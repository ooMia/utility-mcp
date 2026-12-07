# ruff: noqa: INP001, S603, S607, T201
# Fixed experiment commands and isolated paths.
"""Run RF01 ASV in the same locked interpreter; keep every command receipt."""

import json
import os
import subprocess
import sys
from datetime import UTC, datetime
from pathlib import Path

ROOT = Path(os.environ["RF01_CHECKOUT"])
OUT = Path(os.environ.get("RF01_OUTPUT", str(ROOT / "lab/performance/rf01/evidence")))
RUNTIME = Path(os.environ["RF01_ROOT"])
OUT.mkdir(parents=True, exist_ok=True)
sha = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip()
config = {
    "version": 1,
    "project": "utility-mcp",
    "repo": str(ROOT),
    "branches": ["lab/rf01-concurrency-poc"],
    "benchmark_dir": str(ROOT / "lab/performance/benchmarks"),
    "environment_type": "existing",
    "env_dir": str(RUNTIME / "asv/env"),
    "results_dir": str(RUNTIME / "asv/results"),
    "html_dir": str(RUNTIME / "asv/html"),
}
cfg = OUT / "asv.conf.json"
cfg.write_text(json.dumps(config, indent=2) + "\n")
commands = [
    ["machine", "--yes", "--machine", "RF01-CONC-P01"],
    ["check", "-E", "existing:" + sys.executable],
    [
        "run",
        "-E",
        "existing:" + sys.executable,
        "--machine",
        "RF01-CONC-P01",
        "--bench",
        "rf01_concurrency",
        "--quick",
        "--dry-run",
        "--show-stderr",
        "--no-pull",
    ],
    [
        "run",
        "-E",
        "existing:" + sys.executable,
        "--machine",
        "RF01-CONC-P01",
        "--bench",
        "rf01_concurrency",
        "--record-samples",
        "--show-stderr",
        "--no-pull",
        "--set-commit-hash",
        sha,
    ],
]
receipts = []
for i, args in enumerate(commands):
    cmd = [sys.executable, "-m", "asv", *args, "--config", str(cfg)]
    started = datetime.now(UTC).isoformat()
    print("ASV", i, args[0], flush=True)
    with (OUT / f"asv-{i}.log").open("w") as log:
        done = subprocess.run(
            cmd,
            cwd=ROOT,
            stdout=log,
            stderr=subprocess.STDOUT,
            check=False,
            timeout=1800,
        )
    receipts.append(
        {
            "command": cmd,
            "start": started,
            "finish": datetime.now(UTC).isoformat(),
            "exit_code": done.returncode,
        }
    )
    (OUT / "asv-receipts.json").write_text(json.dumps(receipts, indent=2) + "\n")
    if done.returncode:
        raise SystemExit(done.returncode)
print("ASV complete", flush=True)
