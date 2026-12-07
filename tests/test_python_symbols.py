"""PythonSymbols behavior through its direct API, with file assets per test."""

from pathlib import Path

import pytest

from utility_mcp.registry import Object
from utility_mcp.tools.python_symbols import PythonSymbols, SymbolOperationError

pytestmark = pytest.mark.unit
FIRST = 'def target(): return "첫째"\n'
DECORATED = '@(\n    left\n@ right\n)\nasync def target(): return "둘째"'
ORIGINAL = f"{FIRST}\n{DECORATED}"
REPLACEMENT = 'async def target(): return "변경"'
EDITED_SOURCE = 'def target(): return "첫째"\n\nasync def target(): return "변경"'


@pytest.fixture
def symbol_root(tmp_path: Path) -> Path:
    root = tmp_path / "workspace"
    root.mkdir()
    (root / "sample.py").write_bytes(ORIGINAL.encode("utf-8"))
    outside = tmp_path / "outside.py"
    outside.write_bytes(ORIGINAL.encode("utf-8"))
    (root / "link.py").symlink_to(outside)
    return root


@pytest.fixture
def symbols(symbol_root: Path) -> PythonSymbols:
    return PythonSymbols(symbol_root)


@pytest.fixture
def target(symbol_root: Path) -> Path:
    return symbol_root / "sample.py"


@pytest.fixture
def outside(symbol_root: Path) -> Path:
    return symbol_root.parent / "outside.py"


@pytest.fixture
def symbol_edit_args(symbols: PythonSymbols) -> Object:
    second = symbols.search(path="sample.py", name="target")["matches"][1]
    symbol = symbols.inspect(symbol_id=second["symbol_id"])
    return {
        "edit_ref": symbol["edit_ref"],
        "replacement": REPLACEMENT,
        "request_id": "edit-one",
    }


@pytest.fixture
def committed_symbol_edit(symbols: PythonSymbols, symbol_edit_args: Object) -> Object:
    return symbols.edit(**symbol_edit_args)


def test_symbol_file_inspection_returns_exact_source(symbols: PythonSymbols) -> None:
    """File inspection preserves Unicode source and its missing final newline."""
    assert symbols.inspect(path="sample.py")["source"] == ORIGINAL


def test_symbol_search_distinguishes_duplicate_decorated_functions(
    symbols: PythonSymbols,
) -> None:
    """Duplicate names retain distinct references and decorated spans."""
    first, second = symbols.search(path="sample.py", name="target")["matches"]
    assert (first["start"], first["end"]) == (1, 1)
    assert (second["start"], second["end"]) == (3, 7)
    assert first["symbol_id"] != second["symbol_id"]


def test_symbol_inspection_returns_the_complete_decorated_span(
    symbols: PythonSymbols,
) -> None:
    """Each reference resolves to its entire function, including decorators."""
    first, second = symbols.search(path="sample.py", name="target")["matches"]
    assert symbols.inspect(symbol_id=first["symbol_id"])["source"] == FIRST
    assert symbols.inspect(symbol_id=second["symbol_id"])["source"] == DECORATED


@pytest.mark.parametrize(
    "path", ["../outside.py", "link.py"], ids=["parent-traversal", "symlink"]
)
def test_symbol_search_rejects_paths_outside_root(
    symbols: PythonSymbols, target: Path, outside: Path, path: str
) -> None:
    """Root escapes and symlinks fail without changing either source file."""
    with pytest.raises(SymbolOperationError, match=r"^invalid_python_path$"):
        symbols.search(path=path, name="target")
    assert target.read_bytes() == ORIGINAL.encode("utf-8")
    assert outside.read_bytes() == ORIGINAL.encode("utf-8")


def test_invalid_symbol_replacement_preserves_original_bytes(
    symbols: PythonSymbols, symbol_edit_args: Object, target: Path
) -> None:
    """Invalid replacement syntax is rejected before changing bytes."""
    with pytest.raises(SyntaxError):
        symbols.edit(**(symbol_edit_args | {"replacement": "def target("}))
    assert target.read_bytes() == ORIGINAL.encode("utf-8")


def test_rejected_symbol_edit_does_not_reserve_request_id(
    symbols: PythonSymbols, symbol_edit_args: Object, target: Path
) -> None:
    """The same request ID may be corrected after syntax rejection."""
    with pytest.raises(SyntaxError):
        symbols.edit(**(symbol_edit_args | {"replacement": "def target("}))
    edit = symbols.edit(**symbol_edit_args)
    assert edit["applied"]
    assert target.read_bytes() == EDITED_SOURCE.encode("utf-8")


def test_symbol_edit_receipt_describes_the_applied_change(
    symbols: PythonSymbols, symbol_edit_args: Object, target: Path, outside: Path
) -> None:
    """A successful edit preserves untouched bytes and describes the actual change."""
    edit = symbols.edit(**symbol_edit_args)
    receipt = symbols.inspect_change(receipt_id=edit["receipt_id"])
    assert target.read_bytes() == EDITED_SOURCE.encode("utf-8")
    assert receipt["syntax_valid"]
    assert '+async def target(): return "변경"\n' in receipt["diff"]
    assert outside.read_bytes() == ORIGINAL.encode("utf-8")


def test_identical_symbol_request_replays_without_another_write(
    symbols: PythonSymbols,
    symbol_edit_args: Object,
    committed_symbol_edit: Object,
    target: Path,
) -> None:
    """An identical replay returns the same receipt without replacing the inode."""
    edited_stat = target.stat()
    assert symbols.edit(**symbol_edit_args) == committed_symbol_edit
    replayed_stat = target.stat()
    assert replayed_stat.st_ino == edited_stat.st_ino
    assert replayed_stat.st_mtime_ns == edited_stat.st_mtime_ns
    assert target.read_bytes() == EDITED_SOURCE.encode("utf-8")


def test_symbol_request_id_conflict_preserves_committed_bytes(
    symbols: PythonSymbols,
    symbol_edit_args: Object,
    committed_symbol_edit: Object,  # noqa: ARG001 - establish the committed request
    target: Path,
) -> None:
    """A reused ID with different content cannot overwrite a committed change."""
    with pytest.raises(SymbolOperationError, match=r"^request_id_conflict$"):
        symbols.edit(**(symbol_edit_args | {"replacement": "def target(): pass"}))
    assert target.read_bytes() == EDITED_SOURCE.encode("utf-8")


def test_stale_symbol_reference_preserves_committed_bytes(
    symbols: PythonSymbols,
    symbol_edit_args: Object,
    committed_symbol_edit: Object,  # noqa: ARG001 - establish changed source
    target: Path,
) -> None:
    """An old reference with a fresh request ID cannot overwrite changed source."""
    with pytest.raises(SymbolOperationError, match=r"^stale_symbol$"):
        symbols.edit(**(symbol_edit_args | {"request_id": "stale-edit"}))
    assert target.read_bytes() == EDITED_SOURCE.encode("utf-8")
