"""Optional ast-grep Python binding: immutable CST nodes and literal node edits."""

from importlib import import_module
from typing import TYPE_CHECKING
from uuid import uuid4

from utility_mcp.registry import MUTATE, READ, Object, Tool
from utility_mcp.tools.registration import entry
from utility_mcp.tools.workspace import RWError, Workspace

if TYPE_CHECKING:
    from ast_grep_py import SgNode, SgRoot


class SgPython:
    """Retain immutable parser roots and expose native character-based observations."""

    def __init__(self, workspace: Workspace) -> None:
        self.workspace = workspace
        self.sg_root: type[SgRoot] = import_module("ast_grep_py").SgRoot
        self.refs: dict[str, tuple[str, str, SgNode, SgNode, str]] = {}

    def _retain(
        self, path: str, version: str, root: SgNode, node: SgNode, source: str
    ) -> Object:
        reference = uuid4().hex
        self.refs[reference] = (path, version, root, node, source)
        location = node.range()
        start, end = location.start.index, location.end.index
        if source[start:end] != node.text():
            raise RWError("binding_offset_contract_mismatch")
        parent = node.parent()
        return {
            "node_ref": reference,
            "kind": node.kind(),
            "text": node.text(),
            "range": {"start": start, "end": end, "unit": "Unicode character"},
            "byte_range": {
                "start": len(source[:start].encode()),
                "end": len(source[:end].encode()),
            },
            "parent_kind": parent.kind() if parent else None,
            "children": [
                {"kind": child.kind(), "text": child.text()}
                for child in node.children()
            ],
        }

    def _location(self, reference: str) -> tuple[str, str, SgNode, SgNode, str]:
        if reference not in self.refs:
            raise RWError("unknown_node_ref")
        path, version, root, node, source = self.refs[reference]
        if self.workspace.read(path)[1] != version:
            raise RWError("stale_node")
        return path, version, root, node, source

    def query(
        self, path: str, rule: Object, language: str = "python", scope_ref: str = ""
    ) -> Object:
        """Search a native root or an observed subtree; offsets remain file-relative."""
        if scope_ref:
            actual_path, version, root, scope, source = self._location(scope_ref)
            if actual_path != path:
                raise RWError("scope_path_mismatch")
        else:
            data, version = self.workspace.read(path)
            source = data.decode()
            root = self.sg_root(source, language).root()
            scope = root
        return {
            "path": path,
            "version": version,
            "scope": "subtree" if scope_ref else "root",
            "root_ref": self._retain(path, version, root, root, source)["node_ref"],
            "nodes": [
                self._retain(path, version, root, node, source)
                for node in scope.find_all(**rule)
            ],
        }

    def inspect_node(
        self, node_ref: str, field: str = "", relation: str = "", child_index: int = 0
    ) -> Object:
        """Inspect a node, named field, parent or concrete child with a fresh reference."""
        path, version, root, node, source = self._location(node_ref)
        if field and relation:
            raise RWError("ambiguous_traversal")
        if field:
            node = node.field(field)
        elif relation == "parent":
            node = node.parent()
        elif relation == "child":
            node = node.child(child_index)
        elif relation:
            raise RWError("invalid_relation")
        if node is None:
            raise RWError("missing_node")
        return self._retain(path, version, root, node, source)

    def replace_nodes(self, node_refs: list[str], replacements: list[str]) -> Object:
        """Use replace/commit_edits on the root after rejecting overlaps explicitly.

        Native commit_edits may silently skip overlapping edits and returns only
        subtree text when called on a subtree. Always commit on the retained root.
        Replacement text is literal; Python does not interpolate CLI metavariables.
        """
        if not node_refs or len(node_refs) != len(replacements):
            raise RWError("invalid_edits")
        locations = [self._location(reference) for reference in node_refs]
        path, version, root, _, source = locations[0]
        if any((item[0], item[1]) != (path, version) for item in locations):
            raise RWError("mixed_file_versions")
        character_edits = []
        byte_edits = []
        native_edits = []
        for (_, _, _, node, _), replacement in zip(
            locations, replacements, strict=True
        ):
            location = node.range()
            start, end = location.start.index, location.end.index
            character_edits.append((start, end))
            byte_edits.append(
                (
                    len(source[:start].encode()),
                    len(source[:end].encode()),
                    replacement.encode(),
                )
            )
            native_edits.append(node.replace(replacement))
        last = -1
        for start, end in sorted(character_edits):
            if start < last or start == end == last:
                raise RWError("overlap")
            last = end
        expected = source.encode()
        for start, end, replacement in sorted(byte_edits, reverse=True):
            expected = expected[:start] + replacement + expected[end:]
        root_range = root.range()
        committed = (
            source[: root_range.start.index]
            + root.commit_edits(native_edits)
            + source[root_range.end.index :]
        )
        if committed.encode() != expected:
            raise RWError("binding_commit_contract_mismatch")
        return self.workspace.apply(path, version, byte_edits)


def binding_tools(workspace: Workspace) -> tuple[Tool, ...]:
    """Build independent opt-in native binding catalog entries."""
    binding = SgPython(workspace)
    string = {"type": "string"}
    strings = {"type": "array", "items": string, "minItems": 1}
    return (
        entry(
            "fs.read.sgpy.query",
            "sgpy_query",
            READ,
            binding.query,
            {
                "path": string,
                "rule": {"type": "object"},
                "language": string,
                "scope_ref": string,
            },
            ["path", "rule"],
            {"path": "sample.py", "rule": {"kind": "function_definition"}},
        ),
        entry(
            "fs.read.sgpy.inspect_node",
            "sgpy_inspect_node",
            READ,
            binding.inspect_node,
            {
                "node_ref": string,
                "field": string,
                "relation": {"enum": ["parent", "child"]},
                "child_index": {"type": "integer", "minimum": 0},
            },
            ["node_ref"],
            {"node_ref": "observed", "field": "body"},
        ),
        entry(
            "fs.write.sgpy.replace_nodes",
            "sgpy_replace_nodes",
            MUTATE,
            binding.replace_nodes,
            {"node_refs": strings, "replacements": strings},
            ["node_refs", "replacements"],
            {"node_refs": ["observed"], "replacements": ["return 2"]},
        ),
    )
