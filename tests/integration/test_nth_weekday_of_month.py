from pathlib import Path

import pytest
from mcp import ClientSession

from utility_mcp.registry import Object

from .client_helpers import (
    MCP_TOOL_NAMES,
    connect,
    execute,
    listing,
    production_stdio_params,
    set_enabled,
    tool_names,
)

pytestmark = [pytest.mark.integration, pytest.mark.anyio]
TID = "calendar.compute.nth_weekday_of_month"
EXAMPLE = {"year": 2026, "month": 12, "ordinal": 2, "weekday": "wednesday"}

MODULE_SCOPE = "module"
TID_KEY = "tid"
LEGACY_ID_KEY = "id"
EXAMPLE_ARGS_KEY = "example_args"
INPUT_SCHEMA_KEY = "input_schema"
TYPE_KEY = "type"
OBJECT_TYPE = "object"
REQUIRED_KEY = "required"
ADDITIONAL_PROPERTIES_KEY = "additionalProperties"
PROPERTIES_KEY = "properties"
ORDINAL_KEY = "ordinal"
DATE_KEY = "date"
EXPECTED_DATE = "2026-12-09"
ERROR_KEY = "error"
INVALID_ARGS_ERROR = "invalid_args"
MISSING_ARGNAME = "missing"
MEASUREMENT_TID = "measurement.read.calls"
UNKNOWN_TOOL = "unknown_tool"

EXPECTED_ORDINAL_SCHEMA = {
    "type": "integer",
    "minimum": 1,
    "maximum": 5,
}

DISCOVERY_ARGNAMES = ("query", "expected_tids")
DISCOVERY_CASES = [
    ("", [TID]),
    ("WEEKDAY", [TID]),
    (" date ", [TID]),
    ("Nth occurrence", [TID]),
    ("echo", []),
]
DISCOVERY_IDS = ["all", "case-insensitive", "label-and-trim", "description", "no-match"]

EXECUTE_CALENDAR_ARGNAMES = ("overrides", "expected")
EXECUTE_CALENDAR_CASES = [
    ({}, "2026-12-09"),
    ({"month": 2, "ordinal": 5}, None),
    ({"ordinal": 2.0}, "2026-12-09"),
]
EXECUTE_CALENDAR_IDS = ["example", "absent-occurrence", "integral-float"]

INVALID_ARGS_ARGNAMES = "overrides"
INVALID_ARGS_CASES = [
    {"ordinal": True},
    {"ordinal": 0},
    {"ordinal": 6},
    {"ordinal": 2.5},
    {"ordinal": "2"},
    {"year": 0},
    {"year": 10000},
    {"month": 0},
    {"month": 13},
    {"weekday": "x"},
    {"extra": "x"},
]
INVALID_ARGS_IDS = [
    "boolean-not-integer",
    "ordinal-below-minimum",
    "ordinal-above-maximum",
    "fractional-number",
    "numeric-string",
    "year-below-minimum",
    "year-above-maximum",
    "month-below-minimum",
    "month-above-maximum",
    "invalid-weekday",
    "unexpected-property",
]

SERVER_ENTRYPOINT_ARGNAMES = "configured"
SERVER_ENTRYPOINT_CASES = [False, True]
SERVER_ENTRYPOINT_IDS = ["default", "empty-allowlist"]


@pytest.fixture(scope=MODULE_SCOPE)
def enabled_tids() -> tuple[str, ...]:
    return (TID,)


async def test_manifest(shared_client: ClientSession) -> None:
    [date] = await listing(shared_client)
    assert date[TID_KEY] == TID
    assert LEGACY_ID_KEY not in date
    assert date[EXAMPLE_ARGS_KEY] == EXAMPLE
    schema = date[INPUT_SCHEMA_KEY]
    assert schema[TYPE_KEY] == OBJECT_TYPE
    assert set(schema[REQUIRED_KEY]) == set(EXAMPLE)
    assert schema[ADDITIONAL_PROPERTIES_KEY] is False
    assert schema[PROPERTIES_KEY][ORDINAL_KEY] == EXPECTED_ORDINAL_SCHEMA
    assert await execute(shared_client, TID, date[EXAMPLE_ARGS_KEY]) == {
        DATE_KEY: EXPECTED_DATE
    }


@pytest.mark.parametrize(DISCOVERY_ARGNAMES, DISCOVERY_CASES, ids=DISCOVERY_IDS)
async def test_discovery(
    shared_client: ClientSession,
    query: str,
    expected_tids: list[str],
) -> None:
    assert [
        entry[TID_KEY] for entry in await listing(shared_client, query=query)
    ] == expected_tids


@pytest.mark.parametrize(
    EXECUTE_CALENDAR_ARGNAMES, EXECUTE_CALENDAR_CASES, ids=EXECUTE_CALENDAR_IDS
)
async def test_execute_calendar(
    shared_client: ClientSession,
    overrides: Object,
    expected: str | None,
) -> None:
    assert await execute(shared_client, TID, EXAMPLE | overrides) == {
        DATE_KEY: expected
    }


@pytest.mark.parametrize(
    INVALID_ARGS_ARGNAMES, INVALID_ARGS_CASES, ids=INVALID_ARGS_IDS
)
async def test_invalid_args(shared_client: ClientSession, overrides: Object) -> None:
    assert await execute(shared_client, TID, EXAMPLE | overrides, error=True) == {
        ERROR_KEY: INVALID_ARGS_ERROR,
    }


@pytest.mark.parametrize(MISSING_ARGNAME, list(EXAMPLE))
async def test_missing_required_arg(shared_client: ClientSession, missing: str) -> None:
    args = {key: value for key, value in EXAMPLE.items() if key != missing}
    assert await execute(shared_client, TID, args, error=True) == {
        ERROR_KEY: INVALID_ARGS_ERROR
    }


@pytest.mark.parametrize(
    SERVER_ENTRYPOINT_ARGNAMES, SERVER_ENTRYPOINT_CASES, ids=SERVER_ENTRYPOINT_IDS
)
async def test_server_entrypoint(registry: Path, *, configured: bool) -> None:
    set_enabled(registry)
    params = production_stdio_params(registry if configured else None)
    async with connect(params) as client:
        assert await tool_names(client) == MCP_TOOL_NAMES
        assert [entry[TID_KEY] for entry in await listing(client)] == (
            [] if configured else [TID, MEASUREMENT_TID]
        )
        assert await execute(client, TID, EXAMPLE, error=configured) == (
            {ERROR_KEY: UNKNOWN_TOOL} if configured else {DATE_KEY: EXPECTED_DATE}
        )
