"""Lab-only production stdio surface and handler interval capture."""

# Standalone lab executable.

import json
import os
import sys
from pathlib import Path
from threading import Lock
from time import perf_counter_ns
from typing import TypedDict, Unpack
from unittest.mock import patch

from fastmcp import FastMCP
from fastmcp.tools import FunctionTool, Tool

from utility_mcp import server
from utility_mcp.registry import AccessMode, Catalog, Object, World


class _CatalogPolicy(TypedDict, total=False):
    access: AccessMode | None
    world: World | None


def serve(cell: str, root: Path, trace: Path) -> None:
    """Select one surface and scheduling mode before opening stdio."""
    split = cell in {"C01", "C03"}
    threaded = cell in {"C02", "C03"}
    execute = Catalog.execute
    add_tool = FastMCP.add_tool
    lock = Lock()

    def timed(
        catalog: Catalog, tid: str, args: Object, **policy: Unpack[_CatalogPolicy]
    ) -> Object:
        start = perf_counter_ns()
        try:
            return execute(catalog, tid, args, **policy)
        finally:
            stop = perf_counter_ns()
            with lock, trace.open("a", encoding="utf-8") as stream:
                stream.write(json.dumps([tid, start, stop]) + "\n")

    def register(instance: FastMCP, tool: Tool) -> Tool:
        if tool.name != "list_tools" and (tool.name == "exec_tool") == split:
            return tool
        assert isinstance(tool, FunctionTool)
        tool.run_in_thread = threaded
        return add_tool(instance, tool)

    with (
        patch.object(Catalog, "execute", timed),
        patch.object(FastMCP, "add_tool", register),
    ):
        if os.environ.get("UTILITY_MCP_INSTANCE_MODE") != "benchmark":
            raise ValueError("Lab requires an isolated benchmark instance")
        meter = server.Measurement.from_environment()
        try:
            service = server.build_server(
                measurement=meter,
                rw_root=root,
                trail=next(iter(sys.argv[4:]), None),
            )
            service.run(transport="stdio", show_banner=False)
        finally:
            meter.close()


if __name__ == "__main__":
    serve(sys.argv[1], Path(sys.argv[2]), Path(sys.argv[3]))
