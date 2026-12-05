import sqlite3
from contextlib import AbstractContextManager, closing
from pathlib import Path
from threading import Event

import pytest

from utility_mcp.measurement import Measurement, MeasurementError
from utility_mcp.server import observe_call, result

pytestmark = pytest.mark.unit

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

REJECT_RESPONSE_TRIGGER_SQL = """
    CREATE TRIGGER reject_response BEFORE INSERT ON responses
    WHEN (SELECT COUNT(*) FROM calls) = 1
    BEGIN SELECT RAISE(ABORT, 'test failure'); END
    """


def test_database_assigns_and_preserves_tool_identities(tmp_path: Path) -> None:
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
    db = tmp_path / DB_FILENAME
    store = Measurement(db)
    store.register_names((BASE_TID,))
    store.register_alias(BASE_TID, RENAMED_TID)
    Measurement(db).register_names((RENAMED_TID,))
    with closing(sqlite3.connect(db)) as connection:
        names = dict(connection.execute(SELECT_TOOL_NAMES_SQL))
    assert names[BASE_TID] == names[RENAMED_TID]


def test_alias_cannot_rebind_an_existing_name(tmp_path: Path) -> None:
    store = Measurement(tmp_path / DB_FILENAME)
    store.register_names((BASE_TID, ECHO_TID))
    with pytest.raises(MeasurementError, match=ALREADY_BOUND_MESSAGE):
        store.register_alias(BASE_TID, ECHO_TID)


def test_tool_returns_while_writer_is_blocked(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("utility_mcp.measurement.QUEUE_CAPACITY", 2)
    store = Measurement(tmp_path / DB_FILENAME)
    store.register_names((EXEC_TOOL_NAME, BASE_TID))
    entered = Event()
    release = Event()
    original = Measurement._connection  # noqa: SLF001

    def blocked(
        self: Measurement, **kwargs: bool
    ) -> AbstractContextManager[sqlite3.Connection]:
        entered.set()
        if not release.wait(3):
            raise sqlite3.OperationalError("writer stayed blocked")
        return original(self, **kwargs)

    monkeypatch.setattr(Measurement, "_connection", blocked)
    try:
        response = observe_call(
            store, EXEC_TOOL_NAME, {}, lambda: result({TEXT_KEY: OK_TEXT}), tid=BASE_TID
        )
        assert entered.wait(3)
        assert response.structured_content == {TEXT_KEY: OK_TEXT}
        for _ in range(2):
            saturated = observe_call(
                store,
                EXEC_TOOL_NAME,
                {},
                lambda: result({TEXT_KEY: OK_TEXT}),
                tid=BASE_TID,
            )
            assert saturated.structured_content == {TEXT_KEY: OK_TEXT}
    finally:
        release.set()
    store.close()
    rows = store.query_calls()["calls"]
    expected_calls = 2
    assert len(rows) == expected_calls
    assert sum(row["outcome"] == "success" for row in rows) == 1


def test_response_recording_failure_preserves_tool_result(tmp_path: Path) -> None:
    db = tmp_path / DB_FILENAME
    store = Measurement(db)
    store.register_names((EXEC_TOOL_NAME, BASE_TID))
    with closing(sqlite3.connect(db)) as connection, connection:
        connection.execute(
            REJECT_RESPONSE_TRIGGER_SQL,
        )

    response = observe_call(
        store,
        EXEC_TOOL_NAME,
        {},
        lambda: result({TEXT_KEY: OK_TEXT}),
        tid=BASE_TID,
    )
    assert response.structured_content == {TEXT_KEY: OK_TEXT}
    subsequent = observe_call(
        store, EXEC_TOOL_NAME, {}, lambda: result({TEXT_KEY: OK_TEXT}), tid=BASE_TID
    )
    assert subsequent.structured_content == {TEXT_KEY: OK_TEXT}
    store.close()
    with closing(sqlite3.connect(db)) as connection:
        assert connection.execute(COUNT_CALLS_SQL).fetchone() == (2,)
        assert connection.execute(COUNT_RESPONSES_SQL).fetchone() == (1,)
