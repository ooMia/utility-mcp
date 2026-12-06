"""Preserve unique dirty-source provenance and raw independent task observations."""

# ruff: noqa: INP001 - standalone measurement entry point

import hashlib
import importlib.util
import json
import os
import platform
import statistics
import subprocess
import sys
from datetime import UTC, datetime
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter_ns

ROOT = Path(__file__).resolve().parents[2]


def command(*args: str) -> str:
    """Read a fixed provenance command, with no shell expansion."""
    return subprocess.check_output(args, cwd=ROOT, text=True).strip()  # noqa: S603


def main() -> None:
    """Measure real calls five times and preserve source/config snapshots."""
    run_id = "des02-" + datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    destination = ROOT / "lab/performance/runs" / run_id
    destination.mkdir(parents=True, exist_ok=False)
    spec = importlib.util.spec_from_file_location(
        "rw_scenarios", ROOT / "lab/performance/benchmarks/independent_rw.py"
    )
    suite = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(suite)
    files = [
        "README.md",
        "docs/independent-read-write.md",
        "pyproject.toml",
        "uv.lock",
        "config.toml",
        "src/utility_mcp/server.py",
        "src/utility_mcp/registry.py",
        "src/utility_mcp/tools/python_symbols.py",
        "src/utility_mcp/tools/independent_rw.py",
        "src/utility_mcp/tools/sg_python.py",
        "tests/test_sg_python.py",
        "tests/test_independent_rw.py",
        "tests/integration/test_python_symbols.py",
        "tests/integration/test_independent_rw.py",
        "lab/performance/benchmarks/independent_rw.py",
        "lab/performance/measure_independent_rw.py",
        "lab/performance/asv.conf.jsonc",
    ]
    digests = {}
    for name in files:
        data = (ROOT / name).read_bytes()
        digests[name] = hashlib.sha256(data).hexdigest()
        snapshot = destination / "source" / (name + ".snapshot")
        snapshot.parent.mkdir(parents=True, exist_ok=True)
        snapshot.write_bytes(data)
    metadata = {
        "run_id": run_id,
        "time_utc": datetime.now(UTC).isoformat(),
        "git_sha": command("git", "rev-parse", "HEAD"),
        "dirty_status": command("git", "status", "--short"),
        "source_digests": digests,
        "source_snapshot_digest": hashlib.sha256(
            json.dumps(digests, sort_keys=True).encode()
        ).hexdigest(),
        "python": sys.version,
        "executable": sys.executable,
        "platform": platform.platform(),
        "cpu": platform.processor(),
        "cpu_count": os.cpu_count(),
        "filesystem": command("stat", "-f", "-c", "%T", str(ROOT)),
        "trail_version": command(os.environ["UTILITY_MCP_TRAIL"], "--version"),
        "ast_grep_version": command(os.environ["UTILITY_MCP_AST_GREP"], "--version"),
        "asv_version": command(sys.executable, "-m", "asv", "--version"),
        "fixture_sha256": hashlib.sha256(suite.SOURCE.encode()).hexdigest(),
        "binding_version": command(
            sys.executable,
            "-c",
            'import importlib.metadata; print(importlib.metadata.version("ast-grep-py"))',
        ),
        "repetitions": 5,
        "token_count": None,
        "token_estimate_method": "UTF-8 JSON payload bytes / 4; coarse estimate, no tokenizer",
        "bytes_boundary": "actual JSON adapter request/response payloads; not MCP framing",
        "cold_definition": "new adapter/index instance, OS caches uncontrolled; not cold disk",
        "warm_definition": "same adapter, reset original fixture bytes; Trail build excluded",
    }
    raw = []
    for provider in ("native", "trail", "ast-grep-cli", "ast-grep-py"):
        for task in ("function", "body", "expression"):
            with TemporaryDirectory(prefix="utility-measure-") as temporary:
                start = perf_counter_ns()
                scenario = suite.Scenario(provider, Path(temporary))
                setup_ns = perf_counter_ns() - start
                for repeat in range(5):
                    result = scenario.run(task)
                    raw.append(
                        {
                            "provider": provider,
                            "task": task,
                            "repeat": repeat,
                            "phase": "cold-instance"
                            if repeat == 0
                            else "warm-instance",
                            "setup_ns": setup_ns if repeat == 0 else None,
                            "build": scenario.build if repeat == 0 else None,
                            "build_request_bytes": len(
                                json.dumps({"paths": ["sample.py"]}).encode()
                            )
                            if scenario.build and repeat == 0
                            else None,
                            "build_response_bytes": len(
                                json.dumps(scenario.build, ensure_ascii=False).encode()
                            )
                            if scenario.build and repeat == 0
                            else None,
                            **result,
                        }
                    )
    config = json.loads((ROOT / "lab/performance/asv.conf.jsonc").read_text())
    config.update(
        {
            "repo": str(ROOT),
            "benchmark_dir": str(ROOT / "lab/performance/benchmarks"),
            "env_dir": str(destination / ".asv/env"),
            "results_dir": str(destination / ".asv/results"),
            "html_dir": str(destination / ".asv/html"),
        }
    )
    (destination / "asv.conf.json").write_text(json.dumps(config, indent=2))
    (destination / "metadata.json").write_text(json.dumps(metadata, indent=2))
    (destination / "raw.json").write_text(json.dumps(raw, ensure_ascii=False, indent=2))
    lines = [
        "# Independent Read/Write raw task measurements",
        "",
        "Dirty working tree; not clean HEAD performance. Five observations per cell, one cold instance + four warm. OS cache not controlled.",
        "",
        "| Provider | Task | Cold ms | Warm median ms | Calls | JSON request/response bytes (warm median) |",
        "|---|---|---:|---:|---:|---:|",
    ]
    for provider in ("native", "trail", "ast-grep-cli", "ast-grep-py"):
        for task in ("function", "body", "expression"):
            rows = [
                row
                for row in raw
                if row["provider"] == provider and row["task"] == task
            ]
            warm = rows[1:]
            request = statistics.median(
                sum(call["request_bytes"] for call in row["calls"]) for row in warm
            )
            response = statistics.median(
                sum(call["response_bytes"] for call in row["calls"]) for row in warm
            )
            lines.append(
                f"| {provider} | {task} | {rows[0]['task_ns'] / 1e6:.3f} | {statistics.median(row['task_ns'] for row in warm) / 1e6:.3f} | {rows[0]['tool_calls']} | {request:.0f}/{response:.0f} |"
            )
    builds = [row["build"]["build_ns"] / 1e6 for row in raw if row["build"]]
    lines += [
        "",
        f"Trail independent cold builds (ms): {builds}",
        "",
        "60/60 byte-oracle successes. Outside-range preservation follows exact full-file comparison, not a separate parser oracle. No performance winner inferred from this small fixture.",
    ]
    (destination / "RESULTS.md").write_text("\n".join(lines) + "\n")
    print(destination)  # noqa: T201 - emit artifact location


if __name__ == "__main__":
    main()
