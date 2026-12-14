"""Bounded admission and batch isolation for completed observations."""

from collections import deque
from collections.abc import Callable
from contextlib import suppress
from dataclasses import dataclass
from pathlib import Path
from sqlite3 import Error as SQLiteError
from threading import Condition, Event, Thread
from time import monotonic_ns, time_ns
from typing import Protocol, Self

from utility_mcp.observation.models import (
    CompletedObservation,
    ServerInstanceState,
    StoreBinding,
)
from utility_mcp.observation.store import DatabaseIdentityChanged, ObservationStore

_NS_PER_SECOND = 1_000_000_000
_MAX_METADATA_BYTES = 16 * 1024


class DiagnosticSink(Protocol):
    """Accept fixed failure codes without blocking the tool or writer."""

    def failure(self, reason: str) -> None:
        """Record evidence of observation loss or unavailability."""


@dataclass(frozen=True, slots=True)
class RecorderOptions:
    """Select event, batch, and lifecycle budgets for metadata recording."""

    event_limit: int = 1024
    batch_size: int = 64
    flush_interval_ns: int = 100_000_000
    busy_timeout_ms: int = 50
    startup_timeout_ns: int = 2_000_000_000
    shutdown_timeout_ns: int = 2_000_000_000
    admission_timeout_ms: int = 0

    def __post_init__(self) -> None:
        """Reject invalid queue and timing settings."""
        if self.event_limit < 1 or not 1 <= self.batch_size <= self.event_limit:
            raise ValueError("observation batch size must fit a positive event limit")
        if (
            min(
                self.flush_interval_ns,
                self.startup_timeout_ns,
                self.shutdown_timeout_ns,
            )
            <= 0
        ):
            raise ValueError("observation deadlines must be positive")
        if min(self.busy_timeout_ms, self.admission_timeout_ms) < 0:
            raise ValueError("observation busy timeout must be nonnegative")


class ObservationRecorder:
    """Record metadata in a single background writer with bounded ownership."""

    def __init__(
        self,
        *,
        options: RecorderOptions,
        diagnostics: DiagnosticSink,
        clock: Callable[[], int],
    ) -> None:
        self._options = options
        self._sink = diagnostics
        self._clock = clock
        self._condition = Condition()
        self._ready = Event()
        self._queue: deque[tuple[int, CompletedObservation]] = deque()
        self._outstanding = 0
        self._binding: StoreBinding | None = None
        self._disabled = False
        self._closing_at: int | None = None
        self._thread: Thread

    @classmethod
    def start(
        cls,
        path_factory: Callable[[], Path],
        state_factory: Callable[[int], ServerInstanceState],
        *,
        options: RecorderOptions,
        diagnostics: DiagnosticSink,
        clock: Callable[[], int] = monotonic_ns,
    ) -> Self:
        """Start a worker and publish a binding only within the startup deadline."""
        recorder = cls(options=options, diagnostics=diagnostics, clock=clock)
        deadline = clock() + options.startup_timeout_ns
        recorder._thread = Thread(
            target=recorder._run,
            args=(path_factory, state_factory, deadline),
            name="utility-observation-v3",
            daemon=True,
        )
        try:
            recorder._thread.start()
        except RuntimeError:
            recorder._disable()
            recorder.report_failure("startup_failed")
            return recorder
        if not recorder._ready.wait(recorder._seconds_until(deadline)):
            recorder._disable()
            recorder.report_failure("startup_timeout")
        return recorder

    @property
    def binding(self) -> StoreBinding | None:
        """Return the active binding while this recorder accepts submissions."""
        with self._condition:
            return (
                self._binding
                if not self._disabled and self._closing_at is None
                else None
            )

    def _seconds_until(self, deadline_ns: int) -> float:
        return max(0, deadline_ns - self._clock()) / _NS_PER_SECOND

    def report_failure(self, reason: str) -> None:
        """Emit a diagnostic without affecting execution."""
        with suppress(Exception):  # Diagnostics cannot affect tool calls.
            self._sink.failure(reason)

    def _disable(self) -> None:
        with self._condition:
            self._disabled = True
            self._outstanding -= len(self._queue)
            self._queue.clear()
            self._condition.notify_all()

    def try_submit(self, event: CompletedObservation) -> bool:
        """Bound queue lock acquisition separately from SQLite I/O."""
        metadata = (event.endpoint, event.tid or "", event.error_code or "")
        try:
            if (
                sum(map(len, metadata)) > _MAX_METADATA_BYTES
                or sum(len(field.encode()) for field in metadata) > _MAX_METADATA_BYTES
            ):
                self.report_failure("metadata_budget_exceeded")
                return False
        except UnicodeError:
            self.report_failure("metadata_invalid")
            return False
        if not self._condition.acquire(
            timeout=self._options.admission_timeout_ms / 1000
        ):
            self.report_failure("admission_busy")
            return False
        try:
            if self._disabled or self._closing_at is not None or self._binding is None:
                reason = "admission_unavailable"
            elif self._binding.server_instance_id != event.server_instance_id:
                reason = "admission_wrong_binding"
            elif self._outstanding >= self._options.event_limit:
                reason = "admission_full"
            else:
                self._queue.append((self._clock(), event))
                self._outstanding += 1
                self._condition.notify()
                return True
        finally:
            self._condition.release()
        self.report_failure(reason)
        return False

    def _next_batch(self) -> tuple[list[CompletedObservation], int | None]:
        with self._condition:
            while not self._disabled:
                deadline = self._closing_at
                if deadline is not None and (
                    not self._queue or self._clock() >= deadline
                ):
                    break
                if not self._queue:
                    self._condition.wait()
                    continue
                oldest = self._queue[0][0]
                wait = self._seconds_until(oldest + self._options.flush_interval_ns)
                if (
                    deadline is None
                    and len(self._queue) < self._options.batch_size
                    and wait
                ):
                    self._condition.wait(wait)
                    continue
                batch_size = min(len(self._queue), self._options.batch_size)
                return [self._queue.popleft()[1] for _ in range(batch_size)], deadline
            return [], self._closing_at

    def _write_batch(
        self,
        store: ObservationStore,
        binding: StoreBinding,
        batch: list[CompletedObservation],
        deadline: int | None,
    ) -> None:
        busy_timeout_ms = self._options.busy_timeout_ms
        if deadline is not None:
            busy_timeout_ms = min(
                busy_timeout_ms, int(self._seconds_until(deadline) * 1000)
            )
        with store.open_writer(binding, busy_timeout_ms=busy_timeout_ms) as connection:
            with self._condition:
                deadline = self._closing_at
            if deadline is not None and not self._seconds_until(deadline):
                self.report_failure("shutdown_pending")
                return
            store.write_batch(connection, binding, batch, deadline_ns=deadline)

    def _write(self, store: ObservationStore, binding: StoreBinding) -> None:
        while True:
            batch, deadline = self._next_batch()
            if not batch:
                break
            try:
                self._write_batch(store, binding, batch, deadline)
            except DatabaseIdentityChanged:
                self._disable()
                self.report_failure("database_replaced")
            except SQLiteError, OSError:
                self.report_failure("write_failed")
            finally:
                with self._condition:
                    self._outstanding -= len(batch)

        with self._condition:
            pending = bool(self._queue)
            disabled = self._disabled
        if pending:
            self._disable()
            self.report_failure("shutdown_pending")
        elif not disabled and deadline is not None and self._seconds_until(deadline):
            busy_timeout_ms = min(
                self._options.busy_timeout_ms,
                int(self._seconds_until(deadline) * 1000),
            )
            try:
                with store.open_writer(
                    binding, busy_timeout_ms=busy_timeout_ms
                ) as connection:
                    if self._seconds_until(deadline):
                        store.mark_stopped(connection, binding, time_ns() // 1000)
            except SQLiteError, OSError:
                self.report_failure("stop_time_failed")

    def _run(
        self,
        path_factory: Callable[[], Path],
        state_factory: Callable[[int], ServerInstanceState],
        deadline_ns: int,
    ) -> None:
        try:
            path = path_factory()
            state = state_factory(deadline_ns)
            if not self._seconds_until(deadline_ns):
                self._disable()
                self.report_failure("startup_timeout")
                return
            path.parent.mkdir(parents=True, exist_ok=True)
            store = ObservationStore(path, clock=self._clock)
            binding = store.register_start(state)
            with self._condition:
                if self._disabled or self._closing_at is not None:
                    return
                if not self._seconds_until(deadline_ns):
                    self._disabled = True
                else:
                    self._binding = binding
            if self.binding is None:
                self.report_failure("startup_timeout")
                return
        except Exception:  # noqa: BLE001 - startup/registration failure disables recording
            self._disable()
            self.report_failure("startup_failed")
            return
        finally:
            self._ready.set()
        try:
            self._write(store, binding)
        except Exception:  # noqa: BLE001 - isolate unexpected worker failures
            self.report_failure("writer_failed")
        finally:
            self._disable()

    def close(self) -> None:
        """Stop accepting events and wait no longer than the first close deadline."""
        with self._condition:
            first = self._closing_at is None
            if first:
                self._closing_at = self._clock() + self._options.shutdown_timeout_ns
                self._condition.notify_all()
            deadline = self._closing_at
        if self._thread.ident is None:
            return
        if deadline is not None:
            self._thread.join(self._seconds_until(deadline))
        if first and self._thread.is_alive():
            self.report_failure("shutdown_timeout")
