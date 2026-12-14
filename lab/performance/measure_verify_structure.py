# ruff: noqa: S603, S607
# Standalone measurement CLI; retain ordered per-repeat observations.
"""Preserve one unique structural PoC observation, including real MCP calls."""

import asyncio
import json
import os
import platform
import shutil
import statistics
import subprocess
import sys
from datetime import UTC, datetime
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter_ns
from uuid import uuid4

from benchmarks.verify_structure import CHECKS, Scenario, compact, fixture
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from utility_mcp.tools.verify_structure import _evaluate

ROOT = Path(__file__).resolve().parents[2]


def write(path: Path, value: object) -> None:
    """Write only a new result, never overwrite prior evidence."""
    with path.open("x") as handle:
        json.dump(value, handle, ensure_ascii=False, indent=2)


def git(*args: str) -> str:
    """Observe current worktree Git metadata."""
    return subprocess.check_output(
        ["git", "-c", "core.filemode=false", *args], cwd=ROOT, text=True
    )


async def mcp_samples(root: Path) -> list[dict]:
    """Record compact SDK models, not transport framing or actual token counts."""
    rows = []
    env = {
        **os.environ,
        "UTILITY_MCP_RW_ROOT": str(root),
        "UTILITY_MCP_SYMBOL_ROOT": "",
        "UTILITY_MCP_ENABLED_FILE": "",
        "UTILITY_MCP_AST_GREP": "",
        "UTILITY_MCP_TRAIL": "",
        "UTILITY_MCP_SG_PY": "0",
        "UTILITY_MCP_INSTANCE_MODE": "benchmark",
        "XDG_STATE_HOME": str(root),
    }
    params = StdioServerParameters(
        command=sys.executable, args=["-m", "utility_mcp.server"], env=env
    )
    for workload in ["B01", "B02", "B03"]:
        params.env = {
            **env,
            "UTILITY_MCP_MEASUREMENT_FILE": str(root / f"{workload}.sqlite3"),
        }
        async with (
            stdio_client(params) as (read, send),
            ClientSession(read, send) as client,
        ):
            await client.initialize()
            for size in [4096, 65536, 262144]:
                scenario = Scenario(root, size)
                for method in ["baseline", "verify"]:
                    for repeat in range(3):
                        before = scenario.path.stat()
                        start = perf_counter_ns()
                        if method == "baseline" and workload == "B02":
                            result, _, _ = scenario.baseline(workload)
                            request_bytes = response_bytes = 0
                        else:
                            tid = (
                                "fs.read.native.lines"
                                if method == "baseline"
                                else "fs.read.native.verify_structure"
                            )
                            args = (
                                {"path": "sample.py"}
                                if method == "baseline"
                                else scenario.args
                            )
                            request = {
                                "name": "exec_read_tool",
                                "arguments": {"tid": tid, "args": args},
                            }
                            response = await client.call_tool(**request)
                            if response.is_error:
                                raise AssertionError(str(response))
                            result = response.structured_content
                            request_bytes = compact(request)
                            response_bytes = compact(
                                response.model_dump(
                                    mode="json", by_alias=True, exclude_none=True
                                )
                            )
                            if method == "baseline":
                                initial = result["version"]
                                data = result["source"].encode()
                                checks = _evaluate(data, "sample.py", CHECKS)
                                final = sha256(scenario.path.read_bytes()).hexdigest()
                                result = {
                                    "verdict": "UNKNOWN"
                                    if initial != scenario.version
                                    or final != scenario.version
                                    else "PASS"
                                    if all(c["verdict"] == "PASS" for c in checks)
                                    else "FAIL",
                                    "checks": checks,
                                }
                        elapsed = perf_counter_ns() - start
                        if (
                            result["verdict"] != "PASS"
                            or result["checks"][1]["actual"] != CHECKS[1]["expected"]
                        ):
                            raise AssertionError("literal oracle failed")
                        rows.append(
                            {
                                "size": size,
                                "workload": workload,
                                "method": method,
                                "repeat": repeat,
                                "boundary": "mcp-sdk-model",
                                "request_bytes": request_bytes,
                                "response_bytes": response_bytes,
                                "task_ns": elapsed,
                                "source_changes": int(
                                    scenario.path.read_bytes() != scenario.data
                                    or scenario.path.stat().st_ino != before.st_ino
                                    or scenario.path.stat().st_mtime_ns
                                    != before.st_mtime_ns
                                ),
                                "false_pass": 0,
                            }
                        )
    return rows


def main() -> None:
    """Snapshot current source/config/lock and collect three small repeats."""
    run_id = datetime.now(UTC).strftime("%Y%m%dT%H%M%S") + "-" + uuid4().hex[:8]
    out = ROOT / "lab/performance/.asv" / run_id
    out.mkdir(parents=True, exist_ok=False)
    snapshot = out / "snapshot"
    files = [
        *ROOT.joinpath("src").rglob("*.py"),
        *ROOT.joinpath("tests").rglob("*.py"),
        *ROOT.joinpath("lab/performance/benchmarks").glob("*.py"),
        ROOT / "lab/performance/measure_verify_structure.py",
        ROOT / "lab/performance/asv.conf.jsonc",
        ROOT / "uv.lock",
        ROOT / "pyproject.toml",
    ]
    hashes = {}
    for file in files:
        relative = file.relative_to(ROOT)
        destination = snapshot / relative
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(file, destination)
        hashes[str(relative)] = sha256(file.read_bytes()).hexdigest()
    config = json.loads((ROOT / "lab/performance/asv.conf.jsonc").read_text())
    config.update(
        repo=str(ROOT),
        benchmark_dir=str(ROOT / "lab/performance/benchmarks"),
        env_dir=str(out / "env"),
        results_dir=str(out / "results"),
        html_dir=str(out / "html"),
    )
    write(out / "asv.conf.json", config)
    write(
        out / "provenance.json",
        {
            "run_id": run_id,
            "head": git("rev-parse", "HEAD").strip(),
            "branch": git("branch", "--show-current").strip(),
            "status": git("status", "--short"),
            "source_sha256": hashes,
            "source_tree_digest": sha256(
                json.dumps(hashes, sort_keys=True).encode()
            ).hexdigest(),
            "python": sys.version,
            "executable": sys.executable,
            "platform": platform.platform(),
            "filesystem": subprocess.check_output(
                ["stat", "-f", "-c", "%T", str(ROOT)], text=True
            ).strip(),
            "checks": CHECKS,
            "fixtures": {
                str(s): sha256(fixture(s)).hexdigest() for s in [4096, 65536, 262144]
            },
            "optional_engines": {
                k: "configured" if os.environ.get(k) else "not_configured"
                for k in ["UTILITY_MCP_AST_GREP", "UTILITY_MCP_TRAIL"]
            },
            "notes": "Dirty editable worktree; both methods same source/evaluator. B02 excludes prior edit transfer. MCP models exclude JSON-RPC envelope/framing. B03 fresh adapter and separate MCP process/session; connection startup excluded.",
        },
    )
    rows = []
    with TemporaryDirectory() as temporary:
        root = Path(temporary)
        for size in [4096, 65536, 262144]:
            scenario = Scenario(root, size)
            for workload in ["B01", "B02", "B03"]:
                for method in ["baseline", "verify"]:
                    for repeat in range(3):
                        rows.append(
                            {
                                "size": size,
                                "workload": workload,
                                "method": method,
                                "repeat": repeat,
                                **scenario.run(workload, method),
                            }
                        )
        rows.extend(asyncio.run(mcp_samples(root)))
        # Negative oracle: one absent call expected to be present must never PASS.
        scenario = Scenario(root, 4096)
        scenario.path.write_bytes(b"pass")
        args = {**scenario.args, "expected_version": sha256(b"pass").hexdigest()}
        negative = scenario.native.verify_structure(**args)
        if negative["verdict"] != "FAIL" or negative["checks"][1]["actual"] != 0:
            raise AssertionError("false PASS negative control")
    if any(row["source_changes"] or row["false_pass"] for row in rows):
        raise AssertionError("source preservation or false PASS failed")
    write(out / "raw.json", rows)
    summary = []
    for key in sorted(
        {(r["boundary"], r["size"], r["workload"], r["method"]) for r in rows}
    ):
        group = [
            r
            for r in rows
            if (r["boundary"], r["size"], r["workload"], r["method"]) == key
        ]
        times = [r["task_ns"] for r in group]
        summary.append(
            {
                "boundary": key[0],
                "size": key[1],
                "workload": key[2],
                "method": key[3],
                "median_ns": statistics.median(times),
                "min_ns": min(times),
                "max_ns": max(times),
                "request_bytes": group[0]["request_bytes"],
                "response_bytes": group[0]["response_bytes"],
            }
        )
    write(out / "summary.json", summary)
    write(out / "negative-control.json", negative)
    print(out)


if __name__ == "__main__":
    main()
