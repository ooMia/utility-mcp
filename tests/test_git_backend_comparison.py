"""Library comparison correctness gates, independent of measured timings."""

import importlib.util
from pathlib import Path

import pytest

pytestmark = pytest.mark.unit


def module():
    path = (
        Path(__file__).parents[1]
        / "lab/performance/benchmarks/git_backend_comparison.py"
    )
    spec = importlib.util.spec_from_file_location("git_backend_comparison", path)
    assert spec is not None and spec.loader is not None
    result = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(result)
    return result


@pytest.mark.parametrize("backend", ["pygit2", "dulwich"])
@pytest.mark.parametrize("selected", [1, 4])
def test_backend_comparison_selected_bytes_and_reset(tmp_path, backend, selected):
    if backend == "dulwich" and importlib.util.find_spec("dulwich") is None:
        pytest.skip("optional git-experimental dependency not installed")
    m = module()
    case = m.LibraryScenario(tmp_path / "repo", 4, selected, backend)
    for _ in range(2):
        assert case.status() == case.expected_status()
        assert len(case.metadata()) == selected
        case.stage()
        case.verify()
        case.reset()


def test_backend_comparison_staged_read_has_no_odb_side_effect(tmp_path):
    if importlib.util.find_spec("dulwich") is None:
        pytest.skip("optional git-experimental dependency not installed")
    m = module()
    for backend in ["pygit2", "dulwich"]:
        case = m.LibraryScenario(tmp_path / backend, 1, 1, backend)
        before = case.git_snapshot()
        case.status()
        case.metadata()
        assert case.git_snapshot() == before
