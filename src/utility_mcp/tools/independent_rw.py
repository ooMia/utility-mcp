"""Independent native-line, Trail-graph and ast-grep-CLI contracts.

Only workspace snapshots and guarded byte writes are shared. CLI processes run in
private temporary directories, receive no update flags, and never load workspace
configuration or custom native grammars.
"""

import ast
import io
import json
import os
import re
import stat
import subprocess
from difflib import unified_diff
from hashlib import sha256
from pathlib import Path
from tempfile import NamedTemporaryFile, TemporaryDirectory
from threading import RLock
from time import perf_counter_ns
from uuid import uuid4

from utility_mcp.registry import Object, Tool

MAX_FILE_BYTES = 8 * 1024 * 1024
MAX_DISCOVERY = 1000
MAX_TRAIL_SCOPE = 100


class RWError(Exception):
    """An independent read/write operation was rejected."""


class Workspace:
    """Constrain existing UTF-8 files and atomically apply observed byte ranges.

    Locks serialize this instance only. The last version check and rename are not
    an OS compare-and-swap against external writers; the root must be trusted.
    """

    def __init__(self, root: Path) -> None:
        self.root = root.resolve(strict=True)
        if not self.root.is_dir():
            raise RWError("invalid_root")
        self.lock = RLock()

    def path(self, path: str) -> Path:
        """Resolve a regular, non-symlink file beneath the workspace."""
        relative = Path(path)
        if (
            not relative.parts
            or relative.is_absolute()
            or any(
                part in ("..", ".git", ".venv", ".aws", ".codex", ".agents")
                or part.startswith(".env")
                for part in relative.parts
            )
        ):
            raise RWError("invalid_path")
        target = self.root / relative
        if target.resolve() != target or not target.is_file():
            raise RWError("invalid_path")
        if target.stat().st_size > MAX_FILE_BYTES:
            raise RWError("file_too_large")
        return target

    def read(self, path: str) -> tuple[bytes, str]:
        """Read original bytes with a whole-file digest."""
        data = self.path(path).read_bytes()
        data.decode("utf-8")
        if b"\0" in data:
            raise RWError("binary_file")
        return data, sha256(data).hexdigest()

    def apply(  # noqa: C901, PLR0912 - guarded transaction
        self, path: str, version: str, edits: list[tuple[int, int, bytes]]
    ) -> Object:
        """Reject stale/overlapping edits, replace atomically, and verify read-back."""
        with self.lock:
            original, current = self.read(path)
            if current != version:
                raise RWError("stale_observation")
            ordered = sorted(edits)
            last = -1
            for start, end, replacement in ordered:
                if not 0 <= start <= end <= len(original):
                    raise RWError("invalid_range")
                if start < last or (start == end == last):
                    raise RWError("overlap")
                original[:start].decode("utf-8")
                original[:end].decode("utf-8")
                replacement.decode("utf-8")
                last = end
            if not ordered:
                raise RWError("empty_candidate")
            updated = original
            for start, end, replacement in reversed(ordered):
                updated = updated[:start] + replacement + updated[end:]
            if len(updated) > MAX_FILE_BYTES:
                raise RWError("file_too_large")
            if b"\0" in updated:
                raise RWError("binary_file")
            if Path(path).suffix == ".py":
                ast.parse(updated.decode("utf-8"))
            target = self.path(path)
            temporary = None
            try:
                if updated != original:
                    with NamedTemporaryFile(dir=target.parent, delete=False) as handle:
                        temporary = Path(handle.name)
                        handle.write(updated)
                        handle.flush()
                        os.fsync(handle.fileno())
                    temporary.chmod(stat.S_IMODE(target.stat().st_mode))
                    if self.read(path)[1] != version:
                        raise RWError("stale_observation")
                    temporary.replace(self.path(path))
                actual, after = self.read(path)
            finally:
                if temporary is not None:
                    temporary.unlink(missing_ok=True)
            return {
                "receipt_id": uuid4().hex,
                "path": path,
                "version_before": version,
                "version_after": after,
                "changed": updated != original,
                "verified": actual == updated,
                "outcome": "applied" if actual == updated else "applied_unverified",
                "source": actual.decode("utf-8"),
                "diff": "".join(
                    unified_diff(
                        original.decode("utf-8").splitlines(keepends=True),
                        updated.decode("utf-8").splitlines(keepends=True),
                        fromfile=f"a/{path}",
                        tofile=f"b/{path}",
                    )
                ),
                "edit_count": len(ordered),
            }


def line_offsets(data: bytes, start: int, end: int) -> tuple[int, int]:
    """Map one-based inclusive physical lines to a half-open UTF-8 byte range."""
    lines = io.StringIO(data.decode("utf-8"), newline="").readlines()
    if not 1 <= start <= end <= len(lines):
        raise RWError("invalid_lines")
    return len("".join(lines[: start - 1]).encode()), len("".join(lines[:end]).encode())


class NativeFiles:
    """Native original-file lines and literal search, independent of symbols."""

    def __init__(self, workspace: Workspace) -> None:
        self.workspace = workspace
        self.refs: dict[str, tuple[str, str, int, int]] = {}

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
        matches: list[Object],
        duration: int,
        *,
        rewrite: bool,
    ) -> Object:
        edits = []
        for match in matches:
            offsets = match["range"]["byteOffset"]
            start, end = offsets["start"], offsets["end"]
            if data[start:end].decode() != match["text"]:
                raise RWError("offset_contract_mismatch")
            reference = uuid4().hex
            self.nodes[reference] = (path, version, start, end)
            match["node_ref"] = reference
            if rewrite:
                replacement = match["replacementOffsets"]
                edits.append(
                    (
                        replacement["start"],
                        replacement["end"],
                        match["replacement"].encode(),
                    )
                )
        candidate = uuid4().hex
        if rewrite:
            self.candidates[candidate] = (path, version, edits)
        return {
            "path": path,
            "version": version,
            "matches": matches,
            "candidate_ref": candidate if rewrite else None,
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


class TrailGraph:
    """Upstream graph over an explicit isolated Python scope with adapter writes."""

    def __init__(self, workspace: Workspace, executable: str) -> None:
        self.workspace = workspace
        self.executable = str(Path(executable).absolute())
        self.graph: Object = {"nodes": [], "edges": []}
        self.versions: dict[str, str] = {}
        self.lines = NativeFiles(workspace)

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
            graph = json.loads(
                (Path(isolated) / "graft/.graph/wiring.json").read_bytes()
            )
            generated = [
                {"path": p.relative_to(isolated).as_posix(), "bytes": p.stat().st_size}
                for p in Path(isolated).rglob("*")
                if p.is_file() and p.relative_to(isolated).as_posix() not in snapshots
            ]
        self.graph = graph
        self.versions = {path: version for path, (_, version) in snapshots.items()}
        self._fresh()
        return {
            **graph,
            "scope": paths,
            "build_ns": duration,
            "generated_files": generated,
            "index_location": "temporary copy (removed)",
            "write_api": "adapter line replacement",
        }

    def _fresh(self) -> None:
        if not self.versions:
            raise RWError("missing_index")
        if any(
            self.workspace.read(path)[1] != version
            for path, version in self.versions.items()
        ):
            raise RWError("stale_index")

    def related(self, symbol_id: str, direction: str = "in") -> Object:
        """Return typed raw edges with confidence; no individual call-site offsets."""
        self._fresh()
        if direction not in ("in", "out"):
            raise RWError("invalid_direction")
        if sum(node["id"] == symbol_id for node in self.graph["nodes"]) != 1:
            raise RWError("ambiguous_or_unknown_symbol")
        key = "target" if direction == "in" else "source"
        edges = [edge for edge in self.graph["edges"] if edge[key] == symbol_id]
        return {"symbol_id": symbol_id, "edges": edges}

    def inspect(self, symbol_id: str, start: int = 0, end: int = 0) -> Object:
        """Observe original inclusive source lines, never graph body_text."""
        self._fresh()
        nodes = [node for node in self.graph["nodes"] if node["id"] == symbol_id]
        if len(nodes) != 1:
            raise RWError("ambiguous_or_unknown_symbol")
        node = nodes[0]
        span = re.fullmatch(r"L(\d+)-L(\d+)", node["span"])
        if span is None or node["path"] not in self.versions:
            raise RWError("invalid_graph_span")
        first, last = map(int, span.groups())
        start, end = start or first, end or last
        if not first <= start <= end <= last:
            raise RWError("outside_symbol_span")
        observed = self.lines.read_lines(node["path"], start, end)
        if observed["version"] != self.versions[node["path"]]:
            raise RWError("stale_index")
        reference = observed.pop("read_ref")
        return {**observed, "span_ref": reference, "node": node}

    def replace_span(self, span_ref: str, replacement: str) -> Object:
        """Adapter-owned replacement of inspected source lines; invalidates graph."""
        self._fresh()
        return self.lines.replace_lines(span_ref, replacement)


def entry(
    tid: str, handler: object, properties: Object, required: list[str], example: Object
) -> Tool:
    """Build one independent catalog contract with an explicit input schema."""
    return Tool(
        tid,
        handler.__doc__ or tid,
        ("read-write",),
        {
            "type": "object",
            "properties": properties,
            "required": required,
            "additionalProperties": False,
        },
        example,
        handler,
    )


def independent_tools(
    root: Path, ast_grep: str | None = None, trail: str | None = None
) -> tuple[Tool, ...]:
    """Register only explicitly enabled operator executables, using unique tids."""
    workspace = Workspace(root)
    native = NativeFiles(workspace)
    string = {"type": "string"}
    integer = {"type": "integer", "minimum": 0}
    tools = [
        entry("native_discover", native.discover, {}, [], {}),
        entry(
            "native_read_lines",
            native.read_lines,
            {"path": string, "start": integer, "end": integer},
            ["path"],
            {"path": "sample.py"},
        ),
        entry(
            "native_literal_search",
            native.literal_search,
            {"path": string, "text": string},
            ["path", "text"],
            {"path": "sample.py", "text": "target"},
        ),
        entry(
            "native_replace_lines",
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
                "sg_outline",
                cli.outline,
                {"path": string, "language": string},
                ["path"],
                {"path": "sample.py"},
            ),
            entry(
                "sg_query",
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
                "sg_scan",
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
                "sg_replace_node",
                cli.replace_node,
                {"node_ref": string, "replacement": string},
                ["node_ref", "replacement"],
                {"node_ref": "observed", "replacement": "2"},
            ),
            entry(
                "sg_apply_candidate",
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
                "trail_build_scope",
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
                "trail_related",
                graph.related,
                {"symbol_id": string, "direction": {"enum": ["in", "out"]}},
                ["symbol_id"],
                {"symbol_id": "sample.py#target"},
            ),
            entry(
                "trail_inspect_span",
                graph.inspect,
                {"symbol_id": string, "start": integer, "end": integer},
                ["symbol_id"],
                {"symbol_id": "sample.py#target"},
            ),
            entry(
                "trail_replace_span",
                graph.replace_span,
                {"span_ref": string, "replacement": string},
                ["span_ref", "replacement"],
                {"span_ref": "observed", "replacement": "def target(): pass\n"},
            ),
        ]
    if os.environ.get("UTILITY_MCP_SG_PY") == "1":
        from utility_mcp.tools.sg_python import binding_tools  # noqa: PLC0415 - optional native dependency

        tools.extend(binding_tools(workspace))
    return tuple(tools)
