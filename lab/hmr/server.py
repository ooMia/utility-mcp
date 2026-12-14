"""Disposable fixture server. Commands are local to the driver's private directory."""

import json
import os
import sys
from pathlib import Path
from threading import Event, Thread
from time import perf_counter_ns

from fastmcp import FastMCP
from mcp.types import CallToolResult, ToolAnnotations

from lab.hmr.generation import Manager
from utility_mcp.execution import discover, dispatch
from utility_mcp.mcp_adapter import catalog_tool, mutable_annotations
from utility_mcp.measurement import Measurement
from utility_mcp.middleware import MeasurementMiddleware, start_call
from utility_mcp.registry import AccessMode, Object


def serve(root, live, measure):
    manager = Manager(root)
    store = Measurement.from_environment() if measure else None
    server = FastMCP("p5")
    if store:
        store.register_names(
            (
                "list_tools",
                "exec_tool",
                "exec_read_tool",
                "exec_write_tool",
                "fixture.edit",
                "fixture.stable",
                "calendar.compute.nth_weekday_of_month",
                "calendar.nth_weekday_of_month",
                "fixture.hmr.read",
            )
        )
        server.add_middleware(MeasurementMiddleware(store))

    def list_tools(query: str = "") -> CallToolResult:
        with manager.pin() as g:
            start_call({"query": query})
            return discover(g.catalog, query)

    def execute(tid, args, access):
        with manager.pin() as g:
            start_call({"tid": tid, "args": args}, tid=tid)
            if (root / "trace").exists():
                with (root / "journal").open("a") as log:
                    print(
                        json.dumps(
                            [
                                os.getenv("P5_BOOT"),
                                g.id,
                                g.provider.token,
                                getattr(g.provider, "digest", None),
                                tid,
                                perf_counter_ns(),
                            ]
                        ),
                        file=log,
                    )
            return dispatch(g.catalog, tid, args, access)

    def exec_tool(tid: str, args: Object) -> CallToolResult:
        return execute(tid, args, None)

    def exec_read_tool(tid: str, args: Object) -> CallToolResult:
        return execute(tid, args, AccessMode.READ)

    def exec_write_tool(tid: str, args: Object) -> CallToolResult:
        return execute(tid, args, AccessMode.WRITE)

    with manager.pin() as g:
        read = ToolAnnotations(
            read_only_hint=True,
            open_world_hint=False,
            destructive_hint=False,
            idempotent_hint=True,
        )
        for fn, hint in [
            (list_tools, read),
            (exec_read_tool, read),
            (exec_tool, mutable_annotations(g.catalog, closed=False)),
            (exec_write_tool, mutable_annotations(g.catalog, closed=True)),
        ]:
            server.add_tool(catalog_tool(fn, hint))
    stop = Event()

    def watch():
        command = root / "activate"
        while not stop.wait(0.005):
            if command.exists():
                command.unlink()
                start = perf_counter_ns()
                try:
                    manager.activate()
                    result = "accepted"
                except Exception as exc:  # noqa: BLE001 - report candidate rejection to driver
                    result = type(exc).__name__
                with manager.pin() as g:
                    tmp = root / "reply.tmp"
                    tmp.write_text(f"{result} {g.id} {perf_counter_ns() - start}")
                    tmp.replace(root / "reply")

    worker = Thread(target=watch)
    if live:
        worker.start()
    try:
        server.run(transport="stdio", show_banner=False)
    finally:
        stop.set()
        if live:
            worker.join()
        manager.close()
        if store:
            store.close()


if __name__ == "__main__":
    serve(Path(sys.argv[1]), sys.argv[2] == "hmr", sys.argv[3] == "on")
