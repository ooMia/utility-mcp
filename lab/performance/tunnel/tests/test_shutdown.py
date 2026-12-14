"""Run explicitly with the installed local proxy."""

import asyncio
import os
import sqlite3
from contextlib import closing

import pytest

from lab.performance.p5.runner import save, stable
from lab.performance.tunnel.scenarios import audit, row
from lab.performance.tunnel.transport import Tunnel


@pytest.mark.skipif(os.environ.get("P5_LIVE") != "1", reason="opt-in local proxy")
def test_shutdown_waits_for_inflight_writes(tmp_path):
    async def run():
        save(tmp_path, "base", "old")
        wire = Tunnel(tmp_path, row("R0"))
        try:
            async with asyncio.timeout(25):
                await wire.start()
                with closing(
                    sqlite3.connect(next(tmp_path.glob("calls-*.sqlite3")))
                ) as db:
                    db.execute("BEGIN IMMEDIATE")
                    assert await stable(wire)
                    assert db.execute("SELECT count(*) FROM calls").fetchone()[0] == 0
                    stopping = asyncio.create_task(wire.stop())
                    await asyncio.sleep(0.15)
                    db.rollback()
                    await stopping
                audit(wire)
                assert wire.row["persisted"] == wire.row["calls"] == 1
        finally:
            await wire.stop()

    asyncio.run(run())
