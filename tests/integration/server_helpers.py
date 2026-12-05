"""통합 테스트의 서버 측 지원 함수와 테스트 전용 MCP subprocess 진입점."""

import sys
from copy import deepcopy
from pathlib import Path

from jsonschema.exceptions import ValidationError

from utility_mcp.registry import Tool
from utility_mcp.server import build_server

RAISE_SENTINEL = "__raise__"
RAISE_KEY_ERROR_SENTINEL = "__raise_key_error__"
RAISE_VALIDATION_ERROR_SENTINEL = "__raise_validation_error__"
FIXTURE_FAILURE_MESSAGE = "fixture failure"
TEXT_KEY = "text"
BASE_TID = "fixture.base"
BASE_DESCRIPTION = "Return the supplied text"
SAMPLE_LABEL = "sample"
ECHO_TID = "fixture.echo"
ECHO_DESCRIPTION = "Echo fixture"
ECHO_LABEL = "echo"

TOOL_INPUT_SCHEMA = {
    "type": "object",
    "properties": {"text": {"type": "string"}},
    "required": ["text"],
    "additionalProperties": False,
}
TOOL_EXAMPLE_ARGS = {"text": "hello"}


def echo_handler(text: str) -> dict[str, str]:
    if text == RAISE_SENTINEL:
        raise RuntimeError(FIXTURE_FAILURE_MESSAGE)
    if text == RAISE_KEY_ERROR_SENTINEL:
        raise KeyError(FIXTURE_FAILURE_MESSAGE)
    if text == RAISE_VALIDATION_ERROR_SENTINEL:
        raise ValidationError(FIXTURE_FAILURE_MESSAGE)
    return {TEXT_KEY: text}


def make_tool(
    tid: str,
    description: str,
    labels: tuple[str, ...],
) -> Tool:
    return Tool(
        tid=tid,
        description=description,
        labels=labels,
        input_schema=deepcopy(TOOL_INPUT_SCHEMA),
        example_args=TOOL_EXAMPLE_ARGS.copy(),
        run=echo_handler,
    )


if __name__ == "__main__":
    registry, *names = sys.argv[1:]
    build_server(
        Path(registry),
        (
            make_tool(
                names[0] if names else BASE_TID,
                BASE_DESCRIPTION,
                (SAMPLE_LABEL,),
            ),
            make_tool(
                ECHO_TID,
                ECHO_DESCRIPTION,
                (ECHO_LABEL,),
            ),
        ),
    ).run()
