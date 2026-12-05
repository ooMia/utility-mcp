"""Expose a fixed MCP tool surface for catalog-backed tools."""

import json
import logging
import os
import sqlite3
from pathlib import Path
from time import perf_counter_ns
from typing import TYPE_CHECKING

from mcp.server.mcpserver import MCPServer
from mcp.types import CallToolResult, TextContent, ToolAnnotations

from utility_mcp.measurement import Measurement, MeasurementError
from utility_mcp.registry import (
    Catalog,
    InvalidToolArgumentsError,
    Object,
    RegistryError,
    Tool,
    ToolUnavailableError,
)
from utility_mcp.tools import TOOLS

if TYPE_CHECKING:
    from collections.abc import Callable


LOGGER = logging.getLogger(__name__)

TEXT_CONTENT_TYPE = "text"
MEASUREMENT_FAILURE_LOG = "Measurement recording failed: %s"
ERROR_KEY = "error"
PHASE_KEY = "phase"
MEASUREMENT_UNAVAILABLE = "measurement_unavailable"
TOOL_EXECUTION_FAILED = "tool_execution_failed"
TOOL_EXECUTION_INTERRUPTED = "tool_execution_interrupted"
REQUEST_PHASE = "request"
RESPONSE_PHASE = "response"
LIST_TOOLS_NAME = "list_tools"
EXEC_TOOL_NAME = "exec_tool"
SERVER_NAME = "utility-mcp"
DEFAULT_QUERY = ""
TOOLS_KEY = "tools"
QUERY_KEY = "query"
REGISTRY_UNAVAILABLE = "registry_unavailable"
UNKNOWN_TOOL = "unknown_tool"
INVALID_ARGS = "invalid_args"
TID_KEY = "tid"
ARGS_KEY = "args"
ENABLED_FILE_ENV = "UTILITY_MCP_ENABLED_FILE"
STDIO_TRANSPORT = "stdio"


def result(content: Object, *, error: bool = False) -> CallToolResult:
    """도구 실행 결과를 MCP 도구 응답으로 변환한다.

    Args:
        content (Object): JSON으로 직렬화할 응답 데이터.
        error (bool): 도구 호출 실패 여부.

    Returns:
        CallToolResult: JSON 텍스트, 구조화된 데이터 및 오류 여부를 담은 응답.

    Raises:
        TypeError: 응답 데이터가 JSON으로 직렬화할 수 없는 값을 포함한 경우.
        ValueError: 응답 데이터에 순환 참조가 포함된 경우.

    """
    return CallToolResult(
        content=[
            TextContent(
                type=TEXT_CONTENT_TYPE, text=json.dumps(content, ensure_ascii=False)
            ),
        ],
        structured_content=content,
        is_error=error,
    )


def _measurement_failure(phase: str) -> CallToolResult:
    """Return an explicit error rather than silently lose an observation."""
    LOGGER.error(MEASUREMENT_FAILURE_LOG, phase)
    return result({ERROR_KEY: MEASUREMENT_UNAVAILABLE, PHASE_KEY: phase}, error=True)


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
    """Commit a request before invoking the tool and its outcome before returning."""
    try:
        call_id = measurement.record_call(tool, arguments, tid=tid)
    except OSError, sqlite3.Error, MeasurementError:
        return _measurement_failure(REQUEST_PHASE)

    response = None
    recording_failure = None
    start = perf_counter_ns()
    try:
        response = _invoke(invoke)
    finally:
        duration_ns = perf_counter_ns() - start
        try:
            _record_response(measurement, call_id, response, duration_ns)
        except OSError, sqlite3.Error, MeasurementError:
            recording_failure = _measurement_failure(RESPONSE_PHASE)
    if recording_failure is not None:
        return recording_failure
    return response


def build_server(
    path: Path | None = None,
    tools: tuple[Tool, ...] = TOOLS,
    *,
    measurement: Measurement | None = None,
) -> MCPServer:
    """도구 카탈로그를 구성하고 읽기 전용 MCP 도구를 등록한다.

    Args:
        path (Path | None): 활성화할 도구 tid 목록의 JSON 파일 경로.
            None이면 모든 등록 도구를 활성화한다.
        tools (tuple[Tool, ...]): 서버에 등록할 도구 목록.
        measurement (Measurement | None): 기본 저장소를 대체할 호출 계측기.

    Returns:
        MCPServer: list_tools와 exec_tool가 등록된 MCP 서버 인스턴스.

    Raises:
        ValueError: 중복된 도구 tid가 존재할 경우.
        SchemaError: 도구의 입력 스키마가 유효하지 않을 경우.
        ValidationError: 도구의 예제 인자가 입력 스키마를 위반할 경우.

    """
    measurement = measurement or Measurement.from_environment()
    catalog = Catalog(path, (*tools, measurement.query_tool()))
    measurement.register_names((LIST_TOOLS_NAME, EXEC_TOOL_NAME, *catalog.tools))
    server = MCPServer(SERVER_NAME)
    read_only = ToolAnnotations(
        read_only_hint=True,
        destructive_hint=False,
        idempotent_hint=True,
        open_world_hint=False,
    )

    @server.tool(annotations=read_only)
    def list_tools(query: str = DEFAULT_QUERY) -> CallToolResult:
        """Discover active catalog tools by tid, description, or label. Omit query to list all."""

        def invoke() -> CallToolResult:
            try:
                return result({TOOLS_KEY: catalog.search(query)})
            except RegistryError:
                return result({ERROR_KEY: REGISTRY_UNAVAILABLE}, error=True)

        return observe_call(measurement, LIST_TOOLS_NAME, {QUERY_KEY: query}, invoke)

    @server.tool(annotations=read_only)
    def exec_tool(tid: str, args: Object) -> CallToolResult:
        """Run a registered read-only catalog tool by tid. Get its schema from list_tools."""

        def invoke() -> CallToolResult:
            try:
                return result(catalog.execute(tid, args))
            except RegistryError:
                return result({ERROR_KEY: REGISTRY_UNAVAILABLE}, error=True)
            except ToolUnavailableError:
                return result({ERROR_KEY: UNKNOWN_TOOL}, error=True)
            except InvalidToolArgumentsError:
                return result({ERROR_KEY: INVALID_ARGS}, error=True)

        return observe_call(
            measurement, EXEC_TOOL_NAME, {TID_KEY: tid, ARGS_KEY: args}, invoke, tid=tid
        )

    return server


def main() -> None:
    """환경 변수에서 활성화 파일 경로를 읽고 stdio MCP 서버를 실행한다."""
    configured = os.environ.get(ENABLED_FILE_ENV)
    build_server(Path(configured).resolve() if configured else None).run(
        transport=STDIO_TRANSPORT,
    )


if __name__ == "__main__":
    main()
