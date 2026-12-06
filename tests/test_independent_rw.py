import json
import os
import subprocess
from pathlib import Path

import pytest

from utility_mcp.tools.independent_rw import (
    AstGrepCLI,
    NativeFiles,
    RWError,
    TrailGraph,
    Workspace,
)

pytestmark = pytest.mark.unit

SOURCE = "# 한글😀\r\ndef target(x):\r\n    return x + 1\r\n\r\ndef caller(): return target(2)"


def test_native_observed_line_and_stale(tmp_path: Path) -> None:
    target = tmp_path / "sample.py"
    target.write_bytes(SOURCE.encode())
    native = NativeFiles(Workspace(tmp_path))
    observed = native.read_lines("sample.py", 3, 3)
    receipt = native.replace_lines(observed["read_ref"], "    return x + 2\r\n")
    assert target.read_bytes() == SOURCE.replace("x + 1", "x + 2").encode()
    assert receipt["verified"]
    assert receipt["diff"]
    with pytest.raises(RWError, match="stale"):
        native.replace_lines(observed["read_ref"], "pass")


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


def test_native_documents_and_literal(tmp_path: Path) -> None:
    target = tmp_path / "config.toml"
    target.write_bytes(b"[tool]\r\nvalue = 1")
    native = NativeFiles(Workspace(tmp_path))
    assert native.literal_search("config.toml", "value")["matches"][0]["line"] == 2  # noqa: PLR2004 - fixture line number
    observation = native.read_lines("config.toml", 2, 2)
    native.replace_lines(observation["read_ref"], "value = 2")
    assert target.read_bytes() == b"[tool]\r\nvalue = 2"


def test_cli_unicode_rewrite_and_stale(tmp_path: Path) -> None:
    executable = os.environ.get("UTILITY_MCP_AST_GREP")
    if not executable:
        pytest.skip("operator CLI path required")
    target = tmp_path / "sample.py"
    target.write_bytes(SOURCE.encode())
    cli = AstGrepCLI(Workspace(tmp_path), executable)
    found = cli.query("sample.py", "x + 1", "x + 2")
    assert found["matches"][0]["text"] == "x + 1"
    assert found["matches"][0]["range"]["byteOffset"]["start"] == SOURCE.encode().index(
        b"x + 1"
    )
    receipt = cli.apply_candidate(found["candidate_ref"])
    assert receipt["verified"]
    assert target.read_bytes() == SOURCE.replace("x + 1", "x + 2").encode()
    with pytest.raises(RWError, match="stale"):
        cli.apply_candidate(found["candidate_ref"])


def test_trail_graph_and_adapter(tmp_path: Path) -> None:
    executable = os.environ.get("UTILITY_MCP_TRAIL")
    if not executable:
        pytest.skip("operator CLI path required")
    target = tmp_path / "sample.py"
    target.write_bytes(SOURCE.encode())
    graph = TrailGraph(Workspace(tmp_path), executable)
    indexed = graph.build(["sample.py"])
    nodes = [node for node in indexed["nodes"] if node["name"] == "target"]
    assert len(nodes) == 1
    edges = graph.related(nodes[0]["id"])
    assert any(edge["relation"] == "calls" for edge in edges["edges"])
    observed = graph.inspect(nodes[0]["id"])
    assert "return x + 1" in observed["source"]
    graph.replace_span(observed["span_ref"], "def target(x):\r\n    return x + 2\r\n")
    assert target.read_bytes() == SOURCE.replace("x + 1", "x + 2").encode()
    with pytest.raises(RWError, match="stale"):
        graph.related(nodes[0]["id"])


def test_cli_nodes_scan_markdown_and_overlap(tmp_path: Path) -> None:
    executable = os.environ.get("UTILITY_MCP_AST_GREP")
    if not executable:
        pytest.skip("operator CLI path required")
    target = tmp_path / "sample.py"
    original = "# 한글😀\n@decorator\ndef target(x):\n    return outer(inner(x))\n"
    target.write_bytes(original.encode())
    cli = AstGrepCLI(Workspace(tmp_path), executable)
    outline = cli.outline("sample.py")
    assert outline["outline"]
    body = cli.scan(
        "sample.py",
        {"kind": "block", "inside": {"kind": "function_definition", "field": "body"}},
    )
    assert body["matches"][0]["text"] == "return outer(inner(x))"
    cli.replace_node(body["matches"][0]["node_ref"], "return x + 1")
    assert (
        target.read_bytes()
        == original.replace("return outer(inner(x))", "return x + 1").encode()
    )
    target.write_bytes(original.encode())
    nested = cli.query("sample.py", "$F($$$ARGS)", "replacement()")
    with pytest.raises(RWError, match="overlap"):
        cli.apply_candidate(nested["candidate_ref"])
    assert target.read_bytes() == original.encode()
    document = tmp_path / "doc.md"
    document.write_bytes("# Heading\r\n한글😀\r\n## Next\r\ntext".encode())
    heading = cli.query("doc.md", "", language="markdown", kind="atx_heading")
    cli.replace_node(heading["matches"][0]["node_ref"], "# Changed\r\n")
    assert document.read_bytes() == "# Changed\r\n한글😀\r\n## Next\r\ntext".encode()


def test_cli_multiple_pattern_rewrite(tmp_path: Path) -> None:
    executable = os.environ.get("UTILITY_MCP_AST_GREP")
    if not executable:
        pytest.skip("operator CLI path required")
    target = tmp_path / "sample.py"
    original = "# 한글😀\r\na = f(1); b = f(2)"
    target.write_bytes(original.encode())
    cli = AstGrepCLI(Workspace(tmp_path), executable)
    candidate = cli.query("sample.py", "f($A)", "g($A)")
    receipt = cli.apply_candidate(candidate["candidate_ref"])
    assert receipt["edit_count"] == 2  # noqa: PLR2004 - two matches
    assert target.read_bytes() == original.replace("f(", "g(").encode()


def test_cross_file_calls_and_scope_freshness(tmp_path: Path) -> None:
    executable = os.environ.get("UTILITY_MCP_TRAIL")
    if not executable:
        pytest.skip("operator CLI path required")
    (tmp_path / "callee.py").write_bytes(b"def target(x): return x + 1\n")
    caller = tmp_path / "caller.py"
    caller.write_bytes(b"from callee import target\ndef invoke(): return target(2)\n")
    graph = TrailGraph(Workspace(tmp_path), executable)
    observed = graph.build(["callee.py", "caller.py"])
    related = graph.related("callee.py#target")
    assert any(
        edge["relation"] == "calls" and edge["source"] == "caller.py#invoke"
        for edge in related["edges"]
    )
    assert all(node["path"] in ("callee.py", "caller.py") for node in observed["nodes"])
    caller.write_bytes(caller.read_bytes().replace(b"target(2)", b"target(3)"))
    with pytest.raises(RWError, match="stale_index"):
        graph.inspect("callee.py#target")


def test_no_mutation_on_invalid_or_stale_candidate(tmp_path: Path) -> None:
    executable = os.environ.get("UTILITY_MCP_AST_GREP")
    if not executable:
        pytest.skip("operator CLI path required")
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
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    target = tmp_path / "sample.py"
    target.write_bytes(b"pass")
    graph = TrailGraph(Workspace(tmp_path), "/unused")

    def fake_build(
        args: list[str], *, cwd: str, **_kwargs: object
    ) -> subprocess.CompletedProcess[bytes]:
        wiring = Path(cwd) / "graft/.graph/wiring.json"
        wiring.parent.mkdir(parents=True)
        wiring.write_text(
            json.dumps(
                {
                    "nodes": [{"id": "n", "span": "L1-L1", "path": target.name}],
                    "edges": [],
                }
            )
        )
        return subprocess.CompletedProcess(args, 0)

    monkeypatch.setattr(subprocess, "run", fake_build)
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
