# ruff: noqa: INP001, ANN001, ANN201, ANN202, D103, S101, S311, S608, PLR2004, PLR0915, FBT002, FBT003, B023, SIM105, RET504, T201
# Lab fixtures and trusted CLI inputs; no production policy exceptions.
"""Real stdio paired controls; raw payloads never leave temporary fixture roots."""

import asyncio
import gzip
import hashlib
import json
import math
import os
import random
import sqlite3
import sys
from contextlib import contextmanager
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter_ns

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from utility_mcp.measurement import Measurement

ROOT = Path(__file__).resolve().parents[3]
OUT = Path(os.environ.get("RF01_OUTPUT", str(ROOT / "lab/performance/rf01/evidence")))
OUT.mkdir(parents=True, exist_ok=True)
SEED = 6101
COUNT = 256
WARMUP = 16
CAL = {"year": 2026, "month": 12, "ordinal": 2, "weekday": "wednesday"}
SOURCE = b"# fixture\r\n" * 2048 + b"def target(): return 1\n"
SPARSE = b"# fixture\r\n" * 32768 + b"# needle"
DENSE = b"# fixture\r\n# needle\r\n" * 2048


def quantile(values, q):
    if not values:
        raise ValueError("empty latency sample")
    return sorted(values)[max(0, math.ceil(len(values) * q) - 1)]


def verify(workload, value):
    if workload == "calendar":
        assert value == {"date": "2026-12-09"}
    elif workload == "search":
        assert len(value["matches"]) == 1
    elif workload == "inspect":
        assert value["source"].encode() == SOURCE
        assert value["version"] == hashlib.sha256(SOURCE).hexdigest()
    elif workload.startswith("native"):
        assert len(value["matches"]) == (1 if workload.endswith("sparse") else 2048)
    elif workload.startswith("query"):
        assert len(value["calls"]) == (1 if workload.endswith("small") else 100)
        assert all(row["run_id"] == "fixture-seed" for row in value["calls"])


def seed_database(db):
    meter = Measurement(db, run_id="fixture-seed")
    meter.register_names(("exec_read_tool", "calendar.nth_weekday_of_month"))
    for i in range(128):
        cid = meter.record_call(
            "exec_read_tool", {"seed": i}, tid="calendar.nth_weekday_of_month"
        )
        meter.record_response(
            cid, {"date": "2026-12-09"}, 1, error=False, error_code=None
        )
    meter.close()


def rss(pid):
    try:
        lines = Path(f"/proc/{pid}/status").read_text().splitlines()
        return int(next(x.split()[1] for x in lines if x.startswith("VmRSS:")))
    except OSError, StopIteration:
        return 0


def proc_cpu(pid):
    fields = Path(f"/proc/{pid}/stat").read_text().rpartition(")")[2].split()
    return (int(fields[11]) + int(fields[12])) / os.sysconf("SC_CLK_TCK")


@contextmanager
def fixture(name):
    with TemporaryDirectory(
        prefix="trial-", dir=str(Path(os.environ["RF01_ROOT"]) / "fixtures")
    ) as d:
        root = Path(d)
        try:
            yield root
        finally:
            if (root / "trace.json").exists() and sys.exc_info()[0] is not None:
                diagnostics = OUT / "session-traces"
                diagnostics.mkdir(exist_ok=True)
                (diagnostics / (name + ".json")).write_bytes(
                    (root / "trace.json").read_bytes()
                )


async def sample_rss(pid, stop, values, cpu_samples):
    while not stop.is_set():
        values.append(rss(pid))
        cpu_samples.append((perf_counter_ns(), proc_cpu(pid)))
        try:
            await asyncio.wait_for(stop.wait(), 0.01)
        except TimeoutError:
            pass


def request(workload, i):
    if workload == "mixed":
        workload = ("search", "query-large", "calendar")[i % 3]
    if workload == "calendar":
        return workload, "calendar.compute.nth_weekday_of_month", CAL
    if workload == "search":
        return workload, "search", {"path": "symbols.py", "name": "target"}
    if workload == "inspect":
        return workload, "inspect", {"path": "symbols.py"}
    if workload.startswith("query"):
        return (
            workload,
            "measurement.read.calls",
            {
                "name": "calendar.nth_weekday_of_month",
                "run_id": "fixture-seed",
                "limit": 1 if workload.endswith("small") else 100,
            },
        )
    return (
        workload,
        "native_literal_search",
        {
            "path": "sparse.py" if workload.endswith("sparse") else "dense.py",
            "text": "needle",
        },
    )


async def session(mode, cap, trial, native, smoke=False):
    name = f"t{trial}-{mode}-c{cap}-native{int(native)}"
    with fixture(name) as root:
        for name, data in (
            ("symbols.py", SOURCE),
            ("sparse.py", SPARSE),
            ("dense.py", DENSE),
        ):
            (root / name).write_bytes(data)
        db = root / "observations.sqlite3"
        trace = root / "trace.json"
        seed_database(db)
        env = {
            k: os.environ[k]
            for k in (
                "PATH",
                "TMPDIR",
                "HOME",
                "XDG_STATE_HOME",
                "XDG_CACHE_HOME",
                "XDG_CONFIG_HOME",
            )
            if k in os.environ
        }
        for name in ("home", "cache", "config", "state"):
            (root / name).mkdir()
        env.update(
            HOME=str(root / "home"),
            XDG_CACHE_HOME=str(root / "cache"),
            XDG_CONFIG_HOME=str(root / "config"),
            XDG_STATE_HOME=str(root / "state"),
            UTILITY_MCP_MEASUREMENT_FILE=str(db),
            UTILITY_MCP_RUN_ID="rf01-trial",
        )
        params = StdioServerParameters(
            command=sys.executable,
            args=[
                "-m",
                "lab.performance.rf01.server",
                mode,
                str(cap),
                str(root),
                str(trace),
                *(["native"] if native else []),
            ],
            env=env,
            cwd=str(ROOT),
        )
        calls = 0
        cells = []
        workloads = (
            ["native-sparse", "native-dense"]
            if native
            else [
                "calendar",
                "search",
                "inspect",
                "mixed",
                "query-small",
                "query-large",
            ]
            if cap == 2
            else ["mixed"]
        )
        random.Random(SEED + trial).shuffle(workloads)
        widths = [1, 2, 4, 8] if not smoke else [4]
        async with stdio_client(params) as streams, ClientSession(*streams) as client:
            await client.initialize()
            assert {t.name for t in (await client.list_tools()).tools} == {
                "list_tools",
                "exec_tool",
                "exec_read_tool",
                "exec_write_tool",
            }
            pid = int(trace.with_suffix(".pid").read_text())
            for workload in workloads:
                for width in widths:
                    latency = []
                    sizes = []
                    stop = asyncio.Event()
                    rss_samples = []
                    cpu_samples = []

                    async def call(i, record):
                        nonlocal calls
                        kind, tid, args = request(workload, i)
                        start = perf_counter_ns()
                        response = await asyncio.wait_for(
                            client.call_tool(
                                "exec_read_tool", {"tid": tid, "args": args}
                            ),
                            30,
                        )
                        elapsed = perf_counter_ns() - start
                        calls += 1
                        assert not response.is_error, (
                            mode,
                            workload,
                            response.structured_content,
                        )
                        verify(kind, response.structured_content)
                        if record:
                            latency.append(elapsed)
                            sizes.append(len(response.model_dump_json().encode()))

                    for i in range(WARMUP):
                        await call(i, False)
                    sampler = asyncio.create_task(
                        sample_rss(pid, stop, rss_samples, cpu_samples)
                    )
                    cpu_before = proc_cpu(pid)
                    start = perf_counter_ns()
                    n = 16 if smoke else COUNT
                    try:
                        for i in range(0, n, width):
                            await asyncio.gather(
                                *(call(j, True) for j in range(i, min(i + width, n)))
                            )
                    finally:
                        elapsed = perf_counter_ns() - start
                        stop.set()
                        await sampler
                    assert len(latency) == n
                    cells.append(
                        {
                            "mode": mode,
                            "cap": cap,
                            "trial": trial,
                            "workload": workload,
                            "concurrency": width,
                            "count": n,
                            "warmup": WARMUP,
                            "wall_ns": elapsed,
                            "start_ns": start,
                            "end_ns": start + elapsed,
                            "cpu_delta_s": proc_cpu(pid) - cpu_before,
                            "cpu_samples": cpu_samples,
                            "errors": 0,
                            "cancelled": 0,
                            "latency_ns": latency,
                            "response_bytes": sizes,
                            "sampled_rss_peak_kib": max(rss_samples, default=rss(pid)),
                            "throughput": n / (elapsed / 1e9),
                            "p50_ns": quantile(latency, 0.5),
                            "p95_ns": quantile(latency, 0.95),
                            "p99_ns": quantile(latency, 0.99),
                        }
                    )
        trace = root / "trace.json"
        assert trace.exists(), "server did not complete finally/drain"
        telemetry = json.loads(trace.read_text())
        assert telemetry["normal_return"]
        with sqlite3.connect(db) as con:
            counts = [
                con.execute(f"select count(*) from {table}").fetchone()[0]
                for table in ("calls", "responses")
            ]
            assert counts == [calls + 128, calls + 128], (calls, counts)
            assert con.execute("pragma foreign_key_check").fetchall() == []
        data = {
            "mode": mode,
            "cap": cap,
            "trial": trial,
            "native": native,
            "cells": cells,
            "rpc_calls": calls,
            "db_counts": counts,
            "telemetry": telemetry,
            "fixture_sha256": {
                k: hashlib.sha256(v).hexdigest()
                for k, v in (("symbols", SOURCE), ("sparse", SPARSE), ("dense", DENSE))
            },
        }
        return data


async def main(smoke=False):
    target = OUT / ("matrix-smoke" if smoke else "matrix")
    target.mkdir(exist_ok=False)
    order = []
    for trial in range(1 if smoke else 5):
        configs = [(False, c) for c in ([2] if smoke else [1, 2, 4, 8])] + [(True, 2)]
        random.Random(SEED + trial).shuffle(configs)
        for native, cap in configs:
            modes = ["B0", "B1", "B2"]
            random.Random(SEED + trial + cap).shuffle(modes)
            for mode in modes:
                name = f"t{trial}-{mode}-c{cap}-native{int(native)}"
                print(name, flush=True)
                (target / "progress.json").write_text(
                    json.dumps({"current": name, "completed": order}) + "\n"
                )
                try:
                    result = await asyncio.wait_for(
                        session(mode, cap, trial, native, smoke), 300
                    )
                except BaseException as exc:
                    (target / (name + "-failure.json")).write_text(
                        json.dumps(
                            {
                                "mode": mode,
                                "cap": cap,
                                "trial": trial,
                                "native": native,
                                "error_type": type(exc).__name__,
                                "completed_order": order,
                                "status": "failed-no-valid-result",
                            }
                        )
                        + "\n"
                    )
                    raise
                (target / (name + ".json.gz")).write_bytes(
                    gzip.compress((json.dumps(result) + "\n").encode(), mtime=0)
                )
                order.append(name)
                (target / "order.json").write_text(json.dumps(order) + "\n")
    print("completed", len(order), "sessions", flush=True)


if __name__ == "__main__":
    asyncio.run(main("--smoke" in sys.argv))
