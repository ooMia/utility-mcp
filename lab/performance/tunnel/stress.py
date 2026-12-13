"""Closed-loop read load and separate controlled faults, never against production."""

import asyncio
import itertools
import json
import math
import os
import tempfile
from hashlib import sha256
from pathlib import Path
from time import monotonic

import httpx2

from lab.performance.p5.runner import save, stable
from lab.performance.p5.wire import Wire

from .__main__ import write
from .scenarios import audit, row, transition
from .transport import Tunnel, check


def resources(w):
    pids = [w.child.pid]
    if isinstance(w, Tunnel):
        pids.append([e[2] for e in w.events() if e[0] == "spawn"][-1])
    result = []
    for pid in pids:
        base = Path(f"/proc/{pid}")
        stat = (base / "stat").read_text().split()
        result.append(
            dict(
                pid=pid,
                cpu=(int(stat[13]) + int(stat[14])) / os.sysconf("SC_CLK_TCK"),
                rss=int(stat[23]) * os.sysconf("SC_PAGE_SIZE"),
                fds=len(list((base / "fd").iterdir())),
                children=(base / f"task/{pid}/children").read_text().split(),
            )
        )
    return result


def percentiles(samples):
    values = sorted(samples)
    return {
        f"p{p}": values[math.ceil(len(values) * p / 100) - 1]
        for p in (50, 95, 99)
        if values and (p != 99 or len(values) >= 10000)
    }


async def read(w, text):
    return await w.call("exec_read_tool", tid="fixture.edit", args={"text": text})


async def load(w, workers, kind, warmup=5, seconds=30):
    text = (kind + ":").ljust(1024, "a")
    expected = {"token": "A", "echo": text}
    if kind == "cpu":
        data = text.encode()
        for _ in range(10000):
            data = sha256(data).digest()
        expected["digest"] = data.hex()
    errors = {}
    samples = []

    async def worker(until, record):
        while monotonic() < until:
            start = monotonic()
            try:
                result = await asyncio.wait_for(read(w, text), 5)
            except (TimeoutError, ConnectionError, httpx2.HTTPError) as exc:
                key = type(exc).__name__
                errors[key] = errors.get(key, 0) + 1
            else:
                check(result == expected, "payload mismatch")
                if record:
                    samples.append(round(1000 * (monotonic() - start), 4))

    async def group(duration, record):
        until = monotonic() + duration
        await asyncio.gather(*(worker(until, record) for _ in range(workers)))

    await group(warmup, False)
    errors.clear()
    stats = []

    async def sample():
        while True:
            point = {"processes": resources(w)}
            if isinstance(w, Tunnel):
                point["queue"] = await w.health("queue")
            stats.append(point)
            await asyncio.sleep(1)

    task = asyncio.create_task(sample())
    start = monotonic()
    try:
        await group(seconds, True)
    finally:
        elapsed = monotonic() - start
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)
    w.row.update(
        duration=elapsed,
        samples=samples,
        errors=errors,
        rps=len(samples) / elapsed,
        stats=stats,
        **percentiles(samples),
    )
    check(bool(stats) and bool(samples), "no load evidence")


async def switch(w, n):
    save(w.root, "base", "A" if n % 2 else "B")
    (w.root / "activate").touch()
    path = w.root / "reply"
    while not path.exists():
        await asyncio.sleep(0.005)
    status, gen, _ = path.read_text().split()
    path.unlink()
    check(status == "accepted" and int(gen) == n, "activation sequence")
    check(
        (await read(w, "test"))["token"] == ("A" if n % 2 else "B"), "wrong generation"
    )


async def fault(w, case, cycles=1000):
    r = w.row
    if case == "repeat":
        r["samples"] = [resources(w)]
        for i in range(2, cycles + 2):
            await switch(w, i)
            if (i - 1) % 50 == 0:
                r["samples"].append(resources(w))
    elif case == "crash":
        await w.replace(crash=True, guard=True)
        check(await stable(w), "failed crash recovery")
    elif case == "saturation":
        # Fixed offered rate, independent of previous completion.
        start = monotonic()

        async def issue(i):
            sent = monotonic() - start
            try:
                await asyncio.wait_for(read(w, f"slow:{i}"), 2)
            except (TimeoutError, httpx2.HTTPError) as exc:
                return sent, type(exc).__name__
            return sent, "ok"

        jobs = []
        r["queues"] = []
        for i in range(128):
            await asyncio.sleep(max(0, start + i * 0.001 - monotonic()))
            jobs.append(asyncio.create_task(issue(i)))
            if i % 16 == 0:
                r["queues"].append(await w.health("queue"))
        r["outcomes"] = await asyncio.gather(*jobs)
        r["queues"].append(await w.health("queue"))
        await asyncio.sleep(4)
        check(await stable(w), "no recovery after load")
    elif case in ("loss", "delay"):
        (w.root / "trace").touch()
        task = asyncio.create_task(read(w, "slow:unique"))
        log = w.root / "journal"
        while not (log.exists() and log.read_text().endswith("\n")):
            await asyncio.sleep(0.005)
        if case == "loss":
            r["response_discarded"] = True
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)
            check(task.cancelled(), "response already delivered")
            await asyncio.sleep(0.8)
        else:
            await switch(w, 2)
            check((await task).get("token") == "A", "delayed result")
        r["journal"] = [json.loads(line) for line in log.read_text().splitlines()]
        check(sum(e[1] == 1 for e in r["journal"]) == 1, "duplicate execution")
    else:
        # Probe the external ingress even while the lifecycle is changing.
        r["probes"] = []
        start = monotonic()

        async def probe(slot):
            sent = monotonic()
            try:
                ok = await asyncio.wait_for(stable(w), 1)
            except ValueError, TimeoutError, RuntimeError, OSError, httpx2.HTTPError:
                ok = False
            r["probes"].append([slot, sent - start, monotonic() - start, ok])

        done = asyncio.Event()

        async def monitor():
            async with asyncio.TaskGroup() as group:
                slot = 0
                while not done.is_set():
                    group.create_task(probe(slot))
                    slot += 1
                    await asyncio.sleep(max(0, start + slot * 0.1 - monotonic()))

        task = asyncio.create_task(monitor())
        try:
            await asyncio.sleep(0.2)
            save(w.root, case, "B")
            await transition(w, case)
            await asyncio.sleep(0.5)
            if case == "add":
                check(
                    (
                        await w.call(
                            "exec_read_tool", tid="fixture.hmr.read", args={"text": "x"}
                        )
                    )["token"]
                    == "B",  # noqa: S105 - fixture revision
                    "change missing",
                )
            else:
                check((await read(w, "test")).get("token") == "A", "rejection failed")
        finally:
            done.set()
            await task


async def run(job, quick=False):
    layer, mode, measure, case, workers, rep = job
    r = row(mode, measure)
    r.update(job=job, start_ms=[])
    with tempfile.TemporaryDirectory() as d:
        root = Path(d)
        save(root, "base", "A")
        if layer == "L1":
            r["mode"] = "hmr" if mode == "H0" else "restart"
            w = Wire(root, r)
        else:
            w = Tunnel(root, r)
        try:
            async with asyncio.timeout(180):
                await w.start()
                check(await stable(w), "baseline")
                if workers:
                    await load(w, workers, case, *((0.1, 0.5) if quick else (5, 30)))
                else:
                    await fault(w, case, 4 if quick else 1000)
                r["ok"] = True
        finally:
            await w.stop()
            if layer == "L2":
                audit(w)
                if case in ("loss", "saturation"):
                    r["unreceived_observations"] = r.get("persisted", 0) - r["calls"]
                    r["measurement_missing"] = None
            elif measure:
                w.events = lambda: []
                audit(w)
    return r


def jobs(name, without_child):
    if name == "load":
        for workers, kind, measure, mode, rep, layer in itertools.product(
            (1, 4, 16),
            ("read", "cpu", "io"),
            (False, True),
            ("R0", "H0"),
            range(3),
            ("L1", "L2"),
        ):
            yield layer, mode, measure, kind, workers, rep
    else:
        for case in ("delay", "loss", "repeat", "crash", "saturation"):
            yield "L2", "H0", True, case, 0, 0
        for mode in (
            ("R0", "R1", "H0") if without_child else ("R0", "R1", "R2", "R3", "H0")
        ):
            yield "L2", mode, True, "add", 0, 0
            if mode in ("R1", "R3", "H0"):
                yield "L2", mode, True, "schema-error", 0, 0


async def stress(directory, name, without_child):
    for i, job in enumerate(jobs(name, without_child)):
        path = directory / f"case-{i:03}.json"
        if not path.exists():
            print(job, flush=True)
            write(path, await run(job))
