"""Construct explicitly registered provider tools."""

from collections.abc import Callable

from utility_mcp.registry import Object, Tool, ToolBehavior


def entry(  # noqa: PLR0913, PLR0917 - explicit registration contract
    tid: str,
    alias: str,
    behavior: ToolBehavior,
    handler: Callable[..., Object],
    properties: Object,
    required: list[str],
    example: Object,
) -> Tool:
    """Build one independent catalog contract with an explicit input schema."""
    return Tool(
        tid,
        handler.__doc__ or tid,
        ("read-write",),
        {
            "type": "object",
            "properties": properties,
            "required": required,
            "additionalProperties": False,
        },
        example,
        handler,
        behavior,
        (alias,),
    )
