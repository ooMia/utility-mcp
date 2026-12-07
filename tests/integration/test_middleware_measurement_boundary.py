"""Boundary: validated MCP invocation <-> request-local measurement middleware."""

import asyncio
from collections.abc import Generator
from contextlib import closing
from dataclasses import replace
from pathlib import Path

import pytest
from fastmcp import FastMCP
from fastmcp.exceptions import NotFoundError, ValidationError

from utility_mcp.measurement import Measurement, payload_size
from utility_mcp.middleware import MeasurementMiddleware, start_call
from utility_mcp.registry import Object
from utility_mcp.server import build_server

from .fixtures.observations import read_history
from .fixtures.tool_assets import BASE_TID, READ_TID, neutral_tools

pytestmark = [pytest.mark.integration, pytest.mark.anyio]


@pytest.fixture
def measured_server(tmp_path: Path) -> Generator[tuple[FastMCP, Measurement]]:
    with closing(
        Measurement(tmp_path / "calls.sqlite", run_id="middleware-run")
    ) as store:
        yield build_server(tools=neutral_tools(), measurement=store), store


@pytest.mark.parametrize(
    ("endpoint", "arguments"),
    [
        ("list_tools", {}),
        ("exec_tool", {"tid": READ_TID, "args": {"text": "ok"}}),
        ("exec_read_tool", {"tid": READ_TID, "args": {"text": "ok"}}),
        ("exec_write_tool", {"tid": BASE_TID, "args": {"text": "ok"}}),
    ],
    ids=["discover", "mixed", "read", "write"],
)
async def test_middleware_records_each_endpoint_once(
    measured_server: tuple[FastMCP, Measurement],
    endpoint: str,
    arguments: Object,
) -> None:
    """Each public endpoint submits exactly one linked request and response."""
    server, store = measured_server
    response = await server.call_tool(endpoint, arguments)
    store.close()
    [row] = read_history(store.path)
    assert row["tool"] == endpoint
    assert row["outcome"] == "success"
    assert row["response_bytes"] == payload_size(response.structured_content)
    assert row["run_id"] == "middleware-run"
    assert row["session_id"] == store.session_id


@pytest.mark.parametrize(
    "arguments",
    [{}, {"query": ""}, {"query": "", "ignored": "value"}],
    ids=["omitted", "explicit", "extra"],
)
async def test_middleware_preserves_normalized_payload_size(
    measured_server: tuple[FastMCP, Measurement],
    arguments: Object,
) -> None:
    """Defaults and ignored surplus fields retain the historical request byte count."""
    server, store = measured_server
    await server.call_tool("list_tools", arguments)
    store.close()
    [row] = read_history(store.path)
    assert row["request_bytes"] == len(b'{"query":""}')


@pytest.mark.parametrize(
    ("endpoint", "arguments", "error"),
    [
        ("list_tools", {"query": []}, ValidationError),
        ("exec_tool", {"tid": READ_TID}, ValidationError),
        ("missing", {}, NotFoundError),
    ],
    ids=["query-validation", "missing-args", "unregistered-endpoint"],
)
async def test_middleware_preserves_pre_handler_exclusion(
    measured_server: tuple[FastMCP, Measurement],
    endpoint: str,
    arguments: Object,
    error: type[Exception],
) -> None:
    """Invalid endpoint envelopes and unregistered endpoints create no observations."""
    server, store = measured_server
    with pytest.raises(error):
        await server.call_tool(endpoint, arguments)
    store.close()
    assert read_history(store.path) == []


@pytest.mark.parametrize(
    "method", ["record_call", "record_response"], ids=["request", "response"]
)
async def test_middleware_failure_preserves_tool_result(
    measured_server: tuple[FastMCP, Measurement],
    monkeypatch: pytest.MonkeyPatch,
    method: str,
) -> None:
    """Synchronous submission failures cannot replace an application's real result."""
    server, store = measured_server

    def fail(*_args: object, **_kwargs: object) -> None:
        raise OSError("submission unavailable")

    monkeypatch.setattr(store, method, fail)
    response = await server.call_tool(
        "exec_read_tool",
        {"tid": READ_TID, "args": {"text": "preserved"}},
    )
    assert not response.is_error
    assert response.structured_content == {"text": "preserved"}


async def test_middleware_isolates_concurrent_calls(
    measured_server: tuple[FastMCP, Measurement],
) -> None:
    """Concurrent calls keep unique identities and one completed pair per request."""
    server, store = measured_server
    responses = await asyncio.gather(
        *(
            server.call_tool(
                "exec_read_tool", {"tid": READ_TID, "args": {"text": str(i)}}
            )
            for i in range(20)
        )
    )
    store.close()
    rows = read_history(store.path)
    assert len(rows) == len(responses) == 20  # noqa: PLR2004 - concurrent workload
    assert len({row["call_id"] for row in rows}) == len(rows)
    assert all(row["outcome"] == "success" for row in rows)
    assert [response.structured_content for response in responses] == [
        {"text": str(i)} for i in range(20)
    ]


async def test_middleware_records_and_propagates_interruption(tmp_path: Path) -> None:
    """A handler cancellation is recorded as interrupted and propagates unchanged."""
    cancelled = asyncio.CancelledError("fixture cancellation")

    def interrupted(text: str) -> Object:
        del text
        raise cancelled

    tools = neutral_tools()
    with closing(Measurement(tmp_path / "calls.sqlite")) as store:
        server = build_server(
            tools=(*tools[:-1], replace(tools[-1], run=interrupted)),
            measurement=store,
        )
        with pytest.raises(asyncio.CancelledError) as caught:
            await server.call_tool(
                "exec_read_tool", {"tid": READ_TID, "args": {"text": "stop"}}
            )
        assert caught.value is cancelled
        store.close()
        [row] = read_history(store.path)
        assert row["outcome"] == "error"
        assert row["error_code"] == "tool_execution_interrupted"


@pytest.mark.parametrize(
    "stage", ["start", "finish"], ids=["start-clock", "finish-clock"]
)
async def test_middleware_clock_failure_preserves_tool_result(
    measured_server: tuple[FastMCP, Measurement],
    monkeypatch: pytest.MonkeyPatch,
    stage: str,
) -> None:
    """A broken observation clock never changes the result of an executed tool."""
    server, _store = measured_server
    ticks = 0

    def clock() -> int:
        nonlocal ticks
        ticks += 1
        if ticks == (1 if stage == "start" else 2):
            raise OSError("clock unavailable")
        return 100

    monkeypatch.setattr("utility_mcp.middleware.perf_counter_ns", clock)
    response = await server.call_tool(
        "exec_read_tool", {"tid": READ_TID, "args": {"text": "ok"}}
    )
    assert not response.is_error
    assert response.structured_content == {"text": "ok"}


async def test_middleware_restores_nested_scope(tmp_path: Path) -> None:
    """Nested calls restore the parent's scope and repeated entry never double-records."""
    with closing(Measurement(tmp_path / "nested.sqlite")) as store:
        store.register_names(("list_tools", "exec_tool"))
        server = FastMCP("nested")
        server.add_middleware(MeasurementMiddleware(store))

        @server.tool(name="list_tools")
        async def outer() -> Object:
            await server.call_tool("exec_tool", {})
            start_call({"query": "outer"})
            start_call({"query": "duplicate"})
            return {"outer": True}

        @server.tool(name="exec_tool")
        async def inner() -> Object:
            start_call({"args": {}, "tid": "inner"}, tid=None)
            await asyncio.sleep(0)
            return {"inner": True}

        response = await server.call_tool("list_tools", {})
        start_call({"query": "outside"})
        store.close()
        rows = read_history(store.path)
        assert response.structured_content == {"outer": True}
        assert [row["tool"] for row in rows] == ["exec_tool", "list_tools"]
        assert all(row["outcome"] == "success" for row in rows)
