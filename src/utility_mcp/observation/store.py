"""Transactional storage of completed observations in a local SQLite DB."""

import sqlite3
from collections.abc import Callable, Generator, Sequence
from contextlib import contextmanager
from pathlib import Path
from time import monotonic_ns

from utility_mcp.observation.compatibility import validate_live_schema
from utility_mcp.observation.models import (
    CompletedObservation,
    ServerInstanceState,
    StoreBinding,
)
from utility_mcp.sqlite_utils import (
    BEGIN_IMMEDIATE_SQL,
    SyncMode,
    WalMode,
    apply_schema,
    configured_connection,
    get_user_version,
)

_SCHEMA_VERSION = 3
_STARTUP_TIMEOUT = 0.05
_NS_PER_MS = 1_000_000
_SCHEMA = {
    "server_instances": """CREATE TABLE server_instances (
    id INTEGER PRIMARY KEY,
    started_at INTEGER,
    stopped_at INTEGER,
    git_revision TEXT,
    state TEXT NOT NULL CHECK (
        CASE WHEN json_valid(state) THEN json_type(state) = 'object' ELSE 0 END
    )
) STRICT""",
    "request_payloads": """CREATE TABLE request_payloads (
    id BLOB PRIMARY KEY NOT NULL CHECK (length(id) = 32),
    codec INTEGER CHECK (codec IN (0, 1)),
    data BLOB CHECK (length(data) <= 4096),
    CHECK ((codec IS NULL) = (data IS NULL))
) STRICT""",
    "observations": """CREATE TABLE observations (
    id BLOB PRIMARY KEY NOT NULL CHECK (
        length(id) = 16 AND substr(hex(id), 13, 1) = '7'
        AND substr(hex(id), 17, 1) IN ('8', '9', 'A', 'B')
    ),
    server_instance_id INTEGER NOT NULL REFERENCES server_instances(id),
    endpoint TEXT NOT NULL,
    tid TEXT,
    started_at INTEGER NOT NULL,
    duration_ns INTEGER NOT NULL CHECK (duration_ns >= 0),
    request_bytes INTEGER CHECK (request_bytes >= 0),
    response_bytes INTEGER CHECK (response_bytes >= 0),
    error_code TEXT CHECK (length(error_code) > 0),
    request_payload_id BLOB REFERENCES request_payloads(id),
    request_capture_status TEXT NOT NULL CHECK (request_capture_status IN (
        'stored', 'not_allowed', 'stored_size_limit', 'source_size_limit',
        'canonicalization_failed', 'resource_exhausted', 'capture_failed',
        'legacy_unavailable'
    )),
    CHECK (
        (request_capture_status IN ('stored', 'stored_size_limit'))
        = (request_payload_id IS NOT NULL)
    )
) STRICT""",
    "observations_start_order": """CREATE INDEX observations_start_order
ON observations (started_at DESC, id DESC)""",
}
_INSERT = """
INSERT INTO observations (
    id, server_instance_id, endpoint, tid, started_at, duration_ns,
    request_bytes, response_bytes, error_code, request_capture_status
) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
"""


def _validate_schema(connection: sqlite3.Connection, *, initialize: bool) -> None:
    version = get_user_version(connection)
    actual = dict(
        connection.execute(
            "SELECT name, sql FROM sqlite_schema WHERE name NOT GLOB 'sqlite_*'",
        ),
    )
    if initialize and version == 0 and not actual:
        apply_schema(connection, _SCHEMA.values(), version=_SCHEMA_VERSION)
        return
    extra = {name: sql for name, sql in actual.items() if name not in _SCHEMA}
    if (
        version != _SCHEMA_VERSION
        or any(actual.get(name) != sql for name, sql in _SCHEMA.items())
        or (extra and not validate_live_schema(extra))
    ):
        raise sqlite3.OperationalError("unsupported observation schema")


def _remaining_ms(deadline_ns: int, clock: Callable[[], int]) -> int:
    remaining = deadline_ns - clock()
    if remaining <= 0:
        raise TimeoutError("observation write deadline elapsed")
    return remaining // _NS_PER_MS


class DatabaseIdentityChanged(sqlite3.OperationalError):
    """The bound database was replaced by a different file."""


class ObservationStore:
    """Maintain one v3 database and reject use of obsolete writer bindings."""

    def __init__(self, path: Path, *, clock: Callable[[], int] = monotonic_ns) -> None:
        self.path = path.absolute()
        self._clock = clock

    def _file_id(self) -> tuple[int, int]:
        try:
            stat = self.path.stat()
        except FileNotFoundError as exc:
            raise sqlite3.OperationalError(
                "observation database is temporarily unavailable"
            ) from exc
        return stat.st_dev, stat.st_ino

    def _require_identity(self, expected: tuple[int, int]) -> None:
        if self._file_id() != expected:
            raise DatabaseIdentityChanged("observation database identity changed")

    def register_start(self, state: ServerInstanceState) -> StoreBinding:
        """Initialize a vacant database and register the frozen server state."""
        if state.started_at_us is None:
            raise ValueError(
                "new observation server registration requires its start time"
            )
        prior = self._file_id() if self.path.exists() else None
        with (
            configured_connection(
                self.path,
                wal=WalMode.PRESERVE,
                foreign_keys=True,
                timeout=_STARTUP_TIMEOUT,
            ) as connection,
            connection,
        ):
            file_id = self._file_id()
            if prior is not None and prior != file_id:
                raise DatabaseIdentityChanged("observation database identity changed")
            connection.execute(BEGIN_IMMEDIATE_SQL)
            _validate_schema(connection, initialize=True)
            self._require_identity(file_id)

        with (
            self._open(file_id, timeout=_STARTUP_TIMEOUT, wal=WalMode.ENABLE) as writer,
            writer,
        ):
            writer.execute(BEGIN_IMMEDIATE_SQL)
            self._require_identity(file_id)
            server = writer.execute(
                "INSERT INTO server_instances(started_at, git_revision, state) VALUES (?, ?, ?)",
                (state.started_at_us, state.git_revision, state.state_json),
            ).lastrowid
            self._require_identity(file_id)
        if server is None:
            raise sqlite3.OperationalError(
                "observation server registration returned no id"
            )
        return StoreBinding(server, file_id)

    @contextmanager
    def _open(
        self, file_id: tuple[int, int], *, timeout: float, wal: WalMode
    ) -> Generator[sqlite3.Connection]:
        self._require_identity(file_id)
        with configured_connection(
            self.path.as_uri() + "?mode=rw",
            wal=wal,
            sync=SyncMode.NORMAL,
            foreign_keys=True,
            timeout=timeout,
            uri=True,
        ) as connection:
            self._require_identity(file_id)
            _validate_schema(connection, initialize=False)
            yield connection

    @contextmanager
    def open_writer(
        self, binding: StoreBinding, *, busy_timeout_ms: int
    ) -> Generator[sqlite3.Connection]:
        """Open a WAL writer using the already registered database identity."""
        if busy_timeout_ms < 0:
            raise ValueError("observation busy timeout must be nonnegative")
        with self._open(
            binding.file_id,
            timeout=busy_timeout_ms / 1000,
            wal=WalMode.REQUIRE,
        ) as connection:
            yield connection

    def write_batch(
        self,
        connection: sqlite3.Connection,
        binding: StoreBinding,
        events: Sequence[CompletedObservation],
        *,
        deadline_ns: int | None = None,
    ) -> None:
        """Commit the batch as one transaction, including all binding checks."""
        if connection.in_transaction:
            raise sqlite3.ProgrammingError(
                "observation writer already has an active transaction"
            )
        self._require_identity(binding.file_id)
        original_timeout = None
        if deadline_ns is not None:
            original_timeout = connection.execute("PRAGMA busy_timeout").fetchone()[0]
            timeout = min(original_timeout, _remaining_ms(deadline_ns, self._clock))
            connection.execute(f"PRAGMA busy_timeout = {timeout}")
        try:
            with connection:
                connection.execute(BEGIN_IMMEDIATE_SQL)
                for event in events:
                    if event.server_instance_id != binding.server_instance_id:
                        raise sqlite3.IntegrityError(
                            "observation server binding mismatch"
                        )
                    connection.execute(
                        _INSERT,
                        (
                            event.id.bytes,
                            event.server_instance_id,
                            event.endpoint,
                            event.tid,
                            event.started_at_us,
                            event.duration_ns,
                            event.request_bytes,
                            event.response_bytes,
                            event.error_code,
                            event.capture.status,
                        ),
                    )
                    if event.context is not None:
                        context = event.context
                        connection.execute(
                            "INSERT INTO call_context VALUES (?, ?, ?, ?, ?, ?)",
                            (
                                event.id.bytes,
                                context.session_id,
                                context.run_id,
                                context.target_known,
                                context.generation,
                                context.digest,
                            ),
                        )
                self._require_identity(binding.file_id)
                if deadline_ns is not None:
                    _remaining_ms(deadline_ns, self._clock)
        finally:
            if original_timeout is not None:
                connection.execute(f"PRAGMA busy_timeout = {original_timeout}")

    def mark_stopped(
        self, connection: sqlite3.Connection, binding: StoreBinding, stopped_at_us: int
    ) -> None:
        """Record the first known stop time for this server instance."""
        if connection.in_transaction:
            raise sqlite3.ProgrammingError(
                "observation writer already has an active transaction"
            )
        self._require_identity(binding.file_id)
        with connection:
            connection.execute(BEGIN_IMMEDIATE_SQL)
            connection.execute(
                "UPDATE server_instances SET stopped_at=? WHERE id=? AND stopped_at IS NULL",
                (stopped_at_us, binding.server_instance_id),
            )
            self._require_identity(binding.file_id)
