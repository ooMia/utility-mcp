# ruff: noqa: INP001, S310, BLE001, T201
# Lab fixtures and trusted CLI inputs; no production policy exceptions.
"""Verify installed public dependency modules against exact release tags."""

import hashlib
import importlib
import json
from importlib.metadata import version
from pathlib import Path
from urllib.request import urlopen

OUT = Path(__file__).with_name("evidence")
MODULES = [
    (
        "fastmcp.tools.function_tool",
        "https://raw.githubusercontent.com/PrefectHQ/fastmcp/v4.2.7/fastmcp_slim/fastmcp/tools/function_tool.py",
    ),
    (
        "fastmcp.server.dependencies",
        "https://raw.githubusercontent.com/PrefectHQ/fastmcp/v4.2.7/fastmcp_slim/fastmcp/server/dependencies.py",
    ),
    (
        "fastmcp.utilities.async_utils",
        "https://raw.githubusercontent.com/PrefectHQ/fastmcp/v4.2.7/fastmcp_slim/fastmcp/utilities/async_utils.py",
    ),
    (
        "anyio.to_thread",
        "https://raw.githubusercontent.com/agronholm/anyio/4.16.0/src/anyio/to_thread.py",
    ),
    (
        "anyio._backends._asyncio",
        "https://raw.githubusercontent.com/agronholm/anyio/4.16.0/src/anyio/_backends/_asyncio.py",
    ),
    (
        "asv.commands.run",
        "https://raw.githubusercontent.com/airspeed-velocity/asv/v0.6.6/asv/commands/run.py",
    ),
]
results = []
for name, url in MODULES:
    installed = Path(importlib.import_module(name).__file__).read_bytes()
    try:
        with urlopen(url, timeout=30) as r:
            tagged = r.read()
        results.append(
            {
                "module": name,
                "url": url,
                "installed_sha256": hashlib.sha256(installed).hexdigest(),
                "tag_sha256": hashlib.sha256(tagged).hexdigest(),
                "exact_match": installed == tagged,
            }
        )
    except Exception as e:
        results.append(
            {"module": name, "url": url, "verified": False, "error": type(e).__name__}
        )
(OUT / "upstream-source.json").write_text(
    json.dumps(
        {
            "versions": {
                n: version(n)
                for n in (
                    "fastmcp",
                    "fastmcp-slim",
                    "anyio",
                    "mcp",
                    "asv",
                    "asv-runner",
                )
            },
            "context7": {
                "fastmcp": "requested 4.2.7; current docs fallback, exact tag verified separately",
                "anyio": "4.16.0 exact indexed",
                "asv": "v0.6.6 exact indexed",
            },
            "firecrawl": "retrieved exact tagged FunctionTool and AnyIO asyncio backend, HTTP 200",
            "modules": results,
        },
        indent=2,
    )
    + "\n"
)
print(json.dumps(results, indent=2))
