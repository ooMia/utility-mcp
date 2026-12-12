"""Identical FastMCP call boundaries for legacy and middleware observation."""

import asyncio
import inspect
import os
import sqlite3
from contextlib import AbstractContextManager, closing
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event
from typing import ClassVar

from utility_mcp.execution import dispatch
from utility_mcp.measurement import Measurement
from utility_mcp.registry import Object
from utility_mcp.server import build_server

COUNT = 32
SATURATION_COUNT = 1200


def _verify_source() -> None:
    expected = os.environ.get("UTILITY_MCP_ASV_EXPECTED")
    legacy = "measurement" in inspect.signature(dispatch).parameters
    if expected is not None and legacy != (expected == "legacy"):
        raise RuntimeError("ASV imported the wrong project revision")


class DisabledMeasurement(Measurement):
    """Exclude event submission while keeping the same application call boundary."""

    def record_call(
        self, tool: str, arguments: Object, *, tid: str | None = None
    ) -> None:
        """Disable submissions for the paired overhead control."""
        del tool, arguments, tid


class MiddlewareCalls:
    """Measure complete FastMCP calls without setup, drain or wire transfer."""

    params: ClassVar[list[list[str]]] = [
        ["list_tools", "exec_tool"],
        ["enabled", "disabled"],
    ]
    param_names: ClassVar[list[str]] = ["endpoint", "recording"]
    repeat = 7
    rounds = 2
    number = 1
    warmup_time = 0

    def setup(self, endpoint: str, recording: str) -> None:
        """Create identical server and SQLite configuration for each sample group."""
        _verify_source()
        self.directory = TemporaryDirectory()
        variant = Measurement if recording == "enabled" else DisabledMeasurement
        self.store = variant(Path(self.directory.name) / "calls.sqlite")
        self.server = build_server(measurement=self.store)
        self.runner = asyncio.Runner()
        self.arguments = (
            {}
            if endpoint == "list_tools"
            else {
                "tid": "calendar.compute.nth_weekday_of_month",
                "args": {
                    "year": 2026,
                    "month": 12,
                    "ordinal": 2,
                    "weekday": "wednesday",
                },
            }
        )
        # Prime FastMCP caches outside the measured boundary for both revisions.
        response = self.runner.run(self.server.call_tool(endpoint, self.arguments))
        if response.is_error:
            raise RuntimeError("Benchmark priming call failed")
        self.successful_calls = 1
        self.recording = recording

    async def _calls(self, endpoint: str, *, concurrent: bool) -> None:
        if concurrent:
            responses = await asyncio.gather(
                *(self.server.call_tool(endpoint, self.arguments) for _ in range(COUNT))
            )
        else:
            responses = [
                await self.server.call_tool(endpoint, self.arguments)
                for _ in range(COUNT)
            ]
        if any(response.is_error for response in responses):
            raise RuntimeError("Benchmark application call failed")
        self.successful_calls += len(responses)

    def time_sequential_calls(self, endpoint: str, _recording: str) -> None:
        """Time a batch of 32 successful sequential application calls."""
        self.runner.run(self._calls(endpoint, concurrent=False))

    def time_concurrent_calls(self, endpoint: str, _recording: str) -> None:
        """Time 32 concurrent application calls on the existing inline runtime."""
        self.runner.run(self._calls(endpoint, concurrent=True))

    def teardown(self, _endpoint: str, _recording: str) -> None:
        """Drain outside timing and reject any lost enabled observations."""
        self.runner.close()
        self.store.close()
        with closing(sqlite3.connect(self.store.path)) as connection:
            calls, responses = connection.execute(
                "SELECT COUNT(*), COUNT(r.call_id) FROM calls c "
                "LEFT JOIN responses r USING (call_id)"
            ).fetchone()
        expected = self.successful_calls if self.recording == "enabled" else 0
        if (
            calls != expected
            or responses != expected
            or self.store._dropped  # benchmark counter
            or self.store._failed
        ):
            raise RuntimeError("Latency workload lost observation events")
        self.directory.cleanup()


class GatedMeasurement(Measurement):
    """Hold the writer while a real server fills the unchanged production queue."""

    def __init__(self, path: Path) -> None:
        self.release = Event()
        super().__init__(path)

    def _open_writer_connection(self) -> AbstractContextManager[sqlite3.Connection]:
        if not self.release.wait(30):
            raise TimeoutError("Saturation workload failed to release writer")
        return super()._open_writer_connection()


class MiddlewareSaturation:
    """Report completed-pair loss under the same controlled queue pressure."""

    def setup(self) -> None:
        """Build a server with the ordinary queue and a paused writer connection."""
        _verify_source()
        self.directory = TemporaryDirectory()
        self.store = GatedMeasurement(Path(self.directory.name) / "calls.sqlite")
        self.server = build_server(measurement=self.store)

    def track_missing_completed_pairs(self) -> int:
        """Count missing responses after 1200 successful calls and a full drain."""

        async def calls() -> None:
            for _ in range(SATURATION_COUNT):
                response = await self.server.call_tool("list_tools", {})
                if response.is_error:
                    raise RuntimeError("Saturated application call failed")

        try:
            asyncio.run(calls())
        finally:
            self.store.release.set()
            self.store.close()
        with closing(sqlite3.connect(self.store.path)) as connection:
            completed = connection.execute("SELECT COUNT(*) FROM responses").fetchone()[
                0
            ]
        if self.store._failed:  # benchmark validates actual writer failures
            raise RuntimeError("Saturation writer failed")
        return SATURATION_COUNT - completed

    def teardown(self) -> None:
        """Release and close the writer in all cases."""
        self.store.release.set()
        self.store.close()
        self.directory.cleanup()
