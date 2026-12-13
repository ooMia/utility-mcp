# ruff: noqa: INP001, ANN201, ANN001, ANN202, ANN003, S101, T201, PLR0915, D103, PLR2004, PT018
"""Check actual FastMCP timeout versus completed mutation after performance runs."""

import asyncio
import hashlib
import json
import os
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event

from mcp.shared.exceptions import MCPError

from lab.performance.rf01.server import Experiment
from utility_mcp.measurement import Measurement

OUT = Path(__file__).with_name("rf01") / "evidence"


async def main():
    with TemporaryDirectory(dir=Path(os.environ["RF01_ROOT"]) / "tmp") as d:
        root = Path(d)
        target = root / "a.py"
        before = b"def target(): return 1\n"
        after = b"def target(): return 2\n"
        target.write_bytes(before)
        meter = Measurement(root / "calls.sqlite3")
        experiment = Experiment("B2", 1, root, meter)
        original_factory = experiment.register
        captured = {}

        def timed(fn, annotations):
            tool = original_factory(fn, annotations)
            if tool.name == "exec_write_tool":
                tool.timeout = 1.0
            captured[tool.name] = tool
            return tool

        experiment.register = timed
        service = experiment.build()

        async def call(tid, args, endpoint="exec_read_tool"):
            return await service.call_tool(endpoint, {"tid": tid, "args": args})

        entered, release = Event(), Event()
        draining = asyncio.Event()
        mutation = []
        try:
            found = await call("search", {"path": "a.py", "name": "target"})
            sid = found.structured_content["matches"][0]["symbol_id"]
            inspected = await call("inspect", {"symbol_id": sid})
            args = {
                "edit_ref": inspected.structured_content["edit_ref"],
                "replacement": after.decode(),
                "request_id": "timeout-edit",
            }
            original = experiment.actual_catalog.tools["fs.write.symbols.edit"]

            def controlled(**arguments):
                entered.set()
                if not release.wait(5):
                    raise TimeoutError("worker release deadline")
                response = original.run(**arguments)
                mutation.append(response)
                return response

            experiment.actual_catalog.tools[original.tid] = replace(
                original, run=controlled
            )
            phase = experiment.gate.on_phase

            def notify(name, tid):
                phase(name, tid)
                if name == "draining":
                    draining.set()

            experiment.gate.on_phase = notify
            task = asyncio.create_task(
                captured["exec_write_tool"].run({"tid": "edit", "args": args})
            )
            assert await asyncio.wait_for(asyncio.to_thread(entered.wait, 5), 6)
            try:
                await asyncio.wait_for(draining.wait(), 4)
                assert experiment.gate.workers.borrowed_tokens == 1
                assert experiment.gate.domains["symbols"].locked()
                assert target.read_bytes() == before
            finally:
                release.set()
            [outcome] = await asyncio.wait_for(
                asyncio.gather(task, return_exceptions=True), 6
            )
            assert isinstance(outcome, MCPError), type(outcome).__name__
            code = getattr(
                outcome, "code", getattr(getattr(outcome, "error", None), "code", None)
            )
            assert code == -32000, code
            assert target.read_bytes() == after
            assert len(mutation) == 1 and mutation[0]["applied"]
            assert experiment.gate.workers.borrowed_tokens == 0
            stat = target.stat()
            replay = await call("edit", args, "exec_write_tool")
            assert replay.structured_content == mutation[0]
            assert target.stat().st_ino == stat.st_ino
            assert target.stat().st_mtime_ns == stat.st_mtime_ns
            receipt = await call(
                "inspect_change", {"receipt_id": mutation[0]["receipt_id"]}
            )
            assert receipt.structured_content["syntax_valid"]
            found = await call("search", {"path": "a.py", "name": "target"})
            fresh = await call(
                "inspect",
                {"symbol_id": found.structured_content["matches"][0]["symbol_id"]},
            )
            fresh_ref = fresh.structured_content["edit_ref"]
            launch, ready = asyncio.Event(), asyncio.Event()
            arrived = 0
            replacements = ["def target(): return 3\n", "def target(): return 4\n"]

            async def contender(index):
                nonlocal arrived
                arrived += 1
                if arrived == 2:
                    ready.set()
                await launch.wait()
                return await call(
                    "edit" if index == 0 else "fs.write.symbols.edit",
                    {
                        "edit_ref": fresh_ref,
                        "replacement": replacements[index],
                        "request_id": f"race-{index}",
                    },
                    "exec_tool" if index == 0 else "exec_write_tool",
                )

            competitors = [asyncio.create_task(contender(i)) for i in range(2)]
            await asyncio.wait_for(ready.wait(), 4)
            launch.set()
            outcomes = await asyncio.wait_for(asyncio.gather(*competitors), 6)
            assert sum(not r.is_error for r in outcomes) == 1
            winner = next(i for i, r in enumerate(outcomes) if not r.is_error)
            assert outcomes[1 - winner].structured_content == {"error": "stale_symbol"}
            assert target.read_bytes() == replacements[winner].encode()
            result = {
                "timeout_exception": type(outcome).__name__,
                "code": code,
                "worker_tokens_retained_until_completion": True,
                "mutation_completed_despite_timeout": True,
                "before_sha256": hashlib.sha256(before).hexdigest(),
                "after_sha256": hashlib.sha256(after).hexdigest(),
                "replay_preserved_receipt_and_inode": True,
                "two_writer_cross_endpoint_one_success_one_stale": True,
                "two_writer_final_sha256": hashlib.sha256(
                    target.read_bytes()
                ).hexdigest(),
                "boundary": "actual FunctionTool.run metadata timeout; real Catalog/PythonSymbols; post-performance check",
            }
            (OUT / "fastmcp-timeout.json").write_text(
                json.dumps(result, indent=2) + "\n"
            )
            print(json.dumps(result, indent=2))
        finally:
            release.set()
            meter.close()


if __name__ == "__main__":
    asyncio.run(main())
