import subprocess
import sys
from pathlib import Path

import pytest

pytestmark = pytest.mark.integration

_CHILD = """
import os
from threading import Event

from utility_mcp.observation import diagnostics

blocked = Event()
finished = Event()
write = os.write
os.set_blocking(2, False)
try:
    while True:
        write(2, b"x" * 4096)
except BlockingIOError:
    # Drain no pipe bytes. Fill any leftover space smaller than PIPE_BUF.
    try:
        while True:
            write(2, b"x")
    except BlockingIOError:
        pass
finally:
    os.set_blocking(2, True)

def witness(fd, data):
    blocked.set()
    try:
        return write(fd, data)
    finally:
        finished.set()

diagnostics.write = witness
sink = diagnostics.StderrDiagnostics()
sink.failure("write_failed")
assert blocked.wait(2)
assert not finished.wait(0.05)
sink.close()
print("stdout stayed available", flush=True)
"""


def test_stderr_backpressure_does_not_hold_child_process_open() -> None:
    with subprocess.Popen(  # noqa: S603
        [sys.executable, "-c", _CHILD],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    ) as child:
        try:
            assert child.wait(timeout=5) == 0
            assert child.stdout is not None
            assert child.stdout.read() == b"stdout stayed available\n"
        finally:
            if child.poll() is None:
                child.kill()
                child.wait(timeout=5)


_WORKER_CHILD = """
import sys
from pathlib import Path
from threading import Event
from uuid import uuid7

from utility_mcp.observation.diagnostics import StderrDiagnostics
from utility_mcp.observation.models import (
    CaptureStatus, CompletedObservation, MetadataOnly, ServerInstanceState,
)
from utility_mcp.observation.recorder import ObservationRecorder, RecorderOptions
from utility_mcp.observation.store import ObservationStore

entered = Event()
release = Event()
def stall(_store, *_args, **_kwargs):
    entered.set()
    release.wait(30)

ObservationStore.write_batch = stall
sink = StderrDiagnostics()
recorder = ObservationRecorder.start(
    lambda: Path(sys.argv[1]),
    lambda _: ServerInstanceState(1, None, "{}"),
    options=RecorderOptions(event_limit=1, batch_size=1, shutdown_timeout_ns=50_000_000),
    diagnostics=sink,
)
binding = recorder.binding
assert binding is not None
event = CompletedObservation(
    uuid7(), binding.server_instance_id, "read_local", "fixture.read",
    1, 2, 3, 4, None, MetadataOnly(CaptureStatus.NOT_ALLOWED),
)
assert recorder.try_submit(event)
assert entered.wait(3)
assert not recorder.try_submit(event)
recorder.close()
sink.close()
print("worker is still blocked; close returned", flush=True)
"""


def test_full_queue_and_blocked_writer_allow_natural_child_exit(tmp_path: Path) -> None:
    child = subprocess.run(  # noqa: S603
        [sys.executable, "-c", _WORKER_CHILD, str(tmp_path / "obs.sqlite")],
        capture_output=True,
        check=False,
        timeout=5,
    )
    assert child.returncode == 0, child.stderr.decode()
    assert child.stdout == b"worker is still blocked; close returned\n"
