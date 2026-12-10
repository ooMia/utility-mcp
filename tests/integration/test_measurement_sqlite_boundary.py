"""Boundary: Measurement writer, identity and migration <-> SQLite.

Real components: Measurement, its writer thread, sqlite_utils and SQLite.
Fixture assets: temporary stores, neutral names, populated v1 schema and writer gate.
Owns: persistent identity, alias/rename history, durability, drain and migration rollback.
"""

import sqlite3
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from pathlib import Path
from threading import Event

import pytest

from utility_mcp.measurement import Measurement, MeasurementError

from .fixtures.observations import WriterGate

pytestmark = pytest.mark.integration

DB_FILENAME = "measurement.sqlite"
BASE_TID = "fixture.base"
ECHO_TID = "fixture.echo"
RENAMED_TID = "fixture.renamed"
ALREADY_BOUND_MESSAGE = "already bound"
EXEC_TOOL_NAME = "exec_tool"
TEXT_KEY = "text"
OK_TEXT = "ok"
SELECT_TOOL_NAMES_SQL = "SELECT name, tool_id FROM tool_names"
COUNT_CALLS_SQL = "SELECT COUNT(*) FROM calls"
COUNT_RESPONSES_SQL = "SELECT COUNT(*) FROM responses"


def test_measurement_database_uses_wal(tmp_path: Path) -> None:
    """Initializing the measurement store enables persistent WAL journal mode."""
    db = tmp_path / DB_FILENAME
    with closing(Measurement(db)) as store:
        store.register_names((BASE_TID,))
    with closing(sqlite3.connect(db)) as connection:
        assert connection.execute("PRAGMA journal_mode").fetchone() == ("wal",)


def test_database_assigns_and_preserves_tool_identities(tmp_path: Path) -> None:
    """Registration assigns distinct persistent IDs and retains them when reopened."""
    db = tmp_path / DB_FILENAME
    store = Measurement(db)
    store.register_names((BASE_TID, ECHO_TID))
    with closing(sqlite3.connect(db)) as connection:
        original = dict(connection.execute(SELECT_TOOL_NAMES_SQL))
    assert set(original) == {BASE_TID, ECHO_TID}
    assert original[BASE_TID] != original[ECHO_TID]
    assert all(original.values())

    Measurement(db).register_names((BASE_TID, ECHO_TID))
    with closing(sqlite3.connect(db)) as connection:
        assert dict(connection.execute(SELECT_TOOL_NAMES_SQL)) == original


def test_database_alias_preserves_existing_identity(tmp_path: Path) -> None:
    """Alias registration must bind the existing persistent identity."""
    db = tmp_path / DB_FILENAME
    store = Measurement(db)
    store.register_names((BASE_TID,))
    store.register_alias(BASE_TID, RENAMED_TID)
    Measurement(db).register_names((RENAMED_TID,))
    with closing(sqlite3.connect(db)) as connection:
        names = dict(connection.execute(SELECT_TOOL_NAMES_SQL))
    assert names[BASE_TID] == names[RENAMED_TID]


def test_alias_cannot_rebind_an_existing_name(tmp_path: Path) -> None:
    """An existing name cannot be reassigned to another stored identity."""
    store = Measurement(tmp_path / DB_FILENAME)
    store.register_names((BASE_TID, ECHO_TID))
    with pytest.raises(MeasurementError, match=ALREADY_BOUND_MESSAGE):
        store.register_alias(BASE_TID, ECHO_TID)


def test_writer_drains_concurrent_calls_and_preserves_first_response(
    tmp_path: Path,
) -> None:
    """Accepted concurrent events drain once and duplicate responses preserve the first outcome."""
    store = Measurement(tmp_path / DB_FILENAME)
    store.register_names((EXEC_TOOL_NAME, BASE_TID))
    calls_per_worker = 10
    workers = 4
    first_duration = 2

    def submit() -> None:
        for _ in range(calls_per_worker):
            call_id = store.record_call(EXEC_TOOL_NAME, {}, tid=BASE_TID)
            assert call_id is not None
            store.record_response(call_id, {TEXT_KEY: OK_TEXT}, 1, error=False)

    incomplete = store.record_call(EXEC_TOOL_NAME, {}, tid=BASE_TID)
    retried = store.record_call(EXEC_TOOL_NAME, {}, tid=BASE_TID)
    assert incomplete is not None
    assert retried is not None
    store.record_response(retried, {TEXT_KEY: OK_TEXT}, first_duration, error=False)
    store.record_response(retried, None, 3, error=True)

    with ThreadPoolExecutor(max_workers=workers) as executor:
        for job in [executor.submit(submit) for _ in range(workers)]:
            job.result()
    store.close()

    rows = {row["call_id"]: row for row in store.query_calls()["calls"]}
    assert len(rows) == workers * calls_per_worker + 2
    assert rows[incomplete]["outcome"] == "incomplete"
    assert rows[retried]["duration_ns"] == first_duration
    assert sum(row["outcome"] == "success" for row in rows.values()) == (
        workers * calls_per_worker + 1
    )


def test_v1_migration_preserves_history_and_aliases(v1_database: Path) -> None:
    """Migration preserves history, identities, alias lookup and foreign-key consistency."""
    with closing(Measurement(v1_database)) as measurement:
        measurement.register_names(("exec_tool", "a.alias", "other.tool"))
        assert measurement.get_canonical_name("tool-id") == "z.original"
        expected = {
            "calls": [
                {
                    "call_id": "call-1",
                    "session_id": "session-1",
                    "run_id": "run-1",
                    "tool": "exec_tool",
                    "tid": "z.original",
                    "started_at": "2026-12-06T00:00:00Z",
                    "request_bytes": 13,
                    "finished_at": "2026-12-06T00:00:01Z",
                    "duration_ns": 42,
                    "response_bytes": 5,
                    "outcome": "error",
                    "error_code": "example_error",
                }
            ]
        }
        assert measurement.query_calls("a.alias", "run-1") == expected
        assert measurement.query_calls("z.original", "run-1") == expected

    with closing(Measurement(v1_database)) as reopened:
        reopened.register_names(("exec_tool", "a.alias", "other.tool"))
        assert reopened.query_calls("a.alias", "run-1") == expected

    with closing(sqlite3.connect(v1_database)) as connection:
        assert connection.execute("PRAGMA user_version").fetchone() == (2,)
        assert connection.execute("PRAGMA foreign_key_check").fetchall() == []
        assert connection.execute(
            "SELECT count(*) FROM tool_identities"
        ).fetchone() == (3,)
        assert connection.execute("SELECT count(*) FROM tool_renames").fetchone() == (
            0,
        )


def test_v1_migration_rolls_back_failed_copy(v1_database: Path) -> None:
    """A failed migration rolls back schema and names to the original store."""
    with closing(sqlite3.connect(v1_database)) as connection, connection:
        connection.execute("INSERT INTO tool_names VALUES ('orphan', 'missing-id')")

    with (
        closing(Measurement(v1_database)) as measurement,
        pytest.raises(sqlite3.IntegrityError),
    ):
        measurement.register_names(())

    with closing(sqlite3.connect(v1_database)) as connection:
        assert connection.execute("PRAGMA user_version").fetchone() == (1,)
        assert connection.execute(
            "SELECT * FROM tool_names ORDER BY rowid"
        ).fetchall() == [
            ("exec_tool", "exec-id"),
            ("z.original", "tool-id"),
            ("a.alias", "tool-id"),
            ("orphan", "missing-id"),
        ]
        assert (
            connection.execute(
                "SELECT name FROM sqlite_schema WHERE name IN ('tool_names_v1', 'tool_renames')"
            ).fetchall()
            == []
        )


def test_v1_migration_rolls_back_failed_registration(v1_database: Path) -> None:
    """A failure after conversion leaves the v1 history intact and retryable."""
    with closing(sqlite3.connect(v1_database)) as connection:
        before = list(connection.iterdump())

    failure = "name inventory interrupted"

    def interrupted_names() -> Iterator[str]:
        yield "fixture.new"
        raise RuntimeError(failure)

    with (
        closing(Measurement(v1_database)) as store,
        pytest.raises(RuntimeError, match=failure),
    ):
        store.register_names(interrupted_names())

    with closing(sqlite3.connect(v1_database)) as connection:
        assert connection.execute("PRAGMA user_version").fetchone() == (1,)
        assert list(connection.iterdump()) == before

    with closing(Measurement(v1_database)) as retry:
        retry.register_names(("fixture.new",))
        assert retry.query_calls("a.alias", "run-1")["calls"][0]["call_id"] == "call-1"

    with closing(sqlite3.connect(v1_database)) as connection:
        assert connection.execute("PRAGMA user_version").fetchone() == (2,)
        assert connection.execute("PRAGMA foreign_key_check").fetchall() == []


def test_renamed_identity_preserves_persisted_history(tmp_path: Path) -> None:
    """Renaming and reopening retain identity while preserving the original requested names."""
    db = tmp_path / "measurement.sqlite"
    with closing(Measurement(db, run_id="old-run")) as old:
        old.register_names(("exec_tool", "fixture.old"))
        first = old.record_call("exec_tool", {}, tid="fixture.old")
        assert first is not None
        old.record_response(first, {"text": "old"}, 1, error=False)
    with closing(Measurement(db, run_id="new-run")) as renamed:
        renamed.register_alias("fixture.old", "fixture.new")
        renamed.register_names(("fixture.new",))
        second = renamed.record_call("exec_tool", {}, tid="fixture.new")
        assert second is not None
        renamed.record_response(second, {"text": "new"}, 2, error=False)
    with closing(Measurement(db)) as reopened:
        old_history = reopened.query_calls(name="fixture.old")["calls"]
        assert reopened.query_calls(name="fixture.new")["calls"] == old_history
        assert [row["call_id"] for row in old_history] == [second, first]
        assert [row["tid"] for row in old_history] == ["fixture.new", "fixture.old"]
        assert [row["run_id"] for row in old_history] == ["new-run", "old-run"]
    with closing(sqlite3.connect(db)) as connection:
        names = dict(connection.execute("SELECT name, tool_id FROM tool_names"))
        assert names["fixture.old"] == names["fixture.new"]
        assert connection.execute("PRAGMA foreign_key_check").fetchall() == []


def test_close_drains_pending_pairs(tmp_path: Path, writer_gate: WriterGate) -> None:
    """Close waits for already accepted queued pairs and persists them before returning."""
    store = Measurement(tmp_path / "measurement.sqlite")
    store.register_names(("exec_tool", "fixture.pending"))
    ids = []
    closing_started, closed = Event(), Event()

    def close_store() -> None:
        closing_started.set()
        store.close()
        closed.set()

    with ThreadPoolExecutor(max_workers=1) as executor:
        try:
            for _ in range(3):
                call_id = store.record_call("exec_tool", {}, tid="fixture.pending")
                assert call_id is not None
                ids.append(call_id)
                store.record_response(call_id, {"ok": True}, 1, error=False)
            assert writer_gate.entered.wait(3)
            finished = executor.submit(close_store)
            assert closing_started.wait(3)
            assert not closed.wait(0.05)
        finally:
            writer_gate.release.set()
            store.close()
        finished.result(timeout=3)
    assert closed.is_set()
    rows = store.query_calls()["calls"]
    assert {row["call_id"] for row in rows} == set(ids)
    assert all(row["outcome"] == "success" for row in rows)
