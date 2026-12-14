"""The real server writes v3 and retains the v2 read interface across upgrade."""

import sqlite3
from contextlib import closing
from pathlib import Path
from uuid import UUID

import pytest

from utility_mcp.measurement import Measurement, Revision
from utility_mcp.observation.live import LiveMeasurement
from utility_mcp.observation.live_usage import read_live
from utility_mcp.server import build_server

pytestmark = pytest.mark.integration


@pytest.fixture
def database(tmp_path, monkeypatch):
    directory = tmp_path / "development"
    path = directory / "measurement.sqlite3"
    directory.mkdir()
    monkeypatch.setenv("UTILITY_MCP_INSTANCE_MODE", "development")
    monkeypatch.setenv("UTILITY_MCP_MEASUREMENT_FILE", str(path))
    return path


def seed_v2(path: Path):
    with closing(Measurement(path, "legacy")) as meter:
        meter.register_names(["exec_tool", "old"])
        meter.register_alias("old", "current")
        first = meter.record_call("exec_tool", {}, tid="old")
        assert first is not None
        meter.record_response(first, {}, 35, error=False)
        unfinished = meter.record_call("exec_tool", {}, tid="current")
    return first, unfinished


def test_upgrade_preserves_ids_and_unfinished_calls(database):
    ids = seed_v2(database)

    for _ in range(2):
        with closing(LiveMeasurement.from_environment()) as meter:
            build_server(measurement=meter)
            rows = meter.query_calls(name="current", run_id="legacy")["calls"]
            assert [row["call_id"] for row in rows] == list(reversed(ids))
            assert [row["outcome"] for row in rows] == ["incomplete", "success"]
            ticket = meter.record_call("list_tools", {"secret": "not retained"})
            assert ticket is not None and UUID(ticket).version == 7
            meter.record_response(ticket, {}, 30, error=False)
    with closing(sqlite3.connect(database)) as db:
        assert db.execute("PRAGMA user_version").fetchone() == (3,)
        assert db.execute("PRAGMA integrity_check").fetchone() == ("ok",)
        assert not db.execute("PRAGMA foreign_key_check").fetchall()
        assert db.execute("SELECT count(*) FROM observations").fetchone() == (3,)
        assert db.execute("SELECT count(*) FROM request_payloads").fetchone() == (0,)
        assert db.execute("SELECT count(*) FROM calls").fetchone() == (4,)
        assert db.execute(
            "SELECT count(*) FROM server_instances WHERE stopped_at IS NOT NULL"
        ).fetchone() == (2,)
    [archive] = database.parent.glob("*/archive.sqlite")
    with closing(sqlite3.connect(archive)) as old:
        assert old.execute("PRAGMA user_version").fetchone() == (2,)
        assert old.execute("SELECT count(*) FROM calls").fetchone() == (2,)
    total = next(
        row for row in read_live(database, archive)["usage"] if row["scope"] == "total"
    )
    assert (total["calls"], total["incomplete"]) == (4, 1)


def test_failed_upgrade_leaves_old_tables_and_version(database):
    seed_v2(database)
    with closing(sqlite3.connect(database)) as db, db:
        db.execute("UPDATE calls SET started_at='invalid'")
    with pytest.raises(ValueError, match="isoformat"):
        build_server()
    with closing(sqlite3.connect(database)) as db:
        assert db.execute("PRAGMA user_version").fetchone() == (2,)
        assert db.execute("SELECT count(*) FROM calls").fetchone() == (2,)
        assert not db.execute(
            "SELECT name FROM sqlite_schema WHERE name='observations'"
        ).fetchall()


def test_v1_names_and_completed_call_survive_upgrade(database):
    from .fixtures.observations import V1_DATABASE

    key = "00000000000040008000000000000042"
    with closing(sqlite3.connect(database)) as db:
        db.executescript(V1_DATABASE.replace("call-1", key))
    with closing(LiveMeasurement.from_environment()) as meter:
        build_server(measurement=meter)
        assert meter.get_canonical_name("tool-id") == "z.original"
        [row] = meter.query_calls(name="a.alias")["calls"]
        assert row["call_id"] == key
        assert row["error_code"] == "example_error"
    with closing(sqlite3.connect(database)) as db:
        assert db.execute("PRAGMA user_version").fetchone() == (3,)
        assert db.execute("SELECT count(*) FROM observations").fetchone() == (1,)


def test_late_response_keeps_admission_revision_and_only_one_outcome(database):
    with closing(LiveMeasurement.from_environment()) as meter:
        meter.register_names(["exec_tool", "read"])
        earlier = meter.record_call(
            "exec_tool", {}, tid="read", revision=Revision(1, "a" * 64, True)
        )
        later = meter.record_call(
            "exec_tool", {}, tid="read", revision=Revision(2, "b" * 64, False)
        )
        assert earlier and later
        meter.record_response(later, {}, 20, error=True, error_code="access_denied")
        meter.record_response(earlier, {}, 30, error=False)
        meter.record_response(earlier, {}, 40, error=True)
    with closing(sqlite3.connect(database)) as db:
        assert db.execute("""
            SELECT call_id, generation, content_sha256, target_id IS NULL, outcome
            FROM calls JOIN catalog_calls USING (call_id) JOIN responses USING (call_id)
            ORDER BY generation
        """).fetchall() == [
            (earlier, 1, "a" * 64, 0, "success"),
            (later, 2, "b" * 64, 1, "error"),
        ]
        assert db.execute("SELECT count(*) FROM observations").fetchone() == (2,)


def test_upgrade_rolls_back_ddl_if_registration_fails(database):
    seed_v2(database)

    def fail():
        yield "first"
        raise RuntimeError("registration failed")

    with (
        closing(LiveMeasurement.from_environment()) as meter,
        pytest.raises(RuntimeError, match="registration failed"),
    ):
        meter.register_names(fail())
    with closing(sqlite3.connect(database)) as db:
        assert db.execute("PRAGMA user_version").fetchone() == (2,)
        assert db.execute("SELECT count(*) FROM calls").fetchone() == (2,)
        assert db.execute("PRAGMA integrity_check").fetchone() == ("ok",)
        assert not db.execute(
            "SELECT name FROM sqlite_schema WHERE name='observations'"
        ).fetchall()


def test_immediate_successive_responses_survive_writer_wakeups(database):
    with closing(LiveMeasurement.from_environment()) as meter:
        meter.register_names(["exec_tool"])
        for _ in range(256):
            key = meter.record_call("exec_tool", {})
            assert key
            meter.record_response(key, {}, 1, error=False)
    with closing(sqlite3.connect(database)) as db:
        assert db.execute("SELECT count(*) FROM observations").fetchone() == (256,)
        assert db.execute("SELECT count(*) FROM call_context").fetchone() == (256,)
