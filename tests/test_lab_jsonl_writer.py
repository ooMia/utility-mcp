"""Contract tests for the offline, durable run-record store."""

import errno
import hashlib
import json
import os
import runpy
import stat
import subprocess
import sys
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

import pytest

fcntl = pytest.importorskip("fcntl")

pytestmark = [
    pytest.mark.unit,
    pytest.mark.skipif(os.name != "posix", reason="POSIX local filesystem writer"),
]

ROOT = Path(__file__).resolve().parents[1]
WRITER = ROOT / "lab/performance/append_run_record.py"


def api() -> dict[str, Any]:
    assert WRITER.is_file(), "Durable JSONL writer is missing"
    return runpy.run_path(str(WRITER))


def record(run_id: str) -> dict[str, Any]:
    return {
        "schema_version": 1,
        "run_id": run_id,
        "runner": "asv",
        "task": "git-best",
        "mode": "formal",
        "started_at": "2026-12-08T01:00:00+00:00",
        "finished_at": "2026-12-08T01:00:01+00:00",
        "duration_ms": 1000,
        "source_sha": "a" * 40,
        "harness_head": "a" * 40,
        "config_hash": "b" * 64,
        "status": "succeeded",
        "exit_code": 0,
        "result": {"description": "측정 결과", "samples": [1.25, 2.5]},
    }


def line(value: object) -> bytes:
    return json.dumps(value, ensure_ascii=False).encode("utf-8") + b"\n"


@pytest.fixture
def recovery(tmp_path: Path) -> Path:
    archive = tmp_path / "source"
    archive.mkdir()
    (archive / "evidence").write_bytes(b"source evidence")
    return archive


def test_append_receipt_and_prefix_preservation(tmp_path: Path, recovery: Path) -> None:
    append = api()["append_run_record"]
    store = tmp_path / "runs.jsonl"
    first = record("first")
    receipt = append(store, first, recovery_path=recovery)
    prefix = store.read_bytes()
    assert prefix.endswith(b"\n")
    assert prefix.count(b"\n") == 1
    assert "측정 결과".encode() in prefix
    assert json.loads(prefix) == first
    assert receipt == {
        "status": "appended",
        "run_id": "first",
        "offset": 0,
        "bytes_written": len(prefix),
        "sha256": hashlib.sha256(prefix).hexdigest(),
    }
    second = record("second")
    next_receipt = append(store, second, recovery_path=recovery)
    final = store.read_bytes()
    assert final.startswith(prefix)
    assert list(map(json.loads, final.splitlines())) == [first, second]
    assert next_receipt["offset"] == len(prefix)
    assert next_receipt["sha256"] == hashlib.sha256(final[len(prefix) :]).hexdigest()
    assert (recovery / "evidence").read_bytes() == b"source evidence"


@pytest.mark.parametrize("different", [False, True])
def test_duplicate_is_explicit_and_does_not_write(
    tmp_path: Path,
    recovery: Path,
    different: bool,  # noqa: FBT001
) -> None:
    module = api()
    store = tmp_path / "runs.jsonl"
    value = record("same")
    module["append_run_record"](store, value, recovery_path=recovery)
    before = store.read_bytes()
    if different:
        value["result"] = {"changed": True}
    with pytest.raises(module["RunStoreError"]) as error:
        module["append_run_record"](store, value, recovery_path=recovery)
    assert error.value.code == "duplicate_run_id"
    assert error.value.recovery_path == recovery
    assert not error.value.may_have_appended
    assert store.read_bytes() == before


@pytest.mark.parametrize(
    "damage",
    [
        "unterminated_json",
        "partial_json",
        "blank",
        "bad_utf8",
        "nan",
        "overflow",
        "duplicate_key",
        "old_duplicate",
        "invalid_envelope",
    ],
)
def test_corrupt_store_is_not_repaired_or_appended(
    tmp_path: Path, recovery: Path, damage: str
) -> None:
    module = api()
    store = tmp_path / "runs.jsonl"
    prefix = line(record("first"))
    second = line(record("second"))
    tails = {
        "unterminated_json": second[:-1],
        "partial_json": b'{"run_id":',
        "blank": b"\n",
        "bad_utf8": b"\xff\n",
        "nan": second.replace(b"1.25", b"NaN"),
        "overflow": second.replace(b"1.25", b"1e999"),
        "duplicate_key": second.replace(
            b'"run_id": "second"', b'"run_id": "other", "run_id": "second"'
        ),
        "old_duplicate": prefix,
        "invalid_envelope": b'{"run_id":"second"}\n',
    }
    before = prefix + tails[damage]
    store.write_bytes(before)
    with pytest.raises(module["RunStoreError"]) as error:
        module["append_run_record"](store, record("new"), recovery_path=recovery)
    assert error.value.code == "invalid_store"
    assert not error.value.may_have_appended
    assert store.read_bytes() == before


@pytest.mark.parametrize(
    "damage", ["nan", "inf", "missing", "version", "empty_id", "key", "surrogate"]
)
def test_invalid_input_does_not_create_destination(
    tmp_path: Path, recovery: Path, damage: str
) -> None:
    module = api()
    store = tmp_path / "runs.jsonl"
    value = record("new")
    if damage == "missing":
        del value["result"]
    elif damage == "version":
        value["schema_version"] = True
    elif damage == "empty_id":
        value["run_id"] = ""
    else:
        value["result"] = {
            "nan": {"sample": float("nan")},
            "inf": {"sample": float("inf")},
            "key": {1: "invalid JSON key"},
            "surrogate": {"text": "\ud800"},
        }[damage]
    with pytest.raises(module["RunStoreError"]) as error:
        module["append_run_record"](store, value, recovery_path=recovery)
    assert error.value.code == "invalid_record"
    assert not error.value.may_have_appended
    assert not store.exists()


def test_missing_parent_preserves_recovery_path(tmp_path: Path, recovery: Path) -> None:
    module = api()
    store = tmp_path / "absent" / "runs.jsonl"
    with pytest.raises(module["RunStoreError"]) as error:
        module["append_run_record"](store, record("new"), recovery_path=recovery)
    assert error.value.code == "storage_error"
    assert error.value.recovery_path == recovery
    assert not error.value.may_have_appended
    assert not store.parent.exists()
    assert (recovery / "evidence").read_bytes() == b"source evidence"


def test_symlink_destination_is_not_followed(tmp_path: Path, recovery: Path) -> None:
    module = api()
    target = recovery / "evidence"
    store = tmp_path / "runs.jsonl"
    store.symlink_to(target)
    with pytest.raises(module["RunStoreError"]) as error:
        module["append_run_record"](store, record("new"), recovery_path=recovery)
    assert not error.value.may_have_appended
    assert store.is_symlink()
    assert target.read_bytes() == b"source evidence"


def test_short_writes_are_completed(
    tmp_path: Path, recovery: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    append = api()["append_run_record"]
    store = tmp_path / "runs.jsonl"
    write = os.write

    def short_write(fd: int, data: bytes) -> int:
        return write(fd, data[:17])

    with monkeypatch.context() as patch:
        patch.setattr(os, "write", short_write)
        receipt = append(store, record("short"), recovery_path=recovery)
    final = store.read_bytes()
    assert json.loads(final) == record("short")
    assert receipt["bytes_written"] == len(final)


def test_partial_write_error_preserves_prefix_and_blocks_next_append(
    tmp_path: Path, recovery: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    module = api()
    append = module["append_run_record"]
    store = tmp_path / "runs.jsonl"
    append(store, record("first"), recovery_path=recovery)
    prefix = store.read_bytes()
    write = os.write
    calls = 0

    def broken_write(fd: int, data: bytes) -> int:
        nonlocal calls
        calls += 1
        if calls == 1:
            return write(fd, data[:17])
        raise OSError(errno.ENOSPC, "injected write error")

    with monkeypatch.context() as patch:
        patch.setattr(os, "write", broken_write)
        with pytest.raises(module["RunStoreError"]) as error:
            append(store, record("partial"), recovery_path=recovery)
    assert error.value.code == "write_uncertain"
    assert error.value.may_have_appended
    assert error.value.recovery_path == recovery
    after = store.read_bytes()
    assert after.startswith(prefix)
    assert len(after) == len(prefix) + 17
    with pytest.raises(module["RunStoreError"]) as blocked:
        append(store, record("next"), recovery_path=recovery)
    assert blocked.value.code == "invalid_store"
    assert store.read_bytes() == after
    assert (recovery / "evidence").read_bytes() == b"source evidence"


@pytest.mark.parametrize("failure", ["file_sync", "directory_sync", "readback"])
def test_post_write_failure_is_not_success(
    tmp_path: Path, recovery: Path, monkeypatch: pytest.MonkeyPatch, failure: str
) -> None:
    module = api()
    append = module["append_run_record"]
    store = tmp_path / "runs.jsonl"
    append(store, record("first"), recovery_path=recovery)
    prefix = store.read_bytes()
    sync = os.fsync

    def broken_sync(fd: int) -> None:
        is_directory = stat.S_ISDIR(os.fstat(fd).st_mode)
        if is_directory == (failure == "directory_sync"):
            raise OSError(errno.EIO, "injected sync error")
        sync(fd)

    def wrong_readback(_fd: int, _size: int, _offset: int) -> bytes:
        return b""

    with monkeypatch.context() as patch:
        if failure == "readback":
            patch.setattr(os, "pread", wrong_readback)
        else:
            patch.setattr(os, "fsync", broken_sync)
        with pytest.raises(module["RunStoreError"]) as error:
            append(store, record("uncertain"), recovery_path=recovery)
    assert error.value.code == "write_uncertain"
    assert error.value.may_have_appended
    assert error.value.recovery_path == recovery
    assert store.read_bytes().startswith(prefix)
    assert json.loads(store.read_bytes()[len(prefix) :]) == record("uncertain")
    with pytest.raises(module["RunStoreError"]) as duplicate:
        append(store, record("uncertain"), recovery_path=recovery)
    assert duplicate.value.code == "duplicate_run_id"
    assert (recovery / "evidence").read_bytes() == b"source evidence"


def test_lock_timeout_does_not_append(tmp_path: Path, recovery: Path) -> None:
    module = api()
    store = tmp_path / "runs.jsonl"
    prefix = line(record("first"))
    store.write_bytes(prefix)
    with store.open("rb+") as locked:
        fcntl.flock(locked, fcntl.LOCK_EX)
        with pytest.raises(module["RunStoreError"]) as error:
            module["append_run_record"](
                store, record("next"), recovery_path=recovery, lock_timeout=0.05
            )
        assert error.value.code == "lock_timeout"
        assert not error.value.may_have_appended
        assert store.read_bytes() == prefix


def test_concurrent_threads_preserve_every_record(
    tmp_path: Path, recovery: Path
) -> None:
    append = api()["append_run_record"]
    store = tmp_path / "runs.jsonl"
    values = [record(str(index)) for index in range(16)]

    def write_one(value: dict[str, Any]) -> dict[str, Any]:
        return append(store, value, recovery_path=recovery)

    with ThreadPoolExecutor(max_workers=8) as executor:
        receipts = list(executor.map(write_one, values))
    lines = store.read_bytes().splitlines(keepends=True)
    assert len(lines) == len(values)
    by_id = {json.loads(raw)["run_id"]: json.loads(raw) for raw in lines}
    assert by_id == {value["run_id"]: value for value in values}
    by_offset = {receipt["offset"]: receipt for receipt in receipts}
    offset = 0
    for raw in lines:
        assert by_offset[offset]["sha256"] == hashlib.sha256(raw).hexdigest()
        offset += len(raw)


CHILD = """\
import json, runpy, sys
from pathlib import Path
api = runpy.run_path(sys.argv[1])
try:
    api["append_run_record"](Path(sys.argv[2]), json.loads(sys.argv[3]),
                             recovery_path=Path(sys.argv[4]))
except api["RunStoreError"] as error:
    if error.code == "duplicate_run_id":
        sys.exit(3)
    raise
"""


@pytest.mark.parametrize("same_id", [False, True])
def test_concurrent_processes_serialize_and_detect_duplicate(
    tmp_path: Path,
    recovery: Path,
    same_id: bool,  # noqa: FBT001
) -> None:
    api()
    store = tmp_path / "runs.jsonl"
    workers = 6
    values = [record("same" if same_id else str(index)) for index in range(workers)]

    def write_one(value: dict[str, Any]) -> int:
        process = subprocess.run(  # noqa: S603
            [
                sys.executable,
                "-c",
                CHILD,
                str(WRITER),
                str(store),
                json.dumps(value),
                str(recovery),
            ],
            check=False,
            capture_output=True,
            timeout=15,
        )
        assert process.returncode in {0, 3}, process.stderr.decode()
        return process.returncode

    with ThreadPoolExecutor(max_workers=workers) as executor:
        outcomes = list(executor.map(write_one, values))
    expected = 1 if same_id else workers
    assert outcomes.count(0) == expected
    assert outcomes.count(3) == workers - expected
    rows = [json.loads(raw) for raw in store.read_bytes().splitlines()]
    assert len(rows) == expected
    assert {row["run_id"] for row in rows} == {value["run_id"] for value in values}


GIT_BEST_ARCHIVE = ROOT / "lab/performance/archive/runs/git-best-5nymrw6l"
GIT_BEST_INVENTORY_SHA = (
    "89f3e5cd77cc052b945b43c3e7fc7d8d6b50991f641968c4f25155a97f57e9ed"
)
GIT_BEST_SOURCE = "00a2b182ca6dab4e3af561fbc4d87656a2e46c36"
GIT_BEST_BENCHMARK = "git_best_diff.GitBestDiff.time_metadata"
GIT_BEST_CASES = 768
GIT_BEST_FILES = 27
GIT_BEST_SAMPLES = 3840
GIT_BEST_STATS = 4608


def file_sha256(path: Path) -> str:
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


@pytest.fixture
def actual_asv_record() -> Iterator[dict[str, Any]]:
    if not GIT_BEST_ARCHIVE.exists():
        pytest.skip("Historical local archive is not installed")
    checksum = GIT_BEST_ARCHIVE / "SHA256SUMS.json"
    assert file_sha256(checksum) == GIT_BEST_INVENTORY_SHA
    inventory = json.loads(checksum.read_bytes())
    assert len(inventory) == GIT_BEST_FILES
    names_before = sorted(
        path.relative_to(GIT_BEST_ARCHIVE).as_posix()
        for path in GIT_BEST_ARCHIVE.rglob("*")
    )

    def verify_source_unchanged() -> None:
        assert file_sha256(checksum) == GIT_BEST_INVENTORY_SHA
        assert {
            name: file_sha256(GIT_BEST_ARCHIVE / name) for name in inventory
        } == inventory
        assert (
            sorted(
                path.relative_to(GIT_BEST_ARCHIVE).as_posix()
                for path in GIT_BEST_ARCHIVE.rglob("*")
            )
            == names_before
        )

    verify_source_unchanged()
    try:
        collector = ROOT / "lab/performance/collect_asv_results.py"
        collected = runpy.run_path(str(collector))["collect_asv_record"](
            GIT_BEST_ARCHIVE
        )
        assert collected["run_id"] == "git-best-5nymrw6l"
        assert collected["source_sha"] == collected["harness_head"] == GIT_BEST_SOURCE
        assert collected["result"]["assets"] == inventory
        yield collected
    finally:
        verify_source_unchanged()


@pytest.mark.parametrize("with_prefix", [False, True])
def test_actual_asv_record_round_trip(
    tmp_path: Path,
    actual_asv_record: dict[str, Any],
    capsys: pytest.CaptureFixture[str],
    with_prefix: bool,  # noqa: FBT001
) -> None:
    append = api()["append_run_record"]
    store = tmp_path / "runs.jsonl"
    prefix = b""
    if with_prefix:
        append(store, record("prior"), recovery_path=GIT_BEST_ARCHIVE)
        prefix = store.read_bytes()
    receipt = append(store, actual_asv_record, recovery_path=GIT_BEST_ARCHIVE)
    stored = store.read_bytes()
    assert stored.startswith(prefix)
    raw = stored[len(prefix) :]
    assert raw.endswith(b"\n")
    assert raw.count(b"\n") == 1
    decoded = json.loads(raw.decode("utf-8"))
    assert decoded == actual_asv_record
    expected_bytes = (
        json.dumps(
            actual_asv_record,
            ensure_ascii=False,
            allow_nan=False,
            sort_keys=True,
            separators=(",", ":"),
        ).encode("utf-8")
        + b"\n"
    )
    assert raw == expected_bytes
    assert receipt == {
        "status": "appended",
        "run_id": "git-best-5nymrw6l",
        "offset": len(prefix),
        "bytes_written": len(raw),
        "sha256": hashlib.sha256(raw).hexdigest(),
    }
    result = decoded["result"]
    assert result["selected_cases"] == GIT_BEST_CASES
    assert result["measurement_state"] == "complete"
    (env,) = result["environments"]
    assert env["counts"]["measured"] == GIT_BEST_CASES
    cases = env["benchmarks"][GIT_BEST_BENCHMARK]["cases"]
    assert len(cases) == GIT_BEST_CASES
    assert sum(len(case["samples"]) for case in cases) == GIT_BEST_SAMPLES
    assert sum(len(case["stats"]) for case in cases) == GIT_BEST_STATS
    summary = {
        "receipt": receipt,
        "archive_files": GIT_BEST_FILES,
        "selected_cases": len(cases),
        "samples": GIT_BEST_SAMPLES,
        "stats": GIT_BEST_STATS,
        "existing_prefix_bytes": len(prefix),
    }
    with capsys.disabled():
        print("ASV_JSONL_ROUND_TRIP " + json.dumps(summary, sort_keys=True))  # noqa: T201


def test_actual_asv_record_duplicate_is_rejected(
    tmp_path: Path, actual_asv_record: dict[str, Any]
) -> None:
    module = api()
    append = module["append_run_record"]
    store = tmp_path / "runs.jsonl"
    receipt = append(store, actual_asv_record, recovery_path=GIT_BEST_ARCHIVE)
    before = store.read_bytes()
    with pytest.raises(module["RunStoreError"]) as error:
        append(store, actual_asv_record, recovery_path=GIT_BEST_ARCHIVE)
    assert error.value.code == "duplicate_run_id"
    assert error.value.recovery_path == GIT_BEST_ARCHIVE
    assert not error.value.may_have_appended
    assert store.read_bytes() == before
    assert file_sha256(store) == receipt["sha256"]


@pytest.mark.parametrize(
    ("field", "invalid"),
    [
        ("runner", None),
        ("task", " "),
        ("mode", "unknown"),
        ("status", "failed"),
        ("status", ["succeeded"]),
        ("exit_code", 1),
        ("exit_code", True),
        ("duration_ms", -1),
        ("duration_ms", True),
        ("started_at", "not-a-timestamp"),
        ("started_at", "2026-12-08T01:00:00"),
        ("finished_at", "2026-12-08T00:00:00+00:00"),
        ("source_sha", "not-a-sha"),
        ("harness_head", None),
        ("config_hash", "a" * 40),
    ],
)
@pytest.mark.parametrize("location", ["incoming", "existing"])
def test_invalid_envelope_metadata_blocks_append(
    tmp_path: Path, recovery: Path, field: str, invalid: object, location: str
) -> None:
    module = api()
    store = tmp_path / "runs.jsonl"
    bad = record("bad")
    bad[field] = invalid
    good = record("new")
    before = b""
    if location == "existing":
        before = line(bad) + line(record("prior"))
        store.write_bytes(before)
    with pytest.raises(module["RunStoreError"]) as error:
        module["append_run_record"](
            store,
            bad if location == "incoming" else good,
            recovery_path=recovery,
        )
    expected = "invalid_record" if location == "incoming" else "invalid_store"
    assert error.value.code == expected
    assert not error.value.may_have_appended
    assert error.value.recovery_path == recovery
    if location == "incoming":
        assert not store.exists()
    else:
        assert store.read_bytes() == before


def test_failed_early_run_retains_unknown_provenance(
    tmp_path: Path, recovery: Path
) -> None:
    append = api()["append_run_record"]
    store = tmp_path / "runs.jsonl"
    failed = record("early-failure")
    failed.update(
        source_sha=None,
        harness_head=None,
        config_hash=None,
        status="failed",
        exit_code=2,
        result={"measurement_state": "incomplete"},
    )
    append(store, failed, recovery_path=recovery)
    append(store, record("later"), recovery_path=recovery)
    assert list(map(json.loads, store.read_bytes().splitlines())) == [
        failed,
        record("later"),
    ]
