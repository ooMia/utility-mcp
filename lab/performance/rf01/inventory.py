# ruff: noqa: INP001, ANN001, ANN002, ANN201, D103, S603, S607, S108, T201
# Lab fixtures and trusted CLI inputs; no production policy exceptions.
"""Sanitized RF01 baseline inventory; never reads operational database payloads."""

import hashlib
import json
import os
import platform
import subprocess
import sys
import sysconfig
from datetime import UTC, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
CONTROL = Path("/home/mia/Github/mcp/utility-mcp")
OUT = ROOT / "lab/performance/rf01/evidence"
OUT.mkdir(exist_ok=True)


def git(root, *args):
    return subprocess.check_output(
        ["git", "-c", "core.filemode=false", *args],
        cwd=root,
        env={**os.environ, "GIT_OPTIONAL_LOCKS": "0"},
    )


def digest(data):
    return hashlib.sha256(data).hexdigest()


def controller():
    status = git(CONTROL, "status", "--porcelain=v1", "-z")
    files = []
    for part in status.decode().split("\0"):
        if not part:
            continue
        path = part[3:]
        p = CONTROL / path
        files.append([path, digest(p.read_bytes()) if p.is_file() else None])
    return {
        "head": git(CONTROL, "rev-parse", "HEAD").decode().strip(),
        "branch": git(CONTROL, "branch", "--show-current").decode().strip(),
        "main": git(CONTROL, "rev-parse", "main").decode().strip(),
        "index_digest": digest(git(CONTROL, "ls-files", "--stage", "-z")),
        "status_digest": digest(status),
        "changed_file_digests": files,
    }


phase = sys.argv[1]
record = {
    "at": datetime.now(UTC).isoformat(),
    "controller": controller(),
    "baseline_sha": "63bdcfc761742158a639a64d79a66b4cf5a3ac1c",
    "baseline_tree": git(ROOT, "rev-parse", "63bdcfc^{tree}").decode().strip(),
    "worktree_head": git(ROOT, "rev-parse", "HEAD").decode().strip(),
    "lock_sha256": digest((ROOT / "uv.lock").read_bytes()),
    "python": sys.version,
    "executable": sys.executable,
    "gil_disabled_build": sysconfig.get_config_var("Py_GIL_DISABLED"),
    "gil_enabled": getattr(sys, "_is_gil_enabled", lambda: None)(),
    "platform": platform.platform(),
    "cpu": next(
        (
            x.split(":", 1)[1].strip()
            for x in Path("/proc/cpuinfo").read_text().splitlines()
            if x.startswith("model name")
        ),
        None,
    ),
    "filesystem": subprocess.check_output(["stat", "-f", "-c", "%T", str(ROOT)])
    .decode()
    .strip(),
    "tmp_filesystem": subprocess.check_output(["stat", "-f", "-c", "%T", "/tmp"])
    .decode()
    .strip(),
}
if phase == "finish":
    before = json.loads((OUT / "start.json").read_text())
    record["controller_unchanged"] = before["controller"] == record["controller"]
(OUT / (phase + ".json")).write_text(json.dumps(record, indent=2) + "\n")
print(json.dumps({k: v for k, v in record.items() if k != "controller"}, indent=2))
