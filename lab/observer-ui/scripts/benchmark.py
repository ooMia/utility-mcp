"""Run with python -m scripts.benchmark from the lab root."""

import asyncio
import json
import multiprocessing as mp
import tempfile
import threading
import time
from contextlib import closing
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

from backend.main import sample_forever
from backend.monitoring_store import MonitoringStore
from backend.targets import Target


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        elapsed = time.monotonic() - self.server.start
        self.send_response(503 if 301 <= elapsed < 420 else 200)
        self.end_headers()

    def log_message(self, *args):
        pass


async def collect(store, period, start):
    stop = asyncio.Event()
    if period:
        worker = asyncio.create_task(sample_forever(store, stop, interval=period))
    await asyncio.sleep(start + 600 - time.monotonic())
    stop.set()
    if period:
        await worker


def trial(url, period, start, wall):
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "db"
        store = MonitoringStore(path, {"m": Target("m", "mcp", "M", url, "readiness")})
        store.initialize()

        def sizes():
            return [
                p.stat().st_size if p.exists() else 0
                for p in (path, Path(str(path) + "-wal"))
            ]

        with closing(store.connect()) as conn:
            conn.execute("SELECT COUNT(*) FROM checks")
            before = sizes()
            time.sleep(max(0, start - time.monotonic()))
            cpu = time.process_time()
            asyncio.run(collect(store, period, start))
            cpu = time.process_time() - cpu
            growth = [b - a for a, b in zip(before, sizes())]
            count = conn.execute("SELECT COUNT(*) FROM checks").fetchone()[0]
            failure = conn.execute(
                "SELECT MIN(checked_at) FROM checks WHERE status='abnormal'"
            ).fetchone()[0]
            print(
                json.dumps(
                    dict(
                        period=period,
                        cpu=cpu,
                        growth=growth,
                        count=count,
                        delay=failure - wall - 301 if failure else None,
                    )
                ),
                flush=True,
            )


if __name__ == "__main__":
    with HTTPServer(("127.0.0.1", 0), Handler) as server:
        server.start = time.monotonic() + 3
        wall = time.time() + 3
        url = f"http://127.0.0.1:{server.server_port}/"
        threading.Thread(target=server.serve_forever, daemon=True).start()
        workers = [
            mp.Process(target=trial, args=(url, p, server.start, wall))
            for p in (0, 5, 15, 30)
        ]
        for w in workers:
            w.start()
        for w in workers:
            w.join()
            assert w.exitcode == 0
