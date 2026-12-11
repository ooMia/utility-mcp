import json
import subprocess
from copy import deepcopy
from pathlib import Path

import pytest
from provider_test_assets import (
    CLI_MARKDOWN_ARGS,
    CLI_MULTIPLE,
    CLI_MULTIPLE_ARGS,
    CLI_NESTED_ARGS,
    CLI_OUTLINE_ARGS,
    CLI_OUTLINE_SCAN,
    CLI_REWRITE,
    CLI_REWRITE_ARGS,
    CLI_SCAN_CONFIG,
    TRAIL_CROSS_FILE,
    TRAIL_FINAL_SPAN,
    CLIResponses,
    GraphResponse,
)

from utility_mcp.execution import dispatch
from utility_mcp.registry import AccessMode, Catalog
from utility_mcp.tools.independent_rw import (
    AstGrepCLI,
    NativeFiles,
    RWError,
    TrailGraph,
    Workspace,
    independent_tools,
)

pytestmark = pytest.mark.unit

SOURCE = "# 한글😀\r\ndef target(x):\r\n    return x + 1\r\n\r\ndef caller(): return target(2)"


@pytest.fixture
def cli_responses(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> CLIResponses:
    executable = tmp_path / "unused-cli"
    executable.write_bytes(b"")
    fixture = CLIResponses(str(executable))

    def fake_json(
        _executable: str, _arguments: list[str], _cwd: str, _source: bytes | None = None
    ) -> tuple[object, int]:
        fixture.requests.append((_executable, _arguments.copy(), _source))
        return deepcopy(fixture.replies.pop(0)), 1

    monkeypatch.setattr("utility_mcp.tools.independent_rw.run_json", fake_json)
    return fixture


@pytest.fixture
def graph_response(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> GraphResponse:
    fixture = GraphResponse(str(tmp_path / "unused-trail"))

    def fake_build(
        args: list[str], *, cwd: str, **_kwargs: object
    ) -> subprocess.CompletedProcess[bytes]:
        fixture.snapshots.append(
            {
                p.relative_to(cwd).as_posix(): p.read_bytes()
                for p in Path(cwd).rglob("*")
                if p.is_file()
            }
        )
        wiring = Path(cwd) / "graft/.graph/wiring.json"
        wiring.parent.mkdir(parents=True)
        wiring.write_text(json.dumps(fixture.graph), encoding="utf-8")
        return subprocess.CompletedProcess(args, 0, stdout=b"", stderr=b"")

    monkeypatch.setattr("utility_mcp.tools.independent_rw.subprocess.run", fake_build)
    return fixture


def test_native_observed_line_and_stale(tmp_path: Path) -> None:
    target = tmp_path / "sample.py"
    target.write_bytes(SOURCE.encode())
    native = NativeFiles(Workspace(tmp_path))
    observed = native.read_lines("sample.py", 3, 3)
    receipt = native.replace_lines(observed["read_ref"], "    return x + 2\r\n")
    assert target.read_bytes() == SOURCE.replace("x + 1", "x + 2").encode()
    assert receipt["verified"]
    assert receipt["diff"]
    with pytest.raises(RWError, match=r"^stale_observation$"):
        native.replace_lines(observed["read_ref"], "pass")
    assert target.read_bytes() == SOURCE.replace("x + 1", "x + 2").encode()


def test_path_overlap_and_outside_preservation(tmp_path: Path) -> None:
    target = tmp_path / "sample.py"
    target.write_bytes(SOURCE.encode())
    store = Workspace(tmp_path)
    for path in ("../sample.py", "/etc/passwd", ".git/config"):
        with pytest.raises(RWError):
            store.read(path)
    (tmp_path / "link.py").symlink_to(target)
    with pytest.raises(RWError):
        store.read("link.py")
    data, version = store.read("sample.py")
    with pytest.raises(RWError, match="overlap"):
        store.apply("sample.py", version, [(0, 5, b"a"), (1, 2, b"b")])
    assert target.read_bytes() == data


@pytest.mark.parametrize(
    ("filename", "original", "needle", "replacement", "expected"),
    [
        pytest.param(
            "config.toml",
            b"[tool]\r\nvalue = 1",
            "value",
            "value = 2",
            b"[tool]\r\nvalue = 2",
            id="document",
        ),
        pytest.param(
            "sample.py",
            b"def target(x):\r\n    return x + 1",
            "return",
            "    return x + 2",
            b"def target(x):\r\n    return x + 2",
            id="python-unterminated-line",
        ),
    ],
)
def test_native_documents_and_literal(  # noqa: PLR0913, PLR0917 - explicit literal input/output case
    tmp_path: Path,
    filename: str,
    original: bytes,
    needle: str,
    replacement: str,
    expected: bytes,
) -> None:
    """Replacing an unterminated line preserves preceding CRLF bytes in each file type."""
    target = tmp_path / filename
    target.write_bytes(original)
    native = NativeFiles(Workspace(tmp_path))
    assert native.literal_search(filename, needle)["matches"][0]["line"] == 2  # noqa: PLR2004 - fixture line number
    observation = native.read_lines(filename, 2, 2)
    receipt = native.replace_lines(observation["read_ref"], replacement)
    assert receipt["verified"]
    assert target.read_bytes() == expected


def test_cli_unicode_rewrite_and_stale(
    tmp_path: Path, cli_responses: CLIResponses
) -> None:
    executable = cli_responses.executable
    cli_responses.replies.append(CLI_REWRITE)
    target = tmp_path / "sample.py"
    target.write_bytes(SOURCE.encode())
    cli = AstGrepCLI(Workspace(tmp_path), executable)
    found = cli.query("sample.py", "x + 1", "x + 2")
    assert cli_responses.requests == [(executable, CLI_REWRITE_ARGS, SOURCE.encode())]
    assert found["matches"][0]["text"] == "x + 1"
    assert found["matches"][0]["range"]["byteOffset"]["start"] == 41  # noqa: PLR2004 - hand-counted UTF-8 offset
    receipt = cli.apply_candidate(found["candidate_ref"])
    assert receipt["verified"]
    assert target.read_bytes() == SOURCE.replace("x + 1", "x + 2").encode()
    with pytest.raises(RWError, match="stale"):
        cli.apply_candidate(found["candidate_ref"])
    assert target.read_bytes() == SOURCE.replace("x + 1", "x + 2").encode()


def test_trail_graph_and_adapter(tmp_path: Path, graph_response: GraphResponse) -> None:
    executable = graph_response.executable
    graph_response.graph = TRAIL_FINAL_SPAN
    original = "# 한글😀\r\ndef caller(): return target(2)\r\n\r\ndef target(x):\r\n    return x + 1"
    target = tmp_path / "sample.py"
    target.write_bytes(original.encode())
    graph = TrailGraph(Workspace(tmp_path), executable)
    indexed = graph.build(["sample.py"])
    assert graph_response.snapshots == [{"sample.py": original.encode()}]
    nodes = [node for node in indexed["nodes"] if node["name"] == "target"]
    assert len(nodes) == 1
    edges = graph.related(nodes[0]["id"])
    assert any(edge["relation"] == "calls" for edge in edges["edges"])
    observed = graph.inspect(nodes[0]["id"])
    assert "return x + 1" in observed["source"]
    receipt = graph.replace_span(
        observed["span_ref"], "def target(x):\r\n    return x + 2"
    )
    assert receipt["verified"]
    assert target.read_bytes() == original.replace("x + 1", "x + 2").encode()
    with pytest.raises(RWError, match="stale"):
        graph.related(nodes[0]["id"])


TRAIL_SOURCE = "# 한글😀\r\ndef caller(): return target(2)\r\n\r\ndef target(x):\r\n    return x + 1"


def _graph_for_path(path: str) -> dict:
    return json.loads(json.dumps(TRAIL_FINAL_SPAN).replace("sample.py", path))


def test_trail_inspect_uses_one_generation_across_rebuild(
    tmp_path: Path, graph_response: GraphResponse, monkeypatch: pytest.MonkeyPatch
) -> None:
    (tmp_path / "sample.py").write_text(TRAIL_SOURCE)
    (tmp_path / "other.py").write_text(TRAIL_SOURCE.replace("x + 1", "x + 2"))
    graph_response.graph = _graph_for_path("sample.py")
    workspace = Workspace(tmp_path)
    adapter = TrailGraph(workspace, graph_response.executable)
    first = adapter.build(["sample.py"])
    previous = next(node["id"] for node in first["nodes"] if node["name"] == "target")
    read = workspace.read
    reads = 0
    check_read = 2

    def rebuild_before_returning_source(path: str) -> tuple[bytes, str]:
        nonlocal reads
        observed = read(path)
        if path == "sample.py":
            reads += 1
            if reads == check_read:  # freshness observation, then source read
                graph_response.graph = _graph_for_path("other.py")
                adapter.build(["other.py"])
        return observed

    monkeypatch.setattr(workspace, "read", rebuild_before_returning_source)
    observed = adapter.inspect(previous)
    assert observed["path"] == "sample.py"
    assert "x + 1" in observed["source"]
    assert reads == check_read
    with pytest.raises(RWError, match="unknown"):
        adapter.related(previous)
    with pytest.raises(RWError, match="unknown"):
        adapter.replace_span(observed["span_ref"], "pass")
    assert (tmp_path / "sample.py").read_text() == TRAIL_SOURCE.replace("\r\n", "\n")


def test_trail_build_that_fails_freshness_keeps_old_generation(
    tmp_path: Path, graph_response: GraphResponse, monkeypatch: pytest.MonkeyPatch
) -> None:
    (tmp_path / "sample.py").write_text(TRAIL_SOURCE)
    target = tmp_path / "other.py"
    target.write_text(TRAIL_SOURCE)
    graph_response.graph = _graph_for_path("sample.py")
    workspace = Workspace(tmp_path)
    adapter = TrailGraph(workspace, graph_response.executable)
    first = adapter.build(["sample.py"])
    previous = next(node["id"] for node in first["nodes"] if node["name"] == "target")
    before = adapter.inspect(previous)
    read = workspace.read
    reads = 0
    check_read = 2

    def change_during_final_source_check(path: str) -> tuple[bytes, str]:
        nonlocal reads
        if path == "other.py":
            reads += 1
            if reads == check_read:
                target.write_text(TRAIL_SOURCE.replace("x + 1", "x + 2"))
        return read(path)

    graph_response.graph = _graph_for_path("other.py")
    monkeypatch.setattr(workspace, "read", change_during_final_source_check)
    with pytest.raises(RWError, match="stale_index"):
        adapter.build(["other.py"])
    assert reads == check_read
    assert adapter.inspect(previous)["source"] == before["source"]
    receipt = adapter.replace_span(before["span_ref"], "def target(x): return x")
    assert receipt["verified"]


@pytest.mark.parametrize("malformed", [{}, {"nodes": [], "edges": [{}]}])
def test_trail_malformed_candidate_preserves_previous_publication(
    tmp_path: Path, graph_response: GraphResponse, malformed: dict
) -> None:
    (tmp_path / "sample.py").write_text(TRAIL_SOURCE)
    graph_response.graph = _graph_for_path("sample.py")
    adapter = TrailGraph(Workspace(tmp_path), graph_response.executable)
    initial = adapter.build(["sample.py"])
    previous = next(node["id"] for node in initial["nodes"] if node["name"] == "target")
    existing = adapter.inspect(previous)["source"]
    graph_response.graph = malformed
    with pytest.raises(RWError, match="invalid_trail_graph"):
        adapter.build(["sample.py"])
    assert adapter.inspect(previous)["source"] == existing


def test_cli_nodes_scan_markdown_and_overlap(
    tmp_path: Path, cli_responses: CLIResponses
) -> None:
    executable = cli_responses.executable
    cli_responses.replies.extend(CLI_OUTLINE_SCAN)
    target = tmp_path / "sample.py"
    original = "# 한글😀\n@decorator\ndef target(x):\n    return outer(inner(x))\n"
    target.write_bytes(original.encode())
    cli = AstGrepCLI(Workspace(tmp_path), executable)
    outline = cli.outline("sample.py")
    assert cli_responses.requests[0] == (
        executable,
        CLI_OUTLINE_ARGS,
        original.encode(),
    )
    assert outline["outline"]
    body = cli.scan(
        "sample.py",
        {"kind": "block", "inside": {"kind": "function_definition", "field": "body"}},
    )
    command, arguments, stdin = cli_responses.requests[1]
    assert command == executable
    assert arguments[:3] == ["scan", "--stdin", "--inline-rules"]
    assert json.loads(arguments[3]) == CLI_SCAN_CONFIG
    assert arguments[4:] == ["--json=compact"]
    assert stdin == original.encode()
    assert body["matches"][0]["text"] == "return outer(inner(x))"
    cli.replace_node(body["matches"][0]["node_ref"], "return x + 1")
    assert (
        target.read_bytes()
        == original.replace("return outer(inner(x))", "return x + 1").encode()
    )
    target.write_bytes(original.encode())
    nested = cli.query("sample.py", "$F($$$ARGS)", "replacement()")
    assert cli_responses.requests[-1] == (
        executable,
        CLI_NESTED_ARGS,
        original.encode(),
    )
    with pytest.raises(RWError, match="overlap"):
        cli.apply_candidate(nested["candidate_ref"])
    assert target.read_bytes() == original.encode()
    document = tmp_path / "doc.md"
    document.write_bytes("# Heading\r\n한글😀\r\n## Next\r\ntext".encode())
    heading = cli.query("doc.md", "", language="markdown", kind="atx_heading")
    assert cli_responses.requests[-1] == (
        executable,
        CLI_MARKDOWN_ARGS,
        "# Heading\r\n한글😀\r\n## Next\r\ntext".encode(),
    )
    cli.replace_node(heading["matches"][0]["node_ref"], "# Changed\r\n")
    assert document.read_bytes() == "# Changed\r\n한글😀\r\n## Next\r\ntext".encode()


def test_cli_multiple_pattern_rewrite(
    tmp_path: Path, cli_responses: CLIResponses
) -> None:
    executable = cli_responses.executable
    cli_responses.replies.append(CLI_MULTIPLE)
    target = tmp_path / "sample.py"
    original = "# 한글😀\r\na = f(1); b = f(2)"
    target.write_bytes(original.encode())
    cli = AstGrepCLI(Workspace(tmp_path), executable)
    candidate = cli.query("sample.py", "f($A)", "g($A)")
    assert cli_responses.requests == [
        (executable, CLI_MULTIPLE_ARGS, original.encode())
    ]
    receipt = cli.apply_candidate(candidate["candidate_ref"])
    assert receipt["edit_count"] == 2  # noqa: PLR2004 - two matches
    assert target.read_bytes() == original.replace("f(", "g(").encode()


@pytest.mark.parametrize("payload", [{}, (), None], ids=["object", "tuple", "null"])
def test_cli_rejects_non_array_response(
    tmp_path: Path, cli_responses: CLIResponses, payload: object
) -> None:
    (tmp_path / "sample.py").write_text("f(1)", encoding="utf-8")
    cli_responses.replies.append(payload)
    cli = AstGrepCLI(Workspace(tmp_path), cli_responses.executable)

    with pytest.raises(RWError, match=r"^invalid_cli_json:expected_match_array$"):
        cli.query("sample.py", "f($A)")
    assert not cli.nodes
    assert not cli.candidates


@pytest.mark.parametrize(
    ("fields", "error"),
    [
        pytest.param(None, "invalid_cli_json", id="null-row"),
        pytest.param({"text": None}, "invalid_cli_json", id="non-string-text"),
        pytest.param({"range": []}, "invalid_cli_json", id="non-object-range"),
        pytest.param({"range": {}}, "invalid_cli_json", id="missing-byte-offset"),
        pytest.param(
            {"range": {"byteOffset": {"start": 28.0, "end": 32}}},
            "invalid_cli_json",
            id="float-offset",
        ),
        pytest.param(
            {"text": "", "range": {"byteOffset": {"start": 32, "end": 100}}},
            "offset_contract_mismatch",
            id="slice-would-clamp",
        ),
        pytest.param(
            {"text": "", "range": {"byteOffset": {"start": 3, "end": 3}}},
            "offset_contract_mismatch",
            id="empty-span-inside-utf8",
        ),
        pytest.param({"text": "wrong"}, "offset_contract_mismatch", id="text-mismatch"),
        pytest.param({"replacement": 42}, "invalid_cli_json", id="non-string-fix"),
        pytest.param({"replacement": "\ud800"}, "invalid_cli_json", id="surrogate-fix"),
        pytest.param(
            {"replacementOffsets": []}, "invalid_cli_json", id="non-object-fix-range"
        ),
        pytest.param(
            {"replacementOffsets": {"start": False, "end": 32}},
            "invalid_cli_json",
            id="boolean-fix-offset",
        ),
        pytest.param(
            {"replacementOffsets": {"start": 28}},
            "invalid_cli_json",
            id="missing-fix-end",
        ),
        pytest.param(
            {"replacementOffsets": {"start": -1, "end": 32}},
            "offset_contract_mismatch",
            id="negative-fix-offset",
        ),
        pytest.param(
            {"replacementOffsets": {"start": 32, "end": 28}},
            "offset_contract_mismatch",
            id="reversed-fix-offsets",
        ),
        pytest.param(
            {"replacementOffsets": {"start": 2, "end": 3}},
            "offset_contract_mismatch",
            id="fix-ends-inside-utf8",
        ),
    ],
)
def test_cli_invalid_later_row_preserves_reference_tables(
    tmp_path: Path,
    cli_responses: CLIResponses,
    fields: dict[str, object] | None,
    error: str,
) -> None:
    target = tmp_path / "sample.py"
    original = "# 한글😀\r\na = f(1); b = f(2)".encode()
    target.write_bytes(original)
    first, second = CLI_MULTIPLE
    invalid = None if fields is None else second | fields
    cli_responses.replies.extend(([first], [first, invalid]))
    cli = AstGrepCLI(Workspace(tmp_path), cli_responses.executable)
    cli.query("sample.py", "f($A)", "g($A)")
    nodes, candidates = cli.nodes.copy(), cli.candidates.copy()

    with pytest.raises(RWError, match=error):
        cli.query("sample.py", "f($A)", "g($A)")

    assert cli.nodes == nodes
    assert cli.candidates == candidates
    assert target.read_bytes() == original


def test_cli_scan_with_missing_fix_uses_provider_error(
    tmp_path: Path, cli_responses: CLIResponses
) -> None:
    (tmp_path / "sample.py").write_bytes(SOURCE.encode())
    [valid] = CLI_REWRITE
    cli_responses.replies.append(
        [valid, {"text": valid["text"], "range": valid["range"]}]
    )
    catalog = Catalog(None, independent_tools(tmp_path, cli_responses.executable))

    response = dispatch(
        catalog,
        "sg_scan",
        {"path": "sample.py", "rule": {"pattern": "x + 1"}, "fix": "x + 2"},
        AccessMode.READ,
    )

    assert response.is_error
    assert response.structured_content == {"error": "invalid_cli_json:expected_rewrite"}


def test_cross_file_calls_and_scope_freshness(
    tmp_path: Path, graph_response: GraphResponse
) -> None:
    executable = graph_response.executable
    graph_response.graph = TRAIL_CROSS_FILE
    (tmp_path / "callee.py").write_bytes(b"def target(x): return x + 1\n")
    caller = tmp_path / "caller.py"
    caller.write_bytes(b"from callee import target\ndef invoke(): return target(2)\n")
    graph = TrailGraph(Workspace(tmp_path), executable)
    observed = graph.build(["callee.py", "caller.py"])
    assert graph_response.snapshots == [
        {
            "callee.py": b"def target(x): return x + 1\n",
            "caller.py": b"from callee import target\ndef invoke(): return target(2)\n",
        }
    ]
    related = graph.related("callee.py#target")
    assert any(
        edge["relation"] == "calls" and edge["source"] == "caller.py#invoke"
        for edge in related["edges"]
    )
    assert all(node["path"] in ("callee.py", "caller.py") for node in observed["nodes"])
    caller.write_bytes(caller.read_bytes().replace(b"target(2)", b"target(3)"))
    with pytest.raises(RWError, match="stale_index"):
        graph.inspect("callee.py#target")


def test_no_mutation_on_invalid_or_stale_candidate(
    tmp_path: Path, cli_responses: CLIResponses
) -> None:
    executable = cli_responses.executable
    cli_responses.replies.append(CLI_REWRITE)
    target = tmp_path / "sample.py"
    target.write_bytes(SOURCE.encode())
    cli = AstGrepCLI(Workspace(tmp_path), executable)
    found = cli.query("sample.py", "x + 1", "x + 2")
    assert target.read_bytes() == SOURCE.encode()
    changed = SOURCE.replace("target(2)", "target(3)").encode()
    target.write_bytes(changed)
    with pytest.raises(RWError, match="stale"):
        cli.apply_candidate(found["candidate_ref"])
    assert target.read_bytes() == changed
    observation = NativeFiles(Workspace(tmp_path))
    line = observation.read_lines("sample.py", 3, 3)
    with pytest.raises(SyntaxError):
        observation.replace_lines(line["read_ref"], "    return (\r\n")
    assert target.read_bytes() == changed


@pytest.mark.parametrize(
    "replacement", ["\0", "x" * (8 * 1024 * 1024 + 1)], ids=["nul", "oversized"]
)
def test_reject_unreadable_result_before_mutation(
    tmp_path: Path, replacement: str
) -> None:
    target = tmp_path / "sample.txt"
    target.write_bytes(b"original")
    native = NativeFiles(Workspace(tmp_path))
    observed = native.read_lines("sample.txt")
    with pytest.raises(RWError):
        native.replace_lines(observed["read_ref"], replacement)
    assert target.read_bytes() == b"original"


def test_empty_file_observation_and_insert(tmp_path: Path) -> None:
    target = tmp_path / "empty.txt"
    target.write_bytes(b"")
    native = NativeFiles(Workspace(tmp_path))
    observed = native.read_lines("empty.txt")
    assert observed["source"] == ""
    receipt = native.replace_lines(observed["read_ref"], "new")
    assert receipt["verified"]
    assert target.read_bytes() == b"new"


@pytest.mark.parametrize("candidate", [b"return", b"# coding: invalid_codec\npass\n"])
def test_rejects_uncompilable_python_before_write(
    tmp_path: Path, candidate: bytes
) -> None:
    target = tmp_path / "sample.py"
    target.write_bytes(b"pass")
    store = Workspace(tmp_path)
    _, version = store.read(target.name)
    with pytest.raises(SyntaxError):
        store.apply(target.name, version, [(0, 4, candidate)])
    assert target.read_bytes() == b"pass"


def test_trail_rebuild_expires_reference(
    tmp_path: Path, graph_response: GraphResponse
) -> None:
    target = tmp_path / "sample.py"
    target.write_bytes(b"pass")
    graph_response.graph = {
        "nodes": [{"id": "n", "span": "L1-L1", "path": "sample.py"}],
        "edges": [],
    }
    graph = TrailGraph(Workspace(tmp_path), graph_response.executable)
    graph.build([target.name])
    ref = graph.inspect("n")["span_ref"]
    graph.build([target.name])
    with pytest.raises(RWError):
        graph.replace_span(ref, "raise Exception")
    assert target.read_bytes() == b"pass"


def test_committed_write_survives_readback_failure(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    target = tmp_path / "sample.py"
    target.write_bytes(b"pass")
    store = Workspace(tmp_path)
    original_read = store.read
    _, version = store.read(target.name)

    def fail_after_replace(path: str) -> tuple[bytes, str]:
        if target.read_bytes() == b"pass#":
            raise OSError
        return original_read(path)

    monkeypatch.setattr(store, "read", fail_after_replace)
    receipt = store.apply(target.name, version, [(4, 4, b"#")])
    assert receipt["receipt_id"]
    assert receipt["outcome"] == "applied_unverified"
    assert receipt["verified"] is False
    assert receipt["source"] is None
    assert target.read_bytes() == b"pass#"
