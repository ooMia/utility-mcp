"""Connect the serving MCP process to the v3 completed-observation writer."""

import json
import sqlite3
from dataclasses import dataclass, field
from pathlib import Path
from tempfile import mkdtemp
from time import time_ns
from uuid import UUID, uuid7

from utility_mcp.measurement import (
    Measurement,
    MeasurementError,
    Revision,
    _migrate_v1_to_v2,
    payload_size,
)
from utility_mcp.observation import compatibility, migration
from utility_mcp.observation.diagnostics import StderrDiagnostics
from utility_mcp.observation.models import (
    CallContext,
    CaptureStatus,
    CompletedObservation,
    MetadataOnly,
    ServerInstanceState,
)
from utility_mcp.observation.recorder import ObservationRecorder, RecorderOptions
from utility_mcp.observation.store import _SCHEMA, _SCHEMA_VERSION, _validate_schema
from utility_mcp.registry import Object
from utility_mcp.sqlite_utils import apply_schema, get_user_version, table_exists

# The free-threaded consumer briefly owns the queue lock after each wakeup.
# Wait only for this handoff. Full queues still reject immediately.
_OPTIONS = RecorderOptions(admission_timeout_ms=5)


def _upgrade(db: sqlite3.Connection, path: Path, version: int) -> None:
    """Keep a private recovery copy before changing a legacy DB under BEGIN IMMEDIATE."""
    directory = Path(mkdtemp(prefix=f"{path.name}.v{version}-", dir=path.parent))
    archive = directory / "archive.sqlite"
    stage = directory / "converted.sqlite"
    manifest = directory / "conversion.json"
    migration.create_archive(path, archive)
    migration.convert_archive(archive, stage, manifest)
    report = migration.verify_conversion(archive, stage, manifest)
    if report.source_version != version:
        raise MeasurementError("Legacy archive version changed")
    if version == 1:
        _migrate_v1_to_v2(db)
    if table_exists(db, "catalog_calls"):
        db.execute("ALTER TABLE catalog_calls RENAME TO legacy_catalog_calls")
    db.execute("ALTER TABLE responses RENAME TO legacy_responses")
    db.execute("ALTER TABLE calls RENAME TO legacy_calls")
    apply_schema(db, _SCHEMA.values(), version=_SCHEMA_VERSION)
    db.execute("ATTACH DATABASE ? AS converted", (str(stage),))
    db.execute("INSERT INTO server_instances SELECT * FROM converted.server_instances")
    db.execute("INSERT INTO observations SELECT * FROM converted.observations")
    if db.execute("SELECT count(*) FROM observations").fetchone() != (
        report.completed,
    ):
        raise MeasurementError("Incomplete observation import")


@dataclass(frozen=True, slots=True)
class _Admission:
    endpoint: str
    tid: str | None
    started_at: int
    size: int | None
    revision: Revision | None


@dataclass
class LiveMeasurement(Measurement):
    """Support the existing MCP history API over atomic v3 observations."""

    _pending: dict[str, _Admission] = field(
        default_factory=dict, init=False, repr=False
    )
    _recorder: ObservationRecorder | None = field(default=None, init=False, repr=False)
    _diagnostics: StderrDiagnostics | None = field(default=None, init=False, repr=False)

    def _prepare_schema(self, connection: sqlite3.Connection) -> None:
        version = get_user_version(connection)
        if version in (1, 2):
            _upgrade(connection, self.path, version)
        else:
            _validate_schema(connection, initialize=True)
            if table_exists(connection, "call_context"):
                return
            for sql in compatibility.IDENTITIES:
                connection.execute(sql)
        connection.execute(compatibility.CONTEXT)
        compatibility.install_views(
            connection, revisions=self.instance_mode == "development"
        )
        _validate_schema(connection, initialize=False)
        if connection.execute("PRAGMA foreign_key_check").fetchone():
            raise MeasurementError("Observation foreign key mismatch")

    def enable_revisions(self) -> None:
        """Require a development DB for per-call revision metadata."""
        if self.instance_mode != "development":
            raise ValueError("Catalog revisions require development mode")

    def _start(self) -> ObservationRecorder:
        self._diagnostics = StderrDiagnostics()
        state = ServerInstanceState(
            time_ns() // 1000,
            None,
            json.dumps({"schema_version": 1, "mode": self.instance_mode}),
        )
        return ObservationRecorder.start(
            lambda: self.path,
            lambda _: state,
            options=_OPTIONS,
            diagnostics=self._diagnostics,
        )

    def record_call(
        self,
        tool: str,
        arguments: Object,
        *,
        tid: str | None = None,
        revision: Revision | None = None,
    ) -> str | None:
        """Retain bounded metadata only until the matching response arrives."""
        size = payload_size(arguments)
        with self._lock:
            if self._closed:
                return None
            if self._recorder is None:
                self._recorder = self._start()
            if self._recorder.binding is None:
                return None
            if len(self._pending) >= _OPTIONS.event_limit:
                self._recorder.report_failure("admission_full")
                return None
            key = uuid7().hex
            self._pending[key] = _Admission(
                tool, tid, time_ns() // 1000, size, revision
            )
            return key

    def record_response(
        self,
        call_id: str,
        content: Object | None,
        duration_ns: int,
        *,
        error: bool,
        error_code: str | None = None,
    ) -> None:
        """Submit the final outcome and the generation captured on entry together."""
        size = payload_size(content)
        with self._lock:
            request = self._pending.pop(call_id, None)
            recorder = self._recorder
            if recorder is None or request is None:
                return
            binding = recorder.binding
            if binding is None:
                return
            revision = request.revision
            event = CompletedObservation(
                UUID(call_id),
                binding.server_instance_id,
                request.endpoint,
                request.tid,
                request.started_at,
                duration_ns,
                request.size,
                size,
                (error_code or "tool_execution_failed") if error else None,
                MetadataOnly(CaptureStatus.NOT_ALLOWED),
                CallContext(
                    self.session_id,
                    self.run_id,
                    revision is None or revision.target_known,
                    revision.generation if revision else None,
                    revision.digest if revision else None,
                ),
            )
            recorder.try_submit(event)

    def close(self) -> None:
        """Drain the v3 queue and stop accepting calls."""
        with self._lock:
            self._closed = True
            self._pending.clear()
            recorder = self._recorder
        if recorder is not None:
            recorder.close()
        if self._diagnostics is not None:
            self._diagnostics.close()
