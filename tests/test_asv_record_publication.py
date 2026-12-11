"""Exercise the archive-first publication CLI with real temporary files."""

import hashlib
import json
import os
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest

pytestmark = [
    pytest.mark.unit,
    pytest.mark.skipif(os.name != "posix", reason="POSIX local filesystem writer"),
]

ROOT = Path(__file__).resolve().parents[1]
PUBLISHER = ROOT / "lab/performance/publish_asv_record.py"
SHA = "a" * 40
MAX_RECEIPT_BYTES = 4096
NAME = "demo.track_value"
NATIVE = "results/host/aaaaaaaa-env.json"
REPLAY = ROOT / "lab/performance/archive/runs/git-best-5nymrw6l"
REPLAY_INVENTORY_SHA = (
    "89f3e5cd77cc052b945b43c3e7fc7d8d6b50991f641968c4f25155a97f57e9ed"
)
REPLAY_RECORD_SHA = "db0ca78cc21e8d37562019551b22e3acf6879af0b1ba6bb7116111cf2ad68e6d"


def snapshot(archive: Path) -> dict[str, str]:
    return {
        path.relative_to(archive).as_posix(): hashlib.sha256(
            path.read_bytes()
        ).hexdigest()
        for path in sorted(archive.rglob("*"))
        if path.is_file()
    }


def write_json(path: Path, data: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data), encoding="utf-8")


def fixture_archive(tmp_path: Path, scenario: str) -> Path:
    archive = tmp_path / "archive"
    mode = scenario if scenario in {"check", "smoke"} else "formal"
    exit_code = 2 if scenario == "process_failure" else 0
    write_json(
        archive / "manifest.json",
        {
            "run_id": "fixture-run",
            "profile": "fixture",
            "mode": mode,
            "source_sha": SHA,
            "harness_head": SHA,
            "started_at": "2026-12-09T00:00:00+00:00",
            "finished_at": "2026-12-09T00:00:01+00:00",
            "exit_status": exit_code,
            "selector": None,
        },
    )
    write_json(archive / "results/trial-config.json", {"branches": [SHA]})
    if mode == "formal":
        write_json(
            archive / "results/benchmarks.json",
            {
                "version": 2,
                NAME: {
                    "name": NAME,
                    "params": [],
                    "param_names": [],
                    "unit": "unit",
                    "version": "fixture-version",
                },
            },
        )
        if scenario != "missing":
            write_json(
                archive / "results/host/machine.json",
                {"version": 1, "machine": "host"},
            )
            value = {"failed_case": None, "skipped_case": float("nan")}.get(
                scenario, 1.25
            )
            write_json(
                archive / NATIVE,
                {
                    "version": 2,
                    "commit_hash": SHA,
                    "env_name": "env",
                    "date": 100,
                    "python": "3.15t",
                    "params": {"machine": "host"},
                    "requirements": {},
                    "env_vars": {"TOKEN": "fixture-private-value"},
                    "result_columns": ["params", "result"],
                    "results": {NAME: [[], [value]]},
                },
            )
    write_json(archive / "SHA256SUMS.json", snapshot(archive))
    return archive


def publish(archive: Path, store: Path) -> tuple[int, dict[str, Any]]:
    assert PUBLISHER.is_file(), "ASV publication bridge is missing"
    process = subprocess.run(  # noqa: S603
        [sys.executable, str(PUBLISHER), str(archive), str(store)],
        check=False,
        capture_output=True,
        timeout=15,
    )
    assert not process.stderr, process.stderr.decode()
    assert process.stdout.count(b"\n") == 1
    assert len(process.stdout) < MAX_RECEIPT_BYTES
    assert b"fixture-private-value" not in process.stdout
    return process.returncode, json.loads(process.stdout)


@pytest.mark.parametrize(
    ("scenario", "process_exit", "measurement_state", "measurement_succeeded"),
    [
        ("complete", 0, "complete", True),
        ("failed_case", 0, "complete", False),
        ("skipped_case", 0, "complete", False),
        ("missing", 0, "incomplete", False),
        ("process_failure", 2, "complete", False),
        ("check", 0, "not_recorded", None),
        ("smoke", 0, "not_recorded", None),
    ],
)
def test_publication_separates_persistence_from_measurement(
    tmp_path: Path,
    scenario: str,
    process_exit: int,
    measurement_state: str,
    measurement_succeeded: bool | None,  # noqa: FBT001
) -> None:
    archive = fixture_archive(tmp_path, scenario)
    before = snapshot(archive)
    store = tmp_path / "runs.jsonl"
    exit_code, result = publish(archive, store)
    assert exit_code == 0
    assert result["status"] == "persisted"
    assert result["process_exit_code"] == process_exit
    assert result["measurement_state"] == measurement_state
    assert result["measurement_succeeded"] is measurement_succeeded
    raw = store.read_bytes()
    assert raw.count(b"\n") == 1
    assert b"fixture-private-value" not in raw
    row = json.loads(raw)
    assert row["exit_code"] == process_exit
    assert row["status"] == ("failed" if process_exit else "succeeded")
    assert row["result"]["measurement_state"] == measurement_state
    assert row["result"]["assets"] == json.loads(
        (archive / "SHA256SUMS.json").read_bytes()
    )
    assert result["receipt"] == {
        "status": "appended",
        "run_id": "fixture-run",
        "offset": 0,
        "bytes_written": len(raw),
        "sha256": hashlib.sha256(raw).hexdigest(),
    }
    assert snapshot(archive) == before


@pytest.mark.parametrize(
    ("damage", "stage", "code"),
    [
        ("archive_digest", "collect", "invalid_archive"),
        ("missing_manifest", "collect", "invalid_archive"),
        ("duplicate", "append", "duplicate_run_id"),
        ("corrupt_store", "append", "invalid_store"),
        ("missing_parent", "append", "storage_error"),
        ("within_archive", "preflight", "destination_inside_archive"),
    ],
)
def test_publication_failure_preserves_recovery_evidence(
    tmp_path: Path, damage: str, stage: str, code: str
) -> None:
    archive = fixture_archive(tmp_path, "complete")
    store = tmp_path / "runs.jsonl"
    if damage == "archive_digest":
        (archive / "manifest.json").write_bytes(b"{}")
    elif damage == "missing_manifest":
        (archive / "manifest.json").unlink()
    elif damage == "duplicate":
        assert publish(archive, store)[0] == 0
    elif damage == "corrupt_store":
        store.write_bytes(b'{"run_id":')
    elif damage == "missing_parent":
        store = tmp_path / "missing" / "runs.jsonl"
    else:
        store = archive / "runs.jsonl"
    before = snapshot(archive)
    previous = store.read_bytes() if store.is_file() else None
    exit_code, result = publish(archive, store)
    assert exit_code == 1
    assert result == {
        "status": "failed",
        "stage": stage,
        "code": code,
        "recovery_path": str(archive),
        "may_have_appended": False,
    }
    assert snapshot(archive) == before
    if previous is None:
        assert not store.exists()
    else:
        assert store.read_bytes() == previous


def test_actual_archive_publication_preserves_verified_record(tmp_path: Path) -> None:
    if not REPLAY.exists():
        pytest.skip("Historical local archive is not installed")
    before = snapshot(REPLAY)
    assert before["SHA256SUMS.json"] == REPLAY_INVENTORY_SHA
    store = tmp_path / "runs.jsonl"
    exit_code, result = publish(REPLAY, store)
    assert exit_code == 0
    assert result["measurement_succeeded"] is True
    assert result["receipt"]["sha256"] == REPLAY_RECORD_SHA
    assert result["receipt"]["bytes_written"] == store.stat().st_size
    assert hashlib.sha256(store.read_bytes()).hexdigest() == REPLAY_RECORD_SHA
    assert result["case_counts"]["measured"] == 768  # noqa: PLR2004
    assert snapshot(REPLAY) == before


@pytest.mark.parametrize(
    ("native_version", "accepted"),
    [
        ("fixture-version", True),
        (None, True),
        ("absent", True),
        ("incompatible-old-version", False),
    ],
)
def test_publication_native_version_compatibility(
    tmp_path: Path,
    native_version: str | None,
    accepted: bool,  # noqa: FBT001
) -> None:
    """Reject incompatible measurements without rejecting legacy absent versions."""
    archive = fixture_archive(tmp_path, "complete")
    native = archive / NATIVE
    data = json.loads(native.read_bytes())
    if native_version != "absent":
        data["result_columns"].append("version")
        data["results"][NAME].append(native_version)
    write_json(native, data)
    inventory = snapshot(archive)
    inventory.pop("SHA256SUMS.json")
    write_json(archive / "SHA256SUMS.json", inventory)
    before = snapshot(archive)
    store = tmp_path / "runs.jsonl"
    exit_code, receipt = publish(archive, store)
    if accepted:
        assert exit_code == 0
        assert receipt["measurement_succeeded"] is True
        assert receipt["case_counts"]["measured"] == 1
        assert (
            json.loads(store.read_bytes())["result"]["measurement_state"] == "complete"
        )
    else:
        assert exit_code == 1
        assert receipt == {
            "status": "failed",
            "stage": "collect",
            "code": "invalid_archive",
            "recovery_path": str(archive),
            "may_have_appended": False,
        }
        assert not store.exists()
    assert snapshot(archive) == before


@pytest.mark.parametrize(
    "native_version", ["fixture-version", None, "incompatible-old-version"]
)
def test_publication_agrees_with_asv_version_oracle(
    tmp_path: Path,
    native_version: str | None,
) -> None:
    """Compare the published measurement with the actual optional ASV loader."""
    asv_results = pytest.importorskip("asv.results")
    archive = fixture_archive(tmp_path, "complete")
    native = archive / NATIVE
    data = json.loads(native.read_bytes())
    data["durations"] = {}
    data["result_columns"].append("version")
    data["results"][NAME].append(native_version)
    write_json(native, data)
    definitions = json.loads((archive / "results/benchmarks.json").read_bytes())
    definitions.pop("version")
    expected = NAME in asv_results.Results.load(str(native)).get_result_keys(
        definitions
    )
    assert expected is (native_version != "incompatible-old-version")
    inventory = snapshot(archive)
    inventory.pop("SHA256SUMS.json")
    write_json(archive / "SHA256SUMS.json", inventory)
    before = snapshot(archive)
    store = tmp_path / "runs.jsonl"
    exit_code, receipt = publish(archive, store)
    assert (exit_code == 0 and receipt.get("measurement_succeeded") is True) is expected
    assert store.exists() is expected
    assert snapshot(archive) == before


@pytest.mark.parametrize(
    "damage", ["integer_limit", "invalid_utf8", "malformed_json", "duplicate_key"]
)
@pytest.mark.parametrize(
    "existing_store", [False, True], ids=["absent-store", "existing-store"]
)
def test_publication_decoder_failure_preserves_recovery_evidence(
    tmp_path: Path,
    damage: str,
    existing_store: bool,  # noqa: FBT001
) -> None:
    """Decoding failures must produce a bounded, pre-append failure receipt."""
    archive = fixture_archive(tmp_path, "complete")
    store = tmp_path / "runs.jsonl"
    if existing_store:
        assert publish(archive, store)[0] == 0
    previous = store.read_bytes() if existing_store else None

    manifest = archive / "manifest.json"
    raw = manifest.read_bytes()
    assert raw.endswith(b"}")
    digit_limit = sys.int_info.default_max_str_digits
    if damage == "integer_limit":
        payload = raw[:-1] + b', "review_probe": ' + b"1" * (digit_limit + 1) + b"}"
    elif damage == "invalid_utf8":
        payload = raw[:-1] + b', "review_probe": "\xff"}'
    elif damage == "duplicate_key":
        payload = raw[:-1] + b', "run_id": "fixture-run"}'
    else:
        payload = raw + b"{"
    manifest.write_bytes(payload)
    inventory = snapshot(archive)
    inventory.pop("SHA256SUMS.json")
    write_json(archive / "SHA256SUMS.json", inventory)
    before = snapshot(archive)

    process = subprocess.run(  # noqa: S603
        [
            sys.executable,
            "-X",
            f"int_max_str_digits={digit_limit}",
            str(PUBLISHER),
            str(archive),
            str(store),
        ],
        check=False,
        capture_output=True,
        timeout=15,
    )
    assert snapshot(archive) == before
    if previous is None:
        assert not store.exists()
    else:
        assert store.read_bytes() == previous

    assert process.returncode == 1
    assert not process.stderr, process.stderr.decode()
    assert process.stdout.count(b"\n") == 1
    assert len(process.stdout) < MAX_RECEIPT_BYTES
    assert json.loads(process.stdout) == {
        "status": "failed",
        "stage": "collect",
        "code": "invalid_archive",
        "recovery_path": str(archive),
        "may_have_appended": False,
    }


@pytest.mark.parametrize(
    "selector",
    ["(", "x{10000000000}", "(" * 1000 + "x" + ")" * 1000],
    ids=["invalid-syntax", "repeat-overflow", "nesting-limit"],
)
def test_publication_reports_uncompilable_selector(
    tmp_path: Path, selector: str
) -> None:
    """Return a collection failure before an append can begin."""
    archive = fixture_archive(tmp_path, "complete")
    manifest = archive / "manifest.json"
    data = json.loads(manifest.read_bytes())
    data["selector"] = selector
    write_json(manifest, data)
    inventory = snapshot(archive)
    inventory.pop("SHA256SUMS.json")
    write_json(archive / "SHA256SUMS.json", inventory)
    before = snapshot(archive)
    store = tmp_path / "runs.jsonl"
    previous = b'{"run_id":"prior"}\n'
    store.write_bytes(previous)

    exit_code, receipt = publish(archive, store)

    assert exit_code == 1
    assert receipt == {
        "status": "failed",
        "stage": "collect",
        "code": "invalid_archive",
        "recovery_path": str(archive),
        "may_have_appended": False,
    }
    assert store.read_bytes() == previous
    assert snapshot(archive) == before
