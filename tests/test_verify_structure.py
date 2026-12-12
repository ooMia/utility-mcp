# Literal numeric/Unicode oracles; dependency boundaries patched for fault injection.
import ast
import hashlib
import json
from collections.abc import Callable
from pathlib import Path
from unittest.mock import patch

import pytest

from utility_mcp.registry import (
    AccessMode,
    Catalog,
    InvalidToolArgumentsError,
    Object,
    ToolUnavailableError,
    World,
)
from utility_mcp.tools import provider_tools
from utility_mcp.tools import verify_structure as engine
from utility_mcp.tools.independent_rw import NativeFiles
from utility_mcp.tools.workspace import RWError, Workspace

pytestmark = pytest.mark.unit


def checks(count: int = 1) -> list[Object]:
    return [
        {"id": "syntax", "kind": "python.compiles", "expected": True},
        {
            "id": "calls",
            "kind": "python.direct_call_count",
            "callee": "target",
            "expected": count,
        },
    ]


def test_literal_oracle(tmp_path: Path) -> None:
    data = b'@target()\ndef f():\n    target()\n    if False: target()\n    obj.target()\n    s = "target()" # target()\n'
    (tmp_path / "sample.py").write_bytes(data)
    native = NativeFiles(Workspace(tmp_path))
    assert hasattr(native, "verify_structure")
    result = native.verify_structure(
        "sample.py", hashlib.sha256(data).hexdigest(), checks(3)
    )
    assert result["verdict"] == "PASS"
    assert result["checks"][1]["actual"] == 3


def observe(
    tmp_path: Path,
    data: bytes,
    count: int = 1,
    limit: int = 3,
    version: str | None = None,
) -> Object:
    path = tmp_path / "sample.py"
    path.write_bytes(data)
    return NativeFiles(Workspace(tmp_path)).verify_structure(
        "sample.py", version or hashlib.sha256(data).hexdigest(), checks(count), limit
    )


@pytest.mark.parametrize("newline", [b"\n", b"\r\n", b"\r"])
@pytest.mark.parametrize("limit", [0, 1, 10])
def test_coordinates_and_budgets(tmp_path: Path, newline: bytes, limit: int) -> None:
    first = 'x = "한"; target(); target()'.encode()
    data = first + newline + b"target()"
    result = observe(tmp_path, data, 3, limit)
    spans = result["checks"][1]["evidence"]
    starts = [
        first.index(b"target"),
        first.rindex(b"target"),
        len(first) + len(newline),
    ]
    assert [s["start_byte"] for s in spans] == starts[:limit]
    assert [data[s["start_byte"] : s["end_byte"]] for s in spans] == [
        b"target()"
    ] * min(limit, 3)
    assert result["checks"][1]["actual"] == 3
    assert result["evidence_truncated"] == (limit < 3)


@pytest.mark.parametrize("missing", ["end_lineno", "end_col_offset"])
def test_missing_ast_end_coordinates_are_unknown(tmp_path: Path, missing: str) -> None:
    """Incomplete AST coordinates must not yield a verified byte span."""
    expr = ast.parse("target()").body[0]
    assert isinstance(expr, ast.Expr)
    node = expr.value
    assert isinstance(node, ast.Call)
    setattr(node, missing, None)
    with patch.object(engine.ast, "walk", return_value=iter([node])):
        result = observe(tmp_path, b"target()")
    assert result["verdict"] == "UNKNOWN"
    assert result["reason"] == "ast_coordinates_unavailable"
    assert not result["evaluation_complete"]
    assert all(
        row["actual"] is None and not row["evidence"] for row in result["checks"]
    )


def test_compile_failure_not_parse_success(tmp_path: Path) -> None:
    result = observe(tmp_path, b"return target()")
    assert result["verdict"] == "FAIL"
    assert [r["verdict"] for r in result["checks"]] == ["FAIL", "UNKNOWN"]
    assert not result["evaluation_complete"]


def test_syntax_failure(tmp_path: Path) -> None:
    assert observe(tmp_path, b"if (")["verdict"] == "FAIL"


def test_initial_stale(tmp_path: Path) -> None:
    result = observe(tmp_path, b"target()", version="0" * 64)
    assert result["verdict"] == "UNKNOWN"
    assert result["reason"] == "initial_stale"


@pytest.mark.parametrize("failure", [False, True])
def test_final_observation(tmp_path: Path, *, failure: bool) -> None:
    path = tmp_path / "sample.py"
    data = b"target()"
    path.write_bytes(data)
    original = engine._evaluate

    def changed(data: bytes, source_path: str, items: list[Object]) -> list[Object]:
        rows = original(data, source_path, items)
        if failure:
            path.unlink()
        else:
            path.write_bytes(b"pass")
        return rows

    with patch.object(engine, "_evaluate", changed):
        result = NativeFiles(Workspace(tmp_path)).verify_structure(
            "sample.py", hashlib.sha256(data).hexdigest(), checks()
        )
    assert result["verdict"] == "UNKNOWN"
    assert all(r["actual"] is None and not r["evidence"] for r in result["checks"])
    assert result["reason"] == ("final_read_failed" if failure else "final_stale")


@pytest.mark.parametrize(
    "data",
    [
        b"\xef\xbb\xbftarget()",
        b"# coding: latin-1\ntarget()",
        b"# coding: no-such-codec\ntarget()",
        b"\xff",
        b"\0",
        b"#" + b"x" * (1024 * 1024),
    ],
)
def test_unsupported(tmp_path: Path, data: bytes) -> None:
    assert observe(tmp_path, data)["verdict"] == "UNKNOWN"


def test_utf8_declaration_and_nfkc_source(tmp_path: Path) -> None:
    data = "# coding: utf8\nｔａｒｇｅｔ()".encode()
    assert observe(tmp_path, data)["verdict"] == "PASS"


@pytest.mark.parametrize(
    "mutation",
    [
        lambda a: a.update(expected_version="A" * 64),
        lambda a: a.update(extra=1),
        lambda a: a.update(evidence_limit=True),
        lambda a: a.update(evidence_limit=11),
        lambda a: a.update(checks=a["checks"][:1]),
        lambda a: a["checks"].append(a["checks"][0]),
        lambda a: a["checks"][1].update(expected=True),
        lambda a: a["checks"][1].update(expected=-1),
        lambda a: a["checks"][1].update(callee="ｔａｒｇｅｔ"),
        lambda a: a["checks"][1].update(callee="class"),
        lambda a: a["checks"][1].update(id="syntax"),
        lambda a: a["checks"][1].update(extra=1),
        lambda a: a["checks"][0].update(expected=False),
        lambda a: a["checks"].append({**a["checks"][1], "id": "duplicate"}),
    ],
)
def test_malformed(mutation: Callable[[Object], object]) -> None:
    args = {
        "path": "sample.py",
        "expected_version": "0" * 64,
        "checks": checks(),
        "evidence_limit": 3,
    }
    mutation(args)
    with pytest.raises(InvalidToolArgumentsError):
        engine.validate(args)


@pytest.mark.parametrize(
    "name", ["../sample.py", ".env.py", "sample.txt", "missing.py"]
)
def test_policy(tmp_path: Path, name: str) -> None:
    (tmp_path / "sample.txt").write_bytes(b"pass")
    with pytest.raises(RWError):
        NativeFiles(Workspace(tmp_path)).verify_structure(name, "0" * 64, checks())


def test_symlink(tmp_path: Path) -> None:
    (tmp_path / "source.py").write_bytes(b"pass")
    (tmp_path / "sample.py").symlink_to(tmp_path / "source.py")
    with pytest.raises(RWError):
        NativeFiles(Workspace(tmp_path)).verify_structure(
            "sample.py", "0" * 64, checks()
        )


def test_resource_limits(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(engine, "MAX_NODES", 1)
    assert observe(tmp_path, b"target()")["reason"] == "ast_budget"


@pytest.mark.parametrize("error", [MemoryError, RecursionError])
def test_resource_exception(tmp_path: Path, error: type[Exception]) -> None:
    with patch.object(engine, "_evaluate", side_effect=error):
        assert observe(tmp_path, b"target()")["reason"] == "resource_limit"


def test_internal_error_propagates(tmp_path: Path) -> None:
    with (
        patch.object(engine, "_evaluate", side_effect=RuntimeError("internal")),
        pytest.raises(RuntimeError, match="internal"),
    ):
        observe(tmp_path, b"target()")


def test_preserved_and_replay(tmp_path: Path) -> None:
    data = b"target()"
    path = tmp_path / "sample.py"
    path.write_bytes(data)
    before = path.stat()
    results = [
        NativeFiles(Workspace(tmp_path)).verify_structure(
            "sample.py", hashlib.sha256(data).hexdigest(), checks()
        )
        for _ in range(2)
    ]
    after = path.stat()
    assert path.read_bytes() == data
    assert (before.st_ino, before.st_mtime_ns) == (after.st_ino, after.st_mtime_ns)
    for result in results:
        result.pop("observed_at")
    assert results[0] == results[1]


def test_failure_evidence_priority(tmp_path: Path) -> None:
    data = b"target(); other(); other()"
    path = tmp_path / "sample.py"
    path.write_bytes(data)
    items = [
        *checks(),
        {
            "id": "othercalls",
            "kind": "python.direct_call_count",
            "callee": "other",
            "expected": 0,
        },
    ]
    result = NativeFiles(Workspace(tmp_path)).verify_structure(
        "sample.py", hashlib.sha256(data).hexdigest(), items, 1
    )
    assert not result["checks"][1]["evidence"]
    assert result["checks"][2]["evidence"][0]["start_byte"] == 10
    assert result["verdict"] == "FAIL"


def test_canonical_digest() -> None:
    items = checks()
    literal = '[{"expected":true,"id":"syntax","kind":"python.compiles"},{"callee":"target","expected":1,"id":"calls","kind":"python.direct_call_count"}]'
    assert engine.checks_digest(items) == hashlib.sha256(literal.encode()).hexdigest()
    assert engine.checks_digest(items[::-1]) != engine.checks_digest(items)


def test_provider_catalog_and_allowlist(tmp_path: Path) -> None:
    data = b"target()"
    (tmp_path / "sample.py").write_bytes(data)
    allow = tmp_path / "allow.json"
    allow.write_text(json.dumps(["native_verify_structure"]))
    catalog = Catalog(allow, provider_tools(tools=(), rw_root=tmp_path))
    result = catalog.execute(
        "native_verify_structure",
        {
            "path": "sample.py",
            "expected_version": hashlib.sha256(data).hexdigest(),
            "checks": checks(),
        },
        access=AccessMode.READ,
        world=World.CLOSED,
    )
    assert result["verdict"] == "PASS"
    with pytest.raises(ToolUnavailableError):
        catalog.execute("native_read_lines", {"path": "sample.py"})


@pytest.mark.parametrize(
    ("data", "count"),
    [
        (
            b"def target(): pass\ndef outer():\n    def inner(): return target(target())\n",
            2,
        ),
        (b'getattr(obj, "target")(); obj.target(); (lambda: target)()\n', 0),
        (b"raise RuntimeError('must never run')\ntarget()\n", 1),
        ('x = "\u2028"; target()'.encode(), 1),
    ],
)
def test_complete_syntactic_scope(tmp_path: Path, data: bytes, count: int) -> None:
    assert observe(tmp_path, data, count)["verdict"] == "PASS"


def test_empty_and_maximum_file(tmp_path: Path) -> None:
    assert observe(tmp_path, b"", 0)["verdict"] == "PASS"
    data = b"#" * (1024 * 1024)
    assert observe(tmp_path, data, 0)["verdict"] == "PASS"


def test_schema_cardinality() -> None:
    items = checks()
    items.extend(
        {
            "id": f"call{i}",
            "kind": "python.direct_call_count",
            "callee": f"f{i}",
            "expected": 0,
        }
        for i in range(14)
    )
    args = {
        "path": "sample.py",
        "expected_version": "0" * 64,
        "checks": items,
        "evidence_limit": 0,
    }
    engine.validate(args)
    args["checks"].append(
        {
            "id": "extra",
            "kind": "python.direct_call_count",
            "callee": "extra",
            "expected": 0,
        }
    )
    with pytest.raises(InvalidToolArgumentsError):
        engine.validate(args)


def test_version_trailing_newline_rejected() -> None:
    with pytest.raises(InvalidToolArgumentsError):
        engine.validate(
            {
                "path": "sample.py",
                "expected_version": "0" * 64 + "\n",
                "checks": checks(),
                "evidence_limit": 3,
            }
        )
