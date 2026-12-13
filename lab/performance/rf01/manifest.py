# ruff: noqa: INP001, S603, S607, T201
"""Bind measurements to source, interpreter and exact installed distributions."""

import hashlib
import json
import os
import platform
import subprocess
import sys
import sysconfig
from datetime import UTC, datetime
from importlib.metadata import distributions
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
OUT = ROOT / "lab/performance/rf01/evidence"
BASE = "63bdcfc761742158a639a64d79a66b4cf5a3ac1c"


def git(*args: str) -> bytes:
    """Read worktree Git evidence with filemode and index refresh disabled."""
    return subprocess.check_output(
        ["git", "-c", "core.filemode=false", *args],
        cwd=ROOT,
        env={**os.environ, "GIT_OPTIONAL_LOCKS": "0"},
    )


paths = [
    *sorted((ROOT / "src").rglob("*.py")),
    *sorted((ROOT / "lab/performance/rf01").glob("*.py")),
    ROOT / "lab/performance/rf01/env.sh",
    ROOT / "lab/performance/benchmarks/rf01_concurrency.py",
    ROOT / "pyproject.toml",
    ROOT / "uv.lock",
    ROOT / ".python-version",
]
hashes = {
    str(p.relative_to(ROOT)): hashlib.sha256(p.read_bytes()).hexdigest() for p in paths
}
subprocess.run(
    [
        "git",
        "-c",
        "core.filemode=false",
        "diff",
        "--exit-code",
        BASE,
        "--",
        "src",
        "tests",
        "config.toml",
        "uv.lock",
        "pyproject.toml",
        ".python-version",
    ],
    cwd=ROOT,
    check=True,
    stdout=subprocess.DEVNULL,
)
record = {
    "timestamp": datetime.now(UTC).isoformat(),
    "baseline_sha": BASE,
    "candidate_sha": git("rev-parse", "HEAD").decode().strip(),
    "candidate_tree": git("rev-parse", "HEAD^{tree}").decode().strip(),
    "baseline_diff_sha256": hashlib.sha256(git("diff", BASE, "HEAD")).hexdigest(),
    "source_hashes": hashes,
    "source_digest": hashlib.sha256(
        json.dumps(hashes, sort_keys=True).encode()
    ).hexdigest(),
    "python": sys.version,
    "executable": sys.executable,
    "gil_enabled": sys._is_gil_enabled(),  # noqa: SLF001 - actual runtime probe
    "gil_build": sysconfig.get_config_var("Py_GIL_DISABLED"),
    "dependencies": sorted((d.metadata["Name"], d.version) for d in distributions()),
    "platform": platform.platform(),
    "cpu_affinity": sorted(os.sched_getaffinity(0)),
    "cpu": next(
        x.split(":", 1)[1].strip()
        for x in Path("/proc/cpuinfo").read_text().splitlines()
        if x.startswith("model name")
    ),
    "source_fs": subprocess.check_output(
        ["stat", "-f", "-c", "%T", str(ROOT)], text=True
    ).strip(),
    "fixture_fs": subprocess.check_output(
        ["stat", "-f", "-c", "%T", os.environ["RF01_ROOT"]], text=True
    ).strip(),
    "seed": 6101,
    "product_tree_unchanged": True,
}
if sys.argv[1] == "after":
    before = json.loads((OUT / "manifest-before.json").read_text())
    record["measured_sources_unchanged"] = before["source_hashes"] == hashes
    if not record["measured_sources_unchanged"]:
        raise RuntimeError("Measured source changed")
(OUT / ("manifest-" + sys.argv[1] + ".json")).write_text(
    json.dumps(record, indent=2) + "\n"
)
print(record["candidate_sha"], record["source_digest"])
