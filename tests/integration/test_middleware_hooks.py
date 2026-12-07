"""Characterize the locked FastMCP hook before changing production observation."""

import asyncio
from dataclasses import dataclass, field

import pytest
from fastmcp import Client, FastMCP
from fastmcp.exceptions import NotFoundError, ValidationError
from fastmcp.server.middleware import CallNext, Middleware, MiddlewareContext
from fastmcp.tools import ToolResult
from mcp.types import CallToolRequestParams

from utility_mcp.mcp_adapter import CatalogFunctionTool, result
from utility_mcp.registry import Object

pytestmark = [pytest.mark.integration, pytest.mark.anyio]


@dataclass
class Probe(Middleware):
    """Capture the typed hook without changing dispatch or error handling."""

    requests: list[CallToolRequestParams] = field(default_factory=list)
    results: list[ToolResult] = field(default_factory=list)
    failures: list[BaseException] = field(default_factory=list)

    async def on_call_tool(
        self,
        context: MiddlewareContext[CallToolRequestParams],
        call_next: CallNext[CallToolRequestParams, ToolResult],
    ) -> ToolResult:
        self.requests.append(context.message.model_copy(deep=True))
        try:
            response = await call_next(context)
        except BaseException as error:
            self.failures.append(error)
            raise
        self.results.append(response)
        return response


@pytest.fixture
def hooked_server() -> tuple[FastMCP, Probe, list[str]]:
    server = FastMCP("hook-characterization")
    probe = Probe()
    invoked: list[str] = []

    def listing(query: str = "") -> Object:
        invoked.append(query)
        return {"query": query}

    server.add_tool(
        CatalogFunctionTool.from_function(
            listing,
            name="listing",
            run_in_thread=False,
        )
    )
    server.add_middleware(probe)
    return server, probe, invoked


@pytest.mark.parametrize(
    "arguments",
    [{}, {"query": ""}, {"query": "", "ignored": "value"}],
    ids=["omitted-default", "explicit-default", "surplus-argument"],
)
async def test_hook_sees_raw_arguments_before_normalization(
    hooked_server: tuple[FastMCP, Probe, list[str]],
    arguments: Object,
) -> None:
    """Hook input retains raw arguments while the handler receives normalized defaults."""
    server, probe, invoked = hooked_server
    response = await server.call_tool("listing", arguments)
    assert len(probe.requests) == 1
    assert isinstance(probe.requests[0], CallToolRequestParams)
    assert probe.requests[0].name == "listing"
    assert probe.requests[0].arguments == arguments
    assert invoked == [""]
    assert response.structured_content == {"query": ""}


@pytest.mark.parametrize("error", [False, True], ids=["success", "returned-error"])
async def test_hook_receives_sdk_result_as_tool_result(*, error: bool) -> None:
    """Typed hook output preserves SDK structured content and returned is_error."""
    server = FastMCP("result-characterization")
    probe = Probe()

    @server.tool
    def endpoint() -> object:
        return result({"error": "sentinel"} if error else {"value": 1}, error=error)

    server.add_middleware(probe)
    response = await server.call_tool("endpoint")
    assert len(probe.results) == 1
    assert isinstance(response, ToolResult)
    assert probe.results[0] is response
    assert response.is_error is error
    assert response.structured_content == (
        {"error": "sentinel"} if error else {"value": 1}
    )


async def test_hook_observes_argument_validation_exception(
    hooked_server: tuple[FastMCP, Probe, list[str]],
) -> None:
    """Endpoint validation failure reaches the hook before any handler invocation."""
    server, probe, invoked = hooked_server
    with pytest.raises(ValidationError) as caught:
        await server.call_tool("listing", {"query": []})
    assert len(probe.requests) == 1
    assert probe.failures == [caught.value]
    assert probe.results == []
    assert invoked == []


async def test_hook_observes_unknown_endpoint(
    hooked_server: tuple[FastMCP, Probe, list[str]],
) -> None:
    """Unknown endpoint calls enter the typed hook and propagate NotFoundError."""
    server, probe, invoked = hooked_server
    with pytest.raises(NotFoundError) as caught:
        await server.call_tool("missing")
    assert [request.name for request in probe.requests] == ["missing"]
    assert probe.failures == [caught.value]
    assert invoked == []


async def test_hook_propagates_cancellation() -> None:
    """Cancellation crosses the typed hook without conversion to an ordinary error."""
    server = FastMCP("cancellation-characterization")
    probe = Probe()
    entered = asyncio.Event()

    @server.tool
    async def waiting() -> str:
        entered.set()
        await asyncio.Event().wait()
        return "unreachable"

    server.add_middleware(probe)
    task = asyncio.create_task(server.call_tool("waiting"))
    await asyncio.wait_for(entered.wait(), timeout=5)
    task.cancel()
    with pytest.raises(asyncio.CancelledError) as caught:
        await task
    assert len(probe.requests) == 1
    assert probe.failures == [caught.value]
    assert probe.results == []


async def test_sdk_protocol_operations_do_not_enter_call_hook(
    hooked_server: tuple[FastMCP, Probe, list[str]],
) -> None:
    """SDK initialize, ping and tools/list bypass on_call_tool; tools/call enters once."""
    server, probe, invoked = hooked_server
    async with Client(server, mode="legacy") as client:
        await client.ping()
        await client.list_tools()
        assert probe.requests == []
        response = await client.call_tool("listing", {})
    assert len(probe.requests) == 1
    assert invoked == [""]
    assert response.structured_content == {"query": ""}
