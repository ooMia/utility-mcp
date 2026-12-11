"""Independent native-line, Trail-graph and ast-grep-CLI contracts.

Only workspace snapshots and guarded byte writes are shared. CLI processes run in
private temporary directories, receive no update flags, and never load workspace
configuration or custom native grammars.
"""

import io
import json
import os
import re
import subprocess
from dataclasses import dataclass
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Lock
from time import perf_counter_ns
from uuid import uuid4

from utility_mcp.registry import MUTATE, READ, Object, Tool
from utility_mcp.tools.registration import entry
from utility_mcp.tools.sg_python import binding_tools
from utility_mcp.tools.verify_structure import PROPERTIES, verify
from utility_mcp.tools.workspace import RWError, Workspace, line_offsets

MAX_DISCOVERY = 1000
MAX_TRAIL_SCOPE = 100
UTF8_CONTINUATION_BYTES = range(0x80, 0xC0)


class NativeFiles:
    """Native original-file lines and literal search, independent of symbols."""

    def __init__(self, workspace: Workspace) -> None:
        self.workspace = workspace
        self.refs: dict[str, tuple[str, str, int, int]] = {}

    def verify_structure(
        self,
        path: str,
        expected_version: str,
        checks: list[Object],
        evidence_limit: int = 3,
    ) -> Object:
        """Verify version-bound Python compilation and syntactic direct calls."""
        return verify(self.workspace, path, expected_version, checks, evidence_limit)

    def discover(self) -> Object:
        """List accessible non-hidden regular files without following symlinks."""
        paths = []
        for parent, dirs, files in os.walk(self.workspace.root, followlinks=False):
            dirs[:] = sorted(
                d
                for d in dirs
                if not d.startswith(".") and not (Path(parent) / d).is_symlink()
            )
            for name in sorted(files):
                if name.startswith("."):
                    continue
                relative = (
                    (Path(parent) / name).relative_to(self.workspace.root).as_posix()
                )
                try:
                    self.workspace.path(relative)
                except RWError:
                    continue
                paths.append(relative)
                if len(paths) >= MAX_DISCOVERY:
                    return {"paths": paths, "complete": False}
        return {"paths": paths, "complete": True}

    def read_lines(self, path: str, start: int = 1, end: int = 0) -> Object:
        """Observe complete physical lines; end=0 selects the entire file."""
        data, version = self.workspace.read(path)
        end = end or len(io.StringIO(data.decode(), newline="").readlines())
        if not data and start == 1 and end == 0:
            begin, stop = 0, 0
        else:
            begin, stop = line_offsets(data, start, end)
        reference = uuid4().hex
        self.refs[reference] = (path, version, begin, stop)
        return {
            "path": path,
            "version": version,
            "start": start,
            "end": end,
            "source": data[begin:stop].decode(),
            "read_ref": reference,
        }

    def literal_search(self, path: str, text: str) -> Object:
        """Find literal text in physical lines without regex or structural claims."""
        if not text:
            raise RWError("empty_literal")
        data, version = self.workspace.read(path)
        return {
            "path": path,
            "version": version,
            "matches": [
                {"line": i, "text": line}
                for i, line in enumerate(
                    io.StringIO(data.decode(), newline="").readlines(), 1
                )
                if text in line
            ],
        }

    def replace_lines(self, read_ref: str, replacement: str) -> Object:
        """Replace precisely the observed lines; newline bytes are caller-owned."""
        if read_ref not in self.refs:
            raise RWError("unknown_read_ref")
        path, version, start, end = self.refs[read_ref]
        return self.workspace.apply(path, version, [(start, end, replacement.encode())])


def run_json(
    executable: str, arguments: list[str], cwd: str, source: bytes | None = None
) -> tuple[object, int]:
    """Run a bounded fixed-argument CLI in isolation, allowing no-match exit 1."""
    start = perf_counter_ns()
    result = subprocess.run(  # noqa: S603 - operator executable, fixed subcommands
        [executable, *arguments],
        cwd=cwd,
        input=source,
        capture_output=True,
        check=False,
        timeout=60,
    )
    if result.returncode not in (0, 1):
        raise RWError(
            f"cli_failed:{result.returncode}:{result.stderr.decode(errors='replace')[:500]}"
        )
    try:
        value = json.loads(result.stdout)
    except ValueError:
        raise RWError(
            f"invalid_cli_json:{result.stderr.decode(errors='replace')[:500]}"
        ) from None
    return value, perf_counter_ns() - start


def _cli_byte_range(value: object, data: bytes) -> tuple[int, int]:
    if not isinstance(value, dict):
        raise RWError("invalid_cli_json:expected_byte_range")
    start, end = value.get("start"), value.get("end")
    if type(start) is not int or type(end) is not int:
        raise RWError("invalid_cli_json:expected_byte_range")
    if not 0 <= start <= end <= len(data):
        raise RWError("offset_contract_mismatch")
    # Workspace.read validated UTF-8, so continuation bytes cannot start a span
    # or immediately follow its last byte.
    if any(
        offset < len(data) and data[offset] in UTF8_CONTINUATION_BYTES
        for offset in (start, end)
    ):
        raise RWError("offset_contract_mismatch")
    return start, end


def _cli_rewrite(match: Object, data: bytes) -> tuple[int, int, bytes]:
    replacement = match.get("replacement")
    if not isinstance(replacement, str):
        raise RWError("invalid_cli_json:expected_rewrite")
    start, end = _cli_byte_range(match.get("replacementOffsets"), data)
    try:
        return start, end, replacement.encode()
    except UnicodeEncodeError:
        raise RWError("invalid_cli_json:expected_rewrite") from None


class AstGrepCLI:
    """Upstream stdin JSON node ranges and rewrite candidates, not Symbol API."""

    def __init__(self, workspace: Workspace, executable: str) -> None:
        self.workspace = workspace
        self.executable = str(Path(executable).resolve(strict=True))
        self.nodes: dict[str, tuple[str, str, int, int]] = {}
        self.candidates: dict[str, tuple[str, str, list[tuple[int, int, bytes]]]] = {}

    def outline(self, path: str, language: str = "python") -> Object:
        """Return upstream outline JSON for an original-source stdin snapshot."""
        data, version = self.workspace.read(path)
        with TemporaryDirectory(prefix="utility-sg-") as isolated:
            value, duration = run_json(
                self.executable,
                ["outline", "--stdin", "--lang", language, "--json=compact"],
                isolated,
                data,
            )
        return {"path": path, "version": version, "outline": value, "cli_ns": duration}

    def query(
        self,
        path: str,
        pattern: str,
        rewrite: str | None = None,
        language: str = "python",
        kind: str = "",
    ) -> Object:
        """Return upstream matches and observed byte-node refs or rewrite candidate."""
        data, version = self.workspace.read(path)
        arguments = ["run", "--stdin", "--lang", language, "--json=compact"]
        arguments += ["--kind", kind] if kind else ["--pattern", pattern]
        if rewrite is not None:
            arguments += ["--rewrite", rewrite]
        with TemporaryDirectory(prefix="utility-sg-") as isolated:
            matches, duration = run_json(self.executable, arguments, isolated, data)
        return self._capture(
            path, version, data, matches, duration, rewrite=rewrite is not None
        )

    def scan(
        self, path: str, rule: Object, fix: str | None = None, language: str = "python"
    ) -> Object:
        """Run an inline structural rule; never load project rules or native grammars."""
        data, version = self.workspace.read(path)
        config = {
            "id": "observed",
            "language": language,
            "rule": rule,
            "severity": "hint",
            "message": "observed",
        }
        if fix is not None:
            config["fix"] = fix
        with TemporaryDirectory(prefix="utility-sg-") as isolated:
            matches, duration = run_json(
                self.executable,
                [
                    "scan",
                    "--stdin",
                    "--inline-rules",
                    json.dumps(config),
                    "--json=compact",
                ],
                isolated,
                data,
            )
        return self._capture(
            path, version, data, matches, duration, rewrite=fix is not None
        )

    def _capture(  # noqa: PLR0913 - CLI snapshot capture
        self,
        path: str,
        version: str,
        data: bytes,
        matches: object,
        duration: int,
        *,
        rewrite: bool,
    ) -> Object:
        if not isinstance(matches, list):
            raise RWError("invalid_cli_json:expected_match_array")
        validated: list[tuple[Object, int, int]] = []
        edits: list[tuple[int, int, bytes]] = []
        for match in matches:
            if not isinstance(match, dict):
                raise RWError("invalid_cli_json:expected_match")
            text, location = match.get("text"), match.get("range")
            if not isinstance(text, str) or not isinstance(location, dict):
                raise RWError("invalid_cli_json:expected_match")
            start, end = _cli_byte_range(location.get("byteOffset"), data)
            if data[start:end].decode() != text:
                raise RWError("offset_contract_mismatch")
            validated.append((match, start, end))
            if rewrite:
                edits.append(_cli_rewrite(match, data))

        captured = []
        for match, start, end in validated:
            reference = uuid4().hex
            self.nodes[reference] = (path, version, start, end)
            captured.append({**match, "node_ref": reference})
        candidate = None
        if rewrite:
            candidate = uuid4().hex
            self.candidates[candidate] = (path, version, edits)
        return {
            "path": path,
            "version": version,
            "matches": captured,
            "candidate_ref": candidate,
            "cli_ns": duration,
        }

    def replace_node(self, node_ref: str, replacement: str) -> Object:
        """Replace one observed CLI node with literal text, without interpolation."""
        if node_ref not in self.nodes:
            raise RWError("unknown_node_ref")
        path, version, start, end = self.nodes[node_ref]
        return self.workspace.apply(path, version, [(start, end, replacement.encode())])

    def apply_candidate(self, candidate_ref: str) -> Object:
        """Apply all observed rewrite offsets, rejecting nested or duplicate ranges."""
        if candidate_ref not in self.candidates:
            raise RWError("unknown_candidate_ref")
        path, version, edits = self.candidates[candidate_ref]
        return self.workspace.apply(path, version, edits)


def _checked_trail_graph(graph: object) -> Object:
    if not isinstance(graph, dict):
        raise RWError("invalid_trail_graph")
    nodes, edges = graph.get("nodes"), graph.get("edges")
    if not isinstance(nodes, list) or not isinstance(edges, list):
        raise RWError("invalid_trail_graph")
    if any(
        not isinstance(node, dict) or not isinstance(node.get("id"), str)
        for node in nodes
    ):
        raise RWError("invalid_trail_graph")
    if any(
        not isinstance(edge, dict)
        or not isinstance(edge.get("source"), str)
        or not isinstance(edge.get("target"), str)
        for edge in edges
    ):
        raise RWError("invalid_trail_graph")
    return graph


@dataclass(frozen=True, slots=True)
class _TrailSnapshot:
    graph: Object
    versions: dict[str, str]
    lines: NativeFiles


class TrailGraph:
    """Upstream graph over an explicit isolated Python scope with adapter writes."""

    def __init__(self, workspace: Workspace, executable: str) -> None:
        self.workspace = workspace
        self.executable = str(Path(executable).absolute())
        self._snapshot: _TrailSnapshot | None = None
        self._publication_lock = Lock()

    def build(self, paths: list[str]) -> Object:
        """Build only the explicit Python scope in a temporary copy; no deep/LLM pass."""
        if not paths or len(paths) != len(set(paths)) or len(paths) > MAX_TRAIL_SCOPE:
            raise RWError("invalid_scope")
        snapshots = {}
        for path in paths:
            if Path(path).suffix != ".py":
                raise RWError("unsupported_trail_scope")
            snapshots[path] = self.workspace.read(path)
        with TemporaryDirectory(prefix="utility-trail-") as isolated:
            for path, (data, _) in snapshots.items():
                copy = Path(isolated) / path
                copy.parent.mkdir(parents=True, exist_ok=True)
                copy.write_bytes(data)
            start = perf_counter_ns()
            result = subprocess.run(  # noqa: S603 - fixed structural build, isolated copy
                [
                    self.executable,
                    "build",
                    isolated,
                    "--no-gitignore",
                    "--no-ignore",
                    "--strict",
                ],
                cwd=isolated,
                capture_output=True,
                check=False,
                timeout=60,
                env={**os.environ, "GRAFT_TELEMETRY": "0"},
            )
            duration = perf_counter_ns() - start
            if result.returncode:
                raise RWError(
                    "trail_build_failed:" + result.stderr.decode(errors="replace")[:500]
                )
            graph = _checked_trail_graph(
                json.loads((Path(isolated) / "graft/.graph/wiring.json").read_bytes())
            )
            generated = [
                {"path": p.relative_to(isolated).as_posix(), "bytes": p.stat().st_size}
                for p in Path(isolated).rglob("*")
                if p.is_file() and p.relative_to(isolated).as_posix() not in snapshots
            ]
        candidate = _TrailSnapshot(
            graph=graph,
            versions={path: version for path, (_, version) in snapshots.items()},
            lines=NativeFiles(self.workspace),
        )
        with self._publication_lock:
            self._snapshot = self._fresh(candidate)
        return {
            **graph,
            "scope": paths,
            "build_ns": duration,
            "generated_files": generated,
            "index_location": "temporary copy (removed)",
            "write_api": "adapter line replacement",
        }

    def _fresh(self, snapshot: _TrailSnapshot | None) -> _TrailSnapshot:
        if snapshot is None:
            raise RWError("missing_index")
        if any(
            self.workspace.read(path)[1] != version
            for path, version in snapshot.versions.items()
        ):
            raise RWError("stale_index")
        return snapshot

    def related(self, symbol_id: str, direction: str = "in") -> Object:
        """Return typed raw edges with confidence; no individual call-site offsets."""
        snapshot = self._fresh(self._snapshot)
        if direction not in ("in", "out"):
            raise RWError("invalid_direction")
        if sum(node["id"] == symbol_id for node in snapshot.graph["nodes"]) != 1:
            raise RWError("ambiguous_or_unknown_symbol")
        key = "target" if direction == "in" else "source"
        edges = [edge for edge in snapshot.graph["edges"] if edge[key] == symbol_id]
        return {"symbol_id": symbol_id, "edges": edges}

    def inspect(self, symbol_id: str, start: int = 0, end: int = 0) -> Object:
        """Observe original inclusive source lines, never graph body_text."""
        snapshot = self._fresh(self._snapshot)
        nodes = [node for node in snapshot.graph["nodes"] if node["id"] == symbol_id]
        if len(nodes) != 1:
            raise RWError("ambiguous_or_unknown_symbol")
        node = nodes[0]
        span_text, path = node.get("span"), node.get("path")
        span = (
            re.fullmatch(r"L(\d+)-L(\d+)", span_text)
            if isinstance(span_text, str)
            else None
        )
        if span is None or not isinstance(path, str) or path not in snapshot.versions:
            raise RWError("invalid_graph_span")
        first, last = map(int, span.groups())
        start, end = start or first, end or last
        if not first <= start <= end <= last:
            raise RWError("outside_symbol_span")
        observed = snapshot.lines.read_lines(path, start, end)
        if observed["version"] != snapshot.versions[path]:
            raise RWError("stale_index")
        reference = observed.pop("read_ref")
        return {**observed, "span_ref": reference, "node": node}

    def replace_span(self, span_ref: str, replacement: str) -> Object:
        """Adapter-owned replacement of inspected source lines; invalidates graph."""
        with self._publication_lock:
            snapshot = self._fresh(self._snapshot)
            return snapshot.lines.replace_lines(span_ref, replacement)


def independent_tools(
    root: Path, ast_grep: str | None = None, trail: str | None = None
) -> tuple[Tool, ...]:
    """Register only explicitly enabled operator executables, using unique tids."""
    workspace = Workspace(root)
    native = NativeFiles(workspace)
    string = {"type": "string"}
    integer = {"type": "integer", "minimum": 0}
    tools = [
        entry(
            "fs.read.native.discover",
            "native_discover",
            READ,
            native.discover,
            {},
            [],
            {},
        ),
        entry(
            "fs.read.native.lines",
            "native_read_lines",
            READ,
            native.read_lines,
            {"path": string, "start": integer, "end": integer},
            ["path"],
            {"path": "sample.py"},
        ),
        entry(
            "fs.read.native.literal_search",
            "native_literal_search",
            READ,
            native.literal_search,
            {"path": string, "text": string},
            ["path", "text"],
            {"path": "sample.py", "text": "target"},
        ),
        entry(
            "fs.read.native.verify_structure",
            "native_verify_structure",
            READ,
            native.verify_structure,
            PROPERTIES,
            ["path", "expected_version", "checks"],
            {
                "path": "sample.py",
                "expected_version": "0" * 64,
                "checks": [
                    {"id": "syntax", "kind": "python.compiles", "expected": True},
                    {
                        "id": "calls",
                        "kind": "python.direct_call_count",
                        "callee": "target",
                        "expected": 0,
                    },
                ],
            },
        ),
        entry(
            "fs.write.native.replace_lines",
            "native_replace_lines",
            MUTATE,
            native.replace_lines,
            {"read_ref": string, "replacement": string},
            ["read_ref", "replacement"],
            {"read_ref": "observed", "replacement": "value = 2"},
        ),
    ]
    if ast_grep:
        cli = AstGrepCLI(workspace, ast_grep)
        tools += [
            entry(
                "fs.read.ast_grep.outline",
                "sg_outline",
                READ,
                cli.outline,
                {"path": string, "language": string},
                ["path"],
                {"path": "sample.py"},
            ),
            entry(
                "fs.read.ast_grep.query",
                "sg_query",
                READ,
                cli.query,
                {
                    "path": string,
                    "pattern": string,
                    "rewrite": string,
                    "language": string,
                    "kind": string,
                },
                ["path", "pattern"],
                {"path": "sample.py", "pattern": "$A + $B"},
            ),
            entry(
                "fs.read.ast_grep.scan",
                "sg_scan",
                READ,
                cli.scan,
                {
                    "path": string,
                    "rule": {"type": "object"},
                    "fix": string,
                    "language": string,
                },
                ["path", "rule"],
                {"path": "sample.py", "rule": {"kind": "return_statement"}},
            ),
            entry(
                "fs.write.ast_grep.replace_node",
                "sg_replace_node",
                MUTATE,
                cli.replace_node,
                {"node_ref": string, "replacement": string},
                ["node_ref", "replacement"],
                {"node_ref": "observed", "replacement": "2"},
            ),
            entry(
                "fs.write.ast_grep.apply_candidate",
                "sg_apply_candidate",
                MUTATE,
                cli.apply_candidate,
                {"candidate_ref": string},
                ["candidate_ref"],
                {"candidate_ref": "observed"},
            ),
        ]
    if trail:
        graph = TrailGraph(workspace, trail)
        tools += [
            entry(
                "fs.index.trail.build_scope",
                "trail_build_scope",
                MUTATE,
                graph.build,
                {
                    "paths": {
                        "type": "array",
                        "items": string,
                        "minItems": 1,
                        "maxItems": 100,
                    }
                },
                ["paths"],
                {"paths": ["sample.py"]},
            ),
            entry(
                "fs.read.trail.related",
                "trail_related",
                READ,
                graph.related,
                {"symbol_id": string, "direction": {"enum": ["in", "out"]}},
                ["symbol_id"],
                {"symbol_id": "sample.py#target"},
            ),
            entry(
                "fs.read.trail.inspect_span",
                "trail_inspect_span",
                READ,
                graph.inspect,
                {"symbol_id": string, "start": integer, "end": integer},
                ["symbol_id"],
                {"symbol_id": "sample.py#target"},
            ),
            entry(
                "fs.write.trail.replace_span",
                "trail_replace_span",
                MUTATE,
                graph.replace_span,
                {"span_ref": string, "replacement": string},
                ["span_ref", "replacement"],
                {"span_ref": "observed", "replacement": "def target(): pass\n"},
            ),
        ]
    if os.environ.get("UTILITY_MCP_SG_PY") == "1":
        tools.extend(binding_tools(workspace))
    return tuple(tools)
