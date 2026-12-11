"""Bounded best-effort delivery of observation diagnostics to stderr."""

from os import write
from queue import Empty, Queue
from threading import Event, Lock, Thread
from time import monotonic_ns

_IDLE_CHECK_SECONDS = 0.05
_REPEAT_INTERVAL_NS = 1_000_000_000
_CODES = {
    "admission_busy",
    "admission_full",
    "admission_unavailable",
    "admission_wrong_binding",
    "capture_failed",
    "database_replaced",
    "metadata_budget_exceeded",
    "metadata_invalid",
    "shutdown_pending",
    "shutdown_timeout",
    "startup_failed",
    "startup_timeout",
    "stop_time_failed",
    "write_failed",
    "writer_failed",
    "unknown",
}


class StderrDiagnostics:
    """Write diagnostics from a daemon so a blocked pipe cannot hold the caller."""

    def __init__(self) -> None:
        self._messages: Queue[str] = Queue(maxsize=len(_CODES))
        self._closed = Event()
        self._guard = Lock()
        self._pending: set[str] = set()
        self._last_written: dict[str, int] = {}
        thread = Thread(
            target=self._run, name="utility-observation-diagnostics", daemon=True
        )
        try:
            thread.start()
        except RuntimeError:
            self.close()

    def failure(self, reason: str) -> None:
        """Coalesce repeated failures while retaining each distinct failure code."""
        code = reason if reason in _CODES else "unknown"
        with self._guard:
            if self._closed.is_set() or code in self._pending:
                return
            last_written = self._last_written.get(code)
            if (
                last_written is not None
                and monotonic_ns() - last_written < _REPEAT_INTERVAL_NS
            ):
                return
            self._pending.add(code)
            self._messages.put_nowait(code)

    def close(self) -> None:
        """Stop accepting diagnostic events and allow best-effort draining."""
        with self._guard:
            self._closed.set()

    def _run(self) -> None:
        while not self._closed.is_set() or not self._messages.empty():
            try:
                reason = self._messages.get(timeout=_IDLE_CHECK_SECONDS)
            except Empty:
                continue
            try:
                write(2, f"utility-mcp observation loss: {reason}\n".encode())
            except OSError:
                self.close()
                return
            finally:
                with self._guard:
                    self._last_written[reason] = monotonic_ns()
                    self._pending.discard(reason)
