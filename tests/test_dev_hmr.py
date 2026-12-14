"""Development-only provider replacement at the product server boundary."""

import asyncio
import json
import sqlite3
from contextlib import closing
from hashlib import sha256
from pathlib import Path
from threading import Event, Thread

import pytest

from utility_mcp import server
from utility_mcp.measurement import Measurement
from utility_mcp.tools import CALENDAR_TOOL
from utility_mcp.tools.calendar import nth_weekday_of_month as calendar

pytestmark = pytest.mark.unit
SOURCE = Path(calendar.__file__).read_bytes()
ARGS = CALENDAR_TOOL.example_args
TID = CALENDAR_TOOL.tid
ALIAS = CALENDAR_TOOL.aliases[0]
NEW = "calendar.dev.second"
CHANGED = SOURCE.replace(b"7 * (ordinal - 1)", b"7 * ordinal")
EXTRA = b"""
from dataclasses import replace
EXTRA_TOOLS = (replace(TOOL, tid="calendar.dev.second", aliases=()),)
"""


def invoke(service, endpoint="exec_read_tool", tid=TID, args=None):
    data = {} if endpoint == "list_tools" else {"tid": tid, "args": args or ARGS}
    return asyncio.run(service.call_tool(endpoint, data)).structured_content


@pytest.fixture
def dev(tmp_path, monkeypatch):
    from utility_mcp import hmr

    path = tmp_path / "provider.py"
    path.write_bytes(SOURCE)
    monkeypatch.setattr(hmr, "SOURCE", path)
    with closing(Measurement(tmp_path / "dev.db", instance_mode="development")) as m:
        yield path, m


def test_off_by_default_and_no_implicit_production_hmr(tmp_path, monkeypatch):
    with closing(Measurement(tmp_path / "test.db", instance_mode="production")) as m:
        with pytest.raises(ValueError, match="development"):
            server.build_server(measurement=m, hmr=True)
        assert not m.path.exists()
    monkeypatch.setenv("UTILITY_MCP_HMR", "1")
    monkeypatch.delenv("UTILITY_MCP_INSTANCE_MODE", raising=False)
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path))
    with pytest.raises(ValueError, match="development"):
        server.main()
    assert not list(tmp_path.iterdir())


@pytest.mark.parametrize("option", ["rw_root", "git_root", "symbol_root"])
def test_no_workspace_authority_in_hmr(dev, tmp_path, option):
    _, m = dev
    with pytest.raises(ValueError, match="workspace"):
        server.build_server(measurement=m, hmr=True, **{option: tmp_path})
    assert not m.path.exists()


def test_same_endpoints_and_live_policy_even_after_rejection(dev, tmp_path):
    path, m = dev
    policy = tmp_path / "enabled.json"
    policy.write_text(json.dumps([ALIAS]))
    app = server.build_server(policy, measurement=m, hmr=True)
    with closing(Measurement(tmp_path / "fixed.db")) as other:
        fixed = server.build_server(policy, measurement=other)

        def endpoints(service):
            return [
                (t.name, t.parameters, t.annotations)
                for t in asyncio.run(service.list_tools())
            ]

        assert endpoints(app) == endpoints(fixed)
        assert invoke(app, "list_tools") == invoke(fixed, "list_tools")
        path.write_bytes(CHANGED)
        assert invoke(app, tid=ALIAS) == {"date": "2026-12-16"}
        assert invoke(fixed, tid=ALIAS) == {"date": "2026-12-09"}
    assert invoke(app, "exec_write_tool", ALIAS) == {"error": "access_denied"}
    path.write_bytes(b"invalid =")
    policy.write_text("[]")
    for endpoint in ("exec_tool", "exec_read_tool", "exec_write_tool"):
        for tid in (TID, ALIAS):
            assert invoke(app, endpoint, tid) == {"error": "unknown_tool"}
    assert invoke(app, "list_tools") == {"tools": []}
    policy.write_text("bad")
    assert invoke(app, "exec_tool") == {"error": "registry_unavailable"}
    assert invoke(app, "list_tools") == {"error": "registry_unavailable"}
    policy.write_text(json.dumps([TID]))
    assert invoke(app, "exec_tool", ALIAS) == {"date": "2026-12-16"}


@pytest.mark.parametrize(
    "bad",
    [
        b"invalid =",
        b"raise ImportError()",
        b"TOOL.input_schema['type'] = 'broken'",
        b"TOOL.example_args.clear()",
        b"from dataclasses import replace; TOOL = replace(TOOL, aliases=('exec_tool',))",
        b"from dataclasses import replace; TOOL = replace(TOOL, tid='calendar.other')",
        b"from dataclasses import replace; TOOL = replace(TOOL, run=lambda: {})",
        b"from utility_mcp.registry import MUTATE; behavior = MUTATE",
        b"from utility_mcp.registry import ToolBehavior, Effect, World; behavior = ToolBehavior(Effect.READ, World.OPEN)",
        EXTRA + b"EXTRA_TOOLS *= 2",
        EXTRA + b"EXTRA_TOOLS = (replace(TOOL, tid='fs.read', aliases=()),)",
        EXTRA
        + b"EXTRA_TOOLS = (replace(TOOL, tid='calendar.dev.a', aliases=('fs.read',)),)",
    ],
)
def test_rejection_is_atomic_and_repair_is_visible(dev, bad):
    path, m = dev
    app = server.build_server(measurement=m, hmr=True)
    if b"behavior =" in bad:
        bad += b"\nfrom dataclasses import replace; TOOL = replace(TOOL, behavior=behavior)"
    path.write_bytes(CHANGED + b"\n" + bad)
    assert invoke(app, "exec_tool", ALIAS) == {"date": "2026-12-09"}
    assert invoke(app, "exec_write_tool") == {"error": "access_denied"}
    path.write_bytes(CHANGED.replace(b"ordinal", b"occurrence") + EXTRA)
    assert invoke(app, tid=NEW) == {"error": "invalid_args"}
    result = invoke(app, "list_tools")
    assert result is not None
    tool = next(t for t in result["tools"] if t["tid"] == NEW)
    assert "occurrence" in tool["input_schema"]["required"]
    assert invoke(app, tid=NEW, args=tool["example_args"]) == {"date": "2026-12-16"}
    path.write_bytes(SOURCE)
    assert invoke(app, tid=NEW) == {"error": "unknown_tool"}
    assert invoke(app, tid=ALIAS) == {"date": "2026-12-09"}


def test_inflight_call_and_observation_keep_the_admitted_generation(dev, monkeypatch):
    path, m = dev
    app = server.build_server(measurement=m, hmr=True)
    entered, release = Event(), Event()
    dispatch = server.dispatch
    results = []

    def paused(catalog, tid, args, access):
        if tid == ALIAS:
            entered.set()
            assert release.wait(timeout=10)
        return dispatch(catalog, tid, args, access)

    monkeypatch.setattr(server, "dispatch", paused)
    thread = Thread(target=lambda: results.append(invoke(app, tid=ALIAS)))
    thread.start()
    try:
        assert entered.wait(timeout=10)
        path.write_bytes(CHANGED)
        assert invoke(app) == {"date": "2026-12-16"}
        path.write_bytes(SOURCE)
        assert invoke(app) == {"date": "2026-12-09"}
    finally:
        release.set()
        thread.join(timeout=10)
    assert results == [{"date": "2026-12-09"}]
    m.close()
    with closing(sqlite3.connect(m.path)) as db:
        assert db.execute("SELECT count(*) FROM calls").fetchone() == (3,)
        rows = db.execute("""
            SELECT session_id, tid, generation, content_sha256, outcome
            FROM calls c JOIN catalog_calls USING(call_id) JOIN responses USING(call_id)
            ORDER BY c.rowid""").fetchall()
        assert rows == [
            (m.session_id, tid, n, sha256(data).hexdigest(), "success")
            for n, tid, data in [
                (1, ALIAS, SOURCE),
                (2, TID, CHANGED),
                (3, TID, SOURCE),
            ]
        ]


def test_development_database_reuse_and_collision(tmp_path, monkeypatch):
    monkeypatch.setenv("UTILITY_MCP_INSTANCE_MODE", "development")
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path))
    prod = tmp_path / "production" / "measurement.sqlite3"
    prod.parent.mkdir()
    prod.write_bytes(b"do not touch")
    path = tmp_path / "development" / "measurement.sqlite3"
    path.parent.mkdir()
    for invalid in ("", "relative", str(prod), str(prod.parent / "development" / "x")):
        monkeypatch.setenv("UTILITY_MCP_MEASUREMENT_FILE", invalid)
        with pytest.raises(ValueError, match="measurement"):
            Measurement.from_environment()
    monkeypatch.setenv("UTILITY_MCP_MEASUREMENT_FILE", str(path))
    for link in (path.symlink_to, path.hardlink_to):
        link(prod)
        with pytest.raises(ValueError, match="measurement"):
            Measurement.from_environment()
        path.unlink()
    for expected_count in (1, 2):
        with closing(Measurement.from_environment()) as m:
            m.register_names(["list_tools"])
            m.record_call("list_tools", {})
        assert len(m.query_calls()["calls"]) == expected_count
    assert prod.read_bytes() == b"do not touch"


def test_publication_rechecks_source_and_recovers_storage(dev, monkeypatch):
    from utility_mcp import hmr

    path, m = dev
    app = server.build_server(measurement=m, hmr=True)
    path.write_bytes(CHANGED + EXTRA)

    def stale(source):
        result = original(source)
        path.write_bytes(SOURCE + EXTRA)
        return result

    original = hmr._load
    with monkeypatch.context() as patch:
        patch.setattr(hmr, "_load", stale)
        assert invoke(app) == {"date": "2026-12-09"}

    def locked(*_):
        raise sqlite3.OperationalError("locked")

    with monkeypatch.context() as patch:
        patch.setattr(m, "register_names", locked)
        assert invoke(app, tid=NEW) == {"error": "unknown_tool"}
    assert invoke(app, tid=NEW) == {"date": "2026-12-09"}
    m.close()
    with closing(sqlite3.connect(m.path)) as db:
        assert db.execute("""
            SELECT generation, target_id IS NULL FROM calls c JOIN catalog_calls USING(call_id)
            ORDER BY c.rowid
        """).fetchall() == [(1, 0), (1, 1), (2, 0)]


def test_failed_observation_does_not_change_the_tool_result(dev):
    _, m = dev
    app = server.build_server(measurement=m, hmr=True)
    with closing(sqlite3.connect(m.path)) as db:
        db.execute("DROP TABLE catalog_calls")
        assert invoke(app) == {"date": "2026-12-09"}
        m.close()
        assert db.execute("SELECT count(*) FROM calls").fetchone() == (0,)
        assert db.execute("SELECT count(*) FROM responses").fetchone() == (0,)


def test_enabled_symlink_rotation_is_observed(dev, tmp_path):
    path, m = dev
    initial, revoke = tmp_path / "allow", tmp_path / "deny"
    initial.write_text(json.dumps([ALIAS]))
    revoke.write_text("[]")
    policy = tmp_path / "policy"
    policy.symlink_to(initial)
    app = server.build_server(policy, measurement=m, hmr=True)
    assert invoke(app) == {"date": "2026-12-09"}
    path.write_bytes(CHANGED)
    replacement = tmp_path / "next"
    replacement.symlink_to(revoke)
    replacement.replace(policy)
    assert invoke(app, "exec_tool", ALIAS) == {"error": "unknown_tool"}
