"""Exercise the real console entry point in a disposable editable checkout."""

import asyncio
import json
import os
import shutil
import socket
import sqlite3
from contextlib import closing
from hashlib import sha256
from pathlib import Path

import httpx2
import pytest
from mcp import StdioServerParameters

from utility_mcp.tools import CALENDAR_TOOL

from .client_helpers import connect, execute, listing
from .fixtures.observations import wait_for_responses
from .fixtures.tunnel import local_tunnel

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
        async with asyncio.timeout(45):
            async with local_tunnel([child, "dev", "tunnel", "--hmr"], env) as tunnel:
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
                assert rejected is not None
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
                # The statistics endpoint only includes committed observations.
                await asyncio.to_thread(wait_for_responses, database, tunnel.calls)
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
                assert tunnel.initializes == 1
                assert stats["provenance"]["schema_version"] == 3
                await asyncio.to_thread(wait_for_responses, database, tunnel.calls)
        return tunnel.calls, meta["session_id"]

    calls, session_id = asyncio.run(drive())
    assert not (child.parent / "production/wrong.sqlite3").exists()
    with closing(sqlite3.connect(database)) as db:
        assert db.execute("PRAGMA user_version").fetchone() == (3,)
        assert db.execute("SELECT count(*) FROM observations").fetchone() == (10,)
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


@pytest.mark.skipif(
    not shutil.which("npm") or not shutil.which("node"),
    reason="Observer requires Node and npm",
)
def test_first_run_starts_observer_and_proxy_together(checkout):
    child, _, _ = checkout
    root = child.parent
    shutil.copytree(
        ROOT / "apps/observer-ui",
        root / "apps/observer-ui",
        ignore=shutil.ignore_patterns(
            "node_modules",
            ".venv",
            "dist",
            "data",
            "config.toml",
            "__pycache__",
            ".lab",
            "graft",
        ),
    )
    # Randomize the two default ports in the disposable example, without a
    # private profile, so this cannot collide with a developer's running UI.
    template = root / "config/development.example.toml"
    with socket.socket() as ui, socket.socket() as api:
        ui.bind(("127.0.0.1", 0))
        api.bind(("127.0.0.1", 0))
        port = ui.getsockname()[1]
        api_port = api.getsockname()[1]
        template.write_text(
            template.read_text()
            .replace("5174", str(port))
            .replace("8001", str(api_port))
        )

    async def drive():
        env = {"PATH": os.environ["PATH"], "HOME": str(Path.home())}
        async with (
            asyncio.timeout(120),
            local_tunnel([child, "dev", "start"], env) as tunnel,
        ):
            assert await tunnel.call("exec_read_tool", tid=TID, args=ARGS) == {
                "date": "2026-12-09"
            }
            await asyncio.to_thread(
                wait_for_responses, root / ".runtime/development/measurement.sqlite3", 1
            )
            async with httpx2.AsyncClient(
                base_url=f"http://127.0.0.1:{port}", trust_env=False
            ) as http:
                for _ in range(240):
                    try:
                        if (await http.get("/api/health")).status_code == 200:
                            break
                    except httpx2.ConnectError:
                        pass
                    await asyncio.sleep(0.25)
                else:
                    pytest.fail("Observer did not become ready")
                assert (await http.get("/")).status_code == 200
                report = (await http.get("/api/mcp/usage")).json()
                assert report["status"] == "available"
                assert report["data"]["provenance"]["schema_version"] == 3
                assert report["data"]["total"]["calls"] == 1

    asyncio.run(drive())
    for name in ("development", "production"):
        assert not (root / f"config/{name}.toml").exists()
    for address in (port, api_port):
        with socket.socket() as probe:
            probe.settimeout(1)
            assert probe.connect_ex(("127.0.0.1", address)) != 0
