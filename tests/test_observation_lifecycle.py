from pathlib import Path
from threading import Event

import pytest

from utility_mcp.observation import diagnostics, recorder
from utility_mcp.observation.models import ServerInstanceState

pytestmark = pytest.mark.unit


class FailingThread:
    def __init__(self, **_kwargs: object) -> None:
        self.ident = None

    def start(self) -> None:
        raise RuntimeError("thread creation failed")


class Sink:
    def __init__(self) -> None:
        self.reasons: list[str] = []

    def failure(self, reason: str) -> None:
        self.reasons.append(reason)


def test_failed_native_thread_creation_disables_recorder_and_sink(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(recorder, "Thread", FailingThread)
    monkeypatch.setattr(diagnostics, "Thread", FailingThread)
    fallback = Sink()
    active = recorder.ObservationRecorder.start(
        lambda: tmp_path / "not-created.sqlite",
        lambda _deadline: ServerInstanceState(1, None, "{}"),
        options=recorder.RecorderOptions(),
        diagnostics=fallback,
    )
    assert active.binding is None
    assert fallback.reasons == ["startup_failed"]
    active.close()
    sink = diagnostics.StderrDiagnostics()
    sink.failure("write_failed")
    sink.close()
    assert not (tmp_path / "not-created.sqlite").exists()


def test_diagnostic_backlog_preserves_distinct_failure_codes(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    blocked = Event()
    release = Event()
    terminal = Event()
    emitted: list[str] = []

    def write(_fd: int, data: bytes) -> int:
        blocked.set()
        assert release.wait(3)
        emitted.append(data.decode())
        if b"database_replaced" in data:
            terminal.set()
        return len(data)

    monkeypatch.setattr(diagnostics, "write", write)
    sink = diagnostics.StderrDiagnostics()
    try:
        sink.failure("admission_full")
        assert blocked.wait(2)
        for _ in range(30):
            sink.failure("admission_full")
        sink.failure("database_replaced")
    finally:
        sink.close()
        release.set()
    assert terminal.wait(1)
    assert sum("admission_full" in message for message in emitted) == 1
