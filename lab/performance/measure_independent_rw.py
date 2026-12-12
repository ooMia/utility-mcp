"""Preserve unique dirty-source provenance and raw independent task observations."""

# Standalone measurement entry point.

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


def provider_versions(providers: list[str]) -> dict:
    """Describe only available provider binaries and bindings."""
    executables = {"trail": "UTILITY_MCP_TRAIL", "ast-grep-cli": "UTILITY_MCP_AST_GREP"}
    versions = {
        provider: {
            "version": command(os.environ[key], "--version"),
            "binary_sha256": hashlib.sha256(
                Path(os.environ[key]).read_bytes()
            ).hexdigest(),
        }
        for provider, key in executables.items()
        if provider in providers
    }
    if "ast-grep-py" in providers:
        from importlib.metadata import version  # optional provider

        versions["ast-grep-py"] = {"version": version("ast-grep-py")}
    return versions


def main() -> None:  # standalone experiment and evidence collection
    """Measure real calls five times and preserve explicit source snapshots."""
    run_id = "des02-" + datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    destination = ROOT / "lab/performance/runs" / run_id
    destination.mkdir(parents=True, exist_ok=False)
    spec = importlib.util.spec_from_file_location(
        "rw_scenarios", ROOT / "lab/performance/benchmarks/independent_rw.py"
    )
    if spec is None or spec.loader is None:
        raise RuntimeError("Independent RW benchmark loader unavailable")
    suite = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(suite)
    files = [
        "README.md",
        "docs/reference/independent-read-write.md",
        "pyproject.toml",
        "uv.lock",
        *command("git", "ls-files", "src/**/*.py").splitlines(),
        "tests/test_sg_python.py",
        "tests/test_independent_rw.py",
        "tests/test_python_symbols.py",
        "tests/integration/test_external_adapter_boundary.py",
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
        "dirty_status": command(
            "git",
            "--no-optional-locks",
            "-c",
            "core.filemode=false",
            "status",
            "--short",
        ),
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
        "asv_version": command(sys.executable, "-m", "asv", "--version"),
        "fixture_sha256": hashlib.sha256(suite.SOURCE.encode()).hexdigest(),
        "repetitions": 5,
        "token_count": None,
        "token_estimate_method": "UTF-8 JSON payload bytes / 4; coarse estimate, no tokenizer",
        "bytes_boundary": "actual JSON adapter request/response payloads; not MCP framing",
        "cold_definition": "new adapter/index instance, OS caches uncontrolled; not cold disk",
        "warm_definition": "same adapter, reset original fixture bytes; Trail build excluded",
    }
    providers = []
    unavailable = {}
    for provider in ("native", "trail", "ast-grep-cli", "ast-grep-py"):
        try:
            suite.require_provider(provider)
        except NotImplementedError as error:
            unavailable[provider] = str(error)
        else:
            providers.append(provider)
    metadata["provider_versions"] = provider_versions(providers)
    metadata["unavailable"] = unavailable
    raw = []
    for provider in providers:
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
    if command("git", "rev-parse", "HEAD") != metadata["git_sha"] or any(
        hashlib.sha256((ROOT / name).read_bytes()).hexdigest() != digest
        for name, digest in digests.items()
    ):
        raise RuntimeError("Source changed during measurement")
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
        "Source hashes, HEAD and working-tree status are in metadata.json. Five observations per cell include one cold instance and four warm instances. OS cache is uncontrolled.",
        "",
        "| Provider | Task | Cold ms | Warm median ms | Calls | JSON request/response bytes (warm median) |",
        "|---|---|---:|---:|---:|---:|",
    ]
    for provider in providers:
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
        f"{len(raw)} byte-oracle successes. Outside-range preservation follows exact full-file comparison, using an independent expected-byte fixture.",
    ]
    (destination / "RESULTS.md").write_text("\n".join(lines) + "\n")
    print(destination)  # emit artifact location


if __name__ == "__main__":
    main()
