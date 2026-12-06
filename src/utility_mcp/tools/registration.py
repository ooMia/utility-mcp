"""Construct explicitly registered provider tools."""

from utility_mcp.registry import Object, Tool


def entry(
    tid: str, handler: object, properties: Object, required: list[str], example: Object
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
    )
