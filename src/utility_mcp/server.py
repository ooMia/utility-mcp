"""Expose a fixed MCP tool surface for catalog-backed tools."""

import os
from collections.abc import Callable
from pathlib import Path

from fastmcp import FastMCP
from mcp.types import CallToolResult, ToolAnnotations

from utility_mcp.execution import discover, dispatch, observe_call
from utility_mcp.hmr import DevelopmentCatalog
from utility_mcp.mcp_adapter import catalog_tool, mutable_annotations, result
from utility_mcp.measurement import Measurement, Revision
from utility_mcp.middleware import MeasurementMiddleware, start_call
from utility_mcp.observation.live import LiveMeasurement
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


def _check_development(
    measurement: Measurement | None,
    tools: tuple[Tool, ...],
    settings: tuple[object, ...],
) -> None:
    mode = (
        measurement.instance_mode
        if measurement is not None
        else os.environ.get("UTILITY_MCP_INSTANCE_MODE")
    )
    if mode != "development":
        raise ValueError("HMR requires development mode")
    if tools is not TOOLS or any(x is not None for x in settings):
        raise ValueError("HMR does not accept workspace or custom providers")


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
    hmr: bool = False,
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
        hmr (bool): 개발 인스턴스에서만 신뢰된 달력 소스를 다시 읽는다.

    Returns:
        FastMCP: list_tools, exec_tool, exec_read_tool 및
            exec_write_tool이 등록된 MCP 서버 인스턴스.

    Raises:
        ValueError: 도구 tid 또는 alias가 중복되거나 MCP endpoint와 충돌할 경우.
        SchemaError: 도구의 입력 스키마가 유효하지 않을 경우.
        ValidationError: 도구의 예제 인자가 입력 스키마를 위반할 경우.

    """
    if hmr:
        _check_development(
            measurement, tools, (symbol_root, rw_root, git_root, ast_grep, trail)
        )
    measurement = measurement or LiveMeasurement.from_environment()

    def build(providers: tuple[Tool, ...]) -> Catalog:
        names: dict[str, str] = {}
        candidate = Catalog(
            path,
            (
                *providers,
                measurement.query_tool(),
                statistics_tool(
                    measurement.path, mode=measurement.instance_mode, names=names
                ),
            ),
        )
        names.update(candidate.names)
        return candidate

    live = DevelopmentCatalog(build, measurement) if hmr else None
    catalog = (
        live.active.catalog
        if live
        else build(
            provider_tools(
                tools,
                symbol_root=symbol_root,
                rw_root=rw_root,
                git_root=git_root,
                ast_grep=ast_grep,
                trail=trail,
            )
        )
    )
    _register_measurement_names(measurement, catalog)
    if live:
        measurement.enable_revisions()

    def invoke(
        arguments: Object,
        operation: Callable[[Catalog], CallToolResult],
        tid: str | None = None,
    ) -> CallToolResult:
        if live is None:
            start_call(arguments, tid=tid)
            return operation(catalog)
        current = live.snapshot()
        revision = Revision(
            current.number, current.digest, tid in current.catalog.names
        )
        start_call(arguments, tid=tid, revision=revision)
        response = operation(current.catalog)
        response.meta = {
            "utility-mcp/catalog": {
                "session_id": measurement.session_id,
                "generation": current.number,
                "content_sha256": current.digest,
                "status": current.status,
            }
        }
        return response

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
        return invoke({"query": query}, lambda c: discover(c, query))

    def exec_tool(tid: str, args: Object) -> CallToolResult:
        """Execute a catalog entry using the legacy mixed-access interface."""
        return invoke(
            {"tid": tid, "args": args}, lambda c: dispatch(c, tid, args, None), tid
        )

    def exec_read_tool(tid: str, args: Object) -> CallToolResult:
        """Execute a closed-world read operation."""
        return invoke(
            {"tid": tid, "args": args},
            lambda c: dispatch(c, tid, args, AccessMode.READ),
            tid,
        )

    def exec_write_tool(tid: str, args: Object) -> CallToolResult:
        """Execute a closed-world write operation."""
        return invoke(
            {"tid": tid, "args": args},
            lambda c: dispatch(c, tid, args, AccessMode.WRITE),
            tid,
        )

    server.add_tool(catalog_tool(list_tools, read_only))
    server.add_tool(catalog_tool(exec_read_tool, read_only))
    server.add_tool(
        catalog_tool(exec_write_tool, mutable_annotations(catalog, closed=True))
    )
    server.add_tool(catalog_tool(exec_tool, mutable_annotations(catalog, closed=False)))
    return server


def main() -> None:
    """환경 변수에서 활성화 파일 경로를 읽고 stdio MCP 서버를 실행한다."""
    hmr = os.environ.get("UTILITY_MCP_HMR", "0")
    if hmr not in {"0", "1"} or (
        hmr == "1" and os.environ.get("UTILITY_MCP_INSTANCE_MODE") != "development"
    ):
        raise ValueError("UTILITY_MCP_HMR=1 requires development mode")
    enabled_file = os.environ.get(ENABLED_FILE_ENV)
    symbol_root = os.environ.get(SYMBOL_ROOT_ENV)
    measurement = LiveMeasurement.from_environment()
    try:
        rw_root = os.environ.get("UTILITY_MCP_RW_ROOT")
        build_server(
            Path(enabled_file).absolute() if enabled_file else None,
            hmr=hmr == "1",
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
