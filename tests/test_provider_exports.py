from dataclasses import replace
from pathlib import Path
from types import MethodType, SimpleNamespace
from unittest.mock import Mock

import pytest
from jsonschema.validators import Draft202012Validator

from utility_mcp.mcp_adapter import mutable_annotations
from utility_mcp.registry import (
    AccessMode,
    Catalog,
    Effect,
    Tool,
    ToolBehavior,
    World,
)
from utility_mcp.server import _register_measurement_names
from utility_mcp.tools import provider_tools
from utility_mcp.tools.independent_rw import AstGrepCLI, NativeFiles, TrailGraph
from utility_mcp.tools.python_symbols import PythonSymbols
from utility_mcp.tools.sg_python import SgPython

pytestmark = pytest.mark.unit


@pytest.fixture(autouse=True)
def isolated_provider_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("UTILITY_MCP_SG_PY", raising=False)


@pytest.fixture
def neutral_tool() -> Tool:
    return Tool("fixture.operation", "Fixture", (), {"type": "object"}, {}, dict)


def _bound_method(tool: Tool) -> MethodType:
    """Provider handlers must be bound methods, not arbitrary callables."""
    handler = tool.run
    assert isinstance(handler, MethodType)
    return handler


def test_provider_catalog_respects_default_and_explicit_empty_base() -> None:
    """The public factory includes its base bundle unless explicitly replaced."""
    assert [tool.tid for tool in provider_tools()] == [
        "calendar.compute.nth_weekday_of_month"
    ]
    assert provider_tools(tools=()) == ()


def test_native_tool_access_classification(tmp_path: Path) -> None:
    """Native writers carry write authority and readers publish their canonical names."""
    tools = provider_tools(tools=(), rw_root=tmp_path)
    assert [(tool.tid, tool.aliases, tool.behavior.access) for tool in tools] == [
        ("fs.read.native.discover", ("native_discover",), AccessMode.READ),
        ("fs.read.native.lines", ("native_read_lines",), AccessMode.READ),
        ("fs.read.native.literal_search", ("native_literal_search",), AccessMode.READ),
        (
            "fs.read.native.verify_structure",
            ("native_verify_structure",),
            AccessMode.READ,
        ),
        ("fs.write.native.replace_lines", ("native_replace_lines",), AccessMode.WRITE),
    ]
    assert all(
        tool.labels == ("read-write",) and tool.behavior.world is World.CLOSED
        for tool in tools
    )

    assert tuple(_bound_method(tool).__func__ for tool in tools) == (
        NativeFiles.discover,
        NativeFiles.read_lines,
        NativeFiles.literal_search,
        NativeFiles.verify_structure,
        NativeFiles.replace_lines,
    )
    assert len({id(_bound_method(tool).__self__) for tool in tools}) == 1
    requests = {
        "native_verify_structure": next(
            t.example_args for t in tools if t.tid == "fs.read.native.verify_structure"
        ),
        "native_discover": {},
        "native_read_lines": {"path": "sample.py", "start": 2, "end": 2},
        "native_literal_search": {"path": "sample.py", "text": "return"},
        "native_replace_lines": {
            "read_ref": "observed-reference",
            "replacement": "    return x + 2",
        },
    }
    for tool in tools:
        Draft202012Validator.check_schema(tool.input_schema)
        Draft202012Validator(tool.input_schema).validate(requests[tool.aliases[0]])


def test_symbol_catalog_publishes_canonical_operations(tmp_path: Path) -> None:
    """The symbol factory publishes usable canonical names, aliases and authority."""
    tools = provider_tools(tools=(), symbol_root=tmp_path)
    assert [(tool.tid, tool.aliases, tool.behavior.access) for tool in tools] == [
        ("fs.read.symbols.search", ("search",), AccessMode.READ),
        ("fs.read.symbols.inspect", ("inspect",), AccessMode.READ),
        ("fs.write.symbols.edit", ("edit",), AccessMode.WRITE),
        ("fs.read.symbols.inspect_change", ("inspect_change",), AccessMode.READ),
    ]
    assert all(
        tool.labels == ("python", "symbols") and tool.behavior.world is World.CLOSED
        for tool in tools
    )

    assert tuple(_bound_method(tool).__func__ for tool in tools) == (
        PythonSymbols.search,
        PythonSymbols.inspect,
        PythonSymbols.edit,
        PythonSymbols.inspect_change,
    )
    assert len({id(_bound_method(tool).__self__) for tool in tools}) == 1
    requests = {
        "search": [{"path": "sample.py", "name": "target"}],
        "inspect": [{"path": "sample.py"}, {"symbol_id": "observed-symbol"}],
        "edit": [
            {
                "edit_ref": "observed-reference",
                "replacement": "def target(): pass",
                "request_id": "edit-one",
            }
        ],
        "inspect_change": [{"receipt_id": "committed-receipt"}],
    }
    for tool in tools:
        Draft202012Validator.check_schema(tool.input_schema)
        validator = Draft202012Validator(tool.input_schema)
        for arguments in requests[tool.aliases[0]]:
            validator.validate(arguments)


def test_optional_provider_access_classification(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Optional registrations preserve canonical aliases and writer authority without running engines."""
    executable = tmp_path / "engine"
    executable.write_bytes(b"")
    monkeypatch.setenv("UTILITY_MCP_SG_PY", "1")
    monkeypatch.setattr(
        "utility_mcp.tools.sg_python.import_module",
        lambda _: SimpleNamespace(SgRoot=object),
    )
    tools = provider_tools(
        tools=(), rw_root=tmp_path, ast_grep=str(executable), trail=str(executable)
    )
    optional = [tool for tool in tools if ".native." not in tool.tid]
    assert [(tool.tid, tool.aliases, tool.behavior.effect) for tool in optional] == [
        ("fs.read.ast_grep.outline", ("sg_outline",), Effect.READ),
        ("fs.read.ast_grep.query", ("sg_query",), Effect.READ),
        ("fs.read.ast_grep.scan", ("sg_scan",), Effect.READ),
        ("fs.write.ast_grep.replace_node", ("sg_replace_node",), Effect.MUTATE),
        ("fs.write.ast_grep.apply_candidate", ("sg_apply_candidate",), Effect.MUTATE),
        ("fs.index.trail.build_scope", ("trail_build_scope",), Effect.MUTATE),
        ("fs.read.trail.related", ("trail_related",), Effect.READ),
        ("fs.read.trail.inspect_span", ("trail_inspect_span",), Effect.READ),
        ("fs.write.trail.replace_span", ("trail_replace_span",), Effect.MUTATE),
        ("fs.read.sgpy.query", ("sgpy_query",), Effect.READ),
        ("fs.read.sgpy.inspect_node", ("sgpy_inspect_node",), Effect.READ),
        ("fs.write.sgpy.replace_nodes", ("sgpy_replace_nodes",), Effect.MUTATE),
    ]
    assert all(
        tool.labels == ("read-write",) and tool.behavior.world is World.CLOSED
        for tool in optional
    )

    assert tuple(_bound_method(tool).__func__ for tool in optional) == (
        AstGrepCLI.outline,
        AstGrepCLI.query,
        AstGrepCLI.scan,
        AstGrepCLI.replace_node,
        AstGrepCLI.apply_candidate,
        TrailGraph.build,
        TrailGraph.related,
        TrailGraph.inspect,
        TrailGraph.replace_span,
        SgPython.query,
        SgPython.inspect_node,
        SgPython.replace_nodes,
    )
    for group in (optional[:5], optional[5:9], optional[9:]):
        assert len({id(_bound_method(tool).__self__) for tool in group}) == 1
    for tool in optional:
        Draft202012Validator.check_schema(tool.input_schema)
        Draft202012Validator(tool.input_schema).validate(tool.example_args)


@pytest.mark.parametrize("alias", [False, True])
def test_reserved_measurement_name(neutral_tool: Tool, *, alias: bool) -> None:
    """An endpoint name colliding with a tool ID or alias blocks registration."""
    tool = (
        replace(neutral_tool, aliases=("exec_read_tool",))
        if alias
        else replace(neutral_tool, tid="exec_read_tool")
    )
    measurement = Mock()
    with pytest.raises(ValueError, match="conflicts"):
        _register_measurement_names(measurement, Catalog(None, (tool,)))
    measurement.register_names.assert_not_called()


@pytest.mark.parametrize("world", tuple(World))
@pytest.mark.parametrize(
    ("effect", "destructive", "idempotent"),
    [
        (Effect.READ, False, True),
        (Effect.APPEND, False, False),
        (Effect.ENSURE, False, True),
        (Effect.MUTATE, True, False),
        (Effect.RECONCILE, True, True),
    ],
)
def test_closed_endpoint_and_mixed_annotations(
    neutral_tool: Tool,
    effect: Effect,
    world: World,
    *,
    destructive: bool,
    idempotent: bool,
) -> None:
    """Endpoint hints reflect the registered effect and the permitted world."""
    tool = replace(neutral_tool, behavior=ToolBehavior(effect, world))
    catalog = Catalog(None, (tool,))
    external = world is World.OPEN

    hints = mutable_annotations(catalog, closed=False)
    assert hints.read_only_hint is False
    assert hints.destructive_hint is destructive
    assert hints.idempotent_hint is idempotent
    assert hints.open_world_hint is external

    closed = mutable_annotations(catalog, closed=True)
    assert closed.read_only_hint is False
    assert closed.destructive_hint == (destructive and not external)
    assert closed.idempotent_hint == (idempotent or external)
    assert closed.open_world_hint is False


def test_mixed_catalog_annotation_aggregation(neutral_tool: Tool) -> None:
    """Only the mixed endpoint includes open-world effects in its aggregate hints."""
    closed_tool = replace(
        neutral_tool, behavior=ToolBehavior(Effect.ENSURE, World.CLOSED)
    )
    open_tool = replace(
        neutral_tool,
        tid="fixture.open",
        aliases=(),
        behavior=ToolBehavior(Effect.MUTATE, World.OPEN),
    )
    catalog = Catalog(None, (closed_tool, open_tool))

    closed = mutable_annotations(catalog, closed=True)
    assert closed.destructive_hint is False
    assert closed.idempotent_hint is True
    assert closed.open_world_hint is False

    mixed = mutable_annotations(catalog, closed=False)
    assert mixed.destructive_hint is True
    assert mixed.idempotent_hint is False
    assert mixed.open_world_hint is True


@pytest.mark.parametrize(
    ("flag", "with_root"),
    [(None, True), ("0", True), ("true", True), ("1", False)],
)
def test_sgpy_disabled_does_not_import_binding(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    flag: str | None,
    *,
    with_root: bool,
) -> None:
    """Disabled registration must not load the native dependency."""
    if flag is None:
        monkeypatch.delenv("UTILITY_MCP_SG_PY", raising=False)
    else:
        monkeypatch.setenv("UTILITY_MCP_SG_PY", flag)

    def unexpected_import(name: str) -> object:
        pytest.fail(f"Disabled provider attempted to import {name}")

    monkeypatch.setattr("utility_mcp.tools.sg_python.import_module", unexpected_import)
    tools = provider_tools(tools=(), rw_root=tmp_path if with_root else None)
    assert not any(".sgpy." in tool.tid for tool in tools)


def test_sgpy_enabled_missing_binding_fails_visibly(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """An explicitly requested provider cannot silently disappear."""
    monkeypatch.setenv("UTILITY_MCP_SG_PY", "1")

    def missing_binding(name: str) -> object:
        raise ModuleNotFoundError(name=name)

    monkeypatch.setattr("utility_mcp.tools.sg_python.import_module", missing_binding)
    with pytest.raises(ModuleNotFoundError) as error:
        provider_tools(tools=(), rw_root=tmp_path)
    assert error.value.name == "ast_grep_py"


def test_sgpy_enabled_real_binding_catalog(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The registered read handlers share actual native node references."""
    monkeypatch.setenv("UTILITY_MCP_SG_PY", "1")
    target = tmp_path / "sample.py"
    source = "def f(x):\n    return x + 1\n"
    target.write_text(source, encoding="utf-8")
    tools = {
        tool.tid: tool
        for tool in provider_tools(tools=(), rw_root=tmp_path)
        if ".sgpy." in tool.tid
    }
    assert [
        (tool.tid, tool.aliases, tool.behavior.effect) for tool in tools.values()
    ] == [
        ("fs.read.sgpy.query", ("sgpy_query",), Effect.READ),
        ("fs.read.sgpy.inspect_node", ("sgpy_inspect_node",), Effect.READ),
        ("fs.write.sgpy.replace_nodes", ("sgpy_replace_nodes",), Effect.MUTATE),
    ]
    assert all(tool.behavior.world is World.CLOSED for tool in tools.values())
    found = tools["fs.read.sgpy.query"].run(
        path="sample.py", rule={"kind": "function_definition"}
    )
    (node,) = found["nodes"]
    body = tools["fs.read.sgpy.inspect_node"].run(
        node_ref=node["node_ref"], field="body"
    )
    assert body["text"] == "return x + 1"
    assert target.read_text(encoding="utf-8") == source
