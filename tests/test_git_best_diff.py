"""Fixture-only parity gates for the Git best-observed diff experiment."""

import importlib.util
from pathlib import Path

import pytest

pytestmark = pytest.mark.unit


@pytest.mark.parametrize(
    "variant",
    [
        "pygit2-buffer",
        "pygit2-blob",
        "dulwich-roundtrip",
        "dulwich-stream",
        "cli-per-file",
        "cli-batch",
    ],
)
@pytest.mark.parametrize(
    ("changed", "selection"), [(1, "all"), (16, "single"), (64, "all")]
)
def test_diff_metadata_and_read_only(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    variant: str,
    changed: int,
    selection: str,
) -> None:
    if variant.startswith("dulwich") and importlib.util.find_spec("dulwich") is None:
        pytest.skip("optional git-experimental dependency not installed")
    monkeypatch.syspath_prepend(str(Path(__file__).parents[1] / "lab/performance"))
    # Import the benchmark only after selecting the local ASV suite.
    from benchmarks.git_best_diff import DiffScenario  # noqa: PLC0415

    scenario = DiffScenario(tmp_path / "repo", changed, selection)
    before = scenario.git_snapshot()
    expected = [
        (f"file-{i:04d}.txt", ((3, 7, 3, 7), (103, 7, 103, 7), (203, 7, 203, 7)))
        for i in range(1 if selection == "single" else changed)
    ]
    assert scenario.metadata(variant) == expected
    assert scenario.metadata(variant) == expected
    assert scenario.git_snapshot() == before
