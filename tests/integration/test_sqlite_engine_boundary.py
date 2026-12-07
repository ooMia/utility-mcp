"""Boundary: project sqlite_utils <-> SQLite engine.

Real components: configured_connection/transaction/schema helpers and SQLite.
Fixture assets: small SQL tables and invalid statements in temporary databases.
Owns: transaction visibility, rollback, FK/DDL, WAL configuration and handle closure.
"""

import sqlite3
from contextlib import closing
from pathlib import Path

import pytest

from utility_mcp.sqlite_utils import (
    SQLiteConfigurationError,
    WalMode,
    apply_schema,
    get_user_version,
    table_exists,
    transaction,
)

pytestmark = pytest.mark.integration

DB_FILENAME = "test.sqlite3"
TABLE_NAME = "items"
MISSING_TABLE_NAME = "missing"
UNTRUSTED_TABLE_NAME = "items' OR 1=1 --"
CREATE_TABLE_SQL = "CREATE TABLE items (id INTEGER PRIMARY KEY)"
INSERT_ITEM_SQL = "INSERT INTO items(id) VALUES (?)"
SELECT_ITEMS_SQL = "SELECT id FROM items ORDER BY id"
USER_VERSION_SQL = "PRAGMA user_version"
JOURNAL_MODE_SQL = "PRAGMA journal_mode"
SYNC_MODE_SQL = "PRAGMA synchronous"
FOREIGN_KEYS_SQL = "PRAGMA foreign_keys"
WAL_MODE = "wal"
FULL_SYNC = 2
CREATE_PARENT_SQL = "CREATE TABLE parents (id INTEGER PRIMARY KEY)"
CREATE_CHILD_SQL = "CREATE TABLE children (parent_id INTEGER REFERENCES parents(id))"
INSERT_CHILD_SQL = "INSERT INTO children(parent_id) VALUES (?)"
SELECT_CHILDREN_SQL = "SELECT parent_id FROM children"
INVALID_SQL = "CREATE TABLE"
FAILURE_MESSAGE = "intentional failure"
MEMORY_DB = ":memory:"
INVALID_VERSIONS = (-1, 2**31, True, 1.5)
VERSION_ARGNAME = "version"
INVALID_VERSION_MESSAGE = "User version must be an integer"
WAL_REQUIRE_FAILURE_MESSAGE = "WAL requirement accepted a non-WAL database"
WAL_ENABLE_FAILURE_MESSAGE = "WAL enabled on an in-memory database"


def test_commit_and_close(tmp_path: Path) -> None:
    """A successful transaction commits visible rows and closes its handle."""
    db = tmp_path / DB_FILENAME
    with transaction(db) as connection:
        assert connection.in_transaction
        connection.execute(CREATE_TABLE_SQL)
        connection.execute(INSERT_ITEM_SQL, (1,))

    with closing(sqlite3.connect(db)) as reader:
        assert reader.execute(SELECT_ITEMS_SQL).fetchall() == [(1,)]

    with pytest.raises(sqlite3.ProgrammingError):
        connection.execute(SELECT_ITEMS_SQL)


def test_rollback_and_close(tmp_path: Path) -> None:
    """A failed transaction rolls back rows and closes its handle."""
    db = tmp_path / DB_FILENAME
    with transaction(db) as connection:
        connection.execute(CREATE_TABLE_SQL)

    def fail_after_insert(connection: sqlite3.Connection) -> None:
        connection.execute(INSERT_ITEM_SQL, (1,))
        raise RuntimeError(FAILURE_MESSAGE)

    with (
        pytest.raises(RuntimeError, match=FAILURE_MESSAGE),
        transaction(db) as connection,
    ):
        fail_after_insert(connection)

    with closing(sqlite3.connect(db)) as reader:
        assert reader.execute(SELECT_ITEMS_SQL).fetchall() == []

    with pytest.raises(sqlite3.ProgrammingError):
        connection.execute(SELECT_ITEMS_SQL)


def test_wal_configuration(tmp_path: Path) -> None:
    """Requested journal, synchronization and FK settings reach the actual connection."""
    db = tmp_path / DB_FILENAME
    with transaction(db, wal=WalMode.ENABLE, full_sync=True) as connection:
        assert connection.execute(JOURNAL_MODE_SQL).fetchone() == (WAL_MODE,)
        assert connection.execute(SYNC_MODE_SQL).fetchone() == (FULL_SYNC,)
        assert connection.execute(FOREIGN_KEYS_SQL).fetchone() == (1,)

    with transaction(db, wal=WalMode.REQUIRE, immediate=True) as connection:
        assert connection.in_transaction
        assert connection.execute(JOURNAL_MODE_SQL).fetchone() == (WAL_MODE,)


def test_wal_requirement_does_not_enable_wal(tmp_path: Path) -> None:
    """A WAL requirement rejects an incompatible database without changing its journal."""
    db = tmp_path / DB_FILENAME
    with closing(sqlite3.connect(db)) as reader:
        original_mode = reader.execute(JOURNAL_MODE_SQL).fetchone()

    assert original_mode != (WAL_MODE,)
    with pytest.raises(SQLiteConfigurationError), transaction(db, wal=WalMode.REQUIRE):
        pytest.fail(WAL_REQUIRE_FAILURE_MESSAGE)

    with closing(sqlite3.connect(db)) as reader:
        assert reader.execute(JOURNAL_MODE_SQL).fetchone() == original_mode


def test_default_transaction_supports_memory_database() -> None:
    """Default transaction settings permit a real in-memory database."""
    with transaction(MEMORY_DB) as connection:
        connection.execute(CREATE_TABLE_SQL)
        connection.execute(INSERT_ITEM_SQL, (1,))
        assert connection.execute(SELECT_ITEMS_SQL).fetchall() == [(1,)]


def test_wal_enable_rejects_memory_database() -> None:
    """An engine that cannot persist WAL must fail the requested configuration."""
    with (
        pytest.raises(SQLiteConfigurationError),
        transaction(MEMORY_DB, wal=WalMode.ENABLE),
    ):
        pytest.fail(WAL_ENABLE_FAILURE_MESSAGE)


def test_foreign_key_violation_rolls_back(tmp_path: Path) -> None:
    """The configured connection enforces foreign keys and rolls back a rejected insert."""
    db = tmp_path / DB_FILENAME
    with transaction(db) as connection:
        connection.execute(CREATE_PARENT_SQL)
        connection.execute(CREATE_CHILD_SQL)

    with pytest.raises(sqlite3.IntegrityError), transaction(db) as connection:
        connection.execute(INSERT_CHILD_SQL, (1,))

    with closing(sqlite3.connect(db)) as reader:
        assert reader.execute(SELECT_CHILDREN_SQL).fetchall() == []


def test_schema_helpers(tmp_path: Path) -> None:
    """Schema and user_version changes become visible after the transaction commits."""
    db = tmp_path / DB_FILENAME
    with transaction(db, immediate=True) as connection:
        assert get_user_version(connection) == 0
        assert not table_exists(connection, TABLE_NAME)
        apply_schema(connection, (CREATE_TABLE_SQL,), version=3)
        assert table_exists(connection, TABLE_NAME)
        assert not table_exists(connection, MISSING_TABLE_NAME)
        assert not table_exists(connection, UNTRUSTED_TABLE_NAME)

    with closing(sqlite3.connect(db)) as reader:
        assert reader.execute(USER_VERSION_SQL).fetchone() == (3,)
        assert reader.execute(SELECT_ITEMS_SQL).fetchall() == []


def test_schema_failure_rolls_back(tmp_path: Path) -> None:
    """An invalid schema statement rolls back both DDL and version changes."""
    db = tmp_path / DB_FILENAME
    with pytest.raises(sqlite3.Error), transaction(db) as connection:
        apply_schema(connection, (CREATE_TABLE_SQL, INVALID_SQL), version=3)

    with transaction(db) as connection:
        assert get_user_version(connection) == 0
        assert not table_exists(connection, TABLE_NAME)
