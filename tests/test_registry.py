import json
from dataclasses import replace
from pathlib import Path

import pytest
from jsonschema.exceptions import ValidationError

from utility_mcp.registry import (
    READ,
    AccessDeniedError,
    AccessMode,
    Catalog,
    Effect,
    InvalidToolArgumentsError,
    Object,
    RegistryError,
    Tool,
    ToolBehavior,
    ToolUnavailableError,
    World,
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


@pytest.mark.parametrize(
    "content",
    [
        pytest.param(None, id="missing"),
        pytest.param("[", id="malformed-json"),
        pytest.param("{}", id="wrong-shape"),
        pytest.param("[1]", id="non-string-tid"),
        pytest.param(json.dumps([UNKNOWN_TID]), id="unknown-tid"),
        pytest.param(json.dumps([TID, TID]), id="duplicate-tid"),
    ],
)
def test_invalid_registry_fails_closed_and_recovers(
    tmp_path: Path, tool: Tool, content: str | None
) -> None:
    """Both catalog operations must fail closed and reread a repaired allowlist."""
    path = tmp_path / "enabled.json"
    valid = json.dumps([TID])
    path.write_text(valid, encoding="utf-8")
    executions: list[str] = []

    def record_execution(text: str) -> Object:
        executions.append(text)
        return echo(text)

    catalog = Catalog(path, (replace(tool, run=record_execution),))
    assert [entry["tid"] for entry in catalog.search()] == [TID]
    assert catalog.execute(TID, ARGS) == ARGS
    assert executions == ["hello"]

    if content is None:
        path.unlink()
    else:
        path.write_text(content, encoding="utf-8")
    with pytest.raises(RegistryError):
        catalog.search()
    with pytest.raises(RegistryError):
        catalog.execute(TID, ARGS)
    assert executions == ["hello"]

    path.write_text(valid, encoding="utf-8")
    assert [entry["tid"] for entry in catalog.search()] == [TID]
    assert catalog.execute(TID, ARGS) == ARGS
    assert executions == ["hello", "hello"]


@pytest.mark.parametrize(
    ("query", "expected"),
    [
        pytest.param("", ["fixture.base"], id="all"),
        pytest.param("BASE", ["fixture.base"], id="case-insensitive"),
        pytest.param(" sample ", ["fixture.base"], id="label-and-trim"),
        pytest.param("supplied text", ["fixture.base"], id="description"),
        pytest.param("echo", [], id="inactive-match"),
    ],
)
def test_catalog_search_filters_active_tools(
    tool: Tool, tmp_path: Path, query: str, expected: list[str]
) -> None:
    """Search normalizes each query form and filters inactive matches."""
    active = replace(
        tool,
        tid="fixture.base",
        description="Return the supplied text",
        labels=("sample",),
    )
    path = tmp_path / "enabled.json"
    path.write_text('["fixture.base"]', encoding="utf-8")
    catalog = Catalog(path, (active, tool))
    assert [entry["tid"] for entry in catalog.search(query)] == expected


@pytest.mark.parametrize("effect", tuple(Effect))
def test_closed_world_rejects_open_tool(tool: Tool, effect: Effect) -> None:
    """Closed-world authority rejects an external handler before invoking it."""
    invocations: list[str] = []

    def record(text: str) -> Object:
        invocations.append(text)
        return {"text": text}

    external = replace(tool, run=record, behavior=ToolBehavior(effect, World.OPEN))
    catalog = Catalog(None, (external,))
    with pytest.raises(AccessDeniedError):
        catalog.execute(
            external.tid, ARGS, access=external.behavior.access, world=World.CLOSED
        )
    assert invocations == []
    assert catalog.execute(external.tid, ARGS) == ARGS
    assert invocations == ["hello"]
