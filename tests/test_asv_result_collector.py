"""Offline collector contract tests using immutable temporary archives."""

import hashlib
import json
import runpy
from pathlib import Path
from typing import Any

import pytest

pytestmark = pytest.mark.unit

COLLECTOR = (
    Path(__file__).resolve().parents[1] / "lab/performance/collect_asv_results.py"
)
SHA = "a" * 40
NATIVE = "results/host/aaaaaaaa-env.json"


def module() -> dict[str, Any]:
    assert COLLECTOR.is_file(), "Offline ASV collector is missing"
    return runpy.run_path(str(COLLECTOR))


def digest(path: Path) -> str:
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def write_json(path: Path, value: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value), encoding="utf-8")


def publish(root: Path) -> dict[str, str]:
    inventory = {
        path.relative_to(root).as_posix(): digest(path)
        for path in sorted(root.rglob("*"))
        if path.is_file() and path.name != "SHA256SUMS.json"
    }
    write_json(root / "SHA256SUMS.json", inventory)
    return inventory


def snapshot(root: Path) -> dict[str, str]:
    return {
        path.relative_to(root).as_posix(): digest(path)
        for path in sorted(root.rglob("*"))
        if path.is_file() and not path.is_symlink()
    }


@pytest.fixture
def archive(tmp_path: Path) -> Path:
    root = tmp_path / "archive"
    write_json(
        root / "manifest.json",
        {
            "run_id": "fixture-01",
            "profile": "test-smoke",
            "mode": "smoke",
            "source_sha": SHA,
            "harness_head": SHA,
            "started_at": "2026-12-08T01:00:00+00:00",
            "finished_at": "2026-12-08T01:00:01.250000+00:00",
            "exit_status": 0,
            "selector": None,
        },
    )
    write_json(root / "results/trial-config.json", {"branches": [SHA]})
    publish(root)
    return root


def test_verify_archive_preserves_all_inputs(archive: Path) -> None:
    api = module()
    before = snapshot(archive)
    manifest, inventory = api["verify_archive"](archive)
    assert manifest["run_id"] == "fixture-01"
    assert inventory == {
        "manifest.json": before["manifest.json"],
        "results/trial-config.json": before["results/trial-config.json"],
    }
    assert snapshot(archive) == before


def make_symlink_damage(archive: Path, damage: str, inventory: dict[str, str]) -> None:
    outside = archive.parent / "outside"
    outside.mkdir()
    write_json(outside / "external.json", {"outside": True})
    if damage == "symlink_file":
        (archive / "link.json").symlink_to(outside / "external.json")
        inventory["link.json"] = digest(outside / "external.json")
    else:
        (archive / "linked").symlink_to(outside, target_is_directory=True)
        inventory["linked/external.json"] = digest(outside / "external.json")


@pytest.mark.parametrize(
    "damage",
    [
        "digest",
        "missing_file",
        "undeclared_result",
        "duplicate_key",
        "traversal",
        "absolute",
        "symlink_file",
        "symlink_directory",
        "missing_manifest_entry",
        "bad_hash",
        "missing_inventory",
        "normalized_alias",
    ],
)
def test_verify_archive_rejects_unverifiable_input(archive: Path, damage: str) -> None:
    api = module()
    checksum = archive / "SHA256SUMS.json"
    inventory = json.loads(checksum.read_text(encoding="utf-8"))
    manifest = archive / "manifest.json"
    if damage == "digest":
        manifest.write_bytes(b"{}")
    elif damage == "missing_file":
        (archive / "results/trial-config.json").unlink()
    elif damage == "undeclared_result":
        write_json(archive / NATIVE, {"results": {}})
    elif damage == "duplicate_key":
        value = inventory["manifest.json"]
        checksum.write_text(
            '{"manifest.json":"' + value + '","manifest.json":"' + value + '"}',
            encoding="utf-8",
        )
    elif damage in {"traversal", "absolute", "normalized_alias"}:
        name = {
            "traversal": "../outside.json",
            "absolute": "/outside.json",
            "normalized_alias": "results/./trial-config.json",
        }[damage]
        inventory[name] = "0" * 64
        write_json(checksum, inventory)
    elif damage in {"symlink_file", "symlink_directory"}:
        make_symlink_damage(archive, damage, inventory)
        write_json(checksum, inventory)
    elif damage == "missing_manifest_entry":
        del inventory["manifest.json"]
        write_json(checksum, inventory)
    elif damage == "bad_hash":
        inventory["manifest.json"] = "not-a-sha256"
        write_json(checksum, inventory)
    elif damage == "missing_inventory":
        checksum.unlink()
    before = snapshot(archive)
    with pytest.raises(api["ArchiveValidationError"]):
        api["verify_archive"](archive)
    assert snapshot(archive) == before


def test_verify_archive_rejects_symlink_root(archive: Path, tmp_path: Path) -> None:
    api = module()
    link = tmp_path / "linked-archive"
    link.symlink_to(archive, target_is_directory=True)
    with pytest.raises(api["ArchiveValidationError"]):
        api["verify_archive"](link)


def collect(root: Path) -> dict[str, Any]:
    api = module()
    assert "collect_asv_record" in api, "Native result collector is missing"
    return api["collect_asv_record"](root)


def update_manifest(root: Path, **values: object) -> None:
    path = root / "manifest.json"
    manifest = json.loads(path.read_text(encoding="utf-8"))
    manifest.update(values)
    write_json(path, manifest)


def definition(name: str, params: list[list[str]]) -> dict[str, Any]:
    return {
        "name": name,
        "params": params,
        "param_names": ["a", "b"] if params else [],
        "unit": "seconds",
        "version": "fixture-version",
    }


AXES = [["'a'", "'b'"], ["1", "2"]]


@pytest.fixture
def native(archive: Path) -> Path:
    update_manifest(
        archive,
        profile="test-formal",
        mode="formal",
        selector=r"^demo\.",
        discovery={"selected_cases": 7},
    )
    catalog: dict[str, object] = {"version": 2}
    catalog.update(
        {
            name: definition(name, AXES if name == "demo.param" else [])
            for name in (
                "demo.param",
                "demo.single",
                "demo.ambiguous",
                "demo.absent",
                "other.off",
            )
        }
    )
    write_json(archive / "results/benchmarks.json", catalog)
    write_json(
        archive / "results/host/machine.json",
        {"version": 1, "machine": "host", "os": "Linux"},
    )
    write_json(
        archive / NATIVE,
        {
            "version": 2,
            "commit_hash": SHA,
            "env_name": "env",
            "date": 100,
            "python": "3.15t",
            "params": {"machine": "host", "os": "Linux"},
            "requirements": {"pygit2": "1.21.0"},
            "env_vars": {"PRIVATE_TOKEN": "do-not-copy-secret"},
            "result_columns": ["params", "result", "stats_q_25", "samples"],
            "results": {
                "demo.param": [
                    AXES,
                    [2.0, None, float("nan"), 4.0],
                    [1.5, None, None, 3.5],
                    [[1.0, 3.0], None, None, [3.0, 5.0]],
                ],
                "demo.single": [[], [10.0]],
                "demo.ambiguous": [[], None],
                "other.off": [[], [20.0]],
            },
            "durations": {"<build>": 0.2},
            "unknown_metadata": "do-not-copy-secret",
        },
    )
    publish(archive)
    return archive


def test_collect_native_preserves_case_meaning_and_provenance(native: Path) -> None:
    before = snapshot(native)
    record = collect(native)
    assert record["schema_version"] == 1
    assert record["runner"] == "asv"
    assert record["run_id"] == "fixture-01"
    assert record["task"] == "test-formal"
    expected_duration_ms = 1250
    assert record["duration_ms"] == expected_duration_ms
    assert record["source_sha"] == record["harness_head"] == SHA
    assert record["config_hash"] == before["results/trial-config.json"]
    assert record["status"] == "succeeded"
    assert record["exit_code"] == 0
    result = record["result"]
    native_version = 2
    assert result["native_format_version"] == native_version
    assert result["measurement_state"] == "incomplete"
    expected_cases = 7
    assert result["selected_cases"] == expected_cases
    assert result["assets"][NATIVE] == before[NATIVE]
    (environment,) = result["environments"]
    assert environment["machine"] == "host"
    assert environment["env_name"] == "env"
    assert environment["commit_hash"] == SHA
    assert environment["requirements"] == {"pygit2": "1.21.0"}
    assert environment["counts"] == {
        "measured": 3,
        "failed": 1,
        "skipped": 1,
        "missing": 2,
        "unselected": 1,
    }
    benchmark = environment["benchmarks"]["demo.param"]
    assert benchmark["unit"] == "seconds"
    assert benchmark["params"] == AXES
    cases = benchmark["cases"]
    assert [case["params"] for case in cases] == [
        ["'a'", "1"],
        ["'a'", "2"],
        ["'b'", "1"],
        ["'b'", "2"],
    ]
    assert [case["state"] for case in cases] == [
        "measured",
        "failed",
        "skipped",
        "measured",
    ]
    assert [case["value"] for case in cases] == [2.0, None, None, 4.0]
    assert cases[0]["stats"] == {"q_25": 1.5}
    assert cases[0]["samples"] == [1.0, 3.0]
    single = environment["benchmarks"]["demo.single"]["cases"][0]
    assert single["stats"] == {}
    assert single["samples"] is None
    assert environment["benchmarks"]["demo.ambiguous"]["cases"][0]["state"] == "missing"
    assert environment["benchmarks"]["demo.absent"]["cases"][0]["state"] == "missing"
    off = environment["benchmarks"]["other.off"]["cases"][0]
    assert off["state"] == "unselected"
    expected_off = 20.0
    assert off["value"] == expected_off
    encoded = json.dumps(record, allow_nan=False, sort_keys=True)
    assert "do-not-copy-secret" not in encoded
    assert "PRIVATE_TOKEN" not in encoded
    assert json.dumps(collect(native), allow_nan=False, sort_keys=True) == encoded
    assert snapshot(native) == before


def test_collect_preserves_multiple_environments_and_native_order(native: Path) -> None:
    update_manifest(native, selector=r"^demo\.param", discovery={"selected_cases": 4})
    path = native / NATIVE
    data = json.loads(path.read_text(encoding="utf-8"))
    data["env_name"] = "env-two"
    data["results"]["demo.param"] = [
        [["'b'", "'a'"], ["1", "2"]],
        [8.0, 9.0, 6.0, 7.0],
    ]
    write_json(native / "results/host/aaaaaaaa-env-two.json", data)
    publish(native)
    record = collect(native)
    result = record["result"]
    expected_cases = 4
    assert result["selected_cases"] == expected_cases
    assert result["measurement_state"] == "complete"
    envs = {e["env_name"]: e for e in result["environments"]}
    assert set(envs) == {"env", "env-two"}
    assert envs["env"]["counts"]["failed"] == 1
    assert envs["env"]["counts"]["skipped"] == 1
    assert envs["env-two"]["counts"]["measured"] == expected_cases
    cases = envs["env-two"]["benchmarks"]["demo.param"]["cases"]
    assert cases[0]["params"] == ["'b'", "1"]
    expected_first = 8.0
    assert cases[0]["value"] == expected_first


def damage_native_row(data: dict[str, Any], damage: str) -> None:
    row = data["results"]["demo.param"]
    if damage == "null_columns":
        data["result_columns"] = None
    elif damage == "nonstring_column":
        data["result_columns"][0] = 1
    elif damage == "null_row":
        data["results"]["demo.param"] = None
    elif damage == "duplicate_columns":
        data["result_columns"].append("result")
    elif damage == "overlong_row":
        row.append(None)
    elif damage == "wrong_cardinality":
        row[1].pop()
    elif damage == "wrong_stats_cardinality":
        row[2].pop()
    elif damage == "wrong_samples_cardinality":
        row[3].pop()
    elif damage == "wrong_params":
        row[0][0] = ["'x'", "'y'"]
    elif damage == "infinity":
        row[1][0] = float("inf")


@pytest.mark.parametrize(
    "damage",
    [
        "null_columns",
        "nonstring_column",
        "null_row",
        "duplicate_columns",
        "overlong_row",
        "wrong_cardinality",
        "wrong_stats_cardinality",
        "wrong_samples_cardinality",
        "wrong_params",
        "infinity",
        "unsupported_version",
        "wrong_commit",
        "discovery_mismatch",
        "unknown_benchmark",
        "missing_formal_provenance",
    ],
)
def test_collect_rejects_invalid_native_shape(native: Path, damage: str) -> None:
    path = native / NATIVE
    data = json.loads(path.read_text(encoding="utf-8"))
    if damage in {
        "null_columns",
        "nonstring_column",
        "null_row",
        "duplicate_columns",
        "overlong_row",
        "wrong_cardinality",
        "wrong_stats_cardinality",
        "wrong_samples_cardinality",
        "wrong_params",
        "infinity",
    }:
        damage_native_row(data, damage)
    elif damage == "unsupported_version":
        data["version"] = 3
    elif damage == "wrong_commit":
        data["commit_hash"] = "b" * 40
    elif damage == "discovery_mismatch":
        update_manifest(native, discovery={"selected_cases": 8})
    elif damage == "unknown_benchmark":
        data["results"]["unknown"] = [[], [1.0]]
    elif damage == "missing_formal_provenance":
        update_manifest(native, source_sha=None)
    write_json(path, data)
    publish(native)
    before = snapshot(native)
    api = module()
    assert "collect_asv_record" in api, "Native result collector is missing"
    with pytest.raises(api["ArchiveValidationError"]):
        api["collect_asv_record"](native)
    assert snapshot(native) == before


@pytest.mark.parametrize(
    ("mode", "exit_code", "state"),
    [
        ("check", 0, "not_recorded"),
        ("smoke", 0, "not_recorded"),
        ("formal", 0, "incomplete"),
        ("formal", 2, "incomplete"),
        ("check", 1, "not_recorded"),
    ],
)
def test_collect_preserves_process_exit_without_inventing_measurements(
    archive: Path, mode: str, exit_code: int, state: str
) -> None:
    update_manifest(archive, mode=mode, exit_status=exit_code)
    if exit_code:
        update_manifest(archive, source_sha=None, harness_head=None)
        (archive / "results/trial-config.json").unlink()
    publish(archive)
    result = collect(archive)
    assert result["exit_code"] == exit_code
    assert result["status"] == ("failed" if exit_code else "succeeded")
    assert result["result"]["measurement_state"] == state
    assert result["result"]["environments"] == []
    assert result["result"]["selected_cases"] is None
    if exit_code:
        assert result["config_hash"] is None
        assert result["source_sha"] is None


def test_collect_preserves_missing_environment_results(native: Path) -> None:
    (native / NATIVE).unlink()
    publish(native)
    result = collect(native)["result"]
    expected_cases = 7
    assert result["selected_cases"] == expected_cases
    assert result["measurement_state"] == "incomplete"
    assert result["environments"] == []


@pytest.mark.parametrize("damage", ["missing", "mismatch"])
def test_manifest_snapshot_receipt_must_match_inventory(
    archive: Path, damage: str
) -> None:
    path = archive / "snapshot/uv.lock"
    path.parent.mkdir()
    path.write_bytes(b"recorded harness lock")
    update_manifest(archive, sha256={"uv.lock": digest(path)})
    if damage == "missing":
        path.unlink()
    else:
        path.write_bytes(b"different harness lock")
    publish(archive)
    before = snapshot(archive)
    api = module()
    with pytest.raises(api["ArchiveValidationError"]):
        api["collect_asv_record"](archive)
    assert snapshot(archive) == before


@pytest.mark.parametrize("missing_environment", [False, True])
def test_formal_coverage_includes_known_installed_environments(
    native: Path,
    missing_environment: bool,
) -> None:
    update_manifest(native, selector=r"^demo\.single$", discovery={"selected_cases": 1})
    write_json(
        native / "env/first/asv-env-info.json",
        {"python": "3.15t", "requirements": {"pygit2": "1.21.0"}, "tool_name": "uv"},
    )
    write_json(
        native / "env/first/asv-install-status.json",
        {"commit_hash": SHA, "version": 1},
    )
    if missing_environment:
        write_json(
            native / "env/second/asv-env-info.json",
            {
                "python": "3.15t",
                "requirements": {"pygit2": "1.20.0"},
                "tool_name": "uv",
            },
        )
        write_json(
            native / "env/second/asv-install-status.json",
            {"commit_hash": SHA, "version": 1},
        )
    publish(native)
    result = collect(native)["result"]
    assert result["measurement_state"] == (
        "incomplete" if missing_environment else "complete"
    )
    assert result["known_environment_coverage"] == {
        "installed": 2 if missing_environment else 1,
        "missing": 1 if missing_environment else 0,
    }
    assert result["environments"][0]["counts"]["measured"] == 1
