import os
import sqlite3
import tempfile
import threading
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

from backend.availability import probe, readonly
from backend.monitoring_store import MonitoringStore
from backend.targets import Target


class Isolation(unittest.TestCase):
    def test_writer_and_collision(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "측정 ?#.db"
            with closing(sqlite3.connect(path)) as db:
                db.execute("PRAGMA journal_mode=WAL")
                db.execute("PRAGMA user_version=3")
                db.execute("CREATE TABLE request_payloads(id,data)")
                db.execute(
                    "CREATE TABLE observations(id,endpoint,tid,started_at,duration_ns,error_code,request_bytes,response_bytes,request_capture_status,request_payload_id)"
                )
                schema = db.execute("SELECT * FROM sqlite_master").fetchall()
                target = Target("db", "sqlite", "DB", str(path))
                with closing(readonly(path)) as ro:
                    ro.execute("BEGIN")
                    ro.execute("SELECT * FROM observations").fetchall()
                    with self.assertRaises(sqlite3.OperationalError):
                        ro.execute("DELETE FROM observations")

                    def write():
                        with closing(sqlite3.connect(path)) as writer:
                            writer.execute("INSERT INTO observations(id) VALUES(1)")
                            writer.commit()

                    thread = threading.Thread(target=write)
                    thread.start()
                    self.assertEqual(probe(target)["status"], "normal")
                    thread.join(3)
                    self.assertFalse(thread.is_alive())
                self.assertEqual(
                    db.execute("SELECT count(*) FROM observations").fetchone()[0], 1
                )
                link = path.with_suffix(".link")
                os.link(path, link)
                for name in [
                    path,
                    link,
                    Path(str(path) + "-wal"),
                    Path(str(path) + "-shm"),
                ]:
                    with self.assertRaises(ValueError):
                        MonitoringStore(name, {"db": target})
                with patch.dict(os.environ, NODEPULSE_MEASUREMENT_DB=str(path)):
                    with self.assertRaises(ValueError):
                        MonitoringStore(path, {})
                self.assertEqual(
                    db.execute("SELECT * FROM sqlite_master").fetchall(), schema
                )

    def test_old_database_and_id(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "old.db"
            with closing(sqlite3.connect(path)) as db:
                db.execute("CREATE TABLE old(value)")
            before = path.read_bytes()
            with self.assertRaises(ValueError):
                MonitoringStore(path, {}).initialize()
            self.assertEqual(path.read_bytes(), before)
            path = path.with_name("new.db")
            MonitoringStore(path, {"a": Target("a", "local", "a")}).initialize()
            with self.assertRaises(ValueError):
                MonitoringStore(path, {"a": Target("a", "mcp", "a")}).initialize()
