"""Neutral observation inputs, database readers and bounded writer lifecycle assets."""

import sqlite3
from collections.abc import Callable, Generator
from contextlib import AbstractContextManager, closing
from dataclasses import dataclass, field
from pathlib import Path
from threading import Event
from time import monotonic, sleep

import pytest
from fastmcp import FastMCP

from utility_mcp.measurement import Measurement
from utility_mcp.registry import Object
from utility_mcp.server import build_server

from .tool_assets import neutral_tools

REQUEST_BYTES = '{"args":{"text":"한"},"tid":"fixture.read"}'.encode()
RESPONSE_BYTES = '{"text":"한"}'.encode()
ERROR_BYTES = b'{"error":"invalid_args"}'
HISTORY_SQL = """
    SELECT c.*, r.finished_at, r.duration_ns, r.response_bytes, r.outcome, r.error_code
    FROM calls c LEFT JOIN responses r USING (call_id)
    ORDER BY c.rowid
    """


def read_history(path: Path) -> list[Object]:
    with closing(sqlite3.connect(path)) as connection:
        connection.row_factory = sqlite3.Row
        return [dict(row) for row in connection.execute(HISTORY_SQL)]


def wait_for_responses(path: Path, count: int) -> None:
    deadline = monotonic() + 5
    while monotonic() < deadline:
        with closing(sqlite3.connect(path)) as connection:
            if connection.execute("SELECT count(*) FROM responses").fetchone() == (
                count,
            ):
                return
        sleep(0.01)
    raise TimeoutError("Accepted responses were not persisted")


@pytest.fixture
def observed_server(tmp_path: Path) -> Generator[tuple[FastMCP, Measurement]]:
    with closing(
        Measurement(tmp_path / "measurement.sqlite", run_id="observation-run")
    ) as store:
        yield build_server(tools=neutral_tools(), measurement=store), store


@pytest.fixture
def history_rows() -> Callable[[Path], list[Object]]:
    return read_history


@dataclass
class WriterGate:
    entered: Event = field(default_factory=Event)
    release: Event = field(default_factory=Event)
    opened: int = 0


@pytest.fixture
def writer_gate(monkeypatch: pytest.MonkeyPatch) -> Generator[WriterGate]:
    gate = WriterGate()
    original = Measurement._open_writer_connection  # noqa: SLF001 - controlled IO boundary

    def blocked(self: Measurement) -> AbstractContextManager[sqlite3.Connection]:
        gate.opened += 1
        gate.entered.set()
        if not gate.release.wait(5):
            raise sqlite3.OperationalError("writer gate was not released")
        return original(self)

    monkeypatch.setattr(Measurement, "_open_writer_connection", blocked)
    try:
        yield gate
    finally:
        gate.release.set()


V1_DATABASE = """
    CREATE TABLE tool_identities (id TEXT PRIMARY KEY NOT NULL);
    CREATE TABLE tool_names (
        name TEXT PRIMARY KEY NOT NULL,
        tool_id TEXT NOT NULL REFERENCES tool_identities(id)
    );
    CREATE TABLE calls (
        call_id TEXT PRIMARY KEY NOT NULL,
        session_id TEXT NOT NULL,
        run_id TEXT,
        tool_id TEXT NOT NULL REFERENCES tool_identities(id),
        target_id TEXT REFERENCES tool_identities(id),
        tool TEXT NOT NULL,
        tid TEXT,
        started_at TEXT NOT NULL,
        request_bytes INTEGER
    );
    CREATE TABLE responses (
        call_id TEXT PRIMARY KEY NOT NULL REFERENCES calls(call_id),
        finished_at TEXT NOT NULL,
        duration_ns INTEGER NOT NULL CHECK (duration_ns >= 0),
        response_bytes INTEGER,
        outcome TEXT NOT NULL CHECK (outcome IN ('success', 'error')),
        error_code TEXT
    );
    INSERT INTO tool_identities VALUES ('exec-id'), ('tool-id');
    INSERT INTO tool_names VALUES ('exec_tool', 'exec-id'),
        ('z.original', 'tool-id'), ('a.alias', 'tool-id');
    INSERT INTO calls VALUES (
        'call-1', 'session-1', 'run-1', 'exec-id', 'tool-id',
        'exec_tool', 'z.original', '2026-12-06T00:00:00Z', 13
    );
    INSERT INTO responses VALUES (
        'call-1', '2026-12-06T00:00:01Z', 42, 5, 'error', 'example_error'
    );
    PRAGMA user_version = 1;
    """


@pytest.fixture
def v1_database(tmp_path: Path) -> Path:
    path = tmp_path / "measurement.sqlite3"
    with closing(sqlite3.connect(path)) as connection:
        connection.executescript(V1_DATABASE)
    return path


@pytest.fixture
def recording_marker(tmp_path: Path) -> Path:
    marker = tmp_path / "handler.txt"
    marker.write_text("untouched", encoding="utf-8")
    return marker
