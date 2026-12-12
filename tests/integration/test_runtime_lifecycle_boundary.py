"""Boundary: OS process/environment <-> application main startup and shutdown.

Real components: python -m utility_mcp.server, main, configuration, providers and Measurement.
Fixture assets: four isolated runtime profiles, literal catalog IDs and an empty allowlist.
Owns: configured composition, fixed endpoints, default state location and persisted shutdown.
"""

import sqlite3
from contextlib import closing
from hashlib import sha256
from pathlib import Path

import pytest
from mcp import ClientSession, StdioServerParameters

from .client_helpers import MCP_TOOL_NAMES, connect, execute, listing, tool_names
from .fixtures.runtime_profiles import RuntimeProfile

pytestmark = [pytest.mark.integration, pytest.mark.anyio]


async def test_configuration_profile_preserves_mcp_surface(
    runtime_client: ClientSession,
) -> None:
    """Production configuration profiles preserve the same four MCP endpoints."""
    assert await tool_names(runtime_client) == MCP_TOOL_NAMES


async def test_startup_publishes_configured_catalog(
    runtime_client: ClientSession, runtime_profile: RuntimeProfile
) -> None:
    """Production main exposes exactly the catalog selected by its environment and allowlist."""
    assert (
        tuple(entry["tid"] for entry in await listing(runtime_client))
        == runtime_profile.expected_catalog_tids
    )


async def test_environment_selects_default_state_database(
    empty_runtime: tuple[StdioServerParameters, Path],
) -> None:
    """Without a DB override, actual main creates its store below XDG_STATE_HOME."""
    params, db = empty_runtime
    async with connect(params) as client:
        await listing(client)
    assert db.is_file()


async def test_normal_shutdown_persists_accepted_calls(
    empty_runtime: tuple[StdioServerParameters, Path],
) -> None:
    """Normal process shutdown retains every accepted application call and matching outcome."""
    params, db = empty_runtime
    async with connect(params) as client:
        await client.list_tools()  # SDK endpoint discovery is not an application call.
        await listing(client)
        assert await execute(client, "fixture.absent", {}, error=True) == {
            "error": "unknown_tool"
        }
    with closing(sqlite3.connect(db)) as connection:
        assert connection.execute("PRAGMA foreign_key_check").fetchall() == []
        assert connection.execute("SELECT count(*) FROM calls").fetchone() == (2,)
        assert connection.execute("SELECT count(*) FROM responses").fetchone() == (2,)
        assert connection.execute(
            "SELECT count(*) FROM calls LEFT JOIN responses USING (call_id) WHERE responses.call_id IS NULL"
        ).fetchone() == (0,)
        assert connection.execute("SELECT DISTINCT run_id FROM calls").fetchall() == [
            ("boundary-runtime",)
        ]
        assert connection.execute(
            "SELECT c.tool, r.outcome, r.error_code FROM calls c JOIN responses r USING (call_id) ORDER BY c.rowid"
        ).fetchall() == [
            ("list_tools", "success", None),
            ("exec_tool", "error", "unknown_tool"),
        ]


async def test_native_verifier_runtime_boundary(
    runtime_client: ClientSession, runtime_profile: RuntimeProfile
) -> None:
    """Actual READ endpoint honors RW_ROOT and routes strict verifier arguments."""
    if runtime_profile.name != "rw-root":
        return

    data = b"target()"
    path = Path(runtime_profile.env["UTILITY_MCP_RW_ROOT"]) / "sample.py"
    path.write_bytes(data)
    args = {
        "path": "sample.py",
        "expected_version": sha256(data).hexdigest(),
        "checks": [
            {"id": "syntax", "kind": "python.compiles", "expected": True},
            {
                "id": "calls",
                "kind": "python.direct_call_count",
                "callee": "target",
                "expected": 1,
            },
        ],
    }
    result = await runtime_client.call_tool(
        "exec_read_tool", {"tid": "fs.read.native.verify_structure", "args": args}
    )
    assert not result.is_error
    assert result.structured_content["verdict"] == "PASS"


async def test_instance_cutover_and_restart(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture
) -> None:
    """Actual stdio processes must never contaminate the simulated operational database."""
    import json
    import sys

    from utility_mcp.observation.live_usage import main as usage_main

    from .client_helpers import call, production_stdio_params

    old = tmp_path / "history.sqlite3"
    old.write_bytes(b"prior unclassified history")
    db = tmp_path / "production" / old.name
    mode = "UTILITY_MCP_INSTANCE_MODE"
    file = "UTILITY_MCP_MEASUREMENT_FILE"
    monkeypatch.setenv(mode, "production")
    monkeypatch.setenv(file, str(old))
    params = production_stdio_params(None)
    params.env = {mode: "production", file: str(old), "XDG_STATE_HOME": str(tmp_path)}
    tid = "measurement.read.statistics"
    async with connect(params) as client:
        await call(client, "exec_read_tool", {"tid": "absent", "args": {}}, error=True)
    assert db.exists()
    before = sha256(db.read_bytes()).digest()
    for role in ("test", "benchmark", "diagnostic"):
        isolated = production_stdio_params(None)
        if role == "benchmark":
            isolated.env = {mode: role, file: str(tmp_path / "benchmark.sqlite")}
        if role == "diagnostic":
            isolated.args = ["-m", "utility_mcp.diagnostic"]
            isolated.env = {mode: "production", file: str(db)}
        async with connect(isolated) as client:
            result = await call(client, "exec_read_tool", {"tid": tid, "args": {}})
            assert result["provenance"]["scope"] == role
        assert sha256(db.read_bytes()).digest() == before
    monkeypatch.setattr(sys, "argv", ["utility-mcp-usage", "--format", "json"])
    usage_main()
    report = json.loads(capsys.readouterr().out)
    total = next(r for r in report["usage"] if r["scope"] == "total")
    async with connect(params) as client:
        data = await call(
            client,
            "exec_read_tool",
            {"tid": tid, "args": {"view": "detail", "tid": "absent"}},
        )
        assert data["provenance"]["scope"] == "production"
        assert data["tool"]["errors"] == total["error"] == 1
        assert data["errors"] == [{"code": "unknown_tool", "errors": 1}]
    with closing(sqlite3.connect(db)) as con:
        assert con.execute("SELECT count(*) FROM calls").fetchone() == (2,)
    assert old.read_bytes() == b"prior unclassified history"
