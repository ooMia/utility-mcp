# ruff: noqa: ANN202, INP001, ANN201, ANN001, ANN003, D103, S101, T201
"""Characterize cancellation of the actual bounded-native B1 tool control."""

import asyncio
import json
import os
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event

from lab.performance.rf01.server import Experiment
from utility_mcp.measurement import Measurement


async def main():
    with TemporaryDirectory(dir=Path(os.environ["RF01_ROOT"]) / "tmp") as d:
        root = Path(d)
        meter = Measurement(root / "calls.sqlite3")
        experiment = Experiment("B1", 1, root, meter)
        captured = {}
        register = experiment.register

        def capture(fn, annotations):
            tool = register(fn, annotations)
            captured[tool.name] = tool
            return tool

        experiment.register = capture
        experiment.build()
        entered, release, done = Event(), Event(), Event()
        tool = experiment.actual_catalog.tools["calendar.compute.nth_weekday_of_month"]

        def controlled(**args):
            entered.set()
            try:
                if not release.wait(5):
                    raise TimeoutError("release deadline")
                return tool.run(**args)
            finally:
                done.set()

        experiment.actual_catalog.tools[tool.tid] = replace(tool, run=controlled)
        task = asyncio.create_task(
            captured["exec_read_tool"].run(
                {
                    "tid": tool.tid,
                    "args": {
                        "year": 2026,
                        "month": 12,
                        "ordinal": 2,
                        "weekday": "wednesday",
                    },
                }
            )
        )
        try:
            assert await asyncio.wait_for(asyncio.to_thread(entered.wait, 4), 5)
            assert experiment.native_worker_admission.borrowed_tokens == 1
            task.cancel()
            [outcome] = await asyncio.wait_for(
                asyncio.gather(task, return_exceptions=True), 2
            )
            assert isinstance(outcome, asyncio.CancelledError)
            result = {
                "native_cancelled": True,
                "actual_B1_wrapper_borrowed_tokens": experiment.native_worker_admission.borrowed_tokens,
                "worker_done_when_caller_returned": done.is_set(),
            }
            assert result["actual_B1_wrapper_borrowed_tokens"] == 0
            assert not result["worker_done_when_caller_returned"]
        finally:
            release.set()
            assert await asyncio.wait_for(asyncio.to_thread(done.wait, 4), 5)
            meter.close()
        (
            Path(__file__).with_name("rf01") / "evidence/b1-wrapper-cancellation.json"
        ).write_text(json.dumps(result, indent=2) + "\n")
        print(json.dumps(result))


if __name__ == "__main__":
    asyncio.run(main())
