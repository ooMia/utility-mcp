"""Force one graph rebuild/read interleaving with genuine Trail scope outputs."""

# Standalone lab probe.

import json
import os
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event
from unittest.mock import patch

from run_matrix import provenance

from utility_mcp.tools.independent_rw import TrailGraph
from utility_mcp.tools.workspace import RWError, Workspace


def main(destination: Path) -> None:
    """Pause an observation after node lookup and replace its graph generation."""
    before = provenance()
    with TemporaryDirectory() as fixture:
        root = Path(fixture)
        (root / "a.py").write_bytes(b"def a(): return 1\n")
        (root / "b.py").write_bytes(b"def b(): return 2\n")
        graph = TrailGraph(Workspace(root), os.environ["UTILITY_MCP_TRAIL"])
        initial = graph.build(["a.py"])
        node = next(n["id"] for n in initial["nodes"] if n["name"] == "a")
        original = graph.lines.read_lines
        paused, resume = Event(), Event()

        def observe(path: str, start: int, end: int) -> dict:
            paused.set()
            if not resume.wait(15):
                raise TimeoutError
            return original(path, start, end)

        with (
            ThreadPoolExecutor(max_workers=1) as pool,
            patch.object(graph.lines, "read_lines", observe),
        ):
            call = pool.submit(graph.inspect, node)
            try:
                if not paused.wait(15):
                    raise TimeoutError
                graph.build(["b.py"])
            finally:
                resume.set()
            outcome: dict[str, str | bool | None]
            try:
                call.result(timeout=15)
            except (KeyError, RWError) as exc:
                outcome = {"exception": type(exc).__name__, "detail": str(exc)}
            else:
                outcome = {"exception": None}
        outcome["bytes_preserved"] = (
            root / "a.py"
        ).read_bytes() == b"def a(): return 1\n" and (
            root / "b.py"
        ).read_bytes() == b"def b(): return 2\n"
        if before != provenance():
            raise RuntimeError("Source changed during graph probe")
        destination.write_text(
            json.dumps({"source": before, "outcome": outcome}, indent=2)
        )


if __name__ == "__main__":
    main(Path(sys.argv[1]))
