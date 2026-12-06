"""Versioned inspection and replacement of top-level Python functions."""

import ast
import io
import stat
import tokenize
from collections.abc import Callable
from difflib import unified_diff
from hashlib import sha256
from pathlib import Path
from tempfile import NamedTemporaryFile
from threading import Lock
from uuid import uuid4

from utility_mcp.registry import MUTATE, READ, Object, Tool, ToolBehavior


class SymbolOperationError(Exception):
    """A symbol operation was rejected before changing the file."""


class PythonSymbols:
    """Keep symbol references and change receipts local to one server."""

    def __init__(self, root: Path) -> None:
        self.root = root.resolve(strict=True)
        if not self.root.is_dir():
            raise ValueError("Symbol root must be a directory")
        self.lock = Lock()
        self.symbols: dict[str, tuple[str, str, int, int]] = {}
        self.edit_refs: dict[str, tuple[str, str, int, int]] = {}
        self.receipts: dict[str, Object] = {}
        self.requests: dict[str, tuple[str, str, str]] = {}

    def _path(self, path: str) -> Path:
        relative = Path(path)
        if (
            relative.is_absolute()
            or ".." in relative.parts
            or relative.suffix != ".py"
            or ".git" in relative.parts
        ):
            raise SymbolOperationError("invalid_python_path")
        target = self.root / relative
        if target.resolve() != target or not target.is_file():
            raise SymbolOperationError("invalid_python_path")
        return target

    @staticmethod
    def _read(target: Path) -> tuple[str, str]:
        data = target.read_bytes()
        return data.decode("utf-8"), sha256(data).hexdigest()

    @staticmethod
    def _functions(source: str) -> list[ast.FunctionDef | ast.AsyncFunctionDef]:
        return [
            node
            for node in ast.parse(source).body
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
        ]

    @staticmethod
    def _decorator_lines(source: str) -> list[int]:
        positions = []
        starts_statement = True
        reader = io.StringIO(source, newline=None)
        for token in tokenize.generate_tokens(reader.readline):
            if token.type in (tokenize.COMMENT, tokenize.NL):
                continue
            if starts_statement and token.string == "@" and token.start[1] == 0:
                positions.append(token.start[0])
            starts_statement = token.type in (tokenize.NEWLINE, tokenize.DEDENT)
        return positions

    def search(self, path: str, name: str) -> Object:
        """Find matching top-level functions in a Python file."""
        with self.lock:
            source, version = self._read(self._path(path))
            decorators = self._decorator_lines(source)
            matches = []
            for node in self._functions(source):
                if node.name != name:
                    continue
                start = node.lineno
                if node.decorator_list:
                    prior = [line for line in decorators if line < node.lineno]
                    start = prior[-len(node.decorator_list)]
                end = node.end_lineno or node.lineno
                symbol_id = uuid4().hex
                self.symbols[symbol_id] = (path, version, start, end)
                matches.append({"symbol_id": symbol_id, "start": start, "end": end})
            return {"path": path, "name": name, "matches": matches}

    def _location(
        self, reference: str, locations: dict[str, tuple[str, str, int, int]]
    ) -> tuple[Path, str, int, int]:
        if reference not in locations:
            raise SymbolOperationError("unknown_symbol")
        path, version, start, end = locations[reference]
        target = self._path(path)
        source, current_version = self._read(target)
        if current_version != version:
            raise SymbolOperationError("stale_symbol")
        return target, source, start, end

    @staticmethod
    def _lines(source: str) -> list[str]:
        # Python recognizes only LF, CRLF and CR as physical line boundaries.
        return io.StringIO(source, newline="").readlines()

    def inspect(self, path: str = "", symbol_id: str = "") -> Object:
        """Read one Python file or the complete source of one search match."""
        with self.lock:
            if path:
                source, version = self._read(self._path(path))
                return {"path": path, "source": source, "version": version}
            target, source, start, end = self._location(symbol_id, self.symbols)
            body = "".join(self._lines(source)[start - 1 : end])
            # Register a distinct reference only after the caller inspects the match.
            edit_ref = uuid4().hex
            self.edit_refs[edit_ref] = self.symbols[symbol_id]
            return {
                "path": target.relative_to(self.root).as_posix(),
                "name": self._functions(body)[0].name,
                "start": start,
                "end": end,
                "source": body,
                "edit_ref": edit_ref,
            }

    def edit(self, edit_ref: str, replacement: str, request_id: str) -> Object:
        """Replace exactly one inspected function and return a replayable receipt."""
        with self.lock:
            previous = self.requests.get(request_id)
            fingerprint = sha256(replacement.encode()).hexdigest()
            if previous is not None:
                original_ref, original_fingerprint, receipt_id = previous
                if (edit_ref, fingerprint) != (original_ref, original_fingerprint):
                    raise SymbolOperationError("request_id_conflict")
                return {"receipt_id": receipt_id, "applied": True}

            target, source, start, end = self._location(edit_ref, self.edit_refs)
            lines = self._lines(source)
            original = "".join(lines[start - 1 : end])
            statement = ast.parse(replacement).body
            if (
                len(statement) != 1
                or not isinstance(statement[0], (ast.FunctionDef, ast.AsyncFunctionDef))
                or statement[0].name != self._functions(original)[0].name
            ):
                raise SymbolOperationError("expected_same_named_function")

            newline = original.removesuffix("\r\n")
            if newline != original:
                ending = "\r\n"
            else:
                ending = original[-1:] if original.endswith(("\r", "\n")) else ""
            replacement = replacement.rstrip("\r\n") + ending
            updated = "".join([*lines[: start - 1], replacement, *lines[end:]])
            compile(updated, target.name, "exec")
            path = target.relative_to(self.root).as_posix()
            diff = "".join(
                line
                if line.endswith(("\n", "\r"))
                else f"{line}\n\\ No newline at end of file\n"
                for line in unified_diff(
                    lines, self._lines(updated), f"a/{path}", f"b/{path}"
                )
            )
            receipt_id = uuid4().hex
            if updated != source:
                self._replace(target, source, updated)
            self.receipts[receipt_id] = {
                "receipt_id": receipt_id,
                "path": path,
                "diff": diff,
                "syntax_valid": True,
                "changed": updated != source,
            }
            self.requests[request_id] = (edit_ref, fingerprint, receipt_id)
            return {"receipt_id": receipt_id, "applied": True}

    def _replace(self, target: Path, source: str, updated: str) -> None:
        temporary = None
        try:
            with NamedTemporaryFile(dir=target.parent, delete=False) as handle:
                temporary = Path(handle.name)
                handle.write(updated.encode("utf-8"))
            temporary.chmod(stat.S_IMODE(target.stat().st_mode))
            checked = self._path(target.relative_to(self.root).as_posix())
            if self._read(checked)[0] != source:
                raise SymbolOperationError("stale_symbol")
            temporary.replace(checked)
        finally:
            if temporary is not None:
                temporary.unlink(missing_ok=True)

    def inspect_change(self, receipt_id: str) -> Object:
        """Return the recorded diff and syntax check for a successful edit."""
        with self.lock:
            if receipt_id not in self.receipts:
                raise SymbolOperationError("unknown_receipt")
            return self.receipts[receipt_id].copy()

    def tools(self) -> tuple[Tool, ...]:
        """Build the catalog entries bound to this workspace."""
        return (
            _tool(self.search, READ, {"path": "example.py", "name": "example"}),
            _tool(
                self.inspect,
                READ,
                {"path": "example.py", "symbol_id": "example"},
                exclusive=True,
            ),
            _tool(
                self.edit,
                MUTATE,
                {
                    "edit_ref": "example",
                    "replacement": "def example(): pass",
                    "request_id": "example",
                },
            ),
            _tool(self.inspect_change, READ, {"receipt_id": "example"}),
        )


def _tool(
    handler: Callable[..., Object],
    behavior: ToolBehavior,
    examples: dict[str, str],
    *,
    exclusive: bool = False,
) -> Tool:
    schema: Object = {
        "type": "object",
        "properties": {key: {"type": "string", "minLength": 1} for key in examples},
        "additionalProperties": False,
    }
    if exclusive:
        schema["oneOf"] = [{"required": [key]} for key in examples]
        examples = {"path": examples["path"]}
    else:
        schema["required"] = list(examples)
    return Tool(
        tid=f"fs.{behavior.access.value}.symbols.{handler.__name__}",
        aliases=(handler.__name__,),
        description=handler.__doc__ or "",
        labels=("python", "symbols"),
        input_schema=schema,
        example_args=examples,
        run=handler,
        behavior=behavior,
    )
