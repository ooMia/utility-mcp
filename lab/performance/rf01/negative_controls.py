# ruff: noqa: ANN202, INP001, ANN201, D103, S101, E402, T201
"""Separate negative controls; never enable Trail in admitted runtime cells."""

import asyncio
import json
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event
from unittest.mock import patch

import anyio
from fastmcp.tools.function_tool import FunctionTool

from utility_mcp.tools.independent_rw import TrailGraph
from utility_mcp.tools.workspace import RWError, Workspace

OUT = Path(__file__).with_name("evidence")
TRAIL = "/home/mia/.local/share/vite-plus/bin/trail"
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from graph_interleaving import main as two_scope


async def native_cancel():
    entered, release, done = Event(), Event(), Event()
    limiter = anyio.to_thread.current_default_thread_limiter()
    limiter.total_tokens = 1

    def handler() -> dict:
        entered.set()
        try:
            if not release.wait(5):
                raise TimeoutError("release")
            return {"changed": True}
        finally:
            done.set()

    tool = FunctionTool.from_function(handler, run_in_thread=True)
    task = asyncio.create_task(tool.run({}))
    assert await asyncio.to_thread(entered.wait, 5)
    try:
        task.cancel()
        result = await asyncio.gather(task, return_exceptions=True)
        outcome = {
            "native_cancelled": isinstance(result[0], asyncio.CancelledError),
            "worker_done_when_caller_returned": done.is_set(),
            "borrowed_tokens_when_caller_returned": limiter.borrowed_tokens,
        }
    finally:
        release.set()
        assert await asyncio.to_thread(done.wait, 5)
    return outcome


def failed_publication():
    with TemporaryDirectory() as d:
        root = Path(d)
        (root / "a.py").write_bytes(b"def a(): return 1\n")
        (root / "b.py").write_bytes(b"def b(): return 2\n")
        graph = TrailGraph(Workspace(root), TRAIL)
        graph.build(["a.py"])
        original_graph = graph.graph

        def rejected_freshness():
            raise RWError("injected_post_publication_failure")

        with patch.object(graph, "_fresh", rejected_freshness):
            try:
                graph.build(["b.py"])
            except RWError as exc:
                error = str(exc)
            else:
                raise AssertionError("negative control did not fail")
        return {
            "error": error,
            "failed_build_replaced_graph": graph.graph is not original_graph,
            "published_version_paths": sorted(graph.versions),
            "bytes_preserved": (root / "a.py").read_bytes() == b"def a(): return 1\n"
            and (root / "b.py").read_bytes() == b"def b(): return 2\n",
        }


if __name__ == "__main__":
    result = {"native_fastmcp": asyncio.run(native_cancel())}
    try:
        result["trail_failed_publication"] = failed_publication()
    except RWError as exc:
        result["trail_failed_publication"] = {
            "status": "NOT_VERIFIED",
            "error": str(exc),
        }
    import os

    try:
        with patch.dict(os.environ, {"UTILITY_MCP_TRAIL": TRAIL}):
            two_scope(OUT / "trail-two-scope.json")
        result["trail_two_scope"] = {"status": "executed"}
    except RWError as exc:
        result["trail_two_scope"] = {"status": "NOT_VERIFIED", "error": str(exc)}
    (OUT / "negative-controls.json").write_text(json.dumps(result, indent=2) + "\n")
    print(json.dumps(result, indent=2))
