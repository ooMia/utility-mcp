"""Explicitly enabled filesystem providers."""

from pathlib import Path

from utility_mcp.registry import Tool
from utility_mcp.tools.independent_rw import independent_tools
from utility_mcp.tools.python_symbols import PythonSymbols, SymbolOperationError
from utility_mcp.tools.workspace import RWError

__all__ = ["RWError", "SymbolOperationError", "filesystem_tools"]


def filesystem_tools(
    symbol_root: Path | None,
    rw_root: Path | None,
    ast_grep: str | None,
    trail: str | None,
) -> tuple[Tool, ...]:
    """Create providers only for configured roots."""
    symbols = PythonSymbols(symbol_root).tools() if symbol_root else ()
    independent = independent_tools(rw_root, ast_grep, trail) if rw_root else ()
    return (*symbols, *independent)
