"""Replay the pinned historical Git-best archive without running ASV."""

import hashlib
import json
import math
import runpy
from itertools import product
from pathlib import Path
from typing import Any

import pytest

pytestmark = pytest.mark.unit

ROOT = Path(__file__).resolve().parents[1]
ARCHIVE = ROOT / "lab/performance/archive/runs/git-best-5nymrw6l"
COLLECTOR = ROOT / "lab/performance/collect_asv_results.py"
NATIVE = (
    "results/Sean/00a2b182-uv-py3.15t-dulwich1.2.22-fastmcp4.2.7-"
    "pygit21.21.0-pytest9.1.1-pytest-xdist3.8.0.json"
)
INVENTORY_SHA = "89f3e5cd77cc052b945b43c3e7fc7d8d6b50991f641968c4f25155a97f57e9ed"
NATIVE_SHA = "08722de3d7e89ae398e07d968f3da4202e5b5111a3726d9a0b6592f9e245a91d"
SOURCE = "00a2b182ca6dab4e3af561fbc4d87656a2e46c36"
NAME = "git_best_diff.GitBestDiff.time_metadata"
VARIANTS = {
    "'pygit2-buffer'",
    "'pygit2-blob'",
    "'dulwich-roundtrip'",
    "'dulwich-stream'",
    "'cli-per-file'",
    "'cli-batch'",
}
EXPECTED_CASES = 768
EXPECTED_FILES = 27


def digest(path: Path) -> str:
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def read_json(path: Path) -> dict[str, Any]:
    return json.loads(path.read_bytes())


@pytest.fixture
def original() -> tuple[dict[str, str], dict[str, Any], dict[str, Any]]:
    if not ARCHIVE.exists():
        pytest.skip("Historical local archive is not installed")
    checksum_path = ARCHIVE / "SHA256SUMS.json"
    assert digest(checksum_path) == INVENTORY_SHA
    inventory = read_json(checksum_path)
    assert len(inventory) == EXPECTED_FILES
    assert {name: digest(ARCHIVE / name) for name in inventory} == inventory
    assert inventory[NATIVE] == NATIVE_SHA
    return (
        inventory,
        read_json(ARCHIVE / NATIVE),
        read_json(ARCHIVE / "results/benchmarks.json"),
    )


def test_git_best_archive_native_case_oracle(
    original: tuple[dict[str, str], dict[str, Any], dict[str, Any]],
) -> None:
    _, native, definitions = original
    assert native["commit_hash"] == SOURCE
    columns = native["result_columns"]
    row = dict(zip(columns, native["results"][NAME], strict=False))
    expected = set(product(VARIANTS, map(str, range(1, 65)), ("'single'", "'all'")))
    assert set(product(*row["params"])) == expected
    assert set(product(*definitions[NAME]["params"])) == expected
    values = row["result"]
    assert len(values) == EXPECTED_CASES
    assert all(type(value) in (float, int) and math.isfinite(value) for value in values)
    samples = row["samples"]
    assert len(samples) == EXPECTED_CASES
    assert all(isinstance(items, list) and items for items in samples)


def test_git_best_archive_replay_matches_every_native_case(
    original: tuple[dict[str, str], dict[str, Any], dict[str, Any]],
    capsys: pytest.CaptureFixture[str],
) -> None:
    inventory, native, definitions = original
    collect = runpy.run_path(str(COLLECTOR))["collect_asv_record"]
    record = collect(ARCHIVE)
    result = record["result"]
    assert record["run_id"] == "git-best-5nymrw6l"
    assert record["source_sha"] == record["harness_head"] == SOURCE
    assert record["config_hash"] == inventory["results/trial-config.json"]
    assert record["status"] == "succeeded"
    assert result["assets"] == inventory
    assert result["selected_cases"] == EXPECTED_CASES
    assert result["measurement_state"] == "complete"
    assert result["known_environment_coverage"] == {"installed": 1, "missing": 0}
    (env,) = result["environments"]
    assert env["native_asset"] == NATIVE
    assert env["machine"] == "Sean"
    assert env["requirements"] == native["requirements"]
    assert env["counts"]["measured"] == EXPECTED_CASES
    assert all(env["counts"][key] == 0 for key in ("failed", "missing", "skipped"))
    benchmark = env["benchmarks"][NAME]
    assert benchmark["unit"] == definitions[NAME]["unit"]
    columns = native["result_columns"]
    row = dict(zip(columns, native["results"][NAME], strict=False))
    assert benchmark["native_version"] == row.get("version")
    assert benchmark["started_at_ms"] == row.get("started_at")
    assert benchmark["duration"] == row.get("duration")
    cases = benchmark["cases"]
    assert len(cases) == EXPECTED_CASES
    expected_params = list(product(*row["params"]))
    assert [tuple(case["params"]) for case in cases] == expected_params
    for index, case in enumerate(cases):
        assert case["state"] == "measured"
        assert case["value"] == row["result"][index]
        assert case["samples"] == row["samples"][index]
        expected_stats = {
            key.removeprefix("stats_"): vector[index]
            for key, vector in row.items()
            if key.startswith("stats_")
            and vector is not None
            and vector[index] is not None
        }
        assert case["stats"] == expected_stats
    encoded = json.dumps(record, allow_nan=False, sort_keys=True)
    assert json.dumps(collect(ARCHIVE), allow_nan=False, sort_keys=True) == encoded
    assert digest(ARCHIVE / "SHA256SUMS.json") == INVENTORY_SHA
    assert {name: digest(ARCHIVE / name) for name in inventory} == inventory
    summary = {
        "archive_files_verified": len(inventory),
        "case_counts": env["counts"],
        "parameter_axis_sizes": [len(axis) for axis in row["params"]],
        "native_result_rows": len(native["results"]),
        "discovery_benchmarks": len(definitions) - 1,
        "native_columns": columns,
        "native_row_length": len(native["results"][NAME]),
        "sample_count": sum(len(items) for items in row["samples"]),
        "samples_per_case_min": min(map(len, row["samples"])),
        "samples_per_case_max": max(map(len, row["samples"])),
        "stats_populated": {
            key: sum(value is not None for value in vector)
            for key, vector in row.items()
            if key.startswith("stats_") and vector is not None
        },
        "duration_entries": len(native.get("durations", {})),
        "duration_entries_retained": len(env["durations"]),
        "environment_inventory_referenced": "results/asv-environments.json"
        in result["assets"],
        "strict_json_bytes": len(encoded.encode("utf-8")),
    }
    with capsys.disabled():
        print("ASV_ARCHIVE_REPLAY " + json.dumps(summary, sort_keys=True))  # noqa: T201
