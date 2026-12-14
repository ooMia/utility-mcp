"""Replay the pinned historical Git-best archive without running ASV."""

import json
import math
import runpy
from itertools import product
from pathlib import Path
from typing import Any

import pytest

pytestmark = pytest.mark.unit

ROOT = Path(__file__).resolve().parents[1]
COLLECTOR = ROOT / "lab/performance/collect_asv_results.py"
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


def read_json(path: Path) -> dict[str, Any]:
    return json.loads(path.read_bytes())


@pytest.fixture
def original(
    git_best_archive: tuple[Path, dict[str, str]],
) -> tuple[dict[str, Any], dict[str, Any]]:
    archive, inventory = git_best_archive
    (asset,) = (name for name, digest in inventory.items() if digest == NATIVE_SHA)
    return read_json(archive / asset), read_json(archive / "results/benchmarks.json")


def test_git_best_archive_native_case_oracle(
    original: tuple[dict[str, Any], dict[str, Any]],
) -> None:
    native, definitions = original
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
    original: tuple[dict[str, Any], dict[str, Any]],
    git_best_archive: tuple[Path, dict[str, str]],
    capsys: pytest.CaptureFixture[str],
) -> None:
    archive, inventory = git_best_archive
    native, definitions = original
    collect = runpy.run_path(str(COLLECTOR))["collect_asv_record"]
    record = collect(archive)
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
    assert inventory[env["native_asset"]] == NATIVE_SHA
    assert env["machine"] == Path(env["native_asset"]).parent.name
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
    assert json.dumps(collect(archive), allow_nan=False, sort_keys=True) == encoded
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
        print("ASV_ARCHIVE_REPLAY " + json.dumps(summary, sort_keys=True))
