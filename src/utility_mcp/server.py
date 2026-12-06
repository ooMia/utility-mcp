"""Expose a fixed MCP tool surface for catalog-backed tools."""

import json
import os
from pathlib import Path
from time import perf_counter_ns
from typing import TYPE_CHECKING

from fastmcp import FastMCP
from fastmcp.tools import ToolResult
from fastmcp.tools.function_tool import FunctionTool
from mcp.types import CallToolResult, TextContent, ToolAnnotations

from utility_mcp.measurement import Measurement
from utility_mcp.registry import (
    AccessDeniedError,
    AccessMode,
    Catalog,
    Effect,
    InvalidToolArgumentsError,
    Object,
    RegistryError,
    Tool,
    ToolUnavailableError,
    World,
)
from utility_mcp.tools import TOOLS, RWError, SymbolOperationError, provider_tools

if TYPE_CHECKING:
    from collections.abc import Callable


TEXT_CONTENT_TYPE = "text"
ERROR_KEY = "error"
TOOL_EXECUTION_FAILED = "tool_execution_failed"
TOOL_EXECUTION_INTERRUPTED = "tool_execution_interrupted"
LIST_TOOLS_NAME = "list_tools"
EXEC_TOOL_NAME = "exec_tool"
READ_TOOL_NAME = "exec_read_tool"
WRITE_TOOL_NAME = "exec_write_tool"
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
SYMBOL_ROOT_ENV = "UTILITY_MCP_SYMBOL_ROOT"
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
    finally:
        if call_id is not None:
            _record_response(measurement, call_id, response, perf_counter_ns() - start)
    return response


class CatalogFunctionTool(FunctionTool):
    """Preserve the SDK's handling of extra top-level arguments."""

    async def run(self, arguments: Object) -> ToolResult:
        """Pass declared arguments to the validator and ignore surplus keys."""
        properties = self.parameters["properties"]
        return await super().run(
            {name: value for name, value in arguments.items() if name in properties}
        )


def _catalog_tool(
    handler: Callable[..., CallToolResult], annotations: ToolAnnotations
) -> CatalogFunctionTool:
    """Register the original SDK input schema and keep execution inline."""
    tool = CatalogFunctionTool.from_function(
        handler, annotations=annotations, run_in_thread=False
    )
    tool.parameters.pop("additionalProperties", None)
    tool.parameters["title"] = f"{tool.name}Arguments"
    for name, schema in tool.parameters["properties"].items():
        schema["title"] = name.title()
    return tool


def _register_measurement_names(measurement: Measurement, catalog: Catalog) -> None:
    endpoints = (LIST_TOOLS_NAME, EXEC_TOOL_NAME, READ_TOOL_NAME, WRITE_TOOL_NAME)
    if set(endpoints).intersection(catalog.names):
        raise ValueError("Catalog name conflicts with MCP endpoint")
    measurement.register_names(
        (
            *endpoints,
            *(
                tool.aliases[0] if tool.aliases else tool.tid
                for tool in catalog.tools.values()
            ),
        )
    )
    for tool in catalog.tools.values():
        if tool.aliases:
            for name in (*tool.aliases[1:], tool.tid):
                measurement.register_alias(tool.aliases[0], name)


def _mutable_annotations(catalog: Catalog, *, closed: bool) -> ToolAnnotations:
    behaviors = [
        tool.behavior
        for tool in catalog.tools.values()
        if not closed or tool.behavior.world is World.CLOSED
    ]
    return ToolAnnotations(
        read_only_hint=False,
        destructive_hint=any(
            b.effect in (Effect.MUTATE, Effect.RECONCILE) for b in behaviors
        ),
        idempotent_hint=all(
            b.effect in (Effect.READ, Effect.ENSURE, Effect.RECONCILE)
            for b in behaviors
        ),
        open_world_hint=any(b.world is World.OPEN for b in behaviors),
    )


def _dispatch(  # noqa: PLR0913, PLR0917 - shared endpoint execution context
    catalog: Catalog,
    measurement: Measurement,
    endpoint: str,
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
        except (SymbolOperationError, RWError) as error:
            return result({ERROR_KEY: str(error)}, error=True)
        except RegistryError:
            return result({ERROR_KEY: REGISTRY_UNAVAILABLE}, error=True)
        except ToolUnavailableError:
            return result({ERROR_KEY: UNKNOWN_TOOL}, error=True)
        except InvalidToolArgumentsError:
            return result({ERROR_KEY: INVALID_ARGS}, error=True)

    return observe_call(
        measurement, endpoint, {TID_KEY: tid, ARGS_KEY: args}, invoke, tid=tid
    )


def build_server(  # noqa: PLR0913 - explicit opt-in operator configuration
    path: Path | None = None,
    tools: tuple[Tool, ...] = TOOLS,
    *,
    measurement: Measurement | None = None,
    symbol_root: Path | None = None,
    rw_root: Path | None = None,
    ast_grep: str | None = None,
    trail: str | None = None,
) -> FastMCP:
    """도구 카탈로그를 구성하고 MCP 도구를 등록한다.

    Args:
        path (Path | None): 활성화할 도구 tid 목록의 JSON 파일 경로.
            None이면 모든 등록 도구를 활성화한다.
        tools (tuple[Tool, ...]): 서버에 등록할 도구 목록.
        measurement (Measurement | None): 기본 저장소를 대체할 호출 계측기.
        symbol_root (Path | None): Python 심볼 도구를 활성화할 작업 루트.
        rw_root (Path | None): Independent read/write workspace.
        ast_grep (str | None): Operator-selected ast-grep CLI.
        trail (str | None): Operator-selected Trail CLI.

    Returns:
        FastMCP: list_tools와 exec_tool가 등록된 MCP 서버 인스턴스.

    Raises:
        ValueError: 중복된 도구 tid가 존재할 경우.
        SchemaError: 도구의 입력 스키마가 유효하지 않을 경우.
        ValidationError: 도구의 예제 인자가 입력 스키마를 위반할 경우.

    """
    measurement = measurement or Measurement.from_environment()
    providers = provider_tools(
        tools, symbol_root=symbol_root, rw_root=rw_root, ast_grep=ast_grep, trail=trail
    )
    catalog = Catalog(path, (*providers, measurement.query_tool()))
    _register_measurement_names(measurement, catalog)
    server = FastMCP(SERVER_NAME)
    read_only = ToolAnnotations(
        read_only_hint=True,
        destructive_hint=False,
        idempotent_hint=True,
        open_world_hint=False,
    )

    def list_tools(query: str = DEFAULT_QUERY) -> CallToolResult:
        """Discover active catalog tools by tid, description, or label. Omit query to list all."""

        def invoke() -> CallToolResult:
            try:
                return result({TOOLS_KEY: catalog.search(query)})
            except RegistryError:
                return result({ERROR_KEY: REGISTRY_UNAVAILABLE}, error=True)

        return observe_call(measurement, LIST_TOOLS_NAME, {QUERY_KEY: query}, invoke)

    def exec_tool(tid: str, args: Object) -> CallToolResult:
        """Execute a catalog entry using the legacy mixed-access interface."""
        return _dispatch(catalog, measurement, EXEC_TOOL_NAME, tid, args, None)

    def exec_read_tool(tid: str, args: Object) -> CallToolResult:
        """Execute a closed-world read operation."""
        return _dispatch(
            catalog, measurement, READ_TOOL_NAME, tid, args, AccessMode.READ
        )

    def exec_write_tool(tid: str, args: Object) -> CallToolResult:
        """Execute a closed-world write operation."""
        return _dispatch(
            catalog, measurement, WRITE_TOOL_NAME, tid, args, AccessMode.WRITE
        )

    server.add_tool(_catalog_tool(list_tools, read_only))
    server.add_tool(_catalog_tool(exec_read_tool, read_only))
    server.add_tool(
        _catalog_tool(exec_write_tool, _mutable_annotations(catalog, closed=True))
    )
    server.add_tool(
        _catalog_tool(exec_tool, _mutable_annotations(catalog, closed=False))
    )
    return server


def main() -> None:
    """환경 변수에서 활성화 파일 경로를 읽고 stdio MCP 서버를 실행한다."""
    configured = os.environ.get(ENABLED_FILE_ENV)
    symbol_root = os.environ.get(SYMBOL_ROOT_ENV)
    measurement = Measurement.from_environment()
    try:
        build_server(
            Path(configured).resolve() if configured else None,
            measurement=measurement,
            symbol_root=Path(symbol_root) if symbol_root else None,
            rw_root=Path(os.environ["UTILITY_MCP_RW_ROOT"])
            if os.environ.get("UTILITY_MCP_RW_ROOT")
            else None,
            ast_grep=os.environ.get("UTILITY_MCP_AST_GREP"),
            trail=os.environ.get("UTILITY_MCP_TRAIL"),
        ).run(transport=STDIO_TRANSPORT, show_banner=False)
    finally:
        measurement.close()


if __name__ == "__main__":
    main()
