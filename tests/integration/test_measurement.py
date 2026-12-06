import sqlite3
from contextlib import closing
from pathlib import Path

import anyio
import pytest

from utility_mcp.measurement import Measurement

from .client_helpers import (
    connect,
    execute,
    fixture_stdio_params,
    listing,
    production_stdio_params,
    set_enabled,
)

pytestmark = [pytest.mark.integration, pytest.mark.anyio]
TID = "calendar.compute.nth_weekday_of_month"
QUERY_TID = "measurement.read.calls"
ARGS = {"year": 2026, "month": 12, "ordinal": 2, "weekday": "wednesday"}

STATE_DIRECTORY = "utility-mcp"
DEFAULT_DB_FILENAME = "measurement.sqlite3"
STATE_HOME_ENV = "XDG_STATE_HOME"
RUN_ID_ENV = "UTILITY_MCP_RUN_ID"
CALENDAR_RUN_ID = "calendar-test"
TID_KEY = "tid"
CALENDAR_QUERY = "calendar"
DATE_KEY = "date"
EXPECTED_DATE = "2026-12-09"
MONTH_KEY = "month"
ERROR_KEY = "error"
INVALID_ARGS = "invalid_args"
NAME_KEY = "name"
CALLS_KEY = "calls"
OUTCOME_KEY = "outcome"
ERROR_OUTCOME = "error"
SUCCESS_OUTCOME = "success"
RUN_ID_KEY = "run_id"
RESPONSE_BYTES_KEY = "response_bytes"
REQUEST_BYTES_KEY = "request_bytes"
DURATION_NS_KEY = "duration_ns"
JOURNAL_MODE_SQL = "PRAGMA journal_mode"
WAL_MODE = "wal"
FOREIGN_KEY_CHECK_SQL = "PRAGMA foreign_key_check"
COUNT_CALLS_SQL = "SELECT COUNT(*) FROM calls"
COUNT_RESPONSES_SQL = "SELECT COUNT(*) FROM responses"
REGISTRY_FILENAME = "enabled.json"
BASE_TID = "fixture.base"
MEASUREMENT_FILE_ENV = "UTILITY_MCP_MEASUREMENT_FILE"
DB_FILENAME = "calls.sqlite"
TEXT_KEY = "text"
RAISE_SENTINEL = "__raise__"
RAISE_KEY_ERROR_SENTINEL = "__raise_key_error__"
RAISE_VALIDATION_ERROR_SENTINEL = "__raise_validation_error__"
TOOL_EXECUTION_FAILED = "tool_execution_failed"
ERROR_CODE_KEY = "error_code"
OLD_TEXT = "old"
RENAMED_TID = "fixture.renamed"
NEW_TEXT = "new"
COUNT_ALIASES_SQL = (
    "SELECT COUNT(DISTINCT tool_id) FROM tool_names WHERE name IN (?, ?)"
)

INVALID_ARGS_RESPONSE_BYTES = b'{"error":"invalid_args"}'
DATE_RESPONSE_BYTES = b'{"date":"2026-12-09"}'
CALENDAR_REQUEST_BYTES = (
    b'{"args":{"month":12,"ordinal":2,"weekday":"wednesday","year":2026},'
    b'"tid":"calendar.compute.nth_weekday_of_month"}'
)
COUNT_UNPAIRED_CALLS_SQL = (
    "SELECT COUNT(*) FROM calls LEFT JOIN responses USING (call_id) "
    "WHERE responses.call_id IS NULL"
)


async def wait_for_responses(db: Path, count: int) -> None:
    with anyio.fail_after(5):
        while True:
            with closing(sqlite3.connect(db)) as connection:
                if connection.execute(COUNT_RESPONSES_SQL).fetchone() == (count,):
                    return
            await anyio.sleep(0.01)


async def test_measurement_always_on_and_paired(tmp_path: Path) -> None:
    db = tmp_path / STATE_DIRECTORY / DEFAULT_DB_FILENAME
    params = production_stdio_params(None)
    params.env = {
        STATE_HOME_ENV: str(tmp_path),
        RUN_ID_ENV: CALENDAR_RUN_ID,
    }
    async with connect(params) as client:
        assert [
            entry[TID_KEY] for entry in await listing(client, query=CALENDAR_QUERY)
        ] == [
            TID,
        ]
        assert await execute(client, TID, ARGS) == {DATE_KEY: EXPECTED_DATE}
        assert await execute(client, TID, ARGS | {MONTH_KEY: 13}, error=True) == {
            ERROR_KEY: INVALID_ARGS,
        }
        await wait_for_responses(db, 3)
        history = await execute(client, QUERY_TID, {NAME_KEY: TID})
        legacy_history = await execute(
            client,
            "measurement.query_calls",
            {NAME_KEY: "calendar.nth_weekday_of_month"},
        )
        assert legacy_history[CALLS_KEY] == history[CALLS_KEY]
        rows = history[CALLS_KEY]
        assert [row[OUTCOME_KEY] for row in rows] == [ERROR_OUTCOME, SUCCESS_OUTCOME]
        assert all(row[TID_KEY] == TID for row in rows)
        assert all(row[RUN_ID_KEY] == CALENDAR_RUN_ID for row in rows)
        assert rows[0][RESPONSE_BYTES_KEY] == len(INVALID_ARGS_RESPONSE_BYTES)
        assert rows[1][RESPONSE_BYTES_KEY] == len(DATE_RESPONSE_BYTES)
        assert rows[1][REQUEST_BYTES_KEY] == len(
            CALENDAR_REQUEST_BYTES,
        )
        assert all(row[DURATION_NS_KEY] >= 0 for row in rows)

    assert db.is_file()
    with closing(sqlite3.connect(db)) as connection:
        assert connection.execute(JOURNAL_MODE_SQL).fetchone() == (WAL_MODE,)
        assert connection.execute(FOREIGN_KEY_CHECK_SQL).fetchall() == []
        assert connection.execute(
            COUNT_UNPAIRED_CALLS_SQL,
        ).fetchone() == (0,)
        assert connection.execute(COUNT_CALLS_SQL).fetchone() == (5,)
        assert connection.execute(COUNT_RESPONSES_SQL).fetchone() == (5,)


@pytest.mark.parametrize(
    "raise_text",
    [RAISE_SENTINEL, RAISE_KEY_ERROR_SENTINEL, RAISE_VALIDATION_ERROR_SENTINEL],
)
async def test_measurement_records_handler_exception(
    tmp_path: Path,
    raise_text: str,
) -> None:
    registry = tmp_path / REGISTRY_FILENAME
    set_enabled(registry, BASE_TID, QUERY_TID)
    params = fixture_stdio_params(registry)
    db = tmp_path / DB_FILENAME
    params.env = {MEASUREMENT_FILE_ENV: str(db)}
    async with connect(params) as client:
        assert await execute(
            client,
            BASE_TID,
            {TEXT_KEY: raise_text},
            error=True,
        ) == {ERROR_KEY: TOOL_EXECUTION_FAILED}
        await wait_for_responses(db, 1)
        history = await execute(client, QUERY_TID, {NAME_KEY: BASE_TID})
        assert [row[OUTCOME_KEY] for row in history[CALLS_KEY]] == [ERROR_OUTCOME]
        assert history[CALLS_KEY][0][ERROR_CODE_KEY] == TOOL_EXECUTION_FAILED


async def test_measurement_resolves_renamed_tool(tmp_path: Path) -> None:
    registry = tmp_path / REGISTRY_FILENAME
    db = tmp_path / DB_FILENAME
    set_enabled(registry, BASE_TID, QUERY_TID)
    params = fixture_stdio_params(registry)
    params.env = {MEASUREMENT_FILE_ENV: str(db)}
    async with connect(params) as client:
        assert await execute(client, BASE_TID, {TEXT_KEY: OLD_TEXT}) == {
            TEXT_KEY: OLD_TEXT
        }

        await wait_for_responses(db, 1)

    Measurement(db).register_alias(BASE_TID, RENAMED_TID)
    set_enabled(registry, RENAMED_TID, QUERY_TID)
    params = fixture_stdio_params(registry)
    params.args.append(RENAMED_TID)
    params.env = {MEASUREMENT_FILE_ENV: str(db)}
    async with connect(params) as client:
        old_history = await execute(client, QUERY_TID, {NAME_KEY: RENAMED_TID})
        assert [row[TID_KEY] for row in old_history[CALLS_KEY]] == [BASE_TID]
        assert await execute(client, RENAMED_TID, {TEXT_KEY: NEW_TEXT}) == {
            TEXT_KEY: NEW_TEXT,
        }
        await wait_for_responses(db, 3)
        for name in (BASE_TID, RENAMED_TID):
            history = await execute(client, QUERY_TID, {NAME_KEY: name})
            assert [row[TID_KEY] for row in history[CALLS_KEY]] == [
                RENAMED_TID,
                BASE_TID,
            ]

    with closing(sqlite3.connect(db)) as connection:
        assert connection.execute(
            COUNT_ALIASES_SQL,
            (BASE_TID, RENAMED_TID),
        ).fetchone() == (1,)


async def test_measurement_failure_preserves_tool_result(tmp_path: Path) -> None:
    db = tmp_path / DB_FILENAME
    params = production_stdio_params(None)
    params.env = {MEASUREMENT_FILE_ENV: str(db)}
    async with connect(params) as client:
        assert await execute(client, TID, ARGS) == {DATE_KEY: EXPECTED_DATE}
        db.unlink()
        db.mkdir()
        assert await execute(client, TID, ARGS) == {DATE_KEY: EXPECTED_DATE}
