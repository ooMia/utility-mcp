"""Exercise the real console entry point in a disposable editable checkout."""

import asyncio
import json
import os
import shutil
import sqlite3
import subprocess
from contextlib import closing
from hashlib import sha256
from pathlib import Path

import pytest
from mcp import StdioServerParameters

from lab.performance.tunnel.transport import Tunnel
from utility_mcp.tools import CALENDAR_TOOL

from .client_helpers import connect, execute, listing

pytestmark = [
    pytest.mark.integration,
    pytest.mark.skipif(
        os.getenv("P5_LIVE") != "1", reason="opt-in editable checkout and Go proxy"
    ),
]
ROOT = Path(__file__).resolve().parents[2]
TID = CALENDAR_TOOL.tid
ARGS = CALENDAR_TOOL.example_args
ALIAS = CALENDAR_TOOL.aliases[0]


@pytest.fixture
def checkout(tmp_path):
    root = tmp_path / "checkout with spaces"
    root.mkdir()
    for file in (
        "utility",
        "pyproject.toml",
        "uv.lock",
        ".python-version",
        "README.md",
    ):
        shutil.copy2(ROOT / file, root)
    shutil.copytree(
        ROOT / "src", root / "src", ignore=shutil.ignore_patterns("__pycache__")
    )
    (root / "config").mkdir()
    for example in (ROOT / "config").glob("*.example.toml"):
        shutil.copy2(example, root / "config")
    child = root / "utility"
    subprocess.run([child, "init"], check=True)  # noqa: S603
    source = root / "src/utility_mcp/tools/calendar/nth_weekday_of_month.py"
    policy = root / "enabled.json"
    policy.write_text(json.dumps([ALIAS, "measurement.read.statistics"]))
    return child, source, policy


@pytest.mark.parametrize("hmr", [False, True])
def test_entrypoint_stdio(checkout, hmr):
    child, source, policy = checkout
    params = StdioServerParameters(
        command=str(child),
        args=["dev", "mcp", *(["--hmr"] if hmr else [])],
        env={"UTILITY_MCP_ENABLED_FILE": str(policy), "UTILITY_MCP_HMR": "1"},
    )

    async def drive():
        async with connect(params) as client:
            assert await execute(client, TID, ARGS) == {"date": "2026-12-09"}
            source.write_bytes(
                source.read_bytes().replace(b"7 * (ordinal - 1)", b"7 * ordinal")
            )
            assert await execute(client, ALIAS, ARGS) == {
                "date": "2026-12-16" if hmr else "2026-12-09"
            }
            policy.write_text("[]")
            assert await listing(client) == []

    asyncio.run(drive())


def test_entrypoint_local_tunnel(checkout):
    child, source, policy = checkout
    original = source.read_bytes()
    edit = original.replace(b"ordinal", b"occurrence").replace(
        b"7 * (occurrence - 1)", b"7 * occurrence"
    )
    database = child.parent / ".runtime/development/measurement.sqlite3"
    env = {
        "PATH": os.environ["PATH"],
        "HOME": str(Path.home()),
        "UTILITY_MCP_ENABLED_FILE": str(policy),
        "UTILITY_MCP_INSTANCE_MODE": "production",
        "UTILITY_MCP_MEASUREMENT_FILE": str(child.parent / "wrong.sqlite3"),
        "UTILITY_MCP_RW_ROOT": str(child.parent),
    }

    async def drive():
        tunnel = Tunnel(
            child.parent, {"pids": [], "calls": 0, "initializes": 0, "measure": False}
        )
        try:
            async with asyncio.timeout(45):
                await tunnel.start_proxy([child, "dev", "tunnel", "--hmr"], env=env)
                first = (await tunnel.health("mcp"))["details"]["child_generation"]
                assert (await tunnel.health("control-plane"))["state"] == "polling"
                assert await tunnel.call("exec_read_tool", tid=TID, args=ARGS) == {
                    "date": "2026-12-09"
                }
                source.write_bytes(edit)
                [tool] = (await tunnel.call("list_tools", query=TID))["tools"]
                assert "occurrence" in tool["input_schema"]["required"]
                assert await tunnel.call("exec_tool", tid=ALIAS, args=ARGS) == {
                    "error": "invalid_args"
                }
                kwargs = {"tid": ALIAS, "args": tool["example_args"]}
                assert await tunnel.call("exec_read_tool", **kwargs) == {
                    "date": "2026-12-16"
                }
                assert await tunnel.call("exec_write_tool", **kwargs) == {
                    "error": "access_denied"
                }
                source.write_bytes(b"broken =")
                rejected = await tunnel.rpc(
                    "tools/call", {"name": "exec_tool", "arguments": kwargs}
                )
                tunnel.row["calls"] += 1
                assert rejected["structuredContent"] == {"date": "2026-12-16"}
                meta = rejected["_meta"]["utility-mcp/catalog"]
                assert meta["generation"] == 2
                assert meta["status"] == "rejected"
                assert meta["content_sha256"] == sha256(edit).hexdigest()
                policy.write_text("[]")
                assert await tunnel.call("exec_tool", **kwargs) == {
                    "error": "unknown_tool"
                }
                policy.write_text("malformed")
                assert await tunnel.call("list_tools") == {
                    "error": "registry_unavailable"
                }
                policy.write_text(json.dumps([TID, "measurement.read.statistics"]))
                source.write_bytes(original)
                assert await tunnel.call("exec_read_tool", tid=TID, args=ARGS) == {
                    "date": "2026-12-09"
                }
                stats = await tunnel.call(
                    "exec_read_tool",
                    tid="measurement.read.statistics",
                    args={"view": "tools"},
                )
                assert stats["provenance"]["scope"] == "development"
                assert any(row["canonical_tid"] == TID for row in stats["tools"])
                await tunnel.surface()
                assert (
                    first == (await tunnel.health("mcp"))["details"]["child_generation"]
                )
                assert tunnel.row["initializes"] == 1
                assert tunnel.child.returncode is None
                # Async writer must drain before the proxy stops the stdio child.
                with closing(sqlite3.connect(database)) as db:
                    for _ in range(100):
                        if (
                            db.execute("SELECT count(*) FROM responses").fetchone()[0]
                            == tunnel.row["calls"]
                        ):
                            break
                        await asyncio.sleep(0.02)
        finally:
            await tunnel.stop()
        assert not tunnel.row.get("forced_stop")
        return tunnel.row["calls"], meta["session_id"]

    calls, session_id = asyncio.run(drive())
    assert not (child.parent / "production/wrong.sqlite3").exists()
    with closing(sqlite3.connect(database)) as db:
        assert db.execute("PRAGMA integrity_check").fetchone() == ("ok",)
        assert db.execute("PRAGMA foreign_key_check").fetchall() == []
        rows = db.execute("""
            SELECT session_id, generation, content_sha256 FROM calls c
            JOIN responses USING(call_id) JOIN catalog_calls USING(call_id) ORDER BY c.rowid
        """).fetchall()
        assert len(rows) == calls == 10
        assert {row[0] for row in rows} == {session_id}
        assert [(n, key) for _, n, key in rows] == [
            (n, sha256(edit if n == 2 else original).hexdigest())
            for n in (1, 2, 2, 2, 2, 2, 2, 2, 3, 3)
        ]
