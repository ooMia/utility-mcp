import asyncio
import tempfile
import unittest
from pathlib import Path

from backend.availability import result
from backend.main import exclusive, sample_forever
from backend.monitoring_store import MonitoringStore
from backend.targets import Target


class Collection(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.now = 1000
        self.store = MonitoringStore(
            Path(tmp.name) / "test.db",
            {k: Target(k, "mcp", k) for k in "ab"},
            lambda: self.now,
        )
        self.store.initialize()

    def test_transition_retention(self):
        for status in ("normal", "abnormal", "abnormal", "normal"):
            self.store.record(result("a", status, "example", self.now, 1))
            self.now += 15
        self.assertEqual(
            [e["status"] for e in self.store.events(None, 10, 0)],
            ["normal", "abnormal"],
        )
        self.now = 1045 + 7 * 86400
        self.store.prune()
        with self.store.transaction() as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM checks").fetchone()[0], 1)
        self.assertEqual(self.store.overview()["devices"][0]["status"], "delayed")
        self.now = 1046 + 30 * 86400
        self.store.prune()
        self.assertEqual(self.store.events(None, 10, 0), [])

    async def test_schedule(self):
        with exclusive(self.store.path):
            with self.assertRaises(BlockingIOError), exclusive(self.store.path):
                pass
        calls = []
        stop = asyncio.Event()

        async def fake(t, collector):
            calls.append(t.id)
            if t.id == "a":
                await asyncio.sleep(1)
            if calls.count("b") == 2:
                stop.set()
            return result(t.id, "normal", "ready", self.now, 1)

        await asyncio.wait_for(sample_forever(self.store, stop, fake, 0.04), 0.5)
        self.assertEqual(calls.count("a"), 1)
        self.assertEqual(calls.count("b"), 2)

    async def test_storage_failure(self):
        import sqlite3

        from backend.main import Health

        state = Health()
        state.saved = 900
        stop = asyncio.Event()

        def fail(row):
            raise sqlite3.OperationalError("private")

        self.store.record = fail

        async def fake(t, c):
            return result(t.id, "normal", "ready", self.now, 1)

        task = asyncio.create_task(sample_forever(self.store, stop, fake, state=state))
        try:
            async with asyncio.timeout(1):
                while not state.errors:
                    await asyncio.sleep(0.01)
            report = state.report(self.store.targets)
            self.assertTrue(report["storage_error"])
            self.assertFalse(report["ok"])
            self.assertEqual(report["last_saved"], 900)
            self.assertTrue(report["last_completed"])
        finally:
            stop.set()
            await task

    def test_restart_and_removed_target(self):
        row = result("a", "normal", "collected", self.now, 1)
        row["snapshot"] = ({"cpu": 89, "memory": 15, "disk": 3}, [], [])
        self.store.record(row)
        self.now += 181
        self.assertEqual(
            self.store.device("a", 60)["device"]["metrics"]["cpu"]["status"], "delayed"
        )
        fresh = MonitoringStore(
            self.store.path, {"b": self.store.targets["b"]}, lambda: self.now
        )
        fresh.initialize()
        self.assertEqual(fresh.history(60, None), [])
        self.assertEqual(fresh.overview()["history"], [])

    def test_expired_backlog_drains(self):
        self.now = 8 * 86400
        with self.store.transaction("write") as db:
            db.executemany(
                "INSERT INTO checks(target_id,checked_at) VALUES('a',?)",
                [(i,) for i in range(600)],
            )
        self.store.prune()
        with self.store.transaction() as db:
            self.assertEqual(db.execute("SELECT count(*) FROM checks").fetchone()[0], 0)
