"""Stateless version-bound syntactic Python verification."""

import ast
import codecs
import io
import json
import keyword
import platform
import re
import tokenize
import unicodedata
from datetime import UTC, datetime
from hashlib import sha256

from jsonschema.exceptions import ValidationError
from jsonschema.validators import Draft202012Validator

from utility_mcp.registry import InvalidToolArgumentsError, Object
from utility_mcp.tools.workspace import RWError, Workspace

MAX_BYTES = 1024 * 1024
MAX_NODES = 200_000
CONTRACT = "python-structure-v1"
_IDENTIFIER = {"type": "string", "minLength": 1, "maxLength": 128}
_COMPILES = {
    "type": "object",
    "properties": {
        "id": _IDENTIFIER,
        "kind": {"const": "python.compiles"},
        "expected": {"const": True, "type": "boolean"},
    },
    "required": ["id", "kind", "expected"],
    "additionalProperties": False,
}
_CALLS = {
    "type": "object",
    "properties": {
        "id": _IDENTIFIER,
        "kind": {"const": "python.direct_call_count"},
        "callee": _IDENTIFIER,
        "expected": {"type": "integer", "minimum": 0, "maximum": MAX_NODES},
    },
    "required": ["id", "kind", "callee", "expected"],
    "additionalProperties": False,
}
PROPERTIES = {
    "path": {"type": "string", "minLength": 1},
    "expected_version": {
        "type": "string",
        "pattern": "^[0-9a-f]{64}$",
        "minLength": 64,
        "maxLength": 64,
    },
    "checks": {
        "type": "array",
        "minItems": 2,
        "maxItems": 16,
        "items": {"oneOf": [_COMPILES, _CALLS]},
        "allOf": [
            {"contains": _COMPILES, "minContains": 1, "maxContains": 1},
            {"contains": _CALLS, "minContains": 1},
        ],
    },
    "evidence_limit": {"type": "integer", "minimum": 0, "maximum": 10},
}
SCHEMA = {
    "type": "object",
    "properties": PROPERTIES,
    "required": ["path", "expected_version", "checks"],
    "additionalProperties": False,
}
_VALIDATOR = Draft202012Validator(SCHEMA)


def validate(arguments: Object) -> None:
    """Enforce the same strict semantics for direct and catalog calls."""
    try:
        _VALIDATOR.validate(arguments)
    except ValidationError as error:
        raise InvalidToolArgumentsError("verify_structure") from error
    ids, callees = set(), set()
    for check in arguments["checks"]:
        for field, seen in (("id", ids), ("callee", callees)):
            if field not in check:
                continue
            value = check[field]
            if (
                not value.isidentifier()
                or unicodedata.normalize("NFKC", value) != value
                or keyword.iskeyword(value)
                or value in seen
            ):
                raise InvalidToolArgumentsError("invalid_or_duplicate_identifier")
            seen.add(value)
        if (
            check["kind"] == "python.direct_call_count"
            and type(check["expected"]) is not int
        ):
            raise InvalidToolArgumentsError("invalid_count")
    if type(arguments["evidence_limit"]) is not int:
        raise InvalidToolArgumentsError("invalid_evidence_limit")


def checks_digest(checks: list[Object]) -> str:
    """Hash ordered checks using deterministic ASCII compact JSON."""
    return sha256(
        json.dumps(
            checks,
            sort_keys=True,
            separators=(",", ":"),
            ensure_ascii=True,
            allow_nan=False,
        ).encode("ascii")
    ).hexdigest()


def _span(node: ast.Call, starts: list[int]) -> Object:
    """Return original-source coordinates only when both AST endpoints exist."""
    end_line, end_column = node.end_lineno, node.end_col_offset
    if end_line is None or end_column is None:
        raise _UnsupportedError("ast_coordinates_unavailable")
    return {
        "start_byte": starts[node.lineno - 1] + node.col_offset,
        "end_byte": starts[end_line - 1] + end_column,
        "start_line": node.lineno,
        "start_column": node.col_offset,
        "end_line": end_line,
        "end_column": end_column,
    }


def _evaluate(  # noqa: C901 - bounded encoding, compilation and AST stages
    data: bytes, path: str, checks: list[Object]
) -> list[Object]:
    """Evaluate all nodes before any evidence budget is applied."""
    if len(data) > MAX_BYTES:
        raise _UnsupportedError("file_budget")
    if data.startswith(codecs.BOM_UTF8) or b"\0" in data:
        raise _UnsupportedError("unsupported_encoding")
    try:
        data.decode("utf-8")
        encoding, _ = tokenize.detect_encoding(io.BytesIO(data).readline)
        if codecs.lookup(encoding).name != "utf-8":
            raise _UnsupportedError("unsupported_encoding")
    except (UnicodeError, SyntaxError, LookupError) as error:
        raise _UnsupportedError("unsupported_encoding") from error
    rows = [
        {**check, "verdict": "UNKNOWN", "actual": None, "evidence": []}
        for check in checks
    ]
    try:
        compile(data, path, "exec", dont_inherit=True, optimize=0)
    except SyntaxError, ValueError:
        for row in rows:
            if row["kind"] == "python.compiles":
                row.update(verdict="FAIL", actual=False)
        return rows
    tree = compile(
        data, path, "exec", flags=ast.PyCF_ONLY_AST, dont_inherit=True, optimize=0
    )
    calls: dict[str, list[ast.Call]] = {}
    for count, node in enumerate(ast.walk(tree), 1):
        if count > MAX_NODES:
            raise _UnsupportedError("ast_budget")
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
            calls.setdefault(node.func.id, []).append(node)
    # Only CRLF, CR and LF are physical Python newlines; splitlines also splits
    # Unicode form feeds and would corrupt byte coordinates.
    starts = [0, *(match.end() for match in re.finditer(rb"\r\n|\r|\n", data))]
    for row in rows:
        if row["kind"] == "python.compiles":
            row.update(verdict="PASS", actual=True)
            continue
        nodes = sorted(
            calls.get(row["callee"], []), key=lambda n: (n.lineno, n.col_offset)
        )
        row["actual"] = len(nodes)
        row["verdict"] = "PASS" if len(nodes) == row["expected"] else "FAIL"
        row["evidence"] = [_span(node, starts) for node in nodes]
    return rows


class _UnsupportedError(Exception):
    """An observation cannot be fully evaluated within the PoC contract."""


def verify(
    workspace: Workspace,
    path: str,
    expected_version: str,
    checks: list[Object],
    evidence_limit: int = 3,
) -> Object:
    """Verify fixed Python bytes and reobserve their digest without execution."""
    validate(
        {
            "path": path,
            "expected_version": expected_version,
            "checks": checks,
            "evidence_limit": evidence_limit,
        }
    )
    target = workspace.path(path)
    if target.suffix != ".py":
        raise RWError("unsupported_path")
    # Raw reads intentionally precede decoding, so unsupported encodings have a
    # version and UNKNOWN rather than Workspace.read's Unicode exception.
    data = target.read_bytes()
    version = sha256(data).hexdigest()
    rows = [{**c, "verdict": "UNKNOWN", "actual": None, "evidence": []} for c in checks]
    reason = None
    if version != expected_version:
        reason = "initial_stale"
    else:
        try:
            rows = _evaluate(data, path, checks)
        except _UnsupportedError as error:
            reason = str(error)
        except MemoryError, RecursionError:
            reason = "resource_limit"
    try:
        final_version = sha256(workspace.path(path).read_bytes()).hexdigest()
        if final_version != version:
            reason = "final_stale"
    except OSError, RWError:
        final_version = None
        reason = "final_read_failed"
    if reason:
        rows = [
            {**c, "verdict": "UNKNOWN", "actual": None, "evidence": []} for c in checks
        ]
    total = sum(len(row["evidence"]) for row in rows)
    remaining = evidence_limit
    for row in sorted(rows, key=lambda r: r["verdict"] != "FAIL"):
        spans = row["evidence"]
        row["evidence"] = spans[:remaining]
        remaining -= len(row["evidence"])
    complete = all(row["verdict"] != "UNKNOWN" for row in rows)
    verdict = (
        "FAIL"
        if any(r["verdict"] == "FAIL" for r in rows)
        else "PASS"
        if complete
        else "UNKNOWN"
    )
    return {
        "verdict": verdict,
        "path": path,
        "expected_version": expected_version,
        "version": version,
        "final_version": final_version,
        "checks": rows,
        "evaluation_complete": complete,
        "evidence_truncated": total > evidence_limit,
        "validator": {
            "contract": CONTRACT,
            "implementation": platform.python_implementation(),
            "python": platform.python_version(),
        },
        "checks_digest": checks_digest(checks),
        "observed_at": datetime.now(UTC).isoformat(),
        "reason": reason,
    }
