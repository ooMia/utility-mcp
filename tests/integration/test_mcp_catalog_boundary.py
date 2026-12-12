"""Boundary: MCP adapter <-> Catalog/dispatch.

Real components: SDK client, stdio, build_server, adapter, Catalog, dispatch.
Fixture assets: neutral read/write/disabled/alias/error descriptors and payloads.
Owns: endpoint contracts, manifest and argument forwarding, authority, error envelopes.
"""

import asyncio
from collections.abc import Callable
from pathlib import Path

import pytest
from mcp import ClientSession, StdioServerParameters

from utility_mcp.registry import Object

from .client_helpers import (
    MCP_TOOL_NAMES,
    call,
    connect,
    execute,
    fixture_stdio_params,
    listing,
    set_enabled,
)
from .fixtures.tool_assets import BASE_TID, EXAMPLE, EXTRA_TID, READ_TID

pytestmark = [pytest.mark.integration, pytest.mark.anyio]


@pytest.fixture(scope="module")
def stdio_params_factory() -> Callable[[Path], StdioServerParameters]:
    return fixture_stdio_params


@pytest.fixture(scope="module")
def enabled_tids() -> tuple[str, ...]:
    return (BASE_TID, READ_TID)


@pytest.mark.parametrize("endpoint", MCP_TOOL_NAMES)
async def test_mcp_input_schema_preserves_client_contract(
    shared_client: ClientSession, endpoint: str
) -> None:
    """Each endpoint must advertise its compatible argument schema."""
    tools = (await shared_client.list_tools()).tools
    tool = next(tool for tool in tools if tool.name == endpoint)
    schema = tool.input_schema
    properties = schema["properties"]
    assert schema["type"] == "object"
    assert schema["title"] == f"{endpoint}Arguments"
    assert "additionalProperties" not in schema
    if endpoint == "list_tools":
        assert set(properties) == {"query"}
        assert not schema.get("required")
        assert properties["query"]["type"] == "string"
        assert properties["query"]["default"] == ""
    else:
        assert set(properties) == {"tid", "args"}
        assert set(schema["required"]) == {"tid", "args"}
        assert properties["tid"]["type"] == "string"
        assert properties["args"]["type"] == "object"
    for name, definition in properties.items():
        assert definition["title"] == name.title()


@pytest.mark.parametrize(
    ("endpoint", "read_only"),
    [
        pytest.param("list_tools", True, id="discovery"),
        pytest.param("exec_read_tool", True, id="read"),
        pytest.param("exec_write_tool", False, id="write"),
        pytest.param("exec_tool", False, id="legacy"),
    ],
)
async def test_mcp_annotations_describe_endpoint_behavior(
    shared_client: ClientSession, endpoint: str, *, read_only: bool
) -> None:
    """Endpoint hints must describe the operations available in this catalog."""
    tools = (await shared_client.list_tools()).tools
    tool = next(tool for tool in tools if tool.name == endpoint)
    assert tool.annotations is not None
    assert tool.annotations.read_only_hint is read_only
    assert tool.annotations.destructive_hint is (not read_only)
    assert tool.annotations.idempotent_hint is read_only
    assert tool.annotations.open_world_hint is False


@pytest.mark.parametrize(
    ("endpoint", "arguments", "error"),
    [
        pytest.param("list_tools", {}, False, id="discovery-default-query"),
        pytest.param(
            "list_tools", {"query": "echo"}, False, id="discovery-explicit-query"
        ),
        pytest.param(
            "exec_tool", {"tid": BASE_TID, "args": EXAMPLE}, False, id="legacy"
        ),
        pytest.param(
            "exec_write_tool", {"tid": BASE_TID, "args": EXAMPLE}, False, id="write"
        ),
        pytest.param(
            "exec_read_tool", {"tid": BASE_TID, "args": EXAMPLE}, True, id="read"
        ),
    ],
)
async def test_tool_calls_ignore_extra_top_level_arguments(
    shared_client: ClientSession,
    endpoint: str,
    arguments: Object,
    *,
    error: bool,
) -> None:
    """Surplus endpoint arguments must not alter catalog dispatch."""
    expected = await call(shared_client, endpoint, arguments, error=error)

    assert (
        await call(shared_client, endpoint, arguments | {"extra": True}, error=error)
        == expected
    )


@pytest.mark.parametrize(
    "tid",
    [
        pytest.param(EXTRA_TID, id="disabled"),
        pytest.param("fixture.unknown", id="unregistered"),
    ],
)
async def test_unavailable_tool_returns_unknown_tool(
    shared_client: ClientSession, tid: str
) -> None:
    """Unregistered and disabled catalog names must use the same error contract."""
    assert await execute(shared_client, tid, EXAMPLE, error=True) == {
        "error": "unknown_tool"
    }


async def test_write_endpoint_rejects_disabled_tool(
    shared_client: ClientSession,
) -> None:
    """The write endpoint must enforce the operator allowlist."""
    assert await call(
        shared_client,
        "exec_write_tool",
        {"tid": EXTRA_TID, "args": EXAMPLE},
        error=True,
    ) == {"error": "unknown_tool"}


async def test_handler_failure_is_not_catalog_failure(
    shared_client: ClientSession,
) -> None:
    """Handler exceptions must map to the tool execution error contract."""
    failure = await execute(
        shared_client, "fixture.base", {"text": "__raise_key_error__"}, error=True
    )
    assert failure == {"error": "tool_execution_failed"}


async def test_session_accepts_calls_after_handler_failure(
    shared_client: ClientSession,
) -> None:
    """A failed handler must leave the same MCP session usable."""
    await execute(
        shared_client, "fixture.base", {"text": "__raise_key_error__"}, error=True
    )

    assert await execute(shared_client, "fixture.base", {"text": "ok"}) == {
        "text": "ok"
    }


async def test_nonfinite_handler_output_is_tool_error(
    shared_client: ClientSession,
) -> None:
    """Non-JSON numeric results must use the structured tool error contract."""
    failure = await execute(
        shared_client, "fixture.base", {"text": "__nan__"}, error=True
    )
    assert failure == {"error": "tool_execution_failed"}


@pytest.mark.parametrize(
    "arguments", [{"text": 42}, {}], ids=["wrong-type", "missing-field"]
)
async def test_schema_failure_is_invalid_args(
    shared_client: ClientSession, arguments: Object
) -> None:
    """Catalog validation failures must retain their distinct protocol code."""
    assert await execute(shared_client, BASE_TID, arguments, error=True) == {
        "error": "invalid_args"
    }


async def test_discovery_returns_registered_fixture(
    shared_client: ClientSession,
) -> None:
    """A catalog search must reach the client through the discovery adapter."""
    assert [entry["tid"] for entry in await listing(shared_client, query=READ_TID)] == [
        READ_TID
    ]


async def test_manifest_reaches_client_unchanged(
    shared_client: ClientSession, advertised_manifest: Object
) -> None:
    """The adapter must preserve registered metadata, including aliases and schema."""
    assert await listing(shared_client, query=READ_TID) == [advertised_manifest]


async def test_advertised_fixture_example_dispatches(
    shared_client: ClientSession,
) -> None:
    """A published alias and example must be usable at the execution boundary."""
    [entry] = await listing(shared_client, query=READ_TID)
    assert await call(
        shared_client,
        "exec_read_tool",
        {"tid": entry["aliases"][0], "args": entry["example_args"]},
    ) == {"text": "hello"}


async def test_read_endpoint_denies_before_handler_invocation(
    tmp_path: Path, recording_marker: Path
) -> None:
    """Read authority must reject a writer before its observable side effect."""
    registry = tmp_path / "enabled.json"
    set_enabled(registry, BASE_TID)
    async with connect(
        fixture_stdio_params(registry, marker=recording_marker)
    ) as client:
        arguments = {"tid": BASE_TID, "args": {"text": "invoked"}}
        assert await call(client, "exec_read_tool", arguments, error=True) == {
            "error": "access_denied"
        }
        assert (
            await asyncio.to_thread(recording_marker.read_text, encoding="utf-8")
            == "untouched"
        )
        assert await call(client, "exec_write_tool", arguments) == {"text": "invoked"}
        assert (
            await asyncio.to_thread(recording_marker.read_text, encoding="utf-8")
            == "invoked"
        )


async def test_statistics_is_discoverable_and_callable_by_read_endpoint(
    tmp_path: Path,
) -> None:
    tid = "measurement.read.statistics"
    registry = tmp_path / "enabled.json"
    set_enabled(registry, tid)
    async with connect(fixture_stdio_params(registry)) as client:
        [entry] = await listing(client, query=tid)
        assert entry["access"] == "read"
        report = await call(client, "exec_read_tool", {"tid": tid, "args": {}})
        assert report["provenance"]["scope"] == "test"
        assert isinstance(report["calls"], int)
        for view in ("tools", "trend", "errors", "detail"):
            args = {"view": view, "tid": tid}
            data = await call(client, "exec_read_tool", {"tid": tid, "args": args})
            assert data["view"] == view and not data["provenance"]["history_included"]
        for invalid in (
            {"view": "detail"},
            {"since": "yesterday"},
            {"limit": 51, "view": "tools"},
            {"database": "other.db"},
        ):
            assert await call(
                client, "exec_read_tool", {"tid": tid, "args": invalid}, error=True
            ) == {"error": "invalid_args"}
