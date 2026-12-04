"""Stable MCP tool surface; individual utilities are catalog entries."""

import json
import os
from pathlib import Path

from mcp.server.fastmcp import FastMCP
from mcp.types import CallToolResult, TextContent, ToolAnnotations

from utility_mcp.registry import (
    Catalog,
    Object,
    RegistryError,
    Utility,
    ValidationError,
)
from utility_mcp.tools.nth_weekday_of_month import UTILITY

DEFAULT_UTILITIES = (UTILITY,)


def result(content: Object, *, error: bool = False) -> CallToolResult:
    """유틸리티 실행 결과를 MCP 도구 응답으로 변환한다.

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
            TextContent(type="text", text=json.dumps(content, ensure_ascii=False)),
        ],
        structuredContent=content,
        isError=error,
    )


def build_server(
    path: Path | None = None,
    utilities: tuple[Utility, ...] = DEFAULT_UTILITIES,
) -> FastMCP:
    """유틸리티 카탈로그를 구성하고 읽기 전용 MCP 도구를 등록한다.

    Args:
        path (Path | None): 활성화할 유틸리티 tid 목록의 JSON 파일 경로.
            None이면 모든 등록 유틸리티를 활성화한다.
        utilities (tuple[Utility, ...]): 서버에 등록할 유틸리티 목록.

    Returns:
        FastMCP: list_utilities와 exec_utility가 등록된 MCP 서버 인스턴스.

    Raises:
        ValueError: 중복된 유틸리티 tid가 존재할 경우.
        SchemaError: 유틸리티의 입력 스키마가 유효하지 않을 경우.
        ValidationError: 유틸리티의 예제 인자가 입력 스키마를 위반할 경우.

    """
    catalog = Catalog(path, utilities)
    server = FastMCP("utility-mcp")
    read_only = ToolAnnotations(
        readOnlyHint=True,
        destructiveHint=False,
        idempotentHint=True,
        openWorldHint=False,
    )

    @server.tool(annotations=read_only)
    def list_utilities(query: str = "") -> CallToolResult:
        """Discover active utilities by tid, description, or label. Omit query to list all."""
        try:
            return result({"utilities": catalog.search(query)})
        except RegistryError:
            return result({"error": "registry_unavailable"}, error=True)

    @server.tool(annotations=read_only)
    def exec_utility(tid: str, args: Object) -> CallToolResult:
        """Run a registered read-only utility by tid. Get its argument schema from list_utilities."""
        try:
            return result(catalog.execute(tid, args))
        except RegistryError:
            return result({"error": "registry_unavailable"}, error=True)
        except KeyError:
            return result({"error": "unknown_utility"}, error=True)
        except ValidationError:
            return result({"error": "invalid_args"}, error=True)

    return server


def main() -> None:
    """환경 변수에서 활성화 파일 경로를 읽고 stdio MCP 서버를 실행한다."""
    configured = os.environ.get("UTILITY_MCP_ENABLED_FILE")
    build_server(Path(configured).resolve() if configured else None).run(
        transport="stdio",
    )


if __name__ == "__main__":
    main()
