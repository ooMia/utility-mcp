# ruff: noqa: ANN001, ANN201, ANN202, D102, ARG002, FBT003, S608
# Source guard import and ASV fixed positional parameter contract.
"""Single-call boundaries shared by all RF01 scheduling controls."""

import asyncio
import os
import sqlite3
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import ClassVar

# Existing-environment ASV deliberately shares one source and locked runtime.
ROOT = Path(os.environ.get("RF01_CHECKOUT", str(Path(__file__).resolve().parents[3])))
sys.path.insert(0, str(ROOT))


class SingleCall:
    """Compare layers separately; do not subtract unlike boundaries."""

    params: ClassVar = [
        ["B0", "B1", "B2"],
        [
            "direct",
            "catalog",
            "dispatch",
            "serialization",
            "observation",
            "calendar_endpoint",
            "symbols_endpoint",
        ],
    ]
    param_names: ClassVar = ["mode", "boundary"]
    repeat = 5
    rounds = 5
    number = 16
    warmup_time = 0.01

    def setup(self, mode, boundary):
        if "RF01_CHECKOUT" not in os.environ:
            raise NotImplementedError(
                "RF01 is an opt-in lab profile; set RF01_CHECKOUT"
            )
        global dispatch, observe_call, result, Measurement, AccessMode  # noqa: PLW0603
        import utility_mcp  # noqa: PLC0415
        from lab.performance.rf01.server import Experiment  # noqa: PLC0415
        from utility_mcp.execution import dispatch, observe_call  # noqa: PLC0415
        from utility_mcp.mcp_adapter import result  # noqa: PLC0415
        from utility_mcp.measurement import Measurement  # noqa: PLC0415
        from utility_mcp.registry import AccessMode  # noqa: PLC0415

        if (
            Path(utility_mcp.__file__).resolve()
            != (ROOT / "src/utility_mcp/__init__.py").resolve()
        ):
            raise RuntimeError("ASV imported wrong product source")
        if sys._is_gil_enabled():  # noqa: SLF001 - actual measured interpreter
            raise RuntimeError("ASV benchmark unexpectedly enabled GIL")
        self.temp = TemporaryDirectory()
        root = Path(self.temp.name)
        (root / "a.py").write_bytes(b"def target(): return 1\n")
        self.meter = Measurement(root / "calls.sqlite3")
        self.experiment = Experiment(mode, 2, root, self.meter)
        self.server = self.experiment.build()
        self.catalog = self.experiment.actual_catalog
        self.runner = asyncio.Runner()
        self.tid = "calendar.compute.nth_weekday_of_month"
        self.args = {"year": 2026, "month": 12, "ordinal": 2, "weekday": "wednesday"}
        self.expected = {"date": "2026-12-09"}
        self.observed = 0
        self.boundary = boundary
        self._endpoint(False)

    def _endpoint(self, symbols):
        tid = "fs.read.symbols.inspect" if symbols else self.tid
        args = {"path": "a.py"} if symbols else self.args
        response = self.runner.run(
            self.server.call_tool("exec_read_tool", {"tid": tid, "args": args})
        )
        self.observed += 1
        if response.is_error:
            raise AssertionError("endpoint error")
        if symbols:
            if response.structured_content["source"] != "def target(): return 1\n":
                raise AssertionError("bytes")
        elif response.structured_content != self.expected:
            raise AssertionError("calendar")
        return response

    def time_single_call(self, mode, boundary):
        if boundary == "direct":
            value = self.catalog.tools[self.tid].run(**self.args)
        elif boundary == "catalog":
            value = self.catalog.execute(self.tid, self.args, access=AccessMode.READ)
        elif boundary == "dispatch":
            value = dispatch(
                self.catalog, self.tid, self.args, AccessMode.READ
            ).structured_content
        elif boundary == "serialization":
            value = result(self.expected).structured_content
        elif boundary == "observation":
            value = observe_call(
                self.meter,
                "exec_read_tool",
                {"tid": self.tid, "args": self.args},
                lambda: dispatch(self.catalog, self.tid, self.args, AccessMode.READ),
                tid=self.tid,
            ).structured_content
            self.observed += 1
        else:
            self._endpoint(boundary == "symbols_endpoint")
            return
        if value != self.expected:
            raise AssertionError("wrong result")

    def teardown(self, mode, boundary):
        self.runner.close()
        self.meter.close()
        with sqlite3.connect(self.meter.path) as con:
            actual = [
                con.execute(f"select count(*) from {t}").fetchone()[0]
                for t in ("calls", "responses")
            ]
        if actual != [self.observed, self.observed]:
            raise AssertionError((actual, self.observed))
        self.temp.cleanup()
