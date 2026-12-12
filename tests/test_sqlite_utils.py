"""Input preconditions of the SQLite wrapper, without an engine dependency."""

import sqlite3
from unittest.mock import Mock

import pytest

from utility_mcp.sqlite_utils import apply_schema

pytestmark = pytest.mark.unit


@pytest.mark.parametrize("version", [-1, 2**31, True, 1.5])
def test_schema_rejects_invalid_version(version: int | float) -> None:
    """Invalid versions fail before any schema or version statement is sent."""
    connection = Mock(in_transaction=True)
    with pytest.raises(ValueError, match="User version must be an integer"):
        # Exercise the runtime boundary with deliberately ill-typed input.
        apply_schema(
            connection,
            ("CREATE TABLE items (id INTEGER)",),
            version=version,  # pyright: ignore[reportArgumentType]
        )
    connection.execute.assert_not_called()


def test_schema_requires_active_transaction() -> None:
    """Schema mutation requires the caller to establish a transaction first."""
    connection = Mock(in_transaction=False)
    with pytest.raises(sqlite3.ProgrammingError):
        apply_schema(connection, ("CREATE TABLE items (id INTEGER)",), version=1)
    connection.execute.assert_not_called()
