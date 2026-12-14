"""Boundary: operator allowlist file <-> live Catalog, observed over MCP.

Real components: filesystem, Catalog, build_server, adapter, stdio and SDK client.
Fixture assets: neutral descriptors and a per-test restored activation file.
Owns: live activation changes, invalid-state failure, repair and stable endpoints.
"""

import asyncio
from collections.abc import AsyncGenerator, Generator
from pathlib import Path

import pytest
from mcp import ClientSession

from utility_mcp.registry import Object

from .client_helpers import (
    MCP_TOOL_NAMES,
    call,
    connect,
    execute,
    fixture_stdio_params,
    listing,
    set_enabled,
    tool_names,
)
from .fixtures.tool_assets import BASE_TID, EXAMPLE, EXTRA_TID

pytestmark = [pytest.mark.integration, pytest.mark.anyio]


@pytest.fixture(scope="module")
def mutable_registry_path(tmp_path_factory: pytest.TempPathFactory) -> Path:
    path = tmp_path_factory.mktemp("mutable_registry") / "enabled.json"
    set_enabled(path, BASE_TID)
    return path


@pytest.fixture(scope="module")
async def mutable_client(
    mutable_registry_path: Path, anyio_backend: str
) -> AsyncGenerator[ClientSession]:
    async with connect(fixture_stdio_params(mutable_registry_path)) as session:
        yield session


@pytest.fixture
def mutable_registry(mutable_registry_path: Path) -> Generator[Path]:
    # Each test can run alone, even after a previous test left invalid JSON.
    try:
        set_enabled(mutable_registry_path, BASE_TID)
        yield mutable_registry_path
    finally:
        set_enabled(mutable_registry_path, BASE_TID)


CATALOG_CALLS = [
    pytest.param("list_tools", {}, id="discovery"),
    pytest.param("exec_tool", {"tid": BASE_TID, "args": EXAMPLE}, id="execution"),
]


async def corrupt_registry(registry: Path, content: str | None) -> None:
    if content is None:
        await asyncio.to_thread(registry.unlink)
    else:
        await asyncio.to_thread(registry.write_text, content, encoding="utf-8")


async def test_registry_reload_updates_discovery(
    mutable_client: ClientSession, mutable_registry: Path
) -> None:
    """Allowlist changes must affect discovery without restarting the session."""
    assert await listing(mutable_client, query="echo") == []

    set_enabled(mutable_registry, BASE_TID, EXTRA_TID)
    assert [entry["tid"] for entry in await listing(mutable_client)] == [
        BASE_TID,
        EXTRA_TID,
    ]
    assert [entry["tid"] for entry in await listing(mutable_client, query="echo")] == [
        EXTRA_TID
    ]

    set_enabled(mutable_registry, BASE_TID)
    assert await listing(mutable_client, query="echo") == []

    set_enabled(mutable_registry)
    assert await listing(mutable_client) == []


async def test_registry_reload_updates_execution(
    mutable_client: ClientSession, mutable_registry: Path
) -> None:
    """Every execution must respect the current allowlist in the same session."""
    assert await execute(mutable_client, EXTRA_TID, EXAMPLE, error=True) == {
        "error": "unknown_tool"
    }

    set_enabled(mutable_registry, BASE_TID, EXTRA_TID)
    assert await execute(mutable_client, EXTRA_TID, EXAMPLE) == EXAMPLE

    set_enabled(mutable_registry, BASE_TID)
    assert await execute(mutable_client, EXTRA_TID, EXAMPLE, error=True) == {
        "error": "unknown_tool"
    }

    set_enabled(mutable_registry)
    assert await execute(mutable_client, BASE_TID, EXAMPLE, error=True) == {
        "error": "unknown_tool"
    }


async def test_registry_reload_preserves_mcp_tool_names(
    mutable_client: ClientSession, mutable_registry: Path
) -> None:
    """Enabling or disabling catalog entries must leave MCP endpoints fixed."""
    assert await tool_names(mutable_client) == MCP_TOOL_NAMES
    for tids in ((BASE_TID, EXTRA_TID), (BASE_TID,), ()):
        set_enabled(mutable_registry, *tids)
        await listing(mutable_client)
        assert await tool_names(mutable_client) == MCP_TOOL_NAMES


@pytest.mark.parametrize(("endpoint", "arguments"), CATALOG_CALLS)
async def test_invalid_registry_rejects_catalog_calls(
    mutable_client: ClientSession,
    mutable_registry: Path,
    endpoint: str,
    arguments: Object,
) -> None:
    """Invalid allowlists must fail closed with registry_unavailable."""
    await corrupt_registry(mutable_registry, "[")

    assert await call(mutable_client, endpoint, arguments, error=True) == {
        "error": "registry_unavailable"
    }


@pytest.mark.parametrize(("endpoint", "arguments"), CATALOG_CALLS)
async def test_repaired_registry_restores_catalog_calls(
    mutable_client: ClientSession,
    mutable_registry: Path,
    endpoint: str,
    arguments: Object,
) -> None:
    """Repairing an invalid allowlist must restore calls without a restart."""
    await call(mutable_client, endpoint, arguments)
    await corrupt_registry(mutable_registry, None)
    await call(mutable_client, endpoint, arguments, error=True)
    set_enabled(mutable_registry, BASE_TID)

    response = await call(mutable_client, endpoint, arguments)
    if endpoint == "list_tools":
        assert [entry["tid"] for entry in response["tools"]] == [BASE_TID]
    else:
        assert response == EXAMPLE


async def test_invalid_registry_preserves_mcp_tool_names(
    mutable_client: ClientSession, mutable_registry: Path
) -> None:
    """MCP endpoint discovery must remain available when the allowlist fails."""
    await corrupt_registry(mutable_registry, "{}")
    await call(mutable_client, "list_tools", {}, error=True)

    assert await tool_names(mutable_client) == MCP_TOOL_NAMES
