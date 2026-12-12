import sqlite3
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

from backend.availability import probe
from backend.targets import Target


class Reply(BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(self.server.code)
        self.end_headers()

    def log_message(self, *args):
        pass


class Probes(unittest.TestCase):
    def test_independent(self):
        with (
            tempfile.TemporaryDirectory() as folder,
            HTTPServer(("127.0.0.1", 0), Reply) as server,
        ):
            threading.Thread(target=server.serve_forever, daemon=True).start()
            try:
                url = f"http://127.0.0.1:{server.server_port}/"
                mcp = Target("m", "mcp", "M", url, "readiness")
                path = Path(folder) / "private.db"
                db = Target("db", "sqlite", "DB", str(path))
                for server.code, status in [
                    (200, "normal"),
                    (503, "abnormal"),
                    (200, "normal"),
                ]:
                    self.assertEqual(probe(mcp)["status"], status)
                    self.assertEqual(probe(db)["reason_code"], "missing")
                    self.assertFalse(path.exists())
                self.assertEqual(
                    probe(Target("t", "tunnel", "T", url, "health"))["status"],
                    "responding",
                )
                conn = sqlite3.connect(path)
                self.assertEqual(probe(db)["reason_code"], "schema_mismatch")
                conn.execute(
                    "CREATE TABLE observations(id,endpoint,started_at,duration_ns,error_code)"
                )
                conn.close()
                self.assertEqual(probe(db)["status"], "normal")
            finally:
                server.shutdown()
        self.assertEqual(probe(mcp)["reason_code"], "refused")
