from pathlib import Path

import pytest
from jsonschema.exceptions import ValidationError

from utility_mcp.registry import (
    Catalog,
    InvalidToolArgumentsError,
    Object,
    Tool,
    ToolUnavailableError,
)

pytestmark = pytest.mark.unit
TID = "fixture.echo"
UNKNOWN_TID = "fixture.unknown"
ARGS = {"text": "hello"}
SCHEMA = {
    "type": "object",
    "properties": {"text": {"type": "string"}},
    "required": ["text"],
    "additionalProperties": False,
}


def echo(text: str) -> Object:
    return {"text": text}


@pytest.fixture
def tool() -> Tool:
    return Tool(TID, "Echo", ("fixture",), SCHEMA, ARGS, echo)


def test_unknown_tool(tool: Tool) -> None:
    with pytest.raises(ToolUnavailableError):
        Catalog(None, (tool,)).execute(UNKNOWN_TID, ARGS)


def test_inactive_tool(tool: Tool, tmp_path: Path) -> None:
    path = tmp_path / "enabled.json"
    path.write_text("[]", encoding="utf-8")
    with pytest.raises(ToolUnavailableError):
        Catalog(path, (tool,)).execute(TID, ARGS)


def test_invalid_arguments_preserve_cause(tool: Tool) -> None:
    with pytest.raises(InvalidToolArgumentsError) as caught:
        Catalog(None, (tool,)).execute(TID, {"text": 42})
    assert isinstance(caught.value.__cause__, ValidationError)


@pytest.mark.parametrize("exception_type", [KeyError, ValidationError])
def test_handler_exception_is_preserved(
    exception_type: type[Exception],
) -> None:
    error = exception_type("handler failure")

    def fail(**_args: Object) -> Object:
        raise error

    tool = Tool(TID, "Echo", ("fixture",), SCHEMA, ARGS, fail)
    with pytest.raises(exception_type) as caught:
        Catalog(None, (tool,)).execute(TID, ARGS)
    assert caught.value is error


def test_valid_arguments(tool: Tool) -> None:
    assert Catalog(None, (tool,)).execute(TID, ARGS) == ARGS
