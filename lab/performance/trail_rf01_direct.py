# ruff: noqa: INP001, BLE001, T201
# Fixed lab inputs and explicit behavioral/data-integrity oracles.
import hashlib
import json
import os
from pathlib import Path
from unittest.mock import patch

from lab.performance.rf01 import negative_controls as controls

runtime = Path(os.environ["RF01_ROOT"])
node = Path("/home/mia/.local/share/vite-plus/js_runtime/node/24.22.3/bin/node")
entry = Path(
    "/home/mia/.local/share/vite-plus/js_runtime/node/24.22.3/lib/node_modules/@trailhq/trail-code/dist/bin/trail.js"
)
wrapper = runtime / "trail-direct"
wrapper.write_text("#!/bin/sh\nexec '" + str(node) + "' '" + str(entry) + '\' "$@"\n')
wrapper.chmod(0o700)
safe = {
    k: os.environ[k]
    for k in (
        "HOME",
        "PATH",
        "XDG_CACHE_HOME",
        "XDG_CONFIG_HOME",
        "XDG_STATE_HOME",
        "TMPDIR",
    )
    if k in os.environ
}
safe.update(
    NODE_COMPILE_CACHE=str(runtime / "cache/node"),
    GRAFT_TELEMETRY="0",
    UTILITY_MCP_TRAIL=str(wrapper),
)
controls.TRAIL = str(wrapper)
result = {
    "version": "0.30.5",
    "node_sha256": hashlib.sha256(node.read_bytes()).hexdigest(),
    "entrypoint_sha256": hashlib.sha256(entry.read_bytes()).hexdigest(),
    "wrapper_sha256": hashlib.sha256(wrapper.read_bytes()).hexdigest(),
    "environment": "whitelist; fixture-only, no provider credentials",
}
with patch.dict(os.environ, safe, clear=True):
    try:
        result["failed_publication"] = controls.failed_publication()
    except Exception as exc:
        result["failed_publication"] = {"status": "NOT_VERIFIED", "error": str(exc)}
    try:
        controls.two_scope(controls.OUT / "trail-direct-two-scope.json")
        result["two_scope"] = json.loads(
            (controls.OUT / "trail-direct-two-scope.json").read_text()
        )["outcome"]
    except Exception as exc:
        result["two_scope"] = {"status": "NOT_VERIFIED", "error": str(exc)}
(controls.OUT / "trail-direct-controls.json").write_text(
    json.dumps(result, indent=2) + "\n"
)
print(json.dumps(result, indent=2))
