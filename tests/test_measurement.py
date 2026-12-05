import sqlite3
from contextlib import closing
from pathlib import Path

import pytest
from mcp.types import CallToolResult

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
ERROR_KEY = "error"
MEASUREMENT_UNAVAILABLE = "measurement_unavailable"
PHASE_KEY = "phase"
RESPONSE_PHASE = "response"
SELECT_TOOL_NAMES_SQL = "SELECT name, tool_id FROM tool_names"
COUNT_CALLS_SQL = "SELECT COUNT(*) FROM calls"
COUNT_RESPONSES_SQL = "SELECT COUNT(*) FROM responses"
COUNT_PAIRED_CALLS_SQL = "SELECT COUNT(*) FROM calls JOIN responses USING (call_id)"

REJECT_RESPONSE_TRIGGER_SQL = """
    CREATE TRIGGER reject_response BEFORE INSERT ON responses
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


def test_request_is_committed_before_handler_executes(tmp_path: Path) -> None:
    db = tmp_path / DB_FILENAME
    store = Measurement(db)
    store.register_names((EXEC_TOOL_NAME, BASE_TID))

    def invoke() -> CallToolResult:
        with closing(sqlite3.connect(db)) as connection:
            assert connection.execute(COUNT_CALLS_SQL).fetchone() == (1,)
            assert connection.execute(COUNT_RESPONSES_SQL).fetchone() == (0,)
        return result({TEXT_KEY: OK_TEXT})

    response = observe_call(store, EXEC_TOOL_NAME, {}, invoke, tid=BASE_TID)
    assert response.structured_content == {TEXT_KEY: OK_TEXT}
    with closing(sqlite3.connect(db)) as connection:
        assert connection.execute(
            COUNT_PAIRED_CALLS_SQL,
        ).fetchone() == (1,)


def test_response_recording_failure_is_explicit(tmp_path: Path) -> None:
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
    assert response.is_error
    assert response.structured_content == {
        ERROR_KEY: MEASUREMENT_UNAVAILABLE,
        PHASE_KEY: RESPONSE_PHASE,
    }
    with closing(sqlite3.connect(db)) as connection:
        assert connection.execute(COUNT_CALLS_SQL).fetchone() == (1,)
        assert connection.execute(COUNT_RESPONSES_SQL).fetchone() == (0,)
