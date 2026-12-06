"""SQLite writer benchmarks for utility-mcp."""

import sqlite3
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event, Thread
from time import perf_counter_ns, sleep
from typing import ClassVar

from mcp.types import CallToolResult

from utility_mcp.measurement import (
    INSERT_CALL_SQL,
    INSERT_RESPONSE_SQL,
    Measurement,
)
from utility_mcp.registry import Object
from utility_mcp.server import observe_call, result


class PerEventConnection(Measurement):
    """Reproduce the baseline writer from 530952a4d160815ddd5a5c2bdf6df3c1cf697b10."""

    def _write(self) -> None:
        while (event := self._queue.get()) is not None:
            try:
                with self._connection() as connection:
                    connection.execute(*event)
            except OSError, sqlite3.Error, OverflowError, ValueError:
                self._failed += 1


COUNT = 400
SEED = 1000
ARGUMENTS = {"payload": "x" * 128}
TOOL = "exec_tool"
TARGET = "benchmark.target"
SELECT_RESPONSES = "SELECT rowid, call_id FROM responses WHERE rowid > ? ORDER BY rowid"


def invoke(store: Measurement) -> CallToolResult:
    """Submit one representative tool call to the measurement store."""
    return observe_call(store, TOOL, ARGUMENTS, lambda: result(ARGUMENTS), tid=TARGET)


def _seed(store: Measurement) -> None:
    """Populate the database before the measured interval."""
    timestamp = "2026-12-06T00:00:00+00:00"
    with store._connection() as connection:  # noqa: SLF001 - benchmark fixture
        connection.executemany(
            INSERT_CALL_SQL,
            (
                (
                    f"seed-{i:027x}",
                    store.session_id,
                    "seed",
                    TOOL,
                    TARGET,
                    TOOL,
                    TARGET,
                    timestamp,
                    142,
                )
                for i in range(SEED)
            ),
        )
        connection.executemany(
            INSERT_RESPONSE_SQL,
            (
                (f"seed-{i:027x}", timestamp, 100, 142, "success", None)
                for i in range(SEED)
            ),
        )


def _observe_commits(
    db: Path,
    submitted: dict[str, int],
    visible: list[int],
    finished: Event,
    ready: Event,
) -> None:
    """Observe committed responses until the writer has drained."""
    with closing(sqlite3.connect(db, isolation_level=None)) as connection:
        last = connection.execute("SELECT MAX(rowid) FROM responses").fetchone()[0]
        ready.set()
        while True:
            drained = finished.is_set()
            rows = connection.execute(SELECT_RESPONSES, (last,)).fetchall()
            observed = perf_counter_ns()
            for rowid, key in rows:
                last = rowid
                visible.append(observed - submitted[key])
            if drained:
                return
            sleep(0.0005)


def measure(
    db: Path, variant: type[Measurement], interval: float
) -> dict[str, int | float]:
    """Measure writer throughput, visibility and query latency."""
    store = variant(db, "measure")
    store.register_names((TOOL, TARGET))
    _seed(store)

    submitted: dict[str, int] = {}
    submissions: list[int] = []
    visible: list[int] = []
    queries: list[int] = []
    finished = Event()
    ready = Event()

    def track_call(
        tool: str, arguments: Object, *, tid: str | None = None
    ) -> str | None:
        key = original_record_call(tool, arguments, tid=tid)
        if key is not None:
            submitted[key] = perf_counter_ns()
        return key

    original_record_call = store.record_call
    store.record_call = track_call
    observer = Thread(
        target=_observe_commits,
        args=(db, submitted, visible, finished, ready),
        daemon=True,
    )
    observer.start()
    if not ready.wait(5):
        raise RuntimeError("SQLite visibility observer failed to start")
    start = perf_counter_ns()
    try:
        for i in range(COUNT):
            before = perf_counter_ns()
            invoke(store)
            submissions.append(perf_counter_ns() - before)
            if i % 20 == 0:
                before = perf_counter_ns()
                store.query_calls(name=TARGET, run_id="measure")
                queries.append(perf_counter_ns() - before)
            if interval:
                sleep(interval)
    finally:
        store.close()
        elapsed = perf_counter_ns() - start
        finished.set()
        observer.join()

    calls, responses = _validate_counts(db, visible)
    metrics: dict[str, int | float] = {
        "calls": calls,
        "responses": responses,
        "missing_calls": COUNT - calls,
        "missing_responses": COUNT - responses,
        "write_failures": store._failed,  # noqa: SLF001 - benchmark counter
        "queue_drops": store._dropped,  # noqa: SLF001 - benchmark counter
        "committed_calls_s": round(responses * 1e9 / elapsed, 2),
    }
    _summarize_latencies(metrics, submissions, visible, queries)
    return metrics


def _validate_counts(db: Path, visible: list[int]) -> tuple[int, int]:
    """Check seed and measured response counts."""
    with closing(sqlite3.connect(db)) as connection:
        seed_counts = connection.execute(
            "SELECT COUNT(*), COUNT(r.call_id) FROM calls c "
            "LEFT JOIN responses r USING (call_id) WHERE c.run_id = 'seed'"
        ).fetchone()
        calls, responses = connection.execute(
            "SELECT COUNT(*), COUNT(r.call_id) FROM calls c "
            "LEFT JOIN responses r USING (call_id) WHERE c.run_id = 'measure'"
        ).fetchone()
        assert connection.execute("PRAGMA foreign_key_check").fetchall() == []  # noqa: S101
    assert seed_counts == (SEED, SEED)  # noqa: S101
    assert responses == len(visible)  # noqa: S101
    return calls, responses


def _summarize_latencies(
    metrics: dict[str, int | float],
    submissions: list[int],
    visible: list[int],
    queries: list[int],
) -> None:
    """Add the original nearest-rank latency statistics."""
    for name, observations in {
        "response": submissions,
        "visible_after_submission": visible,
        "query": queries,
    }.items():
        sorted_values = sorted(observations)
        metrics[f"{name}_n"] = len(sorted_values)
        for percentile in (50, 95, 99) if name != "query" else (50, 95):
            if sorted_values:
                rank = (len(sorted_values) * percentile + 99) // 100 - 1
                metrics[f"{name}_p{percentile}_ms"] = round(
                    sorted_values[rank] / 1e6, 6
                )


class SQLiteWriterBenchmarks:
    """Benchmark SQLite writer implementations."""

    params: ClassVar[list[str]] = ["burst", "paced_2ms"]
    param_names: ClassVar[list[str]] = ["load"]

    def setup(self, load: str) -> None:
        """Configure the selected workload."""
        self.interval = 0 if load == "burst" else 0.002
        self.variants = (PerEventConnection, Measurement)

    def time_baseline_writer(self, _load: str) -> None:
        """Time the baseline per-event connection writer."""
        with TemporaryDirectory() as directory:
            db = Path(directory) / "measurement.db"
            measure(db, PerEventConnection, self.interval)

    def time_reuse_writer(self, _load: str) -> None:
        """Time the connection reuse writer."""
        with TemporaryDirectory() as directory:
            db = Path(directory) / "measurement.db"
            measure(db, Measurement, self.interval)

    def track_committed_calls_per_second_baseline(self, _load: str) -> int | float:
        """Track committed calls per second for baseline writer."""
        with TemporaryDirectory() as directory:
            db = Path(directory) / "measurement.db"
            metrics = measure(db, PerEventConnection, self.interval)
        return metrics["committed_calls_s"]

    def track_committed_calls_per_second_reuse(self, _load: str) -> int | float:
        """Track committed calls per second for reuse writer."""
        with TemporaryDirectory() as directory:
            db = Path(directory) / "measurement.db"
            metrics = measure(db, Measurement, self.interval)
        return metrics["committed_calls_s"]

    def track_response_p95_ms_baseline(self, _load: str) -> int | float:
        """Track response p95 latency for baseline writer."""
        with TemporaryDirectory() as directory:
            db = Path(directory) / "measurement.db"
            metrics = measure(db, PerEventConnection, self.interval)
        return metrics.get("response_p95_ms", 0)

    def track_response_p95_ms_reuse(self, _load: str) -> int | float:
        """Track response p95 latency for reuse writer."""
        with TemporaryDirectory() as directory:
            db = Path(directory) / "measurement.db"
            metrics = measure(db, Measurement, self.interval)
        return metrics.get("response_p95_ms", 0)

    def track_commit_visible_p95_ms_baseline(self, _load: str) -> int | float:
        """Track commit visible p95 latency for baseline writer."""
        with TemporaryDirectory() as directory:
            db = Path(directory) / "measurement.db"
            metrics = measure(db, PerEventConnection, self.interval)
        return metrics.get("visible_after_submission_p95_ms", 0)

    def track_commit_visible_p95_ms_reuse(self, _load: str) -> int | float:
        """Track commit visible p95 latency for reuse writer."""
        with TemporaryDirectory() as directory:
            db = Path(directory) / "measurement.db"
            metrics = measure(db, Measurement, self.interval)
        return metrics.get("visible_after_submission_p95_ms", 0)

    def track_query_p95_ms_baseline(self, _load: str) -> int | float:
        """Track query p95 latency for baseline writer."""
        with TemporaryDirectory() as directory:
            db = Path(directory) / "measurement.db"
            metrics = measure(db, PerEventConnection, self.interval)
        return metrics.get("query_p95_ms", 0)

    def track_query_p95_ms_reuse(self, _load: str) -> int | float:
        """Track query p95 latency for reuse writer."""
        with TemporaryDirectory() as directory:
            db = Path(directory) / "measurement.db"
            metrics = measure(db, Measurement, self.interval)
        return metrics.get("query_p95_ms", 0)
