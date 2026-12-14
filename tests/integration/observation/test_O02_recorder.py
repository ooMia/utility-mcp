import sqlite3
from collections.abc import Generator, Sequence
from contextlib import closing, contextmanager
from dataclasses import replace
from pathlib import Path
from threading import Event
from time import monotonic, monotonic_ns
from uuid import uuid7

import pytest

from utility_mcp.execution import dispatch
from utility_mcp.observation.invocation import observe_invocation
from utility_mcp.observation.models import (
    CaptureStatus,
    CompletedObservation,
    MetadataOnly,
    ServerInstanceState,
    StoreBinding,
)
from utility_mcp.observation.recorder import ObservationRecorder, RecorderOptions
from utility_mcp.observation.store import ObservationStore
from utility_mcp.registry import READ, AccessMode, Catalog, Tool

pytestmark = pytest.mark.integration
STATE = ServerInstanceState(1, None, '{"schema_version":1}')


class Diagnostics:
    def __init__(self) -> None:
        self.reasons: list[str] = []

    def failure(self, reason: str) -> None:
        self.reasons.append(reason)


def _event(recorder: ObservationRecorder) -> CompletedObservation:
    assert recorder.binding is not None
    return CompletedObservation(
        uuid7(),
        recorder.binding.server_instance_id,
        "read_local",
        "fixture.read",
        1,
        2,
        3,
        4,
        None,
        MetadataOnly(CaptureStatus.NOT_ALLOWED),
    )


def test_full_inflight_batch_does_not_block_caller_or_close(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    first_entered = Event()
    release = Event()
    original = ObservationStore.write_batch

    def blocked(
        store: ObservationStore,
        connection: sqlite3.Connection,
        binding: StoreBinding,
        events: Sequence[CompletedObservation],
        *,
        deadline_ns: int | None = None,
    ) -> None:
        first_entered.set()
        assert release.wait(4)
        original(store, connection, binding, events, deadline_ns=deadline_ns)

    monkeypatch.setattr(ObservationStore, "write_batch", blocked)
    path = tmp_path / "obs.sqlite"
    diagnostics = Diagnostics()
    recorder = ObservationRecorder.start(
        lambda: path,
        lambda _deadline: STATE,
        options=RecorderOptions(
            event_limit=1, batch_size=1, shutdown_timeout_ns=50_000_000
        ),
        diagnostics=diagnostics,
    )
    try:
        first = _event(recorder)
        assert recorder.try_submit(first)
        assert first_entered.wait(3)
        assert not recorder.try_submit(_event(recorder))
        started = monotonic()
        recorder.close()
        recorder.close()
        assert monotonic() - started < 1
        assert "admission_full" in diagnostics.reasons
        assert "shutdown_timeout" in diagnostics.reasons
        assert not recorder.try_submit(first)
    finally:
        release.set()


def test_txn_failure_signals_and_next_batch_survives(tmp_path: Path) -> None:
    path = tmp_path / "obs.sqlite"
    diagnostics = Diagnostics()
    recorder = ObservationRecorder.start(
        lambda: path,
        lambda _deadline: STATE,
        options=RecorderOptions(batch_size=1),
        diagnostics=diagnostics,
    )
    try:
        invalid = replace(_event(recorder), duration_ns=-1)
        valid = _event(recorder)
        assert recorder.try_submit(invalid)
        assert recorder.try_submit(valid)
    finally:
        recorder.close()
    with closing(sqlite3.connect(path)) as db:
        assert db.execute("SELECT id FROM observations").fetchall() == [
            (valid.id.bytes,)
        ]
        assert (
            db.execute("SELECT stopped_at FROM server_instances").fetchone()[0]
            is not None
        )
    assert "write_failed" in diagnostics.reasons


def test_timed_out_bootstrap_cannot_reenable(tmp_path: Path) -> None:
    entered = Event()
    release = Event()
    returned = Event()
    path = tmp_path / "obs.sqlite"

    def late_state(_deadline: int) -> ServerInstanceState:
        entered.set()
        assert release.wait(4)
        returned.set()
        return STATE

    diagnostics = Diagnostics()
    recorder = ObservationRecorder.start(
        lambda: path,
        late_state,
        options=RecorderOptions(startup_timeout_ns=100_000_000),
        diagnostics=diagnostics,
    )
    try:
        assert entered.is_set()
        assert recorder.binding is None
        assert "startup_timeout" in diagnostics.reasons
        release.set()
        assert returned.wait(3)
    finally:
        release.set()
        recorder.close()
    assert not path.exists()
    assert recorder.binding is None


def test_combined_utf8_metadata_budget_drops_only_observation(tmp_path: Path) -> None:
    path = tmp_path / "obs.sqlite"
    diagnostics = Diagnostics()
    recorder = ObservationRecorder.start(
        lambda: path,
        lambda _deadline: STATE,
        options=RecorderOptions(batch_size=1),
        diagnostics=diagnostics,
    )
    try:
        original = _event(recorder)
        large = replace(original, tid="가" * 5600)
        assert not recorder.try_submit(large)
        assert recorder.try_submit(original)
    finally:
        recorder.close()
    with closing(sqlite3.connect(path)) as db:
        assert db.execute("SELECT tid FROM observations").fetchall() == [
            ("fixture.read",)
        ]
    assert "metadata_budget_exceeded" in diagnostics.reasons


def test_expired_shutdown_does_not_start_write_after_open(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    opening = Event()
    release = Event()
    finished = Event()
    original = ObservationStore.open_writer

    @contextmanager
    def blocked(
        store: ObservationStore, binding: StoreBinding, *, busy_timeout_ms: int
    ) -> Generator[sqlite3.Connection]:
        opening.set()
        try:
            assert release.wait(4)
            with original(
                store, binding, busy_timeout_ms=busy_timeout_ms
            ) as connection:
                yield connection
        finally:
            finished.set()

    monkeypatch.setattr(ObservationStore, "open_writer", blocked)
    path = tmp_path / "obs.sqlite"
    diagnostics = Diagnostics()
    recorder = ObservationRecorder.start(
        lambda: path,
        lambda _deadline: STATE,
        options=RecorderOptions(batch_size=1, shutdown_timeout_ns=50_000_000),
        diagnostics=diagnostics,
    )
    try:
        assert recorder.try_submit(_event(recorder))
        assert opening.wait(3)
        recorder.close()
        assert "shutdown_timeout" in diagnostics.reasons
    finally:
        release.set()
    assert finished.wait(3)
    with closing(sqlite3.connect(path)) as db:
        assert db.execute("SELECT id FROM observations").fetchall() == []


def test_catalog_invocations_and_shared_clock_reach_sqlite(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    entered = Event()
    release = Event()
    # Gate worker admission before shutdown and release the batch deterministically.
    next_batch = ObservationRecorder._next_batch

    def wait_before_batch(
        worker: ObservationRecorder,
    ) -> tuple[list[CompletedObservation], int | None]:
        entered.set()
        assert release.wait(3)
        return next_batch(worker)

    monkeypatch.setattr(ObservationRecorder, "_next_batch", wait_before_batch)
    path = tmp_path / "obs.sqlite"
    diagnostics = Diagnostics()
    recorder = ObservationRecorder.start(
        lambda: path,
        lambda _deadline: STATE,
        options=RecorderOptions(),
        diagnostics=diagnostics,
        clock=lambda: monotonic_ns() - 10**16,
    )
    tool = Tool(
        tid="fixture.read",
        description="Read one fixture value",
        labels=("fixture",),
        input_schema={
            "type": "object",
            "properties": {"value": {"type": "integer"}},
            "required": ["value"],
        },
        example_args={"value": 7},
        run=lambda value: {"value": value},
        behavior=READ,
    )
    catalog = Catalog(None, (tool,))
    try:
        assert entered.wait(3)
        for payload in ({"value": 7}, {"value": "invalid"}):
            response = observe_invocation(
                recorder,
                "exec_read_tool",
                payload,
                lambda _hook, args=payload: dispatch(
                    catalog, tool.tid, args, AccessMode.READ
                ),
                tid=tool.tid,
            )
            expected = (
                payload
                if isinstance(payload["value"], int)
                else {"error": "invalid_args"}
            )
            assert response.structured_content == expected
    finally:
        release.set()
        recorder.close()
    with closing(sqlite3.connect(path)) as db:
        assert db.execute(
            "SELECT endpoint, tid, error_code FROM observations ORDER BY rowid",
        ).fetchall() == [
            ("exec_read_tool", "fixture.read", None),
            ("exec_read_tool", "fixture.read", "invalid_args"),
        ]
    assert diagnostics.reasons == []


def test_replacement_latches_disabled_even_if_original_returns(tmp_path: Path) -> None:
    path = tmp_path / "obs.sqlite"
    replacement = tmp_path / "other.sqlite"
    parked = tmp_path / "original.sqlite"
    replaced = Event()

    class Witness(Diagnostics):
        def failure(self, reason: str) -> None:
            super().failure(reason)
            if reason == "database_replaced":
                replaced.set()

    other_binding = ObservationStore(replacement).register_start(STATE)
    recorder = ObservationRecorder.start(
        lambda: path,
        lambda _deadline: STATE,
        options=RecorderOptions(batch_size=1),
        diagnostics=Witness(),
    )
    try:
        event = _event(recorder)
        assert other_binding.server_instance_id == event.server_instance_id
        path.rename(parked)
        replacement.rename(path)
        assert recorder.try_submit(event)
        assert replaced.wait(3)
        assert recorder.binding is None
        path.rename(replacement)
        parked.rename(path)
        assert not recorder.try_submit(event)
    finally:
        recorder.close()
    for item in (path, replacement):
        with closing(sqlite3.connect(item)) as db:
            assert db.execute("SELECT id FROM observations").fetchall() == []
