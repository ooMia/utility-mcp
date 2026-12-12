"""Compare four scheduling cells using independent concurrent requests on one stdio session."""

# ruff: noqa: S607 - standalone experiment with byte and telemetry oracles

import asyncio
import hashlib
import json
import os
import platform
import random
import sqlite3
import statistics
import subprocess
import sys
from contextlib import closing
from importlib.metadata import version
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter_ns

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

ROOT = Path(__file__).resolve().parents[2]
SERVER = Path(__file__).with_name("matrix_server.py")
CELLS = ("C00", "C01", "C02", "C03")
WIDTH = 4
SEED = 3106
SOURCE = b"# fixture\r\n" * 32768 + b"# needle"


def provenance() -> dict:
    """Fingerprint the implementation and both lab drivers before and after."""
    paths = [
        *sorted((ROOT / "src").rglob("*.py")),
        SERVER,
        Path(__file__),
        ROOT / "uv.lock",
    ]
    return {
        "head": subprocess.check_output(
            ["git", "rev-parse", "HEAD"], cwd=ROOT, text=True
        ).strip(),
        "files": {
            str(p.relative_to(ROOT)): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in paths
        },
    }


async def trial(
    cell: str, index: int, destination: Path
) -> dict:  # one isolated client/server lifecycle
    """Time verified independent reads, then exercise conflicting writes out of band."""
    dense = os.environ.get("UTILITY_LAB_DENSE") == "1"
    source = (b"# fixture\r\n# needle\r\n" * 2048) if dense else SOURCE
    with TemporaryDirectory() as fixture:
        root = Path(fixture)
        names = [f"f{i}.py" for i in range(WIDTH)]
        for name in names:
            (root / name).write_bytes(source)
        trace = root / "intervals.jsonl"
        db = root / "measurement.sqlite"
        trail = os.environ.get("UTILITY_MCP_TRAIL")
        params = StdioServerParameters(
            command=sys.executable,
            args=[str(SERVER), cell, fixture, str(trace), *([trail] if trail else [])],
            env={
                "UTILITY_MCP_INSTANCE_MODE": "benchmark",
                "UTILITY_MCP_MEASUREMENT_FILE": str(db),
            },
        )
        records = []
        batches = []
        rpc_count = 0
        async with stdio_client(params) as streams, ClientSession(*streams) as client:
            await client.initialize()
            split = cell in {"C01", "C03"}
            tools = {t.name for t in (await client.list_tools()).tools}
            assert tools == (
                {"list_tools", "exec_read_tool", "exec_write_tool"}
                if split
                else {"list_tools", "exec_tool"}
            )

            async def call(
                tid: str, args: dict, *, write: bool = False
            ) -> tuple[bool, dict]:
                nonlocal rpc_count
                rpc_count += 1
                endpoint = (
                    ("exec_write_tool" if write else "exec_read_tool")
                    if split
                    else "exec_tool"
                )
                response = await client.call_tool(endpoint, {"tid": tid, "args": args})
                return response.is_error, response.structured_content

            async def search(name: str) -> None:
                start = perf_counter_ns()
                error, value = await call(
                    "native_literal_search", {"path": name, "text": "needle"}
                )
                assert not error
                assert len(value["matches"]) == source.count(b"needle")
                records.append(perf_counter_ns() - start)

            await asyncio.gather(*(search(name) for name in names))
            records.clear()
            first = perf_counter_ns()
            for _ in range(6):
                start = perf_counter_ns()
                await asyncio.gather(*(search(name) for name in names))
                batches.append(perf_counter_ns() - start)
            last = perf_counter_ns()

            async def observe(name: str) -> str:
                error, value = await call(
                    "native_read_lines", {"path": name, "start": 1, "end": 1}
                )
                assert not error
                return value["read_ref"]

            async def replace(ref: str, replacement: str) -> tuple[bool, dict]:
                return await call(
                    "native_replace_lines",
                    {"read_ref": ref, "replacement": replacement},
                    write=True,
                )

            refs = await asyncio.gather(observe(names[0]), observe(names[0]))
            if split:
                error, value = await call(
                    "native_replace_lines",
                    {"read_ref": refs[0], "replacement": "pass\n"},
                )
                assert error
                assert value["error"] == "access_denied"
                assert (root / names[0]).read_bytes() == source
            winners = await asyncio.gather(
                *(replace(ref, f"# winner{i}\r\n") for i, ref in enumerate(refs))
            )
            assert sum(not err for err, _ in winners) == 1
            winner = next(i for i, (err, _) in enumerate(winners) if not err)
            assert winners[1 - winner][1]["error"] == "stale_observation"
            assert (
                root / names[0]
            ).read_bytes() == f"# winner{winner}\r\n".encode() + source[
                len(b"# fixture\r\n") :
            ]
            refs = await asyncio.gather(*(observe(name) for name in names[1:]))
            outcomes = await asyncio.gather(
                *(replace(ref, "# separate\r\n") for ref in refs)
            )
            assert all(not err and value["verified"] for err, value in outcomes)
            expected = b"# separate\r\n" + source[len(b"# fixture\r\n") :]
            assert all((root / name).read_bytes() == expected for name in names[1:])
            ref = await observe(names[1])
            read, write = await asyncio.gather(
                call("native_read_lines", {"path": names[1], "start": 1, "end": 1}),
                replace(ref, "# newer\r\n"),
            )
            assert not read[0]
            assert read[1]["source"] in {
                "# separate\r\n",
                "# newer\r\n",
            }
            assert not write[0]
            assert write[1]["verified"]
            assert (root / names[1]).read_bytes() == expected.replace(
                b"# separate", b"# newer", 1
            )
            if trail:
                (root / "symbol.py").write_text("def target(): return 1\n")

                async def build() -> tuple[bool, dict]:
                    return await call(
                        "trail_build_scope", {"paths": ["symbol.py"]}, write=True
                    )

                error, graph = await build()
                assert not error, graph
                symbol = next(n["id"] for n in graph["nodes"] if n["name"] == "target")
                error, span = await call("trail_inspect_span", {"symbol_id": symbol})
                assert not error
                rebuild, related = await asyncio.gather(
                    build(), call("trail_related", {"symbol_id": symbol})
                )
                assert not rebuild[0]
                assert not related[0]
                error, _ = await call(
                    "trail_replace_span",
                    {"span_ref": span["span_ref"], "replacement": "pass"},
                    write=True,
                )
                assert error
                assert (root / "symbol.py").read_bytes() == b"def target(): return 1\n"
        (destination / f"{index}-{cell}.jsonl").write_bytes(trace.read_bytes())
        with closing(sqlite3.connect(db)) as conn:
            paired = conn.execute(
                "select count(*) from calls join responses using(call_id)"
            ).fetchone()[0]
        assert paired == rpc_count, (paired, rpc_count)
        intervals = [
            row
            for line in trace.read_text().splitlines()
            if (row := json.loads(line))[1] >= first and row[2] <= last
        ]
        events = sorted(
            (t, change) for _, a, b in intervals for t, change in ((a, 1), (b, -1))
        )
        active = peak = 0
        for _, change in events:
            active += change
            peak = max(peak, active)
        return {
            "cell": cell,
            "trial": index,
            "latency_ns": records,
            "batch_ns": batches,
            "peak": peak,
            "paired": paired,
            "rpc_count": rpc_count,
            "read_errors": 0,
            "missing_pairs": rpc_count - paired,
            "graph_checked": bool(trail),
        }


async def main(destination: Path) -> None:
    """Counterbalance trials and retain per-call observations."""
    destination.mkdir(parents=True, exist_ok=False)
    before = provenance()
    rng = random.Random(SEED)  # noqa: S311 - reproducible order
    rows = []
    for index in range(3):
        order = list(CELLS)
        rng.shuffle(order)
        for cell in order:
            rows.append(await trial(cell, index, destination))
            (destination / "raw.json").write_text(json.dumps(rows))
    assert before == provenance()
    metadata = {
        "source": before,
        "seed": SEED,
        "versions": {n: version(n) for n in ("mcp", "fastmcp", "asv")},
        "python": sys.version,
        "gil": sys._is_gil_enabled(),  # CPython runtime probe
        "kernel": platform.release(),
        "fixture_sha256": hashlib.sha256(
            (b"# fixture\r\n# needle\r\n" * 2048)
            if os.environ.get("UTILITY_LAB_DENSE") == "1"
            else SOURCE
        ).hexdigest(),
        "dense": os.environ.get("UTILITY_LAB_DENSE") == "1",
    }
    (destination / "metadata.json").write_text(json.dumps(metadata, indent=2))
    for cell in CELLS:
        group = [r for r in rows if r["cell"] == cell]
        ms = [n / 1e6 for r in group for n in r["latency_ns"]]
        rate = [len(r["latency_ns"]) * 1e9 / sum(r["batch_ns"]) for r in group]
        print(
            cell,
            statistics.median(ms),
            statistics.quantiles(ms, n=100, method="inclusive")[94],
            rate,
            [r["peak"] for r in group],
        )


if __name__ == "__main__":
    asyncio.run(main(Path(sys.argv[1]).resolve()))
