"""Validate benchmark evidence rather than accepting paired zero-row loss."""

import runpy
import sqlite3
from contextlib import closing
from pathlib import Path

import pytest

pytestmark = pytest.mark.unit


def test_enabled_benchmark_rejects_silent_pair_loss() -> None:
    """An enabled sample with every pair lost must fail its ASV integrity gate."""
    path = (
        Path(__file__).parents[1]
        / "lab/performance/benchmarks/measurement_middleware.py"
    )
    benchmark = runpy.run_path(str(path))["MiddlewareCalls"]()
    benchmark.setup("list_tools", "enabled")
    try:
        benchmark.time_sequential_calls("list_tools", "enabled")
        benchmark.store.close()
        with closing(sqlite3.connect(benchmark.store.path)) as connection, connection:
            connection.execute("DELETE FROM responses")
            connection.execute("DELETE FROM calls")
        with pytest.raises(RuntimeError, match="lost observation"):
            benchmark.teardown("list_tools", "enabled")
    finally:
        benchmark.runner.close()
        benchmark.store.close()
        benchmark.directory.cleanup()
