# ruff: noqa: B023, S608, INP001, ANN201, ANN001, ANN202, D103, S101, T201, PLR0915, PLR2004, PT018
"""Actual stdio read/write correctness, separate from timed performance samples."""

import asyncio
import hashlib
import json
import os
import sqlite3
import sys
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "lab/performance/rf01/evidence"


async def trial(mode):
    with TemporaryDirectory(dir=Path(os.environ["RF01_ROOT"]) / "fixtures") as d:
        root = Path(d)
        original = "def target(): return '원본'\r\n".encode()
        (root / "a.py").write_bytes(original)
        (root / "b.py").write_bytes(original)
        db = root / "calls.sqlite3"
        trace = root / "trace.json"
        count = 0
        env = {
            k: os.environ[k]
            for k in (
                "HOME",
                "PATH",
                "TMPDIR",
                "XDG_CACHE_HOME",
                "XDG_CONFIG_HOME",
                "XDG_STATE_HOME",
            )
            if k in os.environ
        }
        env["UTILITY_MCP_MEASUREMENT_FILE"] = str(db)
        params = StdioServerParameters(
            command=sys.executable,
            args=[
                "-m",
                "lab.performance.rf01.server",
                mode,
                "2",
                str(root),
                str(trace),
            ],
            env=env,
            cwd=str(ROOT),
        )
        async with stdio_client(params) as streams, ClientSession(*streams) as client:
            await client.initialize()

            async def call(tid, args, endpoint="exec_read_tool"):
                nonlocal count
                count += 1
                response = await asyncio.wait_for(
                    client.call_tool(endpoint, {"tid": tid, "args": args}), 15
                )
                assert (
                    json.loads(response.content[0].text) == response.structured_content
                )
                return response

            async def ref():
                found = await call("search", {"path": "a.py", "name": "target"})
                inspected = await call(
                    "inspect",
                    {"symbol_id": found.structured_content["matches"][0]["symbol_id"]},
                )
                return inspected.structured_content["edit_ref"]

            initial = await ref()
            replacements = ["def target(): return 2\r\n", "def target(): return 3\r\n"]
            arguments = [
                {"edit_ref": initial, "replacement": text, "request_id": f"writer-{i}"}
                for i, text in enumerate(replacements)
            ]
            denied = await call("edit", arguments[0])
            assert denied.is_error and denied.structured_content == {
                "error": "access_denied"
            }
            assert (root / "a.py").read_bytes() == original
            launch, ready = asyncio.Event(), asyncio.Event()
            arrived = 0

            async def writer(index):
                nonlocal arrived
                arrived += 1
                if arrived == 2:
                    ready.set()
                await launch.wait()
                return await call(
                    "edit" if index == 0 else "fs.write.symbols.edit",
                    arguments[index],
                    "exec_tool" if index == 0 else "exec_write_tool",
                )

            tasks = [asyncio.create_task(writer(i)) for i in range(2)]
            await asyncio.wait_for(ready.wait(), 5)
            launch.set()
            outcomes = await asyncio.wait_for(asyncio.gather(*tasks), 20)
            assert sum(not x.is_error for x in outcomes) == 1
            winner = next(i for i, x in enumerate(outcomes) if not x.is_error)
            assert outcomes[1 - winner].structured_content == {"error": "stale_symbol"}
            committed = replacements[winner].encode()
            assert (root / "a.py").read_bytes() == committed
            stat = (root / "a.py").stat()
            replay = await call("edit", arguments[winner], "exec_write_tool")
            assert replay.structured_content == outcomes[winner].structured_content
            assert (root / "a.py").stat().st_ino == stat.st_ino
            assert (root / "a.py").stat().st_mtime_ns == stat.st_mtime_ns
            receipt = await call(
                "inspect_change",
                {"receipt_id": replay.structured_content["receipt_id"]},
            )
            assert receipt.structured_content["syntax_valid"]
            fresh = await ref()
            final = b"def target(): return 4\r\n"
            read, write, other = await asyncio.wait_for(
                asyncio.gather(
                    call("inspect", {"path": "a.py"}),
                    call(
                        "edit",
                        {
                            "edit_ref": fresh,
                            "replacement": final.decode(),
                            "request_id": "read-write",
                        },
                        "exec_write_tool",
                    ),
                    call("inspect", {"path": "b.py"}),
                ),
                20,
            )
            assert not write.is_error
            observed = read.structured_content["source"].encode()
            assert observed in (committed, final)
            assert (
                read.structured_content["version"]
                == hashlib.sha256(observed).hexdigest()
            )
            assert other.structured_content["source"].encode() == original
            assert (root / "a.py").read_bytes() == final
            reads = await asyncio.wait_for(
                asyncio.gather(
                    *(
                        call("inspect", {"path": "a.py" if i % 2 else "b.py"})
                        for i in range(8)
                    )
                ),
                20,
            )
            assert all(not x.is_error for x in reads)
            for i, response in enumerate(reads):
                expected = final if i % 2 else original
                assert response.structured_content["source"].encode() == expected
                assert (
                    response.structured_content["version"]
                    == hashlib.sha256(expected).hexdigest()
                )
            assert (root / "b.py").read_bytes() == original
            stale_count = 1
            for width in (1, 2, 4, 8):
                fresh_ref = await ref()
                launch, ready = asyncio.Event(), asyncio.Event()
                arrived = 0
                versions = [
                    f"def target(): return {width * 10 + i}\r\n" for i in range(width)
                ]

                async def competing(index):
                    nonlocal arrived
                    arrived += 1
                    if arrived == width:
                        ready.set()
                    await launch.wait()
                    return await call(
                        "edit",
                        {
                            "edit_ref": fresh_ref,
                            "replacement": versions[index],
                            "request_id": f"width-{width}-writer-{index}",
                        },
                        "exec_tool" if index % 2 else "exec_write_tool",
                    )

                competitors = [asyncio.create_task(competing(i)) for i in range(width)]
                await asyncio.wait_for(ready.wait(), 5)
                launch.set()
                answers = await asyncio.wait_for(asyncio.gather(*competitors), 20)
                assert sum(not answer.is_error for answer in answers) == 1
                winner = next(
                    i for i, answer in enumerate(answers) if not answer.is_error
                )
                assert all(
                    answer.structured_content == {"error": "stale_symbol"}
                    for answer in answers
                    if answer.is_error
                )
                final = versions[winner].encode()
                assert (root / "a.py").read_bytes() == final
                stale_count += width - 1
        summary = json.loads(trace.read_text())
        assert summary["normal_return"] and summary["peak_worker"] <= 2
        with closing(sqlite3.connect(db)) as con:
            rows = [
                con.execute(f"select count(*) from {t}").fetchone()[0]
                for t in ("calls", "responses")
            ]
            errors = sorted(
                x[0]
                for x in con.execute(
                    "select error_code from responses where outcome='error'"
                )
            )
            assert rows == [count, count]
            assert errors == sorted(
                ["access_denied", *(["stale_symbol"] * stale_count)]
            )
            assert con.execute("pragma foreign_key_check").fetchall() == []
        return {
            "mode": mode,
            "rpc_calls": count,
            "db_counts": rows,
            "expected_errors": errors,
            "two_writer_one_success_one_stale": True,
            "writer_concurrency_verified": [1, 2, 4, 8],
            "read_write_snapshot_and_digest": True,
            "replay_receipt_inode_preserved": True,
            "normal_return": True,
            "final_sha256": hashlib.sha256(final).hexdigest(),
            "peak_worker": summary["peak_worker"],
        }


async def main():
    results = [await trial(mode) for mode in ("B0", "B1", "B2")]
    (OUT / "stdio-correctness.json").write_text(json.dumps(results, indent=2) + "\n")
    print(json.dumps(results, indent=2))


if __name__ == "__main__":
    asyncio.run(main())
