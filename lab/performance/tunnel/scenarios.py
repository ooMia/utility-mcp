"""Save-to-correct-result measurements."""

import asyncio
import json
import sqlite3
import tempfile
from contextlib import closing
from pathlib import Path
from time import monotonic_ns as now
from uuid import uuid4

import httpx2

from lab.hmr.generation import Manager
from lab.performance.p5 import runner as p5

from .transport import Tunnel, check

MODES = ("R0", "R1", "R2", "R3", "H0")
CHANGES = ("add", "edit", "logic", "schema-error", "provider-error")
ERRORS = {
    "schema-error": "SchemaError",
    "provider-error": "ImportError",
    "syntax-error": "SyntaxError",
}


def row(mode, measure=True):
    return dict(
        id=uuid4().hex,
        mode=mode,
        calls=0,
        initializes=0,
        pids=[],
        measure=measure,
        activation=[],
        ok=False,
    )


def audit(w):
    r = w.row
    r.pop("stderr_tail", None)
    events = w.events()
    r["events"] = events
    if r["measure"]:
        count = 0
        for db in w.root.glob("calls-*.sqlite3"):
            with closing(sqlite3.connect(db)) as c:
                calls = c.execute("select count(*) from calls").fetchone()[0]
                replies = c.execute("select count(*) from responses").fetchone()[0]
                count += c.execute(
                    "select count(*) from calls join responses using(call_id)"
                ).fetchone()[0]
                check(
                    calls == replies
                    and not c.execute("pragma foreign_key_check").fetchall(),
                    "orphan rows",
                )
        r["persisted"] = count
        r["measurement_missing"] = count != r["calls"]


async def transition(w, kind, guard=False):
    r = w.row
    mode = r["mode"]
    error = ERRORS.get(kind)
    times = r.setdefault("times", [])
    t = {"save": now()}
    times.append(t)
    if mode in ("R1", "R3"):
        try:
            Manager(w.root).close()
        except Exception as exc:
            if type(exc).__name__ != error:
                raise
            t["reject"] = now()
            return
        check(not error, "invalid preflight")
        t["validation"] = now()
    if mode == "H0":
        (w.root / "activate").touch()
        reply = w.root / "reply"
        while not reply.exists():
            await asyncio.sleep(0.005)
        status, gen, ns = reply.read_text().split()
        reply.unlink()
        r["activation"].append([status, int(gen), int(ns)])
        check(status == (error or "accepted"), "activation status")
        check(int(gen) == (1 if error else 2), "generation")
        t["reject" if error else "activated"] = now()
    else:
        if mode in ("R0", "R1"):
            await w.stop()
            await w.start(bool(error))
        else:
            await w.replace(bool(error), guard=guard)
        if error:
            while True:
                failed = [
                    e for e in w.events()[w.offset :] if e[0] not in ("spawn", "exit")
                ]
                if failed:
                    check(failed[0][0] == error, "wrong startup error")
                    break
                await asyncio.sleep(0.01)
            t["reject"] = now()
            if mode == "R0":
                await w.stop()
            return
    t["protocol"] = now()


async def trial(mode, change, measure=True, guard=False, provider=False):
    r = row(mode, measure)
    r["change"] = change
    with tempfile.TemporaryDirectory() as d:
        root = Path(d)
        w = Tunnel(root, r)
        save = p5.save
        if provider:
            from .source import publish

            save = publish
            (root / "trace").touch()
        save(root, "base", "old")
        try:
            async with asyncio.timeout(70):
                await w.start()
                check(await p5.stable(w), "baseline")
                first = (await w.health("mcp"))["details"]["child_generation"]
                r["poll"] = (await w.health("control-plane"))["state"]
                tid = (
                    "fixture.edit"
                    if change in ("edit", "logic")
                    else "fixture.hmr.read"
                )
                if provider:
                    from .source import TID

                    tid = TID

                async def discover():
                    return (await w.call("list_tools", query=tid))["tools"]

                old = await discover()
                check(bool(old) == (provider or tid == "fixture.edit"), "old catalog")
                save(root, change, r["id"])
                await transition(w, change, guard)
                final = change
                if change in ERRORS:
                    r["reject_ms"] = (now() - r["times"][0]["save"]) / 1e6
                    if mode in ("R1", "R3", "H0"):
                        check(
                            await p5.stable(w) and await discover() == old,
                            "lost baseline",
                        )
                    await asyncio.sleep(max(0, 2 - r["reject_ms"] / 1000))
                    final = "logic" if provider else "add"
                    save(root, final, r["id"])
                    if mode == "R2":
                        # A failed boot is retried by the tunnel itself.
                        t = {"save": now()}
                        r["times"].append(t)
                        while True:
                            try:
                                await w.handshake()
                            except httpx2.HTTPStatusError, OSError, TimeoutError:
                                await asyncio.sleep(0.05)
                            else:
                                break
                        t["protocol"] = now()
                    else:
                        await transition(w, final, guard)
                t = r["times"][-1]
                items = await discover()
                item = next(i for i in items if i["tid"] == tid)
                t["found"] = now()
                field = "value" if final == "edit" else "text"
                args = {field: "monday"}
                expected = {
                    "token": r["id"],
                    "date": "2026-01-12" if final == "logic" else "2026-01-05",
                }
                if provider:
                    from .source import oracle

                    args, expected = oracle(final)
                check(
                    set(item["input_schema"]["required"]) == set(args), "wrong schema"
                )
                t["invoke"] = now()
                result = await w.call("exec_read_tool", tid=tid, args=args)
                t["end"] = now()
                check(result == expected, "wrong result")
                if provider:
                    check(
                        await w.call(
                            "exec_read_tool",
                            tid="calendar.nth_weekday_of_month",
                            args=args,
                        )
                        == expected,
                        "alias",
                    )
                    r["journal"] = [
                        json.loads(line)
                        for line in (root / "journal").read_text().splitlines()
                    ]
                    check(
                        r["journal"][-1][2] == r["id"] and r["journal"][-1][3],
                        "unpublished snapshot",
                    )
                if final == "edit":
                    stale = (
                        {"text": "monday"} if not provider else {**args, "ordinal": 1}
                    )
                    check(
                        "error" in await w.call("exec_read_tool", tid=tid, args=stale),
                        "stale schema accepted",
                    )
                check(await p5.stable(w), "final stable")
                last = (await w.health("mcp"))["details"]["child_generation"]
                r["children"] = [first, last]
                check(
                    r["initializes"] == (1 if mode == "H0" else 2),
                    "unexpected handshake count",
                )
                if mode in ("R2", "R3"):
                    check(any(e[0] == "exit" for e in w.events()), "no normal exit")

                check((first == last) == (mode == "H0"), "wrong child")
                check(
                    (len(r["pids"]) == 1) == (mode in ("H0", "R2", "R3")),
                    "wrong tunnel",
                )
                r["ms"] = (t["end"] - t["save"]) / 1e6
                r["ok"] = True
        except Exception as exc:  # noqa: BLE001 - retain failed trial
            r["failure"] = repr(exc)[:220]
        finally:
            await w.stop()
            audit(w)
            if r.get("forced_stop"):
                r["ok"] = False
    return r
