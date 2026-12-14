"""Keep SQLite's WAL sidecars available to the read-only Observer mount."""

import signal
import sqlite3
from contextlib import closing

with closing(
    sqlite3.connect(
        "file:/state/production/measurement.sqlite3?mode=ro", uri=True, autocommit=True
    )
) as db:
    if db.execute("PRAGMA user_version").fetchone() not in {(2,), (3,)}:
        raise RuntimeError("Expected a v2 or v3 measurement database")
    db.execute("SELECT count(*) FROM sqlite_schema").fetchall()
    # Keep a connection, never a transaction or a read snapshot.
    signal.pause()
