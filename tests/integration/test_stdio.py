import asyncio
import json
from collections.abc import Callable
from pathlib import Path

import pytest
from mcp import ClientSession, StdioServerParameters

from .client_helpers import (
    MCP_TOOL_NAMES,
    call,
    execute,
    fixture_stdio_params,
    listing,
    set_enabled,
    tool_names,
)

pytestmark = [pytest.mark.integration, pytest.mark.anyio]
BASE_TID = "fixture.base"
EXTRA_TID = "fixture.echo"
EXAMPLE = {"text": "hello"}

MODULE_SCOPE = "module"
EXEC_TOOL_NAME = "exec_tool"
PROPERTIES_KEY = "properties"
REQUIRED_KEY = "required"
TID_KEY = "tid"
ARGS_KEY = "args"
TEXT_KEY = "text"
OK_TEXT = "ok"
ERROR_KEY = "error"
UNKNOWN_TOOL = "unknown_tool"
ECHO_QUERY = "echo"
HELLO_TEXT = "hello"
UTF8_ENCODING = "utf-8"
LIST_TOOLS_NAME = "list_tools"
REGISTRY_UNAVAILABLE = "registry_unavailable"

UNAVAILABLE_TIDS = [EXTRA_TID, "fixture.unknown"]

DISCOVERY_ARGNAMES = ("query", "expected_tids")
DISCOVERY_CASES = [
    ("", [BASE_TID]),
    ("BASE", [BASE_TID]),
    (" sample ", [BASE_TID]),
    ("supplied text", [BASE_TID]),
    ("echo", []),
]
DISCOVERY_IDS = ["all", "case-insensitive", "label-and-trim", "description", "no-match"]

REGISTRY_FAILURE_ARGNAMES = "content"
REGISTRY_FAILURE_CASES = [
    None,
    "[",
    "{}",
    "[1]",
    '["fixture.unknown"]',
    json.dumps([BASE_TID, BASE_TID]),
]
REGISTRY_FAILURE_IDS = [
    "missing",
    "malformed-json",
    "wrong-shape",
    "non-string-tid",
    "unknown-tid",
    "duplicate-tid",
]


@pytest.fixture(scope=MODULE_SCOPE)
def enabled_tids() -> tuple[str, ...]:
    return (BASE_TID,)


@pytest.fixture(scope=MODULE_SCOPE)
def stdio_params_factory() -> Callable[[Path], StdioServerParameters]:
    return fixture_stdio_params


async def test_tool_surface(shared_client: ClientSession) -> None:
    tools = (await shared_client.list_tools()).tools
    assert sorted(tool.name for tool in tools) == MCP_TOOL_NAMES
    execute_tool = next(tool for tool in tools if tool.name == EXEC_TOOL_NAME)
    assert set(execute_tool.input_schema[PROPERTIES_KEY]) == {TID_KEY, ARGS_KEY}
    assert set(execute_tool.input_schema[REQUIRED_KEY]) == {TID_KEY, ARGS_KEY}
    for tool in tools:
        assert tool.annotations is not None
        read_only = tool.name in {LIST_TOOLS_NAME, "exec_read_tool"}
        assert tool.annotations.read_only_hint is read_only
        assert tool.annotations.destructive_hint is (not read_only)
        assert tool.annotations.idempotent_hint is read_only
        assert tool.annotations.open_world_hint is False


async def test_tool_calls_ignore_extra_top_level_arguments(
    shared_client: ClientSession,
) -> None:
    assert await call(shared_client, LIST_TOOLS_NAME, {"extra": True}) == {
        "tools": await listing(shared_client),
    }
    assert (
        await call(
            shared_client,
            EXEC_TOOL_NAME,
            {TID_KEY: BASE_TID, ARGS_KEY: EXAMPLE, "extra": True},
        )
        == EXAMPLE
    )


@pytest.mark.parametrize(DISCOVERY_ARGNAMES, DISCOVERY_CASES, ids=DISCOVERY_IDS)
async def test_discovery(
    shared_client: ClientSession,
    query: str,
    expected_tids: list[str],
) -> None:
    assert [
        entry[TID_KEY] for entry in await listing(shared_client, query=query)
    ] == expected_tids


@pytest.mark.parametrize(TID_KEY, UNAVAILABLE_TIDS)
async def test_unavailable_tool(shared_client: ClientSession, tid: str) -> None:
    assert await execute(shared_client, tid, {TEXT_KEY: OK_TEXT}, error=True) == {
        ERROR_KEY: UNKNOWN_TOOL,
    }


async def test_registry_reload_preserves_tool_surface(
    client: ClientSession,
    registry: Path,
) -> None:
    assert await tool_names(client) == MCP_TOOL_NAMES
    assert await listing(client, query=ECHO_QUERY) == []
    assert await execute(client, EXTRA_TID, {TEXT_KEY: OK_TEXT}, error=True) == {
        ERROR_KEY: UNKNOWN_TOOL,
    }

    set_enabled(registry, BASE_TID, EXTRA_TID)
    assert [entry[TID_KEY] for entry in await listing(client)] == [BASE_TID, EXTRA_TID]
    assert [entry[TID_KEY] for entry in await listing(client, query=ECHO_QUERY)] == [
        EXTRA_TID
    ]
    assert await execute(client, EXTRA_TID, {TEXT_KEY: OK_TEXT}) == {TEXT_KEY: OK_TEXT}
    assert await tool_names(client) == MCP_TOOL_NAMES

    set_enabled(registry, BASE_TID)
    assert await listing(client, query=ECHO_QUERY) == []
    assert await execute(client, EXTRA_TID, {TEXT_KEY: OK_TEXT}, error=True) == {
        ERROR_KEY: UNKNOWN_TOOL,
    }
    assert await tool_names(client) == MCP_TOOL_NAMES

    set_enabled(registry)
    assert await listing(client) == []
    assert await execute(client, BASE_TID, EXAMPLE, error=True) == {
        ERROR_KEY: UNKNOWN_TOOL,
    }
    assert await tool_names(client) == MCP_TOOL_NAMES


@pytest.mark.parametrize(
    REGISTRY_FAILURE_ARGNAMES, REGISTRY_FAILURE_CASES, ids=REGISTRY_FAILURE_IDS
)
async def test_registry_failure_and_recovery(
    mutable_client: ClientSession,
    mutable_registry: Path,
    content: str | None,
) -> None:
    assert [entry[TID_KEY] for entry in await listing(mutable_client)] == [BASE_TID]
    assert await execute(mutable_client, BASE_TID, EXAMPLE) == {TEXT_KEY: HELLO_TEXT}

    if content is None:
        await asyncio.to_thread(mutable_registry.unlink)
    else:
        await asyncio.to_thread(
            mutable_registry.write_text, content, encoding=UTF8_ENCODING
        )

    assert await call(mutable_client, LIST_TOOLS_NAME, {}, error=True) == {
        ERROR_KEY: REGISTRY_UNAVAILABLE,
    }
    assert await execute(mutable_client, BASE_TID, EXAMPLE, error=True) == {
        ERROR_KEY: REGISTRY_UNAVAILABLE,
    }
    assert await tool_names(mutable_client) == MCP_TOOL_NAMES

    set_enabled(mutable_registry, BASE_TID)
    assert [entry[TID_KEY] for entry in await listing(mutable_client)] == [BASE_TID]
    assert await execute(mutable_client, BASE_TID, EXAMPLE) == {TEXT_KEY: HELLO_TEXT}


async def test_disabled_write_and_read_only_mismatch(
    shared_client: ClientSession,
) -> None:
    disabled = await call(
        shared_client,
        "exec_write_tool",
        {TID_KEY: EXTRA_TID, ARGS_KEY: EXAMPLE},
        error=True,
    )
    assert disabled == {"error": "unknown_tool"}
    denied = await call(
        shared_client,
        "exec_read_tool",
        {TID_KEY: BASE_TID, ARGS_KEY: EXAMPLE},
        error=True,
    )
    assert denied == {"error": "access_denied"}
