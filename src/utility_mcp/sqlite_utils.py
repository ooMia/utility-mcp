"""SQLite connection, transaction, and schema utilities."""

import sqlite3
from contextlib import closing, contextmanager
from enum import Enum, auto
from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Generator, Iterable


ENABLE_WAL_SQL = "PRAGMA journal_mode=WAL"
JOURNAL_MODE_SQL = "PRAGMA journal_mode"
WAL_MODE = "wal"
WAL_REQUIRED_MESSAGE = "WAL journal mode is required"
FULL_SYNC_SQL = "PRAGMA synchronous=FULL"
NORMAL_SYNC_SQL = "PRAGMA synchronous=NORMAL"
ENABLE_FOREIGN_KEYS_SQL = "PRAGMA foreign_keys=ON"
DISABLE_FOREIGN_KEYS_SQL = "PRAGMA foreign_keys=OFF"
BEGIN_SQL = "BEGIN"
BEGIN_IMMEDIATE_SQL = "BEGIN IMMEDIATE"
USER_VERSION_SQL = "PRAGMA user_version"
SET_USER_VERSION_SQL = "PRAGMA user_version = {}"
TABLE_EXISTS_SQL = "SELECT 1 FROM main.sqlite_schema WHERE type='table' AND name=?"
MAX_USER_VERSION = 2**31 - 1
INVALID_USER_VERSION_MESSAGE = "User version must be an integer from 0 to 2147483647"
TRANSACTION_REQUIRED_MESSAGE = "Schema changes require an active transaction"


class WalMode(Enum):
    """Select whether to preserve, enable, or require WAL journal mode."""

    PRESERVE = auto()
    ENABLE = auto()
    REQUIRE = auto()


class SyncMode(Enum):
    """Select the SQLite synchronous mode explicitly when needed."""

    PRESERVE = auto()
    NORMAL = auto()
    FULL = auto()


class SQLiteConfigurationError(sqlite3.OperationalError):
    """The connection cannot satisfy the requested SQLite configuration."""


@contextmanager
def transaction(  # noqa: PLR0913 - explicit backwards-compatible SQLite options
    database: str | Path,
    *,
    wal: WalMode = WalMode.PRESERVE,
    full_sync: bool = False,
    foreign_keys: bool = True,
    immediate: bool = False,
    sync: SyncMode | None = None,
    timeout: float = 5.0,
    uri: bool = False,
) -> Generator[sqlite3.Connection]:
    """Open a connection and manage one explicit transaction.

    Configure connection pragmas before BEGIN. Commit on normal exit,
    roll back on failure, and always close the connection. The caller
    owns the database path and must not end the transaction or use
    executescript inside the managed block.

    Args:
        database: SQLite database path or special database name.
        wal: Preserve the journal mode, enable WAL, or require existing WAL.
        full_sync: Explicitly request FULL synchronous mode when true.
        foreign_keys: Whether to enforce foreign key constraints.
        immediate: Acquire the write reservation with BEGIN IMMEDIATE.
        sync: Explicit synchronous mode. Mutually exclusive with full_sync=True.
        timeout: SQLite lock timeout in seconds.
        uri: Interpret the database parameter as a SQLite URI.

    Yields:
        The configured connection with an active transaction.

    Raises:
        SQLiteConfigurationError: The requested WAL mode is unavailable.
        sqlite3.Error: A connection, configuration, or transaction fails.

    """
    with (
        configured_connection(
            database,
            wal=wal,
            full_sync=full_sync,
            foreign_keys=foreign_keys,
            sync=sync,
            timeout=timeout,
            uri=uri,
        ) as connection,
        connection,
    ):
        connection.execute(BEGIN_IMMEDIATE_SQL if immediate else BEGIN_SQL)
        yield connection


@contextmanager
def configured_connection(  # noqa: PLR0913 - explicit SQLite connection options
    database: str | Path,
    *,
    wal: WalMode,
    full_sync: bool = False,
    foreign_keys: bool,
    sync: SyncMode | None = None,
    timeout: float = 5.0,
    uri: bool = False,
) -> Generator[sqlite3.Connection]:
    """Open a configured connection with no transaction in progress."""
    if full_sync and sync is not None:
        raise ValueError("full_sync and sync cannot both be set")
    with closing(
        sqlite3.connect(
            database,
            # CPython 3.15 supports this documented sentinel; the pinned Pyright
            # stub accepts only bool. Preserve explicit BEGIN and context-manager
            # commit/rollback semantics until the stub is corrected.
            autocommit=sqlite3.LEGACY_TRANSACTION_CONTROL,  # pyright: ignore[reportArgumentType]
            isolation_level=None,
            timeout=timeout,
            uri=uri,
        )
    ) as connection:
        if wal is not WalMode.PRESERVE:
            pragma = ENABLE_WAL_SQL if wal is WalMode.ENABLE else JOURNAL_MODE_SQL
            if connection.execute(pragma).fetchone() != (WAL_MODE,):
                raise SQLiteConfigurationError(WAL_REQUIRED_MESSAGE)
        if full_sync or sync is SyncMode.FULL:
            connection.execute(FULL_SYNC_SQL)
        elif sync is SyncMode.NORMAL:
            connection.execute(NORMAL_SYNC_SQL)
        connection.execute(
            ENABLE_FOREIGN_KEYS_SQL if foreign_keys else DISABLE_FOREIGN_KEYS_SQL,
        )
        yield connection


def get_user_version(connection: sqlite3.Connection) -> int:
    """Read SQLite's application-defined schema version."""
    return connection.execute(USER_VERSION_SQL).fetchone()[0]


def table_exists(connection: sqlite3.Connection, name: str) -> bool:
    """Check whether the exact table name exists in the main schema."""
    return connection.execute(TABLE_EXISTS_SQL, (name,)).fetchone() is not None


def apply_schema(
    connection: sqlite3.Connection,
    statements: Iterable[str],
    *,
    version: int,
) -> None:
    """Execute trusted schema statements and set the application schema version.

    Require an active transaction so that schema changes and the version
    update can be committed together. The caller supplies ordered, individual
    statements without transaction control and decides when to apply them.
    No migration policy or commit is performed here.

    Raises:
        ValueError: The version is outside SQLite's non-negative signed
            32-bit user_version range.
        sqlite3.ProgrammingError: There is no active transaction.
        sqlite3.Error: A schema statement or version update fails.

    """
    if type(version) is not int or not 0 <= version <= MAX_USER_VERSION:
        raise ValueError(INVALID_USER_VERSION_MESSAGE)
    if not connection.in_transaction:
        raise sqlite3.ProgrammingError(TRANSACTION_REQUIRED_MESSAGE)
    for statement in statements:
        connection.execute(statement)
    connection.execute(SET_USER_VERSION_SQL.format(version))
