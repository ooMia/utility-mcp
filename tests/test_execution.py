from unittest.mock import Mock, call

import pytest
from fastmcp.tools import FunctionTool
from mcp.types import CallToolResult, ToolAnnotations

from utility_mcp import server
from utility_mcp.execution import dispatch, observe_call
from utility_mcp.mcp_adapter import CatalogFunctionTool, catalog_tool, result
from utility_mcp.measurement import Measurement
from utility_mcp.registry import Catalog
from utility_mcp.tools import RWError, SymbolOperationError

pytestmark = pytest.mark.unit


def test_catalog_tool_rejects_wrong_factory_type(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A dependency factory must preserve the adapter's argument filtering."""

    def handler() -> CallToolResult:
        return result({"ok": True})

    annotations = ToolAnnotations()
    base = FunctionTool.from_function(
        handler, annotations=annotations, run_in_thread=False
    )
    assert not isinstance(base, CatalogFunctionTool)
    monkeypatch.setattr(CatalogFunctionTool, "from_function", Mock(return_value=base))
    with pytest.raises(
        TypeError, match="Catalog tool factory must return CatalogFunctionTool"
    ):
        catalog_tool(handler, annotations)


def test_observation_order_and_duration(monkeypatch: pytest.MonkeyPatch) -> None:
    trace = Mock()
    measurement = Mock(spec=Measurement)
    measurement.record_call.return_value = "call-id"
    clock = Mock(side_effect=[100, 125])
    response = result({"ok": True})
    invoke = Mock(return_value=response)
    trace.attach_mock(measurement, "measurement")
    trace.attach_mock(clock, "clock")
    trace.attach_mock(invoke, "invoke")
    monkeypatch.setattr("utility_mcp.execution.perf_counter_ns", clock)

    assert observe_call(measurement, "exec_tool", {}, invoke, tid="fixture") is response
    assert trace.mock_calls == [
        call.measurement.record_call("exec_tool", {}, tid="fixture"),
        call.clock(),
        call.invoke(),
        call.clock(),
        call.measurement.record_response(
            "call-id", {"ok": True}, 25, error=False, error_code=None
        ),
    ]


def test_interrupted_call_records_outcome(monkeypatch: pytest.MonkeyPatch) -> None:
    measurement = Mock(spec=Measurement)
    measurement.record_call.return_value = "call-id"
    monkeypatch.setattr(
        "utility_mcp.execution.perf_counter_ns", Mock(side_effect=[100, 125])
    )
    invoke = Mock(side_effect=KeyboardInterrupt)

    with pytest.raises(KeyboardInterrupt):
        observe_call(measurement, "exec_tool", {}, invoke, tid="fixture")

    measurement.record_response.assert_called_once_with(
        "call-id", None, 25, error=True, error_code="tool_execution_interrupted"
    )


def test_historical_benchmark_imports_preserve_identity() -> None:
    assert server.observe_call is observe_call
    assert server.result is result


@pytest.mark.parametrize(
    ("exception", "expected"),
    [
        pytest.param(RWError("fixture_rw_error"), "fixture_rw_error", id="workspace"),
        pytest.param(
            SymbolOperationError("fixture_symbol_error"),
            "fixture_symbol_error",
            id="symbols",
        ),
        pytest.param(
            SyntaxError("fixture syntax"), "tool_execution_failed", id="syntax"
        ),
    ],
)
def test_dispatch_maps_component_errors(exception: Exception, expected: str) -> None:
    """Dispatch preserves classified component codes and normalizes ordinary failures."""
    catalog = Mock(spec=Catalog)
    catalog.execute.side_effect = exception
    response = dispatch(catalog, "fixture.operation", {}, None)
    assert response.is_error
    assert response.structured_content == {"error": expected}
