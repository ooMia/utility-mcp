"""통합 테스트의 서버 측 지원 함수와 테스트 전용 MCP subprocess 진입점."""

import sys
from pathlib import Path

from jsonschema.exceptions import ValidationError

from utility_mcp.registry import Tool
from utility_mcp.server import build_server


def echo_handler(text: str) -> dict[str, str]:
    if text == "__raise_key_error__":
        raise KeyError("fixture failure")
    if text == "__raise_validation_error__":
        raise ValidationError("fixture failure")
    if text == "__raise__":
        raise RuntimeError("fixture failure")
    return {"text": text}


def make_tool(tid: str, description: str, labels: tuple[str, ...]) -> Tool:
    return Tool(
        tid=tid,
        description=description,
        labels=labels,
        input_schema={
            "type": "object",
            "properties": {"text": {"type": "string"}},
            "required": ["text"],
            "additionalProperties": False,
        },
        example_args={"text": "hello"},
        run=echo_handler,
    )


if __name__ == "__main__":
    build_server(
        Path(sys.argv[1]),
        (
            make_tool("fixture.base", "Return the supplied text", ("sample",)),
            make_tool("fixture.echo", "Echo fixture", ("echo",)),
        ),
    ).run()
