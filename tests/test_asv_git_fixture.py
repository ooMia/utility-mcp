import pytest

pytestmark = pytest.mark.unit


@pytest.mark.parametrize("backend", ["pygit2", "cli"])
def test_asv_fixture_reset_is_repeatable(backend):
    import importlib.util
    from pathlib import Path

    path = Path(__file__).parents[1] / "lab/performance/benchmarks/git_workloads.py"
    spec = importlib.util.spec_from_file_location("git_workloads_test", path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    bench = module.GitOperationsBench()
    bench.setup(backend, 1)
    try:
        for _ in range(3):
            assert bench.case.raw_patch()
            assert bench.case.inspect()
            bench.time_stage_hunks(backend, 1)
            bench.case.verify()
            bench.case.reset()
            assert bench.case.inspect()
        bench.time_task(backend, 1)
    finally:
        bench.teardown(backend, 1)
