"""Read-only HTTP interface and independently scheduled host observation."""

import asyncio
import fcntl
import os
import sqlite3
import time
from contextlib import asynccontextmanager, contextmanager
from pathlib import Path
from typing import Optional

from fastapi import FastAPI, HTTPException, Query, Response

from .availability import TIMEOUT, probe, result
from .local_observer import LocalCollector
from .mcp_observer import UsageUnavailable, read_usage
from .monitoring_store import MonitoringStore
from .targets import load_targets, local_targets

ROOT = Path(__file__).resolve().parents[1]
if os.getenv("NODEPULSE_LOCAL") == "1":
    targets = local_targets(os.getenv("NODEPULSE_MEASUREMENT_DB"))
    os.environ["NODEPULSE_MEASUREMENT_DB"] = targets["measurement"].address
else:
    targets = load_targets(Path(os.getenv("NODEPULSE_CONFIG", ROOT / "config.toml")))
monitor = MonitoringStore(
    Path(os.getenv("NODEPULSE_DB_PATH", ROOT / "data/observer.db")), targets
)


@contextmanager
def exclusive(path):
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(str(path.resolve()) + ".lock", "a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        yield


async def run_probe(target, collector):
    return await asyncio.to_thread(probe, target, collector)


async def pause(stop, seconds):
    try:
        await asyncio.wait_for(stop.wait(), seconds)
    except TimeoutError:
        pass


class Health:
    def __init__(self):
        self.completed = None
        self.saved = None
        self.errors = set()

    def report(self, targets):
        age = time.time() - self.completed if self.completed else None
        stale = (
            age is None
            or age < 0
            or age > (45 if any(t.kind != "local" for t in targets.values()) else 180)
        )
        return dict(
            ok=bool(targets) and not stale and not self.errors,
            configured=bool(targets),
            last_completed=self.completed,
            last_saved=self.saved,
            storage_error=bool(self.errors),
            stale=stale,
        )


health_state = Health()


async def sample_forever(store, stop, run=run_probe, interval=15, state=None):
    state = state or Health()

    async def save(key, func, *args):
        try:
            await asyncio.to_thread(func, *args)
            state.errors.discard(key)
        except OSError, sqlite3.Error:
            state.errors.add(key)
            return False
        return True

    async def collect(t):
        collector = LocalCollector() if t.kind == "local" else None
        period = 60 if collector else interval
        while not stop.is_set():
            due = time.monotonic() + period
            task = asyncio.create_task(run(t, collector))
            try:
                row = await asyncio.wait_for(asyncio.shield(task), TIMEOUT)
            except TimeoutError:
                row = result(
                    t.id, "unknown", "timeout", int(time.time()), TIMEOUT * 1000
                )
            except Exception:
                row = result(t.id, "unknown", "probe_error", int(time.time()), None)
            if await save(t.id, store.record, row):
                state.saved = int(time.time())
            state.completed = int(time.time())
            # Never start a second probe while a timed out worker still runs.
            await asyncio.gather(task, return_exceptions=True)
            await pause(stop, max(0, due - time.monotonic()))

    async def cleanup():
        while not stop.is_set():
            await save(None, store.prune)
            await pause(stop, 60)

    workers = [asyncio.create_task(collect(t)) for t in store.targets.values()]
    workers.append(asyncio.create_task(cleanup()))
    try:
        await stop.wait()
    finally:
        for task in workers:
            task.cancel()
        await asyncio.gather(*workers, return_exceptions=True)


@asynccontextmanager
async def lifespan(app):
    with exclusive(monitor.path):
        monitor.initialize()
        stop = asyncio.Event()
        task = asyncio.create_task(sample_forever(monitor, stop, state=health_state))
        try:
            yield
        finally:
            stop.set()
            await task


app = FastAPI(lifespan=lifespan)


@app.get("/api/health")
def health():
    return health_state.report(monitor.targets)


def require_device(device):
    if device is not None and device not in monitor.targets:
        raise HTTPException(status_code=404, detail="관측 대상이 없습니다.")
    return device


def no_store(response):
    response.headers["Cache-Control"] = "no-store"


@app.get("/api/overview")
def get_overview(response: Response):
    no_store(response)
    return {**monitor.overview(), "observer": health()}


@app.get("/api/history")
def get_history(
    response: Response,
    minutes: int = Query(60, ge=1, le=10080),
    device: Optional[str] = None,
):
    no_store(response)
    return monitor.history(minutes, require_device(device))


@app.get("/api/events")
def get_events(
    response: Response,
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0, le=2_147_483_647),
    device: Optional[str] = None,
):
    no_store(response)
    return monitor.events(require_device(device), limit, offset)


@app.get("/api/devices/{device_id}")
def get_device(
    device_id: str, response: Response, minutes: int = Query(60, ge=1, le=10080)
):
    no_store(response)
    return monitor.device(require_device(device_id), minutes)


@app.get("/api/mcp/usage")
def get_mcp_usage(response: Response):
    no_store(response)
    try:
        return read_usage()
    except UsageUnavailable as exc:
        raise HTTPException(
            status_code=503, detail=str(exc), headers={"Cache-Control": "no-store"}
        ) from None
