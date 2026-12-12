"""Read-only HTTP interface and independently scheduled host observation."""
import asyncio
import logging
import os
import sqlite3
import time
from pathlib import Path
from typing import Optional

from fastapi import FastAPI, HTTPException, Query, Response

DB_PATH = Path(os.environ.get(
    "NODEPULSE_DB_PATH", Path(__file__).resolve().parents[1] / "data" / "app.db"
)).expanduser()


def get_db():
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


app = FastAPI()


@app.get("/api/health")
def health():
    return {"ok": True}


# Only the background sampler writes to the monitoring store.
if __package__:
    from .local_observer import LocalCollector
    from .mcp_observer import UsageUnavailable, read_usage
    from .monitoring_store import INTERVAL, MonitoringStore
    from .simulated_observer import DEVICE_BY_ID
else:
    from local_observer import LocalCollector
    from mcp_observer import UsageUnavailable, read_usage
    from monitoring_store import INTERVAL, MonitoringStore
    from simulated_observer import DEVICE_BY_ID

monitor = MonitoringStore(get_db)
logger = logging.getLogger('monitoring')


def sample(collector):
    now = int(time.time())
    try:
        local = collector.collect(now)
    except (OSError, ValueError, OverflowError):
        logger.warning('Local observation unavailable; retaining the last successful samples')
        local = ({}, [], [])
    monitor.record_cycle(now, local)


async def sample_forever(collector, stop):
    loop = asyncio.get_running_loop()
    next_sample = loop.time() + INTERVAL
    while not stop.is_set():
        try:
            await asyncio.wait_for(stop.wait(), timeout=max(0, next_sample - loop.time()))
            break
        except asyncio.TimeoutError:
            pass
        try:
            await asyncio.to_thread(sample, collector)
        except Exception:
            logger.exception('Monitoring sample failed; will retry next cycle')
        next_sample += INTERVAL
        if next_sample <= loop.time():
            next_sample = loop.time() + INTERVAL


@app.on_event('startup')
async def start_monitoring():
    collector = await asyncio.to_thread(LocalCollector)
    await asyncio.to_thread(monitor.initialize, int(time.time()))
    # CPU usage measures the difference between two real cumulative readings.
    await asyncio.sleep(0.15)
    await asyncio.to_thread(sample, collector)
    app.state.monitor_stop = asyncio.Event()
    app.state.monitor_task = asyncio.create_task(sample_forever(collector, app.state.monitor_stop))


@app.on_event('shutdown')
async def stop_monitoring():
    app.state.monitor_stop.set()
    await app.state.monitor_task


def require_device(device):
    if device is not None and device not in DEVICE_BY_ID:
        raise HTTPException(status_code=404, detail='관측 대상이 없습니다.')
    return device


def no_store(response):
    response.headers['Cache-Control'] = 'no-store'


@app.get('/api/overview')
def get_overview(response: Response):
    no_store(response)
    return monitor.overview()


@app.get('/api/history')
def get_history(response: Response, minutes: int = Query(60, ge=1, le=10080), device: Optional[str] = None):
    no_store(response)
    return monitor.history(minutes, require_device(device))


@app.get('/api/events')
def get_events(response: Response, limit: int = Query(50, ge=1, le=200),
               offset: int = Query(0, ge=0, le=2_147_483_647), device: Optional[str] = None):
    no_store(response)
    return monitor.events(require_device(device), limit, offset)


@app.get('/api/devices/{device_id}')
def get_device(device_id: str, response: Response, minutes: int = Query(60, ge=1, le=10080)):
    no_store(response)
    return monitor.device(require_device(device_id), minutes)


@app.get('/api/mcp/usage')
def get_mcp_usage(response: Response):
    no_store(response)
    try:
        return read_usage()
    except UsageUnavailable as exc:
        raise HTTPException(status_code=503, detail=str(exc),
                            headers={'Cache-Control': 'no-store'}) from None
