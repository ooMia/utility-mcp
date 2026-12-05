"""Interleaved SQLite measurement writer comparison on a local filesystem."""

import csv
import json
import os
import platform
import sqlite3
import sys
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event, Thread
from time import perf_counter_ns, sleep

from utility_mcp.measurement import (
    INSERT_CALL_SQL,
    INSERT_RESPONSE_SQL,
    Measurement,
    MeasurementError,
)
from utility_mcp.server import observe_call, result


class PerEventConnection(Measurement):
    """Reproduce the baseline writer from 530952a4d160815ddd5a5c2bdf6df3c1cf697b10."""

    def _write(self) -> None:
        while (event := self._queue.get()) is not None:
            try:
                with self._connection() as connection:
                    connection.execute(*event)
            except OSError, sqlite3.Error, MeasurementError, OverflowError, ValueError:
                self._failed += 1


COUNT = 400
SEED = 1000
ARGUMENTS = {"payload": "x" * 128}
TOOL = "exec_tool"
TARGET = "benchmark.target"
SELECT_RESPONSES = "SELECT rowid, call_id FROM responses WHERE rowid > ? ORDER BY rowid"


def invoke(store):
    return observe_call(store, TOOL, ARGUMENTS, lambda: result(ARGUMENTS), tid=TARGET)


def measure(db, variant, interval):
    store = variant(db, "measure")
    store.register_names((TOOL, TARGET))
    timestamp = "2026-12-06T00:00:00+00:00"
    with store._connection() as connection:
        connection.executemany(INSERT_CALL_SQL, (
            (f"seed-{i:027x}", store.session_id, "seed", TOOL, TARGET,
             TOOL, TARGET, timestamp, 142)
            for i in range(SEED)
        ))
        connection.executemany(INSERT_RESPONSE_SQL, (
            (f"seed-{i:027x}", timestamp, 100, 142, "success", None)
            for i in range(SEED)
        ))

    submitted = {}
    submissions = []
    visible = []
    queries = []
    finished = Event()
    ready = Event()

    def track_call(tool, args, *, tid=None):
        key = original_record_call(tool, args, tid=tid)
        if key is not None:
            submitted[key] = perf_counter_ns()
        return key

    def observe_commits():
        with closing(sqlite3.connect(db, isolation_level=None)) as connection:
            last = connection.execute("SELECT MAX(rowid) FROM responses").fetchone()[0]
            ready.set()
            while True:
                drained = finished.is_set()
                rows = connection.execute(SELECT_RESPONSES, (last,)).fetchall()
                observed = perf_counter_ns()
                for last, key in rows:
                    visible.append(observed - submitted[key])
                if drained:
                    return
                sleep(0.0005)

    original_record_call = store.record_call
    store.record_call = track_call
    observer = Thread(target=observe_commits, daemon=True)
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

    with closing(sqlite3.connect(db)) as connection:
        seed_counts = connection.execute(
            "SELECT COUNT(*), COUNT(r.call_id) FROM calls c "
            "LEFT JOIN responses r USING (call_id) WHERE c.run_id = 'seed'"
        ).fetchone()
        calls, responses = connection.execute(
            "SELECT COUNT(*), COUNT(r.call_id) FROM calls c "
            "LEFT JOIN responses r USING (call_id) WHERE c.run_id = 'measure'"
        ).fetchone()
        assert connection.execute("PRAGMA foreign_key_check").fetchall() == []
    assert seed_counts == (SEED, SEED)
    assert responses == len(visible)

    metrics = {
        "calls": calls,
        "responses": responses,
        "missing_calls": COUNT - calls,
        "missing_responses": COUNT - responses,
        "write_failures": store._failed,
        "queue_drops": store._dropped,
        "committed_calls_s": round(responses * 1e9 / elapsed, 2),
    }
    for name, observations in {
        "response": submissions, "visible_after_submission": visible, "query": queries
    }.items():
        sorted_values = sorted(observations)
        metrics[f"{name}_n"] = len(sorted_values)
        for percentile in ((50, 95, 99) if name != "query" else (50, 95)):
            if sorted_values:
                rank = (len(sorted_values) * percentile + 99) // 100 - 1
                metrics[f"{name}_p{percentile}_ms"] = round(sorted_values[rank] / 1e6, 6)
    return metrics


def run(output):
    output = Path(output)
    rows = []
    with closing(sqlite3.connect(":memory:")) as connection:
        options = connection.execute("PRAGMA compile_options").fetchall()
    environment = {
        "platform": platform.platform(),
        "python": sys.version,
        "sqlite": sqlite3.sqlite_version,
        "cpus": len(os.sched_getaffinity(0)),
        "wal_autocheckpoint_default": next(
            (option for (option,) in options if option.startswith("DEFAULT_WAL_AUTOCHECKPOINT=")),
            None,
        ),
    }
    output.with_suffix(".json").write_text(json.dumps(environment, indent=2) + "\n")
    for load, interval in (("burst", 0), ("paced_2ms", 0.002)):
        for round_index in range(6):
            variants = (PerEventConnection, Measurement)
            if round_index % 2:
                variants = variants[::-1]
            for variant in variants:
                with TemporaryDirectory(dir=output.parent) as directory:
                    metrics = measure(Path(directory) / "measurement.db", variant, interval)
                rows.append({"load": load, "round": round_index + 1,
                             "variant": variant.__name__, **metrics})
                with output.open("w", newline="") as stream:
                    writer = csv.DictWriter(stream, fieldnames=list(rows[0]))
                    writer.writeheader()
                    writer.writerows(rows)


if __name__ == "__main__":
    run(sys.argv[1])
