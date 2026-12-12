"""Normalize catalog execution; retain observation for historical benchmarks."""

from time import perf_counter_ns
from typing import TYPE_CHECKING

from mcp.types import CallToolResult

from utility_mcp.mcp_adapter import result
from utility_mcp.measurement import Measurement
from utility_mcp.observation.live_usage import LegacyArchiveRequiredError
from utility_mcp.registry import (
    AccessDeniedError,
    AccessMode,
    Catalog,
    InvalidToolArgumentsError,
    Object,
    RegistryError,
    ToolUnavailableError,
    World,
)
from utility_mcp.tools import RWError, SymbolOperationError

if TYPE_CHECKING:
    from collections.abc import Callable


ERROR_KEY = "error"
TOOL_EXECUTION_FAILED = "tool_execution_failed"
TOOL_EXECUTION_INTERRUPTED = "tool_execution_interrupted"
REGISTRY_UNAVAILABLE = "registry_unavailable"
UNKNOWN_TOOL = "unknown_tool"
INVALID_ARGS = "invalid_args"
TID_KEY = "tid"
ARGS_KEY = "args"


def _invoke(invoke: Callable[[], CallToolResult]) -> CallToolResult:
    """Normalize ordinary tool exceptions before recording the outcome."""
    try:
        return invoke()
    except Exception:  # noqa: BLE001 - arbitrary trusted handlers may fail
        return result({ERROR_KEY: TOOL_EXECUTION_FAILED}, error=True)


def _record_response(
    measurement: Measurement,
    call_id: str,
    response: CallToolResult | None,
    duration_ns: int,
) -> None:
    """Persist the outcome, including interruptions without a response."""
    content = response.structured_content if response is not None else None
    error = response is None or response.is_error
    code = content.get(ERROR_KEY) if error and content else None
    measurement.record_response(
        call_id,
        content,
        duration_ns,
        error=error,
        error_code=(
            TOOL_EXECUTION_INTERRUPTED
            if response is None
            else code
            if isinstance(code, str)
            else None
        ),
    )


def observe_call(
    measurement: Measurement,
    tool: str,
    arguments: Object,
    invoke: Callable[[], CallToolResult],
    *,
    tid: str | None = None,
) -> CallToolResult:
    """Submit observations around the call without waiting for persistence."""
    call_id = measurement.record_call(tool, arguments, tid=tid)
    response = None
    start = perf_counter_ns()
    try:
        response = _invoke(invoke)
        return response
    finally:
        if call_id is not None:
            _record_response(measurement, call_id, response, perf_counter_ns() - start)


def discover(catalog: Catalog, query: str) -> CallToolResult:
    """Discover active catalog tools with normalized application errors."""

    def invoke() -> CallToolResult:
        try:
            return result({"tools": catalog.search(query)})
        except RegistryError:
            return result({ERROR_KEY: REGISTRY_UNAVAILABLE}, error=True)

    return _invoke(invoke)


def dispatch(
    catalog: Catalog,
    tid: str,
    args: Object,
    access: AccessMode | None,
) -> CallToolResult:
    """Run a registered catalog tool by tid. Get its schema from list_tools."""

    def invoke() -> CallToolResult:
        try:
            return result(
                catalog.execute(
                    tid,
                    args,
                    access=access,
                    world=World.CLOSED if access is not None else None,
                )
            )
        except AccessDeniedError:
            return result({ERROR_KEY: "access_denied"}, error=True)
        except (SymbolOperationError, RWError, LegacyArchiveRequiredError) as error:
            return result({ERROR_KEY: str(error)}, error=True)
        except RegistryError:
            return result({ERROR_KEY: REGISTRY_UNAVAILABLE}, error=True)
        except ToolUnavailableError:
            return result({ERROR_KEY: UNKNOWN_TOOL}, error=True)
        except InvalidToolArgumentsError:
            return result({ERROR_KEY: INVALID_ARGS}, error=True)

    return _invoke(invoke)
