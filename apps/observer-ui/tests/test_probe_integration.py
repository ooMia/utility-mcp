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
                conn.execute("PRAGMA user_version=3")
                conn.execute("CREATE TABLE request_payloads(id,data)")
                conn.execute(
                    "CREATE TABLE observations(id,endpoint,tid,started_at,duration_ns,error_code,request_bytes,response_bytes,request_capture_status,request_payload_id)"
                )
                conn.close()
                self.assertEqual(probe(db)["status"], "normal")
            finally:
                server.shutdown()
        self.assertEqual(probe(mcp)["reason_code"], "refused")

    def test_product_versions(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "source.db"
            target = Target("db", "sqlite", "DB", str(path))
            conn = sqlite3.connect(path)
            self.addCleanup(conn.close)
            conn.execute(
                "CREATE TABLE calls(call_id, tool, tid, started_at, run_id, request_bytes)"
            )
            conn.execute("PRAGMA user_version=2")
            self.assertEqual(probe(target)["reason_code"], "schema_mismatch")
            conn.execute(
                "CREATE TABLE responses(call_id, outcome, error_code, duration_ns, response_bytes)"
            )
            for version in (1, 2, 3, 4):
                conn.execute(f"PRAGMA user_version={version}")
                expected = "normal" if version in (1, 2) else "abnormal"
                self.assertEqual(probe(target)["status"], expected)
