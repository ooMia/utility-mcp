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
TID = "calendar.nth_weekday_of_month"
EXAMPLE = {"year": 2026, "month": 12, "ordinal": 2, "weekday": "wednesday"}


@pytest.fixture(scope="module")
def enabled_tids() -> tuple[str, ...]:
    return (TID,)


async def test_manifest(shared_client: ClientSession) -> None:
    [date] = await listing(shared_client)
    assert date["tid"] == TID
    assert "id" not in date
    assert date["example_args"] == EXAMPLE
    schema = date["input_schema"]
    assert schema["type"] == "object"
    assert set(schema["required"]) == set(EXAMPLE)
    assert schema["additionalProperties"] is False
    assert schema["properties"]["ordinal"] == {
        "type": "integer",
        "minimum": 1,
        "maximum": 5,
    }
    assert await execute(shared_client, TID, date["example_args"]) == {
        "date": "2026-12-09"
    }


@pytest.mark.parametrize(
    ("query", "expected_tids"),
    [
        ("", [TID]),
        ("WEEKDAY", [TID]),
        (" date ", [TID]),
        ("Nth occurrence", [TID]),
        ("echo", []),
    ],
    ids=["all", "case-insensitive", "label-and-trim", "description", "no-match"],
)
async def test_discovery(
    shared_client: ClientSession,
    query: str,
    expected_tids: list[str],
) -> None:
    assert [
        entry["tid"] for entry in await listing(shared_client, query=query)
    ] == expected_tids


@pytest.mark.parametrize(
    ("overrides", "expected"),
    [
        ({}, "2026-12-09"),
        ({"month": 2, "ordinal": 5}, None),
        ({"ordinal": 2.0}, "2026-12-09"),
    ],
    ids=["example", "absent-occurrence", "integral-float"],
)
async def test_execute_calendar(
    shared_client: ClientSession,
    overrides: Object,
    expected: str | None,
) -> None:
    assert await execute(shared_client, TID, EXAMPLE | overrides) == {"date": expected}


@pytest.mark.parametrize(
    "overrides",
    [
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
    ],
    ids=[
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
    ],
)
async def test_invalid_args(shared_client: ClientSession, overrides: Object) -> None:
    assert await execute(shared_client, TID, EXAMPLE | overrides, error=True) == {
        "error": "invalid_args",
    }


@pytest.mark.parametrize("missing", list(EXAMPLE))
async def test_missing_required_arg(shared_client: ClientSession, missing: str) -> None:
    args = {key: value for key, value in EXAMPLE.items() if key != missing}
    assert await execute(shared_client, TID, args, error=True) == {
        "error": "invalid_args"
    }


@pytest.mark.parametrize(
    "configured",
    [False, True],
    ids=["default", "empty-allowlist"],
)
async def test_server_entrypoint(registry: Path, *, configured: bool) -> None:
    set_enabled(registry)
    params = production_stdio_params(registry if configured else None)
    async with connect(params) as client:
        assert await tool_names(client) == MCP_TOOL_NAMES
        assert [entry["tid"] for entry in await listing(client)] == (
            [] if configured else [TID]
        )
        assert await execute(client, TID, EXAMPLE, error=configured) == (
            {"error": "unknown_utility"} if configured else {"date": "2026-12-09"}
        )
