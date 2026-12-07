from pathlib import Path

import pytest

from utility_mcp.tools.independent_rw import RWError, Workspace
from utility_mcp.tools.sg_python import SgPython

pytestmark = pytest.mark.unit


def test_binding_character_offsets_traversal_and_literal_edit(tmp_path: Path) -> None:
    pytest.importorskip("ast_grep_py")
    original = "# 한글😀\r\ndef target(x):\r\n    return x + 1"
    target = tmp_path / "sample.py"
    target.write_bytes(original.encode())
    binding = SgPython(Workspace(tmp_path))
    found = binding.query("sample.py", {"pattern": "x + 1"})
    node = found["nodes"][0]
    assert node["range"]["start"] == original.index("x + 1")
    assert node["byte_range"]["start"] == original.encode().index(b"x + 1")
    assert node["parent_kind"] == "return_statement"
    assert node["children"]
    changed = binding.replace_nodes([node["node_ref"]], ["x + 2"])
    assert changed["verified"]
    assert target.read_bytes() == original.replace("x + 1", "x + 2").encode()
    with pytest.raises(RWError, match="stale"):
        binding.inspect_node(node["node_ref"])


def test_binding_body_subtree_and_overlap_rejection(tmp_path: Path) -> None:
    pytest.importorskip("ast_grep_py")
    original = "# 한글😀\r\ndef target(x):\r\n    return f(g(x))"
    target = tmp_path / "sample.py"
    target.write_bytes(original.encode())
    binding = SgPython(Workspace(tmp_path))
    found = binding.query("sample.py", {"kind": "function_definition"})
    body = binding.inspect_node(found["nodes"][0]["node_ref"], field="body")
    assert body["text"] == "return f(g(x))"
    calls = binding.query("sample.py", {"kind": "call"}, scope_ref=body["node_ref"])
    assert len(calls["nodes"]) == 2  # noqa: PLR2004 - nested calls
    with pytest.raises(RWError, match="overlap"):
        binding.replace_nodes(
            [node["node_ref"] for node in calls["nodes"]], ["h()", "i()"]
        )
    assert target.read_bytes() == original.encode()
    receipt = binding.replace_nodes([body["node_ref"]], ["return x"])
    assert receipt["verified"]
    assert (
        target.read_bytes() == original.replace("return f(g(x))", "return x").encode()
    )


def test_binding_root_leading_trivia_preserved(tmp_path: Path) -> None:
    pytest.importorskip("ast_grep_py")
    original = "\n\n# 한글😀\ndef f(): return 1 + 2\n\n"
    target = tmp_path / "sample.py"
    target.write_bytes(original.encode())
    binding = SgPython(Workspace(tmp_path))
    found = binding.query("sample.py", {"pattern": "1 + 2"})
    binding.replace_nodes([found["nodes"][0]["node_ref"]], ["3"])
    assert target.read_bytes() == original.replace("1 + 2", "3").encode()
