# ruff: noqa: INP001, ANN001, ANN002, ANN003, ANN201, ANN202, ANN204, D102, FBT002, C901, D103, PLR2004, ARG002
# Lab fixtures and trusted CLI inputs; no production policy exceptions.
"""Lab-only controls around unchanged production registration and handlers."""

import asyncio
import json
import os
import resource
import sys
from contextvars import ContextVar
from dataclasses import replace
from itertools import count
from pathlib import Path
from threading import Lock, get_ident
from time import perf_counter_ns, thread_time_ns
from unittest.mock import patch

import anyio
from fastmcp.server.middleware import Middleware
from fastmcp.tools import ToolResult
from mcp.types import CallToolResult
from pydantic import PrivateAttr

from lab.performance.rf01.admission import Admission
from utility_mcp import execution
from utility_mcp import server as production
from utility_mcp.mcp_adapter import CatalogFunctionTool
from utility_mcp.middleware import start_call
from utility_mcp.registry import AccessMode, Catalog, Object

CLASSIFICATION = {
    "calendar.compute.nth_weekday_of_month": None,
    "fs.read.symbols.search": "symbols",
    "fs.read.symbols.inspect": "symbols",
    "fs.read.symbols.inspect_change": "symbols",
    "fs.write.symbols.edit": "symbols",
    "measurement.read.calls": "measurement",
}
NATIVE = {
    "fs.read.native.discover": "native",
    "fs.read.native.lines": "native",
    "fs.read.native.literal_search": "native",
    "fs.read.native.verify_structure": "native",
    "fs.write.native.replace_lines": "native",
}
RECORD = ContextVar("rf01_record", default=None)


class NativeBoundedTool(CatalogFunctionTool):
    """Bound native FunctionTool calls without reserving transport I/O workers."""

    _worker_admission = PrivateAttr(default=None)

    async def run(self, arguments: Object) -> ToolResult:
        async with self._worker_admission:
            return await super().run(arguments)


class TraceMiddleware(Middleware):
    """Allocate identical phase records for every mode, including native worker waits."""

    def __init__(self, experiment):
        self.experiment = experiment

    async def on_call_tool(self, context, call_next):
        record = {
            "id": next(self.experiment.ids),
            "queued_ns": perf_counter_ns(),
            "admitted_ns": None,
            "handler_start_ns": None,
            "handler_end_ns": None,
            "serialization_ns": 0,
            "handler_cpu_ns": 0,
            "tid": None,
            "finished_ns": None,
        }
        token = RECORD.set(record)
        with self.experiment.trace_lock:
            self.experiment.inflight += 1
            self.experiment.peak_inflight = max(
                self.experiment.peak_inflight, self.experiment.inflight
            )
        try:
            return await call_next(context)
        finally:
            record["finished_ns"] = perf_counter_ns()
            with self.experiment.trace_lock:
                self.experiment.inflight -= 1
                self.experiment.events.append(record)
            RECORD.reset(token)


class Experiment:
    """Protect actual fixture domains identically in every scheduling control."""

    def __init__(self, mode, cap, root, meter, native=False):
        self.mode, self.cap, self.root, self.meter = mode, cap, root, meter
        self.events = []
        self.trace_lock = Lock()
        self.ids = count(1)
        self.classification = CLASSIFICATION | (NATIVE if native else {})
        self.locks = {
            name: Lock() for name in set(self.classification.values()) if name
        }
        self.active = 0
        self.peak = 0
        self.thread_active = 0
        self.thread_peak = 0
        self.inflight = 0
        self.peak_inflight = 0
        self.native_worker_admission = anyio.CapacityLimiter(cap)
        self.loop_thread = get_ident()
        self.gate = None
        self.native = native

    def phase(self, phase, tid):
        record = RECORD.get()
        if record is not None and phase == "admitted":
            record["admitted_ns"] = perf_counter_ns()

    def catalog(self, *args, **kwargs):
        catalog = Catalog(*args, **kwargs)
        self.actual_catalog = catalog
        for tid, tool in list(catalog.tools.items()):
            if tid not in self.classification:
                raise ValueError("NOT_VERIFIED provider: " + tid)

            def protected(_tool=tool, **arguments):
                record = RECORD.get()
                threaded = get_ident() != self.loop_thread
                if threaded:
                    with self.trace_lock:
                        self.thread_active += 1
                        self.thread_peak = max(self.thread_peak, self.thread_active)

                def run():
                    start = perf_counter_ns()
                    cpu = thread_time_ns()
                    if record is not None:
                        record["tid"] = _tool.tid
                        record["handler_start_ns"] = start
                        if record["admitted_ns"] is None:
                            record["admitted_ns"] = start
                    with self.trace_lock:
                        self.active += 1
                        self.peak = max(self.peak, self.active)
                    try:
                        return _tool.run(**arguments)
                    finally:
                        stop = perf_counter_ns()
                        used = thread_time_ns() - cpu
                        if record is not None:
                            record["handler_end_ns"] = stop
                            record["handler_cpu_ns"] = used
                        with self.trace_lock:
                            self.active -= 1

                try:
                    domain = self.classification[_tool.tid]
                    if domain is None:
                        return run()
                    with self.locks[domain]:
                        return run()
                finally:
                    if threaded:
                        with self.trace_lock:
                            self.thread_active -= 1

            catalog.tools[tid] = replace(tool, run=protected)
        self.gate = Admission(
            catalog, self.classification, self.cap, on_phase=self.phase
        )
        return catalog

    def register(self, fn, annotations):
        if fn.__name__ == "list_tools":
            return production.catalog_tool_original(fn, annotations)
        access = {
            "exec_tool": None,
            "exec_read_tool": AccessMode.READ,
            "exec_write_tool": AccessMode.WRITE,
        }[fn.__name__]

        def sync(tid: str, args: Object) -> CallToolResult:
            return fn(tid, args)

        async def async_call(tid: str, args: Object) -> CallToolResult:
            start_call({"tid": tid, "args": args}, tid=tid)
            return await self.gate.execute(tid, args, access)

        handler = async_call if self.mode == "B2" else sync
        handler.__name__ = fn.__name__
        handler.__doc__ = fn.__doc__
        tool = production.catalog_tool_original(handler, annotations)
        if self.mode == "B1":
            native = NativeBoundedTool.from_function(
                handler, annotations=annotations, run_in_thread=True
            )
            native.parameters = tool.parameters
            native._worker_admission = self.native_worker_admission  # noqa: SLF001 - lab control
            return native
        tool.run_in_thread = False
        return tool

    def build(self):
        original = production.catalog_tool
        with (
            patch.object(production, "Catalog", self.catalog),
            patch.object(production, "catalog_tool", self.register),
            patch.object(production, "catalog_tool_original", original, create=True),
        ):
            service = production.build_server(
                measurement=self.meter,
                symbol_root=self.root,
                rw_root=self.root if self.native else None,
            )
        service.add_middleware(TraceMiddleware(self))
        return service

    def summary(self):
        usage = resource.getrusage(resource.RUSAGE_SELF)
        return {
            "mode": self.mode,
            "cap": self.cap,
            "events": self.events,
            "peak_handler": self.peak,
            "peak_worker": self.thread_peak,
            "peak_inflight": self.peak_inflight,
            "cpu_user_s": usage.ru_utime,
            "cpu_system_s": usage.ru_stime,
            "rss_peak_kib": usage.ru_maxrss,
        }


async def serve(mode, cap, root, trace, native):
    meter = production.Measurement.from_environment()
    experiment = Experiment(mode, cap, root, meter, native)
    normal = False
    trace.with_suffix(".pid").write_text(str(os.getpid()))
    original = execution.result

    def serialize(*args, **kwargs):
        record = RECORD.get()
        start = perf_counter_ns()
        try:
            return original(*args, **kwargs)
        finally:
            if record is not None:
                record["serialization_ns"] += perf_counter_ns() - start

    try:
        service = experiment.build()
        with patch.object(execution, "result", serialize):
            await service.run_async(transport="stdio", show_banner=False)
        normal = True
    finally:
        meter.close()
        trace.write_text(
            json.dumps(experiment.summary() | {"normal_return": normal}) + "\n"
        )


if __name__ == "__main__":
    asyncio.run(
        serve(
            sys.argv[1],
            int(sys.argv[2]),
            Path(sys.argv[3]),
            Path(sys.argv[4]),
            len(sys.argv) > 5 and sys.argv[5] == "native",
        )
    )
