"""Explicit public provider catalog."""

from pathlib import Path

from utility_mcp.registry import Tool
from utility_mcp.tools.calendar import TOOL as CALENDAR_TOOL
from utility_mcp.tools.calendar import TOOLS
from utility_mcp.tools.filesystem import RWError, SymbolOperationError, filesystem_tools
from utility_mcp.tools.git_operations import GitOperations

__all__ = [
    "CALENDAR_TOOL",
    "TOOLS",
    "RWError",
    "SymbolOperationError",
    "provider_tools",
]


def provider_tools(  # noqa: PLR0913 - explicit opt-in provider configuration
    tools: tuple[Tool, ...] = TOOLS,
    *,
    symbol_root: Path | None = None,
    rw_root: Path | None = None,
    git_root: Path | None = None,
    ast_grep: str | None = None,
    trail: str | None = None,
) -> tuple[Tool, ...]:
    """Combine the caller's base catalog with opt-in filesystem providers."""
    git = GitOperations(git_root).tools() if git_root else ()
    return (*tools, *filesystem_tools(symbol_root, rw_root, ast_grep, trail), *git)
