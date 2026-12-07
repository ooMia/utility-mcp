"""Boundary: catalog name registration and execution <-> Measurement.

Real components: build_server/dispatch, FastMCP, Measurement queue and SQLite writer.
Fixture assets: neutral tool descriptors, Unicode payloads, writer gate and IO faults.
Owns: identity/alias forwarding, normalized outcomes, envelope sizes and failure isolation.
"""

import asyncio
import sqlite3
from collections.abc import Callable
from contextlib import closing
from pathlib import Path
from unittest.mock import Mock

import pytest
from fastmcp import FastMCP
from fastmcp.tools import ToolResult

from utility_mcp.measurement import Measurement
from utility_mcp.registry import Object
from utility_mcp.server import build_server

from .client_helpers import call, connect, fixture_stdio_params, set_enabled
from .fixtures.observations import (
    ERROR_BYTES,
    REQUEST_BYTES,
    RESPONSE_BYTES,
    WriterGate,
    wait_for_responses,
)
from .fixtures.tool_assets import BASE_TID, LEGACY_TID, READ_TID, neutral_tools

pytestmark = pytest.mark.integration


def execute_measured(
    server: FastMCP,
    _store: Measurement,
    endpoint: str,
    tid: str,
    args: Object,
) -> ToolResult:
    """Exercise the real production hook rather than direct execution observation."""
    return asyncio.run(server.call_tool(endpoint, {"tid": tid, "args": args}))


@pytest.mark.parametrize(
    "text",
    [
        pytest.param("__raise_key_error__", id="key-error"),
        pytest.param("__raise_validation_error__", id="validation-error"),
        pytest.param("__raise__", id="runtime-error"),
        pytest.param("__nan__", id="nan"),
        pytest.param("__inf__", id="positive-infinity"),
        pytest.param("__negative_inf__", id="negative-infinity"),
    ],
)
def test_dispatch_records_normalized_handler_error(
    observed_server: tuple[FastMCP, Measurement],
    monkeypatch: pytest.MonkeyPatch,
    history_rows: Callable[[Path], list[Object]],
    text: str,
) -> None:
    """Handler and serialization errors must reach storage after normalization."""
    catalog, store = observed_server
    duration = 25
    monkeypatch.setattr(
        "utility_mcp.middleware.perf_counter_ns",
        Mock(side_effect=[100, 100 + duration]),
    )
    response = execute_measured(
        catalog, store, "exec_read_tool", READ_TID, {"text": text}
    )
    store.close()
    assert response.is_error
    assert response.structured_content == {"error": "tool_execution_failed"}
    [row] = history_rows(store.path)
    assert row["outcome"] == "error"
    assert row["error_code"] == "tool_execution_failed"
    assert row["duration_ns"] == duration


def test_dispatch_records_call_identity_and_outcome(
    observed_server: tuple[FastMCP, Measurement],
    history_rows: Callable[[Path], list[Object]],
) -> None:
    """Each executed request retains its target, session, run and final outcome."""
    catalog, store = observed_server
    execute_measured(catalog, store, "exec_read_tool", READ_TID, {"text": "ok"})
    execute_measured(catalog, store, "exec_read_tool", READ_TID, {"text": 42})
    store.close()
    rows = history_rows(store.path)
    assert [row["outcome"] for row in rows] == ["success", "error"]
    assert [row["error_code"] for row in rows] == [None, "invalid_args"]
    assert all(
        row["tid"] == READ_TID and row["tool"] == "exec_read_tool" for row in rows
    )
    assert all(
        row["run_id"] == "observation-run" and row["session_id"] == store.session_id
        for row in rows
    )
    assert len({row["call_id"] for row in rows}) == 2  # noqa: PLR2004 - two requests
    with closing(sqlite3.connect(store.path)) as connection:
        names = dict(connection.execute("SELECT name, tool_id FROM tool_names"))
    assert all(
        row["target_id"] == names[READ_TID]
        and row["tool_id"] == names["exec_read_tool"]
        for row in rows
    )


def test_dispatch_records_serialized_envelope_sizes(
    observed_server: tuple[FastMCP, Measurement],
    history_rows: Callable[[Path], list[Object]],
) -> None:
    """Observation receives the full request envelope and compact UTF-8 responses."""
    catalog, store = observed_server
    execute_measured(catalog, store, "exec_read_tool", READ_TID, {"text": "한"})
    execute_measured(catalog, store, "exec_read_tool", READ_TID, {})
    store.close()
    success, error = history_rows(store.path)
    assert success["request_bytes"] == len(REQUEST_BYTES)
    assert success["response_bytes"] == len(RESPONSE_BYTES)
    assert error["response_bytes"] == len(ERROR_BYTES)


@pytest.mark.anyio
async def test_catalog_registration_links_aliases_to_history(tmp_path: Path) -> None:
    """Server registration must forward canonical and historical names to one identity."""
    registry = tmp_path / "enabled.json"
    set_enabled(registry, READ_TID)
    params = fixture_stdio_params(registry)
    db = tmp_path / "measurement.sqlite"
    params.env = {**(params.env or {}), "UTILITY_MCP_MEASUREMENT_FILE": str(db)}
    async with connect(params) as client:
        for name in (READ_TID, LEGACY_TID):
            assert await call(
                client, "exec_read_tool", {"tid": name, "args": {"text": "hello"}}
            ) == {"text": "hello"}
    with closing(sqlite3.connect(db)) as connection:
        identities = [
            connection.execute(
                "SELECT tool_id FROM tool_names WHERE name = ?", (name,)
            ).fetchone()[0]
            for name in (READ_TID, LEGACY_TID)
        ]
        assert identities[0] == identities[1]
        histories = [
            connection.execute(
                "SELECT call_id, tid FROM calls WHERE target_id = (SELECT tool_id FROM tool_names WHERE name = ?) ORDER BY rowid",
                (name,),
            ).fetchall()
            for name in (READ_TID, LEGACY_TID)
        ]
    assert histories[0] == histories[1]
    assert [row[1] for row in histories[0]] == [READ_TID, LEGACY_TID]
    assert len({row[0] for row in histories[0]}) == 2  # noqa: PLR2004 - both names were called


def test_tool_returns_while_writer_is_blocked(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, writer_gate: WriterGate
) -> None:
    """A blocked writer and a full observation queue must not block tool responses."""
    monkeypatch.setattr("utility_mcp.measurement.QUEUE_CAPACITY", 2)
    store = Measurement(tmp_path / "measurement.sqlite")
    server = build_server(tools=neutral_tools(), measurement=store)
    try:
        response = execute_measured(
            server, store, "exec_tool", BASE_TID, {"text": "ok"}
        )
        assert writer_gate.entered.wait(3)
        assert response.structured_content == {"text": "ok"}
        for _ in range(2):
            saturated = execute_measured(
                server, store, "exec_tool", BASE_TID, {"text": "ok"}
            )
            assert saturated.structured_content == {"text": "ok"}
    finally:
        writer_gate.release.set()
        store.close()
    assert writer_gate.opened == 1
    rows = store.query_calls()["calls"]
    assert len(rows) == 2  # noqa: PLR2004 - bounded queue accepts two calls
    assert sum(row["outcome"] == "success" for row in rows) == 1


def test_response_recording_failure_preserves_tool_result(
    observed_server: tuple[FastMCP, Measurement],
    history_rows: Callable[[Path], list[Object]],
    caplog: pytest.LogCaptureFixture,
) -> None:
    """A rejected response transaction must preserve results and allow subsequent records."""
    catalog, store = observed_server
    with closing(sqlite3.connect(store.path)) as connection, connection:
        connection.execute("""CREATE TRIGGER reject_response BEFORE INSERT ON responses
            WHEN (SELECT COUNT(*) FROM calls) = 1
            BEGIN SELECT RAISE(ABORT, 'test failure'); END""")
    for _ in range(2):
        response = execute_measured(
            catalog, store, "exec_read_tool", READ_TID, {"text": "ok"}
        )
        assert not response.is_error
        assert response.structured_content == {"text": "ok"}
    store.close()
    first, subsequent = history_rows(store.path)
    assert first["outcome"] is None
    assert subsequent["outcome"] == "success"
    assert "write_failures=1" in caplog.text


def test_observation_store_failure_preserves_result(
    observed_server: tuple[FastMCP, Measurement],
    caplog: pytest.LogCaptureFixture,
) -> None:
    """Loss of the actual database must cause observed IO failures without changing output."""
    catalog, store = observed_server
    before = execute_measured(
        catalog, store, "exec_read_tool", READ_TID, {"text": "ok"}
    )
    wait_for_responses(store.path, 1)
    store.path.unlink()
    store.path.mkdir()
    after = execute_measured(catalog, store, "exec_read_tool", READ_TID, {"text": "ok"})
    store.close()
    assert not before.is_error
    assert not after.is_error
    assert before.structured_content == after.structured_content == {"text": "ok"}
    assert "write_failures=2" in caplog.text
