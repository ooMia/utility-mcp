"""P5 automatic stdio driver. No host or production registrations."""

import asyncio
import itertools
import json
import os
import platform
import random
import sqlite3
import subprocess
import sys
from contextlib import closing
from datetime import UTC, datetime
from hashlib import sha256
from importlib.metadata import version
from pathlib import Path
from tempfile import TemporaryDirectory, gettempdir
from time import perf_counter_ns as clock
from uuid import uuid4

from jsonschema import SchemaError

from lab.hmr.generation import Manager
from lab.performance.append_run_record import append_run_record

from .events import validate
from .wire import Wire


def save(root, kind, token):
    tmp = root / "tmp"
    tmp.write_text(json.dumps(dict(kind=kind, token=token)))
    tmp.replace(root / "candidate.json")
    return clock()


async def apply(wire, broken):
    root = wire.root
    row = wire.row
    expected = {"schema-error": "SchemaError", "provider-error": "ImportError"}
    if row["mode"] == "hmr":
        (root / "activate").touch()
        reply = root / "reply"
        while not reply.exists():
            await asyncio.sleep(0.005)
        result, generation, duration = reply.read_text().split()
        reply.unlink()
        row["activation"].append([result, int(generation), int(duration)])
        if result != (expected[row["change"]] if broken else "accepted") or int(
            generation
        ) != (1 if broken else 2):
            raise ValueError("incorrect activation")
    else:
        if row["mode"] == "preflight-restart":
            try:
                Manager(root).close()
            except (ValueError, ImportError, SchemaError) as exc:
                if broken and type(exc).__name__ == expected[row["change"]]:
                    return
                raise
            if broken:
                raise ValueError("invalid candidate passed preflight")
        await wire.stop()
        await wire.start(broken)
        if broken:
            await wire.stop()
            if expected[row["change"]] != row["startup_errors"][-1][0]:
                raise ValueError("unexpected rejection")


async def stable(wire):
    return await wire.call("exec_read_tool", tid="fixture.stable", args={}) == {
        "ok": True
    }


async def monitor(wire, start, done):
    async def probe(target):
        sent = clock()
        ok = False
        if wire.ready:
            try:
                ok = await asyncio.wait_for(stable(wire), 1)
            except TimeoutError, ConnectionError, OSError:
                pass
        wire.row["probes"].append(
            [(target - start) / 1e6, (sent - target) / 1e6, (clock() - start) / 1e6, ok]
        )
        wire.row["misses"] += int(not ok)

    async with asyncio.TaskGroup() as group:
        target = start
        while not done.is_set():
            group.create_task(probe(target))
            target += 100_000_000
            await asyncio.sleep(max(0, (target - clock()) / 1e9))


async def scenario(wire, diagnostic):
    r = wire.row
    change = r["change"]
    token = r["id"]
    edit = change == "edit"
    existing = edit or change == "logic"
    tid = "fixture.edit" if existing else "fixture.hmr.read"

    async def entries():
        return (await wire.call("list_tools", query=tid))["tools"]

    before = await entries()
    old = await wire.call("exec_read_tool", tid=tid, args={"text": "monday"})
    if (
        not await stable(wire)
        or (
            existing
            and (
                before[0]["input_schema"]["required"] != ["text"]
                or old != {"token": "old", "date": "2026-01-05"}
            )
        )
        or (not existing and (before or old != {"error": "unknown_tool"}))
    ):
        raise ValueError("bad baseline")
    initial_stream = wire.child.stdin
    start = clock()
    done = asyncio.Event()
    monitor_task = (
        asyncio.create_task(monitor(wire, start, done)) if diagnostic else None
    )
    try:
        saved = save(wire.root, change, token)
        broken = change.endswith("error")
        await apply(wire, broken)
        origin = saved
        if broken:
            r["reject_ms"] = (clock() - saved) / 1e6
            if r["mode"] != "restart" and (not await stable(wire) or await entries()):
                raise ValueError("lost baseline")
            await asyncio.sleep(max(0, 2 - (clock() - saved) / 1e9))
            origin = save(wire.root, "add", token)
            r["repair_at_ms"] = (origin - saved) / 1e6
            await apply(wire, False)
        while True:
            r["queries"] += 1
            tools = await entries()
            if tools and tools[0]["input_schema"]["required"] == (
                ["value"] if edit else ["text"]
            ):
                break
            await asyncio.sleep(0.1)
        found = clock()
        item = tools[0]
        output = await wire.call(
            "exec_read_tool",
            tid=item["tid"],
            args={"value" if edit else "text": "monday"},
        )
        end = clock()
        trace = [
            (token, "save", saved),
            (token, "found", found),
            (token, "success", end),
        ]
        pids = r["pids"] if r["mode"] == "hmr" else r["pids"][-1:]
        elapsed = validate(
            trace,
            token,
            output
            == {
                "token": token,
                "date": "2026-01-12" if change == "logic" else "2026-01-05",
            }
            and item["tid"] == tid,
            pids,
            [wire.child.stdin]
            if r["mode"] != "hmr" or wire.child.stdin is initial_stream
            else [],
        )
        r.update(
            trace=list(map(list, trace)),
            save_to_success_ms=elapsed / 1e6,
            change_to_success_ms=(end - start) / 1e6,
            discovery_ms=(found - saved) / 1e6,
        )
        if broken:
            r["recovery_ms"] = (end - origin) / 1e6
        await wire.surface()
        if not await stable(wire) or r["initializes"] != (
            1 if r["mode"] == "hmr" else 2
        ):
            raise ValueError("connection or availability")
    finally:
        done.set()
        if monitor_task:
            await monitor_task


async def trial(change, mode, diagnostic=False, measure=True):
    row = dict(
        id=uuid4().hex,
        mode=mode,
        change=change,
        pids=[],
        start_ms=[],
        activation=[],
        initializes=0,
        calls=0,
        queries=0,
        measure=measure,
        misses=0,
        probes=[],
        ok=False,
    )
    with TemporaryDirectory() as d:
        root = Path(d)
        save(root, "base", "old")
        wire = Wire(root, row)
        try:
            async with asyncio.timeout(15):
                await wire.start()
            async with asyncio.timeout(30):
                await scenario(wire, diagnostic)
            row["ok"] = True
        except Exception as exc:  # noqa: BLE001 - retain failed trial
            row["failure"] = repr(exc)
        finally:
            await wire.stop()
        if measure and row["ok"]:
            persisted = 0
            for db in root.glob("calls-*.sqlite3"):
                with closing(sqlite3.connect(db)) as connection:
                    persisted += connection.execute(
                        "SELECT count(*) FROM calls JOIN responses USING (call_id)"
                    ).fetchone()[0]
            row["persisted"] = persisted
            if persisted != row["calls"]:
                row.update(
                    ok=False, measurement_missing=True, failure="missing measurements"
                )
        if row.get("forced_stop"):
            row["ok"] = False
    return row


def schedule():
    rng = random.Random(513)  # noqa: S311 - balanced trial order
    for change in ("add", "edit", "schema-error", "provider-error"):
        modes = ["restart", "hmr"]
        if change.endswith("error"):
            modes.append("preflight-restart")
        orders = list(itertools.permutations(modes))
        orders *= 6 // len(orders)
        rng.shuffle(orders)
        for pair, order in enumerate(orders):
            for mode in order:
                yield change, mode, pair, "pilot", True
        for mode in modes:
            yield change, mode, 0, "probe", True
    for i in range(4):
        for label, measure in [("aa1", True), ("aa2", True), ("off", False)]:
            yield "add", "hmr", i, label, measure


def revisions():
    """Bind the experiment to the actual clean product and harness snapshot."""
    head = subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip()  # noqa: S607
    dirty = subprocess.check_output(
        [  # noqa: S607 - Git from the experiment PATH
            "git",
            "status",
            "--porcelain",
            "--untracked-files=all",
            "--",
            "src",
            "uv.lock",
            "pyproject.toml",
            "lab/hmr",
            "lab/performance/p5",
        ],
        text=True,
    )
    if dirty:
        raise ValueError("experiment inputs differ from HEAD")
    return head, head


async def main():
    path = Path("lab/performance/runs/p5-pilot.jsonl")
    path.parent.mkdir(exist_ok=True)
    batch = uuid4().hex
    source, harness_head = revisions()
    env = dict(
        python=sys.version,
        platform=platform.platform(),
        lock=sha256(Path("uv.lock").read_bytes()).hexdigest(),
        packages={p: version(p) for p in ["fastmcp", "mcp", "jsonschema", "anyio"]},
        seed=513,
        device=os.stat(gettempdir()).st_dev,
        harness={
            str(p): sha256(p.read_bytes()).hexdigest()
            for d in ["lab/hmr", "lab/performance/p5"]
            for p in Path(d).rglob("*.py")
        },
    )
    config = sha256(json.dumps(env, sort_keys=True).encode()).hexdigest()
    success = True
    for change, mode, pair, label, measure in schedule():
        start = datetime.now(UTC)
        t = clock()
        r = await trial(change, mode, label == "probe", measure)
        success &= r["ok"]
        r.update(batch=batch, environment=env, pair=pair, label=label)
        record = dict(
            schema_version=1,
            runner="p5",
            run_id=r["id"],
            task=change,
            mode="check",
            started_at=start.isoformat(),
            finished_at=datetime.now(UTC).isoformat(),
            duration_ms=(clock() - t) // 1000000,
            source_sha=source,
            harness_head=harness_head,
            config_hash=config,
            status="succeeded" if r["ok"] else "failed",
            exit_code=int(not r["ok"]),
            result=r,
        )
        recovery = path.with_suffix("." + r["id"] + ".json")
        recovery.write_text(json.dumps(record))
        append_run_record(path, record, recovery_path=recovery)
        recovery.unlink()
        print(
            batch,
            change,
            mode,
            pair,
            label,
            r.get("save_to_success_ms"),
            r.get("failure"),
            flush=True,
        )

    return int(not success)


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
