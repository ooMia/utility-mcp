"""Asynchronous observations of catalog-backed MCP calls."""

import json
import logging
import os
import sqlite3
from contextlib import AbstractContextManager, ExitStack, contextmanager
from copy import deepcopy
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from queue import Empty, Full, Queue
from threading import Lock, Thread
from typing import TYPE_CHECKING, Self
from uuid import uuid4

from utility_mcp.registry import READ, Object, Tool
from utility_mcp.sqlite_utils import (
    BEGIN_SQL,
    SQLiteConfigurationError,
    WalMode,
    apply_schema,
    configured_connection,
    get_user_version,
    table_exists,
    transaction,
)

if TYPE_CHECKING:
    from collections.abc import Generator, Iterable


LOGGER = logging.getLogger(__name__)
type Statement = tuple[str, tuple[object, ...]]


@dataclass(frozen=True)
class Revision:
    """Metadata captured before dispatch, independent of the writer's queue delay."""

    generation: int
    digest: str
    target_known: bool


QUEUE_CAPACITY = 1024
WRITER_CONNECTION_LIMIT = 64

SCHEMA_VERSION = 2
TOOL_NAME_SCHEMA = (
    """
    CREATE TABLE tool_names (
        name TEXT PRIMARY KEY NOT NULL,
        tool_id TEXT NOT NULL REFERENCES tool_identities(id),
        is_canonical BOOLEAN NOT NULL DEFAULT FALSE,
        bound_at TEXT NOT NULL DEFAULT (datetime('now'))
    )
    """,
    """
    CREATE INDEX idx_tool_names_tool_id_canonical
    ON tool_names(tool_id) WHERE is_canonical = TRUE
    """,
    """
    CREATE TABLE tool_renames (
        id TEXT PRIMARY KEY NOT NULL,
        tool_id TEXT NOT NULL REFERENCES tool_identities(id),
        old_name TEXT NOT NULL,
        new_name TEXT NOT NULL,
        renamed_at TEXT NOT NULL DEFAULT (datetime('now'))
    )
    """,
    """
    CREATE INDEX idx_tool_renames_tool_id
    ON tool_renames(tool_id)
    """,
)
SCHEMA = (
    """
    CREATE TABLE tool_identities (
        id TEXT PRIMARY KEY NOT NULL
    )
    """,
    *TOOL_NAME_SCHEMA,
    """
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
    )
    """,
    """
    CREATE TABLE responses (
        call_id TEXT PRIMARY KEY NOT NULL REFERENCES calls(call_id),
        finished_at TEXT NOT NULL,
        duration_ns INTEGER NOT NULL CHECK (duration_ns >= 0),
        response_bytes INTEGER,
        outcome TEXT NOT NULL CHECK (outcome IN ('success', 'error')),
        error_code TEXT
    )
    """,
)


UTF8_ENCODING = "utf-8"
MEASUREMENT_FILE_ENV = "UTILITY_MCP_MEASUREMENT_FILE"
STATE_HOME_ENV = "XDG_STATE_HOME"
LOCAL_DIRECTORY = ".local"
STATE_DIRECTORY = "state"
APP_STATE_DIRECTORY = "utility-mcp"
MEASUREMENT_FILENAME = "measurement.sqlite3"
RUN_ID_ENV = "UTILITY_MCP_RUN_ID"
LEGACY_TABLE_NAME = "calls"
LEGACY_SCHEMA_MESSAGE = "Legacy measurement schema requires migration"
UNSUPPORTED_SCHEMA_MESSAGE = "Unsupported measurement schema version"
SELECT_TOOL_ID_SQL = "SELECT tool_id FROM tool_names WHERE name = ?"
SELECT_CANONICAL_NAME_SQL = (
    "SELECT name FROM tool_names WHERE tool_id = ? AND is_canonical = TRUE"
)
INSERT_TOOL_NAME_SQL = (
    "INSERT INTO tool_names(name, tool_id, is_canonical) VALUES (?, ?, TRUE)"
)
INSERT_TOOL_ALIAS_SQL = (
    "INSERT INTO tool_names(name, tool_id, is_canonical) VALUES (?, ?, FALSE)"
)
UNKNOWN_NAME_MESSAGE = "Unknown previous tool name"
NAME_ALREADY_BOUND_MESSAGE = "Tool name is already bound to another identity"
OUTCOME_ERROR = "error"
OUTCOME_SUCCESS = "success"
NAME_PARAM = "name"
RUN_ID_PARAM = "run_id"
LIMIT_PARAM = "limit"
CALLS_KEY = "calls"
JSON_SEPARATORS = (",", ":")

INSERT_TOOL_IDENTITY_SQL = (
    "INSERT INTO tool_identities(id) VALUES (lower(hex(randomblob(16)))) RETURNING id"
)

INSERT_TOOL_RENAME_SQL = """
    INSERT INTO tool_renames(id, tool_id, old_name, new_name)
    VALUES (lower(hex(randomblob(16))), ?, ?, ?)
    """

INSERT_CALL_SQL = """
    INSERT INTO calls (
        call_id, session_id, run_id, tool_id, target_id,
        tool, tid, started_at, request_bytes
    ) VALUES (
        ?, ?, ?,
        (SELECT tool_id FROM tool_names WHERE name = ?),
        (SELECT tool_id FROM tool_names WHERE name = ?),
        ?, ?, ?, ?
    )
    """

INSERT_RESPONSE_SQL = """
    INSERT INTO responses (
        call_id, finished_at, duration_ns, response_bytes, outcome, error_code
    ) VALUES (?, ?, ?, ?, ?, ?)
    """

QUERY_CALLS_SQL = """
    WITH selected AS (
        SELECT tool_id FROM tool_names WHERE name = :name
    )
    SELECT c.call_id, c.session_id, c.run_id, c.tool, c.tid,
           c.started_at, c.request_bytes, r.finished_at,
           r.duration_ns, r.response_bytes, r.error_code,
           COALESCE(r.outcome, 'incomplete') AS outcome
    FROM calls c LEFT JOIN responses r USING (call_id)
    WHERE (
        :name IS NULL
        OR c.tool_id = (SELECT tool_id FROM selected)
        OR c.target_id = (SELECT tool_id FROM selected)
        OR (c.target_id IS NULL AND c.tid = :name)
    ) AND (:run_id IS NULL OR c.run_id = :run_id)
    ORDER BY c.rowid DESC LIMIT :limit
    """

QUERY_CALLS_BY_CANONICAL_SQL = """
    SELECT c.call_id, c.session_id, c.run_id, c.tool, c.tid,
           c.started_at, c.request_bytes, r.finished_at,
           r.duration_ns, r.response_bytes, r.error_code,
           COALESCE(r.outcome, 'incomplete') AS outcome
    FROM calls c LEFT JOIN responses r USING (call_id)
    WHERE c.tool_id = (
        SELECT tool_id FROM tool_names WHERE name = :name AND is_canonical = TRUE
    ) AND (:run_id IS NULL OR c.run_id = :run_id)
    ORDER BY c.rowid DESC LIMIT :limit
    """

QUERY_TOOL_TID = "measurement.read.calls"
QUERY_TOOL_DESCRIPTION = "Query recorded MCP calls by current or historical tool name."
QUERY_TOOL_LABELS = ("measurement", "observation")
QUERY_TOOL_INPUT_SCHEMA = {
    "type": "object",
    "properties": {
        "name": {"type": "string", "minLength": 1},
        "run_id": {"type": "string", "minLength": 1},
        "limit": {"type": "integer", "minimum": 1, "maximum": 100},
    },
    "additionalProperties": False,
}
QUERY_TOOL_EXAMPLE_ARGS = {"name": "calendar.nth_weekday_of_month"}


def _development_path(
    path: Path, previous: Path, configured: str | None, *, for_write: bool
) -> None:
    if (
        not configured
        or not path.is_absolute()
        or path.parent.name != "development"
        or "production" in path.parts
        or path.resolve() != path
        or path == previous.resolve()
    ):
        raise ValueError("Invalid development measurement path")
    if for_write:
        path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)


class MeasurementError(Exception):
    """The measurement store cannot satisfy its recording contract."""


def _migrate_v1_to_v2(connection: sqlite3.Connection) -> None:
    """Rebuild the name table without changing identity or observation rows."""
    apply_schema(
        connection,
        (
            "ALTER TABLE tool_names RENAME TO tool_names_v1",
            *TOOL_NAME_SCHEMA,
            # V1 has no explicit canonical name or binding timestamp.
            """
            INSERT INTO tool_names(name, tool_id, is_canonical)
            SELECT name, tool_id, rowid IN (
                SELECT MIN(rowid) FROM tool_names_v1 GROUP BY tool_id
            )
            FROM tool_names_v1
            """,
            "DROP TABLE tool_names_v1",
        ),
        version=SCHEMA_VERSION,
    )


def payload_size(value: Object | None) -> int | None:
    """Return canonical JSON UTF-8 size, or None if it is not measurable."""
    if value is None:
        return None
    try:
        return len(
            json.dumps(
                value,
                ensure_ascii=False,
                sort_keys=True,
                separators=JSON_SEPARATORS,
                allow_nan=False,
            ).encode(UTF8_ENCODING),
        )
    except TypeError, ValueError, RecursionError:
        return None


@dataclass
class Measurement:
    """Persist request and response metadata in separate transactions."""

    path: Path
    run_id: str | None = None
    session_id: str = field(default_factory=lambda: uuid4().hex)

    instance_mode: str = "injected"
    _queue: Queue[tuple[Statement, ...] | None] = field(
        default_factory=lambda: Queue(QUEUE_CAPACITY),
        init=False,
        repr=False,
        compare=False,
    )
    _lock: Lock = field(default_factory=Lock, init=False, repr=False, compare=False)
    _writer: Thread | None = field(default=None, init=False, repr=False, compare=False)
    _closed: bool = field(default=False, init=False, repr=False, compare=False)
    _dropped: int = field(default=0, init=False, repr=False, compare=False)
    _failed: int = field(default=0, init=False, repr=False, compare=False)

    def _submit(
        self, sql: str, values: tuple[object, ...], *related: Statement
    ) -> bool:
        with self._lock:
            if self._closed:
                return False
            if self._writer is None:
                worker = Thread(
                    target=self._write, name="measurement-writer", daemon=True
                )
                worker.start()
                self._writer = worker
            try:
                self._queue.put_nowait(((sql, values), *related))
            except Full:
                self._dropped += 1
                return False
            return True

    def _write(self) -> None:
        with ExitStack() as connections:
            connection = None
            identity = None
            remaining = 0
            while True:
                try:
                    event = self._queue.get_nowait()
                except Empty:
                    connections.close()
                    connection = None
                    event = self._queue.get()
                if event is None:
                    return

                try:
                    file = self.path.stat()
                    current_identity = (file.st_dev, file.st_ino)
                    if (
                        connection is None
                        or remaining == 0
                        or current_identity != identity
                    ):
                        connections.close()
                        connection = connections.enter_context(
                            self._open_writer_connection(),
                        )
                        identity = current_identity
                        remaining = WRITER_CONNECTION_LIMIT

                    with connection:
                        connection.execute(BEGIN_SQL)
                        for statement in event:
                            connection.execute(*statement)
                    remaining -= 1
                except OSError, sqlite3.Error, OverflowError, ValueError:
                    self._failed += 1
                    connections.close()
                    connection = None

    def _open_writer_connection(self) -> AbstractContextManager[sqlite3.Connection]:
        return configured_connection(
            self.path, wal=WalMode.REQUIRE, full_sync=True, foreign_keys=True
        )

    def close(self) -> None:
        """Stop accepting records and drain accepted writes."""
        with self._lock:
            if self._closed:
                return
            self._closed = True
            writer = self._writer
        if writer is not None:
            self._queue.put(None)
            writer.join()
        if self._dropped or self._failed:
            LOGGER.warning(
                "Measurement events dropped=%d write_failures=%d",
                self._dropped,
                self._failed,
            )

    @classmethod
    def from_environment(cls, *, for_write: bool = True) -> Self:
        """Keep the pre-cutover database separate from all new production calls."""
        mode = os.environ.get("UTILITY_MCP_INSTANCE_MODE", "production")
        state = Path(
            os.environ.get(STATE_HOME_ENV)
            or Path.home() / LOCAL_DIRECTORY / STATE_DIRECTORY
        )
        previous = state / APP_STATE_DIRECTORY / MEASUREMENT_FILENAME
        configured = os.environ.get(MEASUREMENT_FILE_ENV)
        path = Path(configured).expanduser() if configured else previous
        if mode == "production":
            if path.parent.name != "production":
                path = path.parent / "production" / path.name
            if path.parent.is_symlink() or path.is_symlink():
                raise ValueError("Invalid measurement mode or database path")
            path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        elif mode == "development":
            _development_path(path, previous, configured, for_write=for_write)
        elif mode in {"test", "benchmark", "diagnostic"}:
            if not configured or not path.is_absolute() or path.is_symlink():
                raise ValueError("Invalid measurement mode or database path")
            path = path.resolve()
            if "production" in path.parts or path == previous.resolve():
                raise ValueError("Invalid measurement mode or database path")
        else:
            raise ValueError("Invalid measurement mode or database path")
        if path.exists() and (not path.is_file() or path.stat().st_nlink != 1):
            raise ValueError("Invalid measurement mode or database path")
        if for_write and mode not in {"production", "development"}:
            # Claim a fresh file atomically, even for custom historical DB paths.
            path.touch(mode=0o600, exist_ok=False)
        return cls(
            path.resolve(), os.environ.get(RUN_ID_ENV) or None, instance_mode=mode
        )

    @contextmanager
    def _connection(
        self,
        *,
        initialize: bool = False,
        immediate: bool = False,
    ) -> Generator[sqlite3.Connection]:
        """Apply the measurement store's durability policy to a transaction."""
        try:
            with transaction(
                self.path,
                wal=WalMode.ENABLE if initialize else WalMode.REQUIRE,
                full_sync=True,
                foreign_keys=True,
                immediate=immediate,
            ) as connection:
                yield connection
        except SQLiteConfigurationError as error:
            raise MeasurementError(str(error)) from error

    def _prepare_schema(self, connection: sqlite3.Connection) -> None:
        version = get_user_version(connection)
        if version == 0:
            if table_exists(connection, LEGACY_TABLE_NAME):
                raise MeasurementError(LEGACY_SCHEMA_MESSAGE)
            apply_schema(connection, SCHEMA, version=SCHEMA_VERSION)
        elif version == 1:
            _migrate_v1_to_v2(connection)
        elif version != SCHEMA_VERSION:
            raise MeasurementError(UNSUPPORTED_SCHEMA_MESSAGE)

    def register_names(self, names: Iterable[str]) -> None:
        """Register immutable identities and retain all historical name aliases."""
        with self._connection(initialize=True, immediate=True) as connection:
            self._prepare_schema(connection)
            for name in names:
                if (
                    connection.execute(
                        SELECT_TOOL_ID_SQL,
                        (name,),
                    ).fetchone()
                    is not None
                ):
                    continue
                identity = connection.execute(
                    INSERT_TOOL_IDENTITY_SQL,
                ).fetchone()[0]
                connection.execute(
                    INSERT_TOOL_NAME_SQL,
                    (name, identity),
                )

    def register_alias(self, old_name: str, new_name: str) -> None:
        """Bind a new name to an existing identity before deploying a rename."""
        with self._connection(immediate=True) as connection:
            old = connection.execute(
                SELECT_TOOL_ID_SQL,
                (old_name,),
            ).fetchone()
            if old is None:
                raise MeasurementError(UNKNOWN_NAME_MESSAGE)
            tool_id = old[0]

            # Check if new_name already exists and is bound to a different identity
            existing = connection.execute(
                SELECT_TOOL_ID_SQL,
                (new_name,),
            ).fetchone()
            if existing is not None and existing[0] != tool_id:
                raise MeasurementError(NAME_ALREADY_BOUND_MESSAGE)

            # If new_name doesn't exist, add it as an alias
            if existing is None:
                connection.execute(
                    INSERT_TOOL_ALIAS_SQL,
                    (new_name, tool_id),
                )

            # Atomically switch canonical name in a single statement
            connection.execute(
                """
                UPDATE tool_names
                SET is_canonical = CASE
                    WHEN name = ? THEN TRUE
                    WHEN is_canonical = TRUE THEN FALSE
                    ELSE is_canonical
                END
                WHERE tool_id = ? AND (name = ? OR is_canonical = TRUE)
                """,
                (new_name, tool_id, new_name),
            )

            # Record the rename event
            connection.execute(
                INSERT_TOOL_RENAME_SQL,
                (tool_id, old_name, new_name),
            )

    def get_canonical_name(self, tool_id: str) -> str | None:
        """Return the current canonical name for a tool identity."""
        with self._connection() as connection:
            row = connection.execute(
                SELECT_CANONICAL_NAME_SQL,
                (tool_id,),
            ).fetchone()
            return row[0] if row else None

    def query_calls_by_canonical(
        self,
        name: str,
        run_id: str | None = None,
        limit: int = 50,
    ) -> Object:
        """Query recent observations by canonical tool name only (faster path)."""
        with self._connection() as connection:
            connection.row_factory = sqlite3.Row
            rows = connection.execute(
                QUERY_CALLS_BY_CANONICAL_SQL,
                {NAME_PARAM: name, RUN_ID_PARAM: run_id, LIMIT_PARAM: int(limit)},
            ).fetchall()
        return {CALLS_KEY: [dict(row) for row in rows]}

    def enable_revisions(self) -> None:
        """Attach development metadata without migrating existing production tables."""
        if self.instance_mode != "development":
            raise ValueError("Catalog revisions require development mode")
        with self._connection(immediate=True) as connection:
            connection.execute("""
                CREATE TABLE IF NOT EXISTS catalog_calls (
                    call_id TEXT PRIMARY KEY NOT NULL REFERENCES calls(call_id),
                    generation INTEGER NOT NULL,
                    content_sha256 TEXT NOT NULL
                )
            """)

    def record_call(
        self,
        tool: str,
        arguments: Object,
        *,
        tid: str | None = None,
        revision: Revision | None = None,
    ) -> str | None:
        """Queue the request and return its ID if accepted."""
        call_id = uuid4().hex
        related: tuple[Statement, ...] = ()
        if revision is not None:
            related = (
                (
                    "INSERT INTO catalog_calls(call_id, generation, content_sha256) VALUES (?, ?, ?)",
                    (call_id, revision.generation, revision.digest),
                ),
            )
        accepted = self._submit(
            INSERT_CALL_SQL,
            (
                call_id,
                self.session_id,
                self.run_id,
                tool,
                tid if revision is None or revision.target_known else None,
                tool,
                tid,
                datetime.now(UTC).isoformat(),
                payload_size(arguments),
            ),
            *related,
        )
        return call_id if accepted else None

    def record_response(
        self,
        call_id: str,
        content: Object | None,
        duration_ns: int,
        *,
        error: bool,
        error_code: str | None = None,
    ) -> None:
        """Queue an outcome for an accepted request."""
        self._submit(
            INSERT_RESPONSE_SQL,
            (
                call_id,
                datetime.now(UTC).isoformat(),
                duration_ns,
                payload_size(content),
                OUTCOME_ERROR if error else OUTCOME_SUCCESS,
                error_code,
            ),
        )

    def query_calls(
        self,
        name: str | None = None,
        run_id: str | None = None,
        limit: int = 50,
    ) -> Object:
        """Query recent observations by any historical or current tool name."""
        with self._connection() as connection:
            connection.row_factory = sqlite3.Row
            rows = connection.execute(
                QUERY_CALLS_SQL,
                {NAME_PARAM: name, RUN_ID_PARAM: run_id, LIMIT_PARAM: int(limit)},
            ).fetchall()
        return {CALLS_KEY: [dict(row) for row in rows]}

    def query_tool(self) -> Tool:
        """Expose read-only history lookup through the existing catalog interface."""
        return Tool(
            tid=QUERY_TOOL_TID,
            description=QUERY_TOOL_DESCRIPTION,
            labels=QUERY_TOOL_LABELS,
            input_schema=deepcopy(QUERY_TOOL_INPUT_SCHEMA),
            example_args=QUERY_TOOL_EXAMPLE_ARGS.copy(),
            run=self.query_calls,
            behavior=READ,
            aliases=("measurement.query_calls",),
        )
