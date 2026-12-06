from dataclasses import replace
from pathlib import Path

import pytest
from jsonschema.exceptions import ValidationError

from utility_mcp.registry import (
    READ,
    AccessDeniedError,
    AccessMode,
    Catalog,
    InvalidToolArgumentsError,
    Object,
    RegistryError,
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


def test_read_dispatch_rejects_unclassified_legacy_handler(tool: Tool) -> None:
    with pytest.raises(AccessDeniedError):
        Catalog(None, (tool,)).execute(tool.tid, ARGS, access=AccessMode.READ)


def test_explicit_read_behavior(tool: Tool) -> None:
    reader = replace(tool, behavior=READ)
    catalog = Catalog(None, (reader,))
    assert catalog.execute(tool.tid, ARGS, access=AccessMode.READ) == ARGS
    with pytest.raises(AccessDeniedError):
        catalog.execute(tool.tid, ARGS, access=AccessMode.WRITE)
    assert reader.manifest()["access"] == "read"


def test_invalid_behavior_rejected_at_registration(tool: Tool) -> None:
    with pytest.raises(TypeError, match="Invalid tool behavior"):
        Catalog(None, (replace(tool, behavior="read"),))


def test_aliases_normalize_before_allowlist_duplicate_check(
    tmp_path: Path, tool: Tool
) -> None:
    canonical = replace(tool, tid="canonical", aliases=("old",))
    path = tmp_path / "enabled.json"
    path.write_text('["old"]')
    catalog = Catalog(path, (canonical,))
    assert catalog.execute("canonical", ARGS) == catalog.execute("old", ARGS)
    path.write_text('["old","canonical"]')
    with pytest.raises(RegistryError):
        catalog.active_tids()
