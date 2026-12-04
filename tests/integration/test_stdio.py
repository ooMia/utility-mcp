import asyncio
import json
import sys
from pathlib import Path

import pytest
from mcp import ClientSession, StdioServerParameters

from .support import TOOLS, call, execute, listing, set_enabled, tool_names

pytestmark = [pytest.mark.integration, pytest.mark.anyio]
BASE_TID = "fixture.base"
EXTRA_TID = "fixture.echo"
EXAMPLE = {"text": "hello"}


@pytest.fixture
def enabled_tids() -> tuple[str, ...]:
    return (BASE_TID,)


@pytest.fixture
def stdio_params(registry: Path) -> StdioServerParameters:
    return StdioServerParameters(
        command=sys.executable,
        args=[str(Path(__file__).with_name("fixture_server.py")), str(registry)],
    )


async def test_tool_surface(client: ClientSession) -> None:
    tools = (await client.list_tools()).tools
    assert sorted(tool.name for tool in tools) == TOOLS
    execute_tool = next(tool for tool in tools if tool.name == "exec_utility")
    assert set(execute_tool.inputSchema["properties"]) == {"tid", "args"}
    assert set(execute_tool.inputSchema["required"]) == {"tid", "args"}
    for tool in tools:
        assert tool.annotations is not None
        assert tool.annotations.readOnlyHint is True
        assert tool.annotations.destructiveHint is False
        assert tool.annotations.idempotentHint is True
        assert tool.annotations.openWorldHint is False


@pytest.mark.parametrize(
    ("query", "expected_tids"),
    [
        ("", [BASE_TID]),
        ("BASE", [BASE_TID]),
        (" sample ", [BASE_TID]),
        ("supplied text", [BASE_TID]),
        ("echo", []),
    ],
    ids=["all", "case-insensitive", "label-and-trim", "description", "no-match"],
)
async def test_discovery(
    client: ClientSession,
    query: str,
    expected_tids: list[str],
) -> None:
    assert [
        entry["tid"] for entry in await listing(client, query=query)
    ] == expected_tids


@pytest.mark.parametrize("tid", [EXTRA_TID, "fixture.unknown"])
async def test_unavailable_utility(client: ClientSession, tid: str) -> None:
    assert await execute(client, tid, {"text": "ok"}, error=True) == {
        "error": "unknown_utility",
    }


async def test_registry_reload_preserves_tool_surface(
    client: ClientSession,
    registry: Path,
) -> None:
    assert await tool_names(client) == TOOLS
    assert await listing(client, query="echo") == []
    assert await execute(client, EXTRA_TID, {"text": "ok"}, error=True) == {
        "error": "unknown_utility",
    }

    set_enabled(registry, BASE_TID, EXTRA_TID)
    assert [entry["tid"] for entry in await listing(client)] == [BASE_TID, EXTRA_TID]
    assert [entry["tid"] for entry in await listing(client, query="echo")] == [
        EXTRA_TID
    ]
    assert await execute(client, EXTRA_TID, {"text": "ok"}) == {"text": "ok"}
    assert await tool_names(client) == TOOLS

    set_enabled(registry, BASE_TID)
    assert await listing(client, query="echo") == []
    assert await execute(client, EXTRA_TID, {"text": "ok"}, error=True) == {
        "error": "unknown_utility",
    }
    assert await tool_names(client) == TOOLS

    set_enabled(registry)
    assert await listing(client) == []
    assert await execute(client, BASE_TID, EXAMPLE, error=True) == {
        "error": "unknown_utility",
    }
    assert await tool_names(client) == TOOLS


@pytest.mark.parametrize(
    "content",
    [
        None,
        "[",
        "{}",
        "[1]",
        '["fixture.unknown"]',
        json.dumps([BASE_TID, BASE_TID]),
    ],
    ids=[
        "missing",
        "malformed-json",
        "wrong-shape",
        "non-string-tid",
        "unknown-tid",
        "duplicate-tid",
    ],
)
async def test_registry_failure_and_recovery(
    client: ClientSession,
    registry: Path,
    content: str | None,
) -> None:
    if content is None:
        await asyncio.to_thread(registry.unlink)
    else:
        await asyncio.to_thread(registry.write_text, content, encoding="utf-8")

    assert await call(client, "list_utilities", {}, error=True) == {
        "error": "registry_unavailable",
    }
    assert await execute(client, BASE_TID, EXAMPLE, error=True) == {
        "error": "registry_unavailable",
    }
    assert await tool_names(client) == TOOLS

    set_enabled(registry, BASE_TID)
    assert [entry["tid"] for entry in await listing(client)] == [BASE_TID]
    assert await execute(client, BASE_TID, EXAMPLE) == {"text": "hello"}
