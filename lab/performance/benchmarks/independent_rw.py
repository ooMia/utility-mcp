"""Dirty-working-tree independent providers, using existing Python 3.15 only.

ASV's existing environment is deliberate: the uncommitted MVP must not be
misrepresented as a clean commit build. See the unique run provenance snapshot.
"""

import importlib.util
import json
import os
import sys
from collections.abc import Callable
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter_ns
from typing import TYPE_CHECKING, ClassVar

HAS_RW = importlib.util.find_spec("utility_mcp.tools.independent_rw") is not None
if TYPE_CHECKING or HAS_RW:
    from utility_mcp.tools.independent_rw import (
        AstGrepCLI,
        NativeFiles,
        TrailGraph,
        Workspace,
    )
    from utility_mcp.tools.sg_python import SgPython

SOURCE = "# 한글😀\r\n@decorator\r\ndef target(x):\r\n    value = x + 1\r\n    return value\r\n\r\nclass A:\r\n    def target(self): return 1\r\n\r\ndef caller(): return target(2)"
EXPECTED = {
    "function": SOURCE.replace(
        "def target(x):\r\n    value = x + 1\r\n    return value",
        "def target(x):\r\n    return x + 2",
    ),
    "body": SOURCE.replace("    value = x + 1\r\n    return value", "    return x + 2"),
    "expression": SOURCE.replace("x + 1", "x + 2"),
}


def prepare_binding() -> None:
    """Restore an operator-trusted binding target; ASV deliberately drops PYTHONPATH."""
    target = os.environ.get("UTILITY_MCP_AST_GREP_PY_PATH")
    if target and target not in sys.path:
        sys.path.insert(0, target)


def require_provider(provider: str) -> None:
    """Use ASV's skip convention for an unavailable optional provider."""
    if not HAS_RW:
        raise NotImplementedError("Provider absent from benchmarked revision")
    variables = {"trail": "UTILITY_MCP_TRAIL", "ast-grep-cli": "UTILITY_MCP_AST_GREP"}
    if provider in variables:
        path = os.environ.get(variables[provider])
        if not path or not Path(path).is_file() or not os.access(path, os.X_OK):
            raise NotImplementedError(f"{provider}: executable unavailable")
    if provider == "ast-grep-py":
        prepare_binding()
        if importlib.util.find_spec("ast_grep_py") is None:
            raise NotImplementedError("ast-grep-py: binding unavailable")


class Scenario:
    """The same source/expected byte oracle with provider-native operations."""

    def __init__(self, provider: str, root: Path) -> None:
        self.root = root
        self.target = root / "sample.py"
        self.target.write_bytes(SOURCE.encode())
        self.provider = provider
        workspace = Workspace(root)
        self.native = NativeFiles(workspace)
        self.calls = []
        self.build = None
        if provider == "native":
            self.api = self.native
        elif provider == "trail":
            self.api = TrailGraph(workspace, os.environ["UTILITY_MCP_TRAIL"])
            self.build = self.api.build(["sample.py"])
        elif provider == "ast-grep-py":
            prepare_binding()
            self.api = SgPython(workspace)
        else:
            self.api = AstGrepCLI(workspace, os.environ["UTILITY_MCP_AST_GREP"])

    def call(self, handler: Callable[..., dict], **args: object) -> dict:
        """Record actual JSON payload bytes at the adapter boundary, not wire bytes."""
        request_bytes = len(json.dumps(args, ensure_ascii=False).encode())
        start = perf_counter_ns()
        response = handler(**args)
        elapsed = perf_counter_ns() - start
        self.calls.append(
            {
                "operation": handler.__name__,
                "latency_ns": elapsed,
                "request_bytes": request_bytes,
                "response_bytes": len(
                    json.dumps(response, ensure_ascii=False).encode()
                ),
            }
        )
        return response

    def run(self, task: str) -> dict:  # explicit provider-native tasks
        """Discover, inspect, edit and read back; verify an independent byte oracle."""
        self.target.write_bytes(SOURCE.encode())
        self.calls = []
        start = perf_counter_ns()
        self.call(self.native.discover)
        if self.provider == "native":
            assert isinstance(self.api, NativeFiles)
            self.call(
                self.native.literal_search, path="sample.py", text="def target(x)"
            )
            first, last = {"function": (3, 5), "body": (4, 5), "expression": (4, 4)}[
                task
            ]
            observation = self.call(
                self.api.read_lines, path="sample.py", start=first, end=last
            )
            replacement = {
                "function": "def target(x):\r\n    return x + 2\r\n",
                "body": "    return x + 2\r\n",
                "expression": "    value = x + 2\r\n",
            }[task]
            receipt = self.call(
                self.api.replace_lines,
                read_ref=observation["read_ref"],
                replacement=replacement,
            )
        elif self.provider == "trail":
            assert isinstance(self.api, TrailGraph)
            # Raw graph lookup; unlike skeleton, preserves symbol IDs and typed edges.
            matches = [
                node
                for node in self.api.graph["nodes"]
                if node["name"] == "target" and node["kind"] == "function"
            ]
            symbol = next(node for node in matches if node["span"].startswith("L3-"))
            first, last = {"function": (3, 5), "body": (4, 5), "expression": (4, 4)}[
                task
            ]
            observation = self.call(
                self.api.inspect, symbol_id=symbol["id"], start=first, end=last
            )
            replacement = {
                "function": "def target(x):\r\n    return x + 2\r\n",
                "body": "    return x + 2\r\n",
                "expression": "    value = x + 2\r\n",
            }[task]
            receipt = self.call(
                self.api.replace_span,
                span_ref=observation["span_ref"],
                replacement=replacement,
            )
        elif self.provider == "ast-grep-py":
            assert isinstance(self.api, SgPython)
            found = self.call(
                self.api.query, path="sample.py", rule={"kind": "function_definition"}
            )
            function = next(
                node
                for node in found["nodes"]
                if node["text"].startswith("def target(x)")
            )
            if task == "function":
                node = function
                replacement = "def target(x):\r\n    return x + 2"
            elif task == "body":
                node = self.call(
                    self.api.inspect_node, node_ref=function["node_ref"], field="body"
                )
                replacement = "return x + 2"
            else:
                expression = self.call(
                    self.api.query,
                    path="sample.py",
                    rule={"pattern": "x + 1"},
                    scope_ref=function["node_ref"],
                )
                node = expression["nodes"][0]
                replacement = "x + 2"
            receipt = self.call(
                self.api.replace_nodes,
                node_refs=[node["node_ref"]],
                replacements=[replacement],
            )
        else:
            assert isinstance(self.api, AstGrepCLI)
            self.call(self.api.outline, path="sample.py")
            if task == "function":
                found = self.call(
                    self.api.query,
                    path="sample.py",
                    pattern="",
                    kind="function_definition",
                )
                match = next(
                    match
                    for match in found["matches"]
                    if match["text"].startswith("def target(x)")
                )
                receipt = self.call(
                    self.api.replace_node,
                    node_ref=match["node_ref"],
                    replacement="def target(x):\r\n    return x + 2",
                )
            elif task == "body":
                found = self.call(
                    self.api.scan,
                    path="sample.py",
                    rule={
                        "kind": "block",
                        "inside": {"kind": "function_definition", "field": "body"},
                    },
                )
                match = next(
                    match for match in found["matches"] if "value =" in match["text"]
                )
                receipt = self.call(
                    self.api.replace_node,
                    node_ref=match["node_ref"],
                    replacement="return x + 2",
                )
            else:
                found = self.call(
                    self.api.query, path="sample.py", pattern="x + 1", rewrite="x + 2"
                )
                receipt = self.call(
                    self.api.apply_candidate, candidate_ref=found["candidate_ref"]
                )
        readback = self.call(self.native.read_lines, path="sample.py")
        elapsed = perf_counter_ns() - start
        expected = EXPECTED[task].encode()
        actual = self.target.read_bytes()
        if (
            actual != expected
            or readback["source"].encode() != expected
            or not receipt["verified"]
        ):
            raise AssertionError((self.provider, task, actual, expected))
        return {
            "task_ns": elapsed,
            "calls": self.calls,
            "tool_calls": len(self.calls),
            "byte_exact": True,
            "outside_preserved": True,
            "unintentional_mutations": 0,
        }


class IndependentReadWrite:
    """Comparable three common Python tasks; graph build excluded and separate."""

    params = (
        ("native", "trail", "ast-grep-cli", "ast-grep-py"),
        ("function", "body", "expression"),
    )
    param_names: ClassVar = ["provider", "task"]
    number = 1
    repeat = 3
    warmup_time = 0

    def setup(self, provider: str, _task: str) -> None:
        """Create isolated fixtures; build Trail once outside the task timer."""
        self.temporary = TemporaryDirectory(prefix="utility-asv-")
        require_provider(provider)
        self.scenario = Scenario(provider, Path(self.temporary.name))

    def time_task(self, _provider: str, task: str) -> None:
        """Time the complete task including reset, discovery, write and read-back."""
        self.scenario.run(task)

    def teardown(self, _provider: str, _task: str) -> None:
        """Remove only this benchmark's temporary fixture."""
        self.temporary.cleanup()


class TrailBuild:
    """Cold structural index creation, explicitly separate from task latency."""

    number = 1
    repeat = 3
    warmup_time = 0

    def setup(self) -> None:
        """Create one original file outside measured build."""
        self.temporary = TemporaryDirectory(prefix="utility-asv-build-")
        require_provider("trail")
        self.root = Path(self.temporary.name)
        (self.root / "sample.py").write_bytes(SOURCE.encode())

    def time_build(self) -> None:
        """Build upstream graph in an isolated scope copy."""
        TrailGraph(Workspace(self.root), os.environ["UTILITY_MCP_TRAIL"]).build(
            ["sample.py"]
        )

    def teardown(self) -> None:
        """Remove the private fixture."""
        self.temporary.cleanup()


class MarkdownTask:
    """Document tasks with built-in Markdown grammar; no custom binary loaded."""

    params = (("native", "ast-grep-cli"), ("heading", "section"))
    param_names: ClassVar = ["provider", "task"]
    number = 1
    repeat = 3
    warmup_time = 0

    def setup(self, provider: str, _task: str) -> None:
        """Prepare a CRLF document with Unicode and an EOF without newline."""
        self.temporary = TemporaryDirectory(prefix="utility-asv-md-")
        require_provider(provider)
        self.root = Path(self.temporary.name)
        self.target = self.root / "doc.md"
        self.original = "# Intro\r\n한글😀\r\n\r\n# Next\r\nkeep"
        self.native = NativeFiles(Workspace(self.root))
        self.api = (
            self.native
            if provider == "native"
            else AstGrepCLI(Workspace(self.root), os.environ["UTILITY_MCP_AST_GREP"])
        )

    def time_edit(self, provider: str, task: str) -> None:
        """Observe a heading or section, replace, read back and compare full bytes."""
        self.target.write_bytes(self.original.encode())
        replacement = (
            "# Changed\r\n" if task == "heading" else "# Changed\r\nnew\r\n\r\n"
        )
        if provider == "native":
            observation = self.native.read_lines(
                "doc.md", 1, 1 if task == "heading" else 3
            )
            receipt = self.native.replace_lines(observation["read_ref"], replacement)
        else:
            assert isinstance(self.api, AstGrepCLI)
            found = self.api.query(
                "doc.md",
                "",
                language="markdown",
                kind="atx_heading" if task == "heading" else "section",
            )
            receipt = self.api.replace_node(
                found["matches"][0]["node_ref"], replacement
            )
        expected = self.original.replace(
            "# Intro\r\n" if task == "heading" else "# Intro\r\n한글😀\r\n\r\n",
            replacement,
            1,
        )
        if self.target.read_bytes() != expected.encode() or not receipt["verified"]:
            raise AssertionError("document byte mismatch")

    def teardown(self, _provider: str, _task: str) -> None:
        """Remove this document fixture."""
        self.temporary.cleanup()


class NativeTomlTask:
    """TOML line baseline only; no claim of structural TOML support."""

    params = ("key", "value")
    param_names: ClassVar = ["task"]
    number = 1
    repeat = 3
    warmup_time = 0

    def setup(self, _task: str) -> None:
        """Prepare existing config text."""
        self.temporary = TemporaryDirectory(prefix="utility-asv-toml-")
        require_provider("native")
        self.root = Path(self.temporary.name)
        self.target = self.root / "config.toml"
        self.original = '[tool]\r\nkey = "한글😀"\r\nother = 2'
        self.native = NativeFiles(Workspace(self.root))

    def time_edit(self, task: str) -> None:
        """Replace an observed complete line and independently compare bytes."""
        self.target.write_bytes(self.original.encode())
        observation = self.native.read_lines("config.toml", 2, 2)
        replacement = (
            'renamed = "한글😀"\r\n' if task == "key" else 'key = "changed"\r\n'
        )
        self.native.replace_lines(observation["read_ref"], replacement)
        expected = "[tool]\r\n" + replacement + "other = 2"
        if self.target.read_bytes() != expected.encode():
            raise AssertionError("TOML line mismatch")

    def teardown(self, _task: str) -> None:
        """Remove this config fixture."""
        self.temporary.cleanup()


class CrossFileCalls:
    """Only Trail supports typed cross-file graph traversal in this implementation."""

    number = 1
    repeat = 3
    warmup_time = 0

    def setup(self) -> None:
        """Build two-file graph outside the query timer."""
        self.temporary = TemporaryDirectory(prefix="utility-asv-calls-")
        require_provider("trail")
        root = Path(self.temporary.name)
        (root / "callee.py").write_bytes(b"def target(x): return x + 1\n")
        (root / "caller.py").write_bytes(
            b"from callee import target\ndef invoke(): return target(2)\n"
        )
        self.api = TrailGraph(Workspace(root), os.environ["UTILITY_MCP_TRAIL"])
        self.api.build(["callee.py", "caller.py"])

    def time_related(self) -> None:
        """Return typed edges with freshness validation and validate the expected call."""
        result = self.api.related("callee.py#target")
        if not any(
            edge["relation"] == "calls" and edge["source"] == "caller.py#invoke"
            for edge in result["edges"]
        ):
            raise AssertionError("missing cross-file call")

    def teardown(self) -> None:
        """Remove the graph source fixture."""
        self.temporary.cleanup()


class MultiplePatterns:
    """Native structural multi-match edits, without a common provider schema."""

    params = ("ast-grep-cli", "ast-grep-py")
    param_names: ClassVar = ["provider"]
    number = 1
    repeat = 3
    warmup_time = 0

    def setup(self, provider: str) -> None:
        """Prepare two call expressions on the same line."""
        self.temporary = TemporaryDirectory(prefix="utility-asv-multiple-")
        require_provider(provider)
        self.root = Path(self.temporary.name)
        self.target = self.root / "sample.py"
        self.original = "# 한글😀\r\na = f(1); b = f(2)"
        prepare_binding()
        self.api = (
            AstGrepCLI(Workspace(self.root), os.environ["UTILITY_MCP_AST_GREP"])
            if provider == "ast-grep-cli"
            else SgPython(Workspace(self.root))
        )

    def time_rewrite(self, provider: str) -> None:
        """Rewrite all matches and verify no unintended bytes changed."""
        self.target.write_bytes(self.original.encode())
        if provider == "ast-grep-cli":
            assert isinstance(self.api, AstGrepCLI)
            found = self.api.query("sample.py", "f($A)", "g($A)")
            self.api.apply_candidate(found["candidate_ref"])
        else:
            assert isinstance(self.api, SgPython)
            found = self.api.query("sample.py", {"pattern": "f($A)"})
            self.api.replace_nodes(
                [node["node_ref"] for node in found["nodes"]],
                [node["text"].replace("f(", "g(", 1) for node in found["nodes"]],
            )
        if self.target.read_bytes() != self.original.replace("f(", "g(").encode():
            raise AssertionError("multiple rewrite mismatch")

    def teardown(self, _provider: str) -> None:
        """Remove the private source fixture."""
        self.temporary.cleanup()


class TrailRefresh:
    """Explicit source update followed by this adapter's full scope rebuild."""

    number = 1
    repeat = 3
    warmup_time = 0

    def setup(self) -> None:
        """Observe an index before an external file change."""
        self.temporary = TemporaryDirectory(prefix="utility-asv-refresh-")
        require_provider("trail")
        self.root = Path(self.temporary.name)
        self.target = self.root / "sample.py"
        self.target.write_bytes(b"def target(x): return x + 1\n")
        self.api = TrailGraph(Workspace(self.root), os.environ["UTILITY_MCP_TRAIL"])
        self.api.build(["sample.py"])
        self.target.write_bytes(b"def target(x): return x + 2\n")

    def time_rebuild_after_change(self) -> None:
        """Rebuild an updated scope; not an upstream incremental cache benchmark."""
        self.api.build(["sample.py"])
        observed = self.api.inspect("sample.py#target")
        if "x + 2" not in observed["source"]:
            raise AssertionError("refresh missed updated source")

    def teardown(self) -> None:
        """Remove the private changed fixture."""
        self.temporary.cleanup()
