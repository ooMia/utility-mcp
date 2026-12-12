"""Expose a fixed MCP tool surface for catalog-backed tools."""

import os
from pathlib import Path

from fastmcp import FastMCP
from mcp.types import CallToolResult, ToolAnnotations

from utility_mcp.execution import discover, dispatch, observe_call
from utility_mcp.mcp_adapter import catalog_tool, mutable_annotations, result
from utility_mcp.measurement import Measurement
from utility_mcp.middleware import MeasurementMiddleware, start_call
from utility_mcp.observation.live_usage import statistics_tool
from utility_mcp.registry import AccessMode, Catalog, Object, Tool
from utility_mcp.tools import TOOLS, provider_tools

# Preserve the historical benchmark imports.
__all__ = ["build_server", "main", "observe_call", "result"]

LIST_TOOLS_NAME = "list_tools"
EXEC_TOOL_NAME = "exec_tool"
READ_TOOL_NAME = "exec_read_tool"
WRITE_TOOL_NAME = "exec_write_tool"
ENABLED_FILE_ENV = "UTILITY_MCP_ENABLED_FILE"
SYMBOL_ROOT_ENV = "UTILITY_MCP_SYMBOL_ROOT"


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


def build_server(  # noqa: PLR0913 - explicit opt-in operator configuration
    path: Path | None = None,
    tools: tuple[Tool, ...] = TOOLS,
    *,
    measurement: Measurement | None = None,
    symbol_root: Path | None = None,
    rw_root: Path | None = None,
    git_root: Path | None = None,
    ast_grep: str | None = None,
    trail: str | None = None,
) -> FastMCP:
    """도구 카탈로그를 구성하고 MCP 도구를 등록한다.

    Args:
        path (Path | None): 활성화할 도구 tid 목록의 JSON 파일 경로.
            None이면 모든 등록 도구를 활성화한다.
        tools (tuple[Tool, ...]): 기본 카탈로그에 등록할 도구 목록.
        measurement (Measurement | None): 기본 저장소를 대체할 호출 계측기.
        symbol_root (Path | None): Python 심볼 도구를 활성화할 작업 루트.
        git_root (Path | None): Operator-authorized Git checkout.
        rw_root (Path | None): 독립적인 읽기·쓰기 도구의 작업 루트.
        ast_grep (str | None): 운영자가 지정한 ast-grep CLI.
        trail (str | None): 운영자가 지정한 Trail CLI.

    Returns:
        FastMCP: list_tools, exec_tool, exec_read_tool 및
            exec_write_tool이 등록된 MCP 서버 인스턴스.

    Raises:
        ValueError: 도구 tid 또는 alias가 중복되거나 MCP endpoint와 충돌할 경우.
        SchemaError: 도구의 입력 스키마가 유효하지 않을 경우.
        ValidationError: 도구의 예제 인자가 입력 스키마를 위반할 경우.

    """
    measurement = measurement or Measurement.from_environment()
    providers = provider_tools(
        tools,
        symbol_root=symbol_root,
        rw_root=rw_root,
        git_root=git_root,
        ast_grep=ast_grep,
        trail=trail,
    )
    names: dict[str, str] = {}
    catalog = Catalog(
        path,
        (
            *providers,
            measurement.query_tool(),
            statistics_tool(
                measurement.path, mode=measurement.instance_mode, names=names
            ),
        ),
    )
    names.update(catalog.names)
    _register_measurement_names(measurement, catalog)
    server = FastMCP("utility-mcp")
    server.add_middleware(MeasurementMiddleware(measurement))
    read_only = ToolAnnotations(
        read_only_hint=True,
        destructive_hint=False,
        idempotent_hint=True,
        open_world_hint=False,
    )

    def list_tools(query: str = "") -> CallToolResult:
        """Discover active catalog tools by tid, description, or label. Omit query to list all."""
        start_call({"query": query})
        return discover(catalog, query)

    def exec_tool(tid: str, args: Object) -> CallToolResult:
        """Execute a catalog entry using the legacy mixed-access interface."""
        start_call({"tid": tid, "args": args}, tid=tid)
        return dispatch(catalog, tid, args, None)

    def exec_read_tool(tid: str, args: Object) -> CallToolResult:
        """Execute a closed-world read operation."""
        start_call({"tid": tid, "args": args}, tid=tid)
        return dispatch(catalog, tid, args, AccessMode.READ)

    def exec_write_tool(tid: str, args: Object) -> CallToolResult:
        """Execute a closed-world write operation."""
        start_call({"tid": tid, "args": args}, tid=tid)
        return dispatch(catalog, tid, args, AccessMode.WRITE)

    server.add_tool(catalog_tool(list_tools, read_only))
    server.add_tool(catalog_tool(exec_read_tool, read_only))
    server.add_tool(
        catalog_tool(exec_write_tool, mutable_annotations(catalog, closed=True))
    )
    server.add_tool(catalog_tool(exec_tool, mutable_annotations(catalog, closed=False)))
    return server


def main() -> None:
    """환경 변수에서 활성화 파일 경로를 읽고 stdio MCP 서버를 실행한다."""
    enabled_file = os.environ.get(ENABLED_FILE_ENV)
    symbol_root = os.environ.get(SYMBOL_ROOT_ENV)
    measurement = Measurement.from_environment()
    try:
        rw_root = os.environ.get("UTILITY_MCP_RW_ROOT")
        build_server(
            Path(enabled_file).resolve() if enabled_file else None,
            measurement=measurement,
            symbol_root=Path(symbol_root) if symbol_root else None,
            rw_root=Path(rw_root) if rw_root else None,
            git_root=Path(os.environ["UTILITY_MCP_GIT_ROOT"])
            if os.environ.get("UTILITY_MCP_GIT_ROOT")
            else None,
            ast_grep=os.environ.get("UTILITY_MCP_AST_GREP"),
            trail=os.environ.get("UTILITY_MCP_TRAIL"),
        ).run(transport="stdio", show_banner=False)
    finally:
        measurement.close()


if __name__ == "__main__":
    main()
