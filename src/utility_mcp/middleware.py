"""Observe validated application calls without changing FastMCP dispatch."""

import logging
from contextvars import ContextVar
from dataclasses import dataclass
from time import perf_counter_ns

from fastmcp.server.middleware import CallNext, Middleware, MiddlewareContext
from fastmcp.tools import ToolResult
from mcp.types import CallToolRequestParams

from utility_mcp.measurement import Measurement, Revision
from utility_mcp.registry import Object

LOGGER = logging.getLogger(__name__)
ENDPOINTS = frozenset({"list_tools", "exec_tool", "exec_read_tool", "exec_write_tool"})


@dataclass
class _Observation:
    measurement: Measurement
    endpoint: str
    entered: bool = False
    active: bool = True
    call_id: str | None = None
    started_ns: int | None = None

    def start(
        self, arguments: Object, *, tid: str | None, revision: Revision | None = None
    ) -> None:
        if self.entered or not self.active:
            return
        self.entered = True
        try:
            if revision is None:
                self.call_id = self.measurement.record_call(
                    self.endpoint, arguments, tid=tid
                )
            else:
                self.call_id = self.measurement.record_call(
                    self.endpoint, arguments, tid=tid, revision=revision
                )
            self.started_ns = perf_counter_ns()
        except Exception:
            LOGGER.warning("Measurement request submission failed", exc_info=True)

    def finish(
        self, response: ToolResult | None, failure: BaseException | None
    ) -> None:
        self.active = False
        if self.call_id is None or self.started_ns is None:
            return
        try:
            content = response.structured_content if response is not None else None
            error = response is None or response.is_error
            code = content.get("error") if error and isinstance(content, dict) else None
            if response is None:
                code = (
                    "tool_execution_failed"
                    if isinstance(failure, Exception)
                    else "tool_execution_interrupted"
                )
            self.measurement.record_response(
                self.call_id,
                content,
                perf_counter_ns() - self.started_ns,
                error=error,
                error_code=code if isinstance(code, str) else None,
            )
        except Exception:
            LOGGER.warning("Measurement response submission failed", exc_info=True)


_CURRENT: ContextVar[_Observation | None] = ContextVar(
    "utility_mcp_observation", default=None
)


def start_call(
    arguments: Object, *, tid: str | None = None, revision: Revision | None = None
) -> None:
    """Mark validated handler entry using its normalized application envelope."""
    observation = _CURRENT.get()
    if observation is not None:
        observation.start(arguments, tid=tid, revision=revision)


class MeasurementMiddleware(Middleware):
    """Own one observation scope per supported tools/call request."""

    def __init__(self, measurement: Measurement) -> None:
        self.measurement = measurement

    async def on_call_tool(
        self,
        context: MiddlewareContext[CallToolRequestParams],
        call_next: CallNext[CallToolRequestParams, ToolResult],
    ) -> ToolResult:
        """Observe results while preserving validation and exception propagation."""
        observation = (
            _Observation(self.measurement, context.message.name)
            if context.message.name in ENDPOINTS
            else None
        )
        token = _CURRENT.set(observation)
        response = None
        failure = None
        try:
            response = await call_next(context)
        except BaseException as error:
            failure = error
            raise
        else:
            return response
        finally:
            try:
                if observation is not None:
                    observation.finish(response, failure)
            finally:
                _CURRENT.reset(token)
