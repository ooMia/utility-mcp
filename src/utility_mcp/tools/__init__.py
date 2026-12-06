"""Explicit public provider catalog."""

from pathlib import Path

from utility_mcp.registry import Tool
from utility_mcp.tools.calendar import TOOL as CALENDAR_TOOL
from utility_mcp.tools.calendar import TOOLS
from utility_mcp.tools.filesystem import RWError, SymbolOperationError, filesystem_tools

__all__ = [
    "CALENDAR_TOOL",
    "TOOLS",
    "RWError",
    "SymbolOperationError",
    "provider_tools",
]


def provider_tools(
    tools: tuple[Tool, ...] = TOOLS,
    *,
    symbol_root: Path | None = None,
    rw_root: Path | None = None,
    ast_grep: str | None = None,
    trail: str | None = None,
) -> tuple[Tool, ...]:
    """Combine the caller's base catalog with opt-in filesystem providers."""
    return (*tools, *filesystem_tools(symbol_root, rw_root, ast_grep, trail))
