import sqlite3
import time
from contextlib import closing
from http.client import HTTPConnection, HTTPException, HTTPSConnection
from pathlib import Path
from urllib.parse import urlsplit

from .local_observer import LocalCollector

TIMEOUT = 2


def result(key, status, reason, now, latency):
    return dict(
        target_id=key,
        status=status,
        reason_code=reason,
        checked_at=now,
        last_success_at=now if status in ("normal", "responding") else None,
        latency_ms=latency,
    )


def classify(row, now, stale_after):
    if row is None:
        return result(None, "unknown", "not_checked", None, None)
    age = now - row["checked_at"]
    if age < 0 or age > stale_after:
        return {
            **row,
            "previous_status": row["status"],
            "previous_reason": row["reason_code"],
            "status": "delayed",
            "reason_code": "clock_shift" if age < 0 else "stale",
        }
    return row


def readonly(path):
    return sqlite3.connect(path.as_uri() + "?mode=ro", uri=True, timeout=1)


def check(t):
    if t.kind == "sqlite":
        path = Path(t.address)
        path.stat()
        with closing(readonly(path)) as db:
            db.execute("PRAGMA trusted_schema=OFF")
            db.execute("BEGIN")
            version = db.execute("PRAGMA user_version").fetchone()[0]
            # Match observation.usage.aggregate without fetching bodies or aggregating.
            if version in (1, 2):
                required = {
                    "calls": "call_id, tool, tid, started_at, run_id, request_bytes",
                    "responses": "call_id, outcome, error_code, duration_ns, response_bytes",
                }
            elif version == 3:
                required = {
                    "observations": "id, endpoint, tid, started_at, duration_ns, error_code, "
                    "request_bytes, response_bytes, request_capture_status, request_payload_id",
                    "request_payloads": "id, data",
                }
            else:
                return "abnormal", "schema_mismatch"
            for table, columns in required.items():
                if not db.execute(
                    "SELECT 1 FROM sqlite_master WHERE name=? AND type='table'",
                    (table,),
                ).fetchone():
                    return "abnormal", "schema_mismatch"
                db.execute(f"SELECT {columns} FROM {table} LIMIT 0")
                db.execute(f"SELECT 1 FROM {table} LIMIT 1").fetchone()
        return "normal", "sqlite_read"
    url = urlsplit(t.address)
    client = HTTPSConnection if url.scheme == "https" else HTTPConnection
    with closing(client(url.hostname, url.port, timeout=TIMEOUT)) as conn:
        conn.request("GET", url.path or "/")
        with conn.getresponse() as response:
            code = response.status
    if 200 <= code < 300:
        return (
            ("normal", "ready")
            if t.check == "readiness"
            else ("responding", "health_only")
        )
    return ("unknown" if code in (401, 403) else "abnormal"), f"http_{code}"


def probe(target, collector=None):
    start = time.monotonic()
    snapshot = None
    try:
        if target.kind == "local":
            snapshot = (collector or LocalCollector()).collect(int(time.time()))
            status, reason = (
                ("normal", "collected")
                if all(v is not None for v in snapshot[0].values())
                else ("unknown", "partial")
            )
        else:
            status, reason = check(target)
    except FileNotFoundError:
        status, reason = "abnormal", "missing"
    except PermissionError:
        status, reason = "unknown", "permission"
    except sqlite3.Error as exc:
        status, reason = (
            ("abnormal", "schema_mismatch")
            if "no such column" in str(exc)
            else ("unknown", "sqlite_unavailable")
        )
    except ConnectionRefusedError:
        status, reason = "abnormal", "refused"
    except TimeoutError:
        status, reason = "unknown", "timeout"
    except OSError, HTTPException, ValueError:
        status, reason = "unknown", "probe_error"
    row = result(
        target.id,
        status,
        reason,
        int(time.time()),
        round((time.monotonic() - start) * 1000, 2),
    )
    if snapshot:
        row["snapshot"] = snapshot
    return row
