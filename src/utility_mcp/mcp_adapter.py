"""Adapt catalog-backed endpoints to MCP and FastMCP contracts."""

import json
from typing import TYPE_CHECKING

from fastmcp.tools import ToolResult
from fastmcp.tools.function_tool import FunctionTool
from mcp.types import CallToolResult, TextContent, ToolAnnotations

from utility_mcp.registry import Catalog, Effect, Object, World

if TYPE_CHECKING:
    from collections.abc import Callable


def result(content: Object, *, error: bool = False) -> CallToolResult:
    """도구 실행 결과를 MCP 도구 응답으로 변환한다.

    Args:
        content (Object): JSON으로 직렬화할 응답 데이터.
        error (bool): 도구 호출 실패 여부.

    Returns:
        CallToolResult: JSON 텍스트, 구조화된 데이터 및 오류 여부를 담은 응답.

    Raises:
        TypeError: 응답 데이터가 JSON으로 직렬화할 수 없는 값을 포함한 경우.
        ValueError: 응답 데이터에 순환 참조 또는 비유한 숫자가 포함된 경우.

    """
    return CallToolResult(
        content=[
            TextContent(
                type="text",
                text=json.dumps(content, ensure_ascii=False, allow_nan=False),
            ),
        ],
        structured_content=content,
        is_error=error,
    )


class CatalogFunctionTool(FunctionTool):
    """Preserve the SDK's handling of extra top-level arguments."""

    async def run(self, arguments: Object) -> ToolResult:
        """Pass declared arguments to the validator and ignore surplus keys."""
        properties = self.parameters["properties"]
        return await super().run(
            {name: value for name, value in arguments.items() if name in properties}
        )


def catalog_tool(
    handler: Callable[..., CallToolResult], annotations: ToolAnnotations
) -> CatalogFunctionTool:
    """Register the original SDK input schema and keep execution inline."""
    tool = CatalogFunctionTool.from_function(
        handler, annotations=annotations, run_in_thread=False
    )
    if not isinstance(tool, CatalogFunctionTool):
        raise TypeError("Catalog tool factory must return CatalogFunctionTool")
    tool.parameters.pop("additionalProperties", None)
    tool.parameters["title"] = f"{tool.name}Arguments"
    for name, schema in tool.parameters["properties"].items():
        schema["title"] = name.title()
    return tool


def mutable_annotations(catalog: Catalog, *, closed: bool) -> ToolAnnotations:
    """Aggregate catalog behavior for a mutable MCP endpoint."""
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
