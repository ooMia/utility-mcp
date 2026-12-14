"""Archive, convert, and verify legacy observations using offline paths."""

import argparse
import json
import os
import sqlite3
import sys
from collections.abc import Generator
from contextlib import closing
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from hashlib import file_digest, sha256
from pathlib import Path
from tempfile import TemporaryDirectory
from time import monotonic
from typing import TextIO
from uuid import UUID

from utility_mcp.observation.models import CaptureStatus
from utility_mcp.observation.store import _validate_schema
from utility_mcp.sqlite_utils import BEGIN_IMMEDIATE_SQL, WalMode, configured_connection

_FORMAT_VERSION = 1
_RULE = "legacy-observation/v1"
_SOURCE_VERSIONS = (1, 2)
_LEGACY_UUID_VERSION = 4
_SESSION_MAP_FIELDS = 3
_EPOCH = datetime(1970, 1, 1, tzinfo=UTC)
_ARCHIVE_TIMEOUT = 5.0
_LEGACY_STATE = '{"origin":"legacy_archive","unknown":["started_at","stopped_at","git_revision","effective_config"]}'
_INSERT_OBSERVATION = """
    INSERT INTO observations (
        id, server_instance_id, endpoint, tid, started_at, duration_ns, request_bytes,
        response_bytes, error_code, request_capture_status, request_payload_id
    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
"""
_READ_OBSERVATION = """
    SELECT id, server_instance_id, endpoint, tid, started_at, duration_ns, request_bytes,
           response_bytes, error_code, request_capture_status, request_payload_id
    FROM observations WHERE id=?
"""
_COMPLETED = """
    SELECT c.call_id, c.session_id, c.tool, c.tid, c.started_at, r.duration_ns,
           c.request_bytes, r.response_bytes, r.outcome, r.error_code
    FROM calls c JOIN responses r ON r.call_id=c.call_id
    ORDER BY c.call_id
"""


@dataclass(frozen=True, slots=True)
class ArchiveReport:
    """Identify a readable archive and the legacy schema marker it captured."""

    source_version: int
    archive_sha256: str


@dataclass(frozen=True, slots=True)
class MigrationReport:
    """Record source identity, completion counts, and mapping provenance."""

    source_version: int
    archive_sha256: str
    mapping_sha256: str
    completed: int
    incomplete: int
    normalized_errors: int
    sessions: int
    format_version: int = _FORMAT_VERSION
    conversion_rule: str = _RULE
    verified: bool = True


def _digest(path: Path) -> str:
    with path.open("rb") as stream:
        return file_digest(stream, "sha256").hexdigest()


def _reject_sidecars(path: Path) -> None:
    for suffix in ("-wal", "-shm", "-journal"):
        sidecar = path.with_name(path.name + suffix)
        if sidecar.exists() or sidecar.is_symlink():
            raise ValueError("unexpected SQLite sidecar on an offline database path")


def _offline_digest(path: Path) -> str:
    _reject_sidecars(path)
    digest = _digest(path)
    _reject_sidecars(path)
    return digest


def _reader(path: Path, *, offline: bool = False) -> sqlite3.Connection:
    if offline:
        _reject_sidecars(path)
    options = "?mode=ro&immutable=1" if offline else "?mode=ro"
    return sqlite3.connect(
        path.absolute().as_uri() + options,
        uri=True,
        isolation_level=None,
        timeout=_ARCHIVE_TIMEOUT,
    )


def _mapping_path(manifest: Path) -> Path:
    return manifest.with_name(manifest.name + ".ids.jsonl")


def _check_outputs(source: Path, *outputs: Path) -> None:
    resolved = {source.resolve()}
    for path in outputs:
        key = path.resolve()
        if key in resolved or path.exists() or path.is_symlink():
            raise ValueError("migration output exists or aliases another path")
        resolved.add(key)


def _integrity(connection: sqlite3.Connection) -> None:
    if connection.execute("PRAGMA quick_check").fetchall() != [("ok",)]:
        raise ValueError("SQLite integrity verification failed")


def create_archive(source: Path, archive: Path) -> ArchiveReport:
    """Capture a consistent read-only snapshot including committed WAL entries."""
    _check_outputs(source, archive)
    _reject_sidecars(archive)
    deadline = monotonic() + _ARCHIVE_TIMEOUT

    def progress(_status: int, _remaining: int, _total: int) -> None:
        if monotonic() >= deadline:
            raise TimeoutError("legacy archive deadline elapsed")

    with TemporaryDirectory(prefix=".observations-", dir=archive.parent) as temp:
        staged = Path(temp) / "archive.sqlite"
        with closing(_reader(source)) as old, closing(sqlite3.connect(staged)) as copy:
            old.backup(copy, pages=128, progress=progress, sleep=0.01)
            copy.execute("PRAGMA journal_mode=DELETE")
            _integrity(copy)
            version = copy.execute("PRAGMA user_version").fetchone()[0]
        digest = _offline_digest(staged)
        _reject_sidecars(archive)
        os.link(staged, archive)
    return ArchiveReport(version, digest)


def _start_us(started_at: str) -> int:
    parsed = datetime.fromisoformat(started_at)
    if parsed.tzinfo is None:
        raise ValueError("legacy start time requires a timezone")
    delta = parsed.astimezone(UTC) - _EPOCH
    micros = (delta.days * 86400 + delta.seconds) * 1_000_000 + delta.microseconds
    if not 0 <= micros // 1000 < 1 << 48:
        raise ValueError("legacy start time is outside the UUIDv7 epoch")
    return micros


def _parse_legacy_id(old_id: str) -> UUID:
    if not isinstance(old_id, str):
        raise TypeError("legacy call id is not text")
    legacy = UUID(old_id)
    if legacy.version != _LEGACY_UUID_VERSION or old_id.lower() not in (
        legacy.hex,
        str(legacy),
    ):
        raise ValueError("legacy call id is not an accepted UUIDv4 spelling")
    return legacy


def legacy_uuid_v7(old_id: str, started_at: str) -> UUID:
    """Derive the project-defined version-7 ID from a legacy v4 and start time."""
    legacy = _parse_legacy_id(old_id)
    payload = (
        int.from_bytes(
            sha256(b"utility-mcp/legacy-observation/v1\0" + legacy.bytes).digest(),
            "big",
        )
        >> 182
    )
    high, low = divmod(payload, 1 << 62)
    return UUID(
        int=(_start_us(started_at) // 1000 << 80)
        | (7 << 76)
        | (high << 64)
        | (2 << 62)
        | low
    )


def _check_legacy_layout(connection: sqlite3.Connection, version: int) -> None:
    columns = {
        "tool_identities": "id",
        "tool_names": "name tool_id",
        "calls": "call_id session_id run_id tool_id target_id tool tid started_at request_bytes",
        "responses": "call_id finished_at duration_ns response_bytes outcome error_code",
    }
    foreign_keys = {
        "tool_identities": set(),
        "tool_names": {("tool_id", "tool_identities", "id")},
        "calls": {
            ("tool_id", "tool_identities", "id"),
            ("target_id", "tool_identities", "id"),
        },
        "responses": {("call_id", "calls", "call_id")},
    }
    if version == _SOURCE_VERSIONS[-1]:
        columns["tool_names"] += " is_canonical bound_at"
        columns["tool_renames"] = "id tool_id old_name new_name renamed_at"
        foreign_keys["tool_renames"] = {("tool_id", "tool_identities", "id")}
    types = {
        "request_bytes": "INTEGER",
        "response_bytes": "INTEGER",
        "duration_ns": "INTEGER",
        "is_canonical": "BOOLEAN",
    }
    for name, fields in columns.items():
        expected = [
            (column, types.get(column, "TEXT"), int(index == 0))
            for index, column in enumerate(fields.split())
        ]
        actual = connection.execute(
            "SELECT name, type, pk FROM pragma_table_info(?)", (name,)
        ).fetchall()
        declared_keys = set(
            connection.execute(
                'SELECT "from", "table", "to" FROM pragma_foreign_key_list(?)',
                (name,),
            )
        )
        if actual != expected or declared_keys != foreign_keys[name]:
            raise ValueError("unsupported legacy observation schema layout")


def _check_normalized_ids(
    source: sqlite3.Connection, target: sqlite3.Connection
) -> None:
    target.execute("CREATE TEMP TABLE legacy_v4_ids(id BLOB PRIMARY KEY)")
    for (call_id,) in source.execute("SELECT call_id FROM calls"):
        try:
            call_id_bytes = _parse_legacy_id(call_id).bytes
        except ValueError, TypeError:
            # Incomplete calls are retained in the archive even if individually
            # invalid. _converted validates the IDs of all completed calls.
            continue
        try:
            target.execute(
                "INSERT INTO temp.legacy_v4_ids VALUES (?)", (call_id_bytes,)
            )
        except sqlite3.IntegrityError as exc:
            raise ValueError("duplicate normalized legacy call id") from exc


def _legacy_version(connection: sqlite3.Connection) -> int:
    version = connection.execute("PRAGMA user_version").fetchone()[0]
    tables = {
        row[0]
        for row in connection.execute(
            "SELECT name FROM sqlite_schema WHERE type = 'table'"
        )
    }
    required = {"calls", "responses", "tool_names", "tool_identities"}
    if version == _SOURCE_VERSIONS[-1]:
        required.add("tool_renames")
    if version not in _SOURCE_VERSIONS or not required <= tables:
        raise ValueError("unsupported legacy observation schema")
    _check_legacy_layout(connection, version)
    _integrity(connection)
    if (
        connection.execute("PRAGMA foreign_key_check").fetchone()
        or connection.execute(
            "SELECT 1 FROM responses r LEFT JOIN calls c ON c.call_id=r.call_id "
            "WHERE c.call_id IS NULL LIMIT 1",
        ).fetchone()
    ):
        raise ValueError("legacy observation archive contains orphan references")
    return version


def _write_mapping(stream: TextIO, row: list[str | int]) -> None:
    stream.write(json.dumps(row, separators=(",", ":")) + "\n")


def _converted(
    connection: sqlite3.Connection, source: sqlite3.Connection
) -> Generator[tuple[str, tuple, bool]]:
    for (
        call,
        session,
        endpoint,
        tid,
        started,
        duration,
        request,
        response,
        outcome,
        code,
    ) in source.execute(_COMPLETED):
        if outcome not in ("success", "error") or (outcome == "success" and code):
            raise ValueError("legacy observation outcome conflicts with its error code")
        normalized = outcome == "error" and not code
        final_code = None if outcome == "success" else (code or "tool_execution_failed")
        server = connection.execute(
            "SELECT id FROM temp.legacy_sessions WHERE session=?",
            (session,),
        ).fetchone()
        if server is None:
            raise ValueError("legacy session mapping is incomplete")
        yield (
            call,
            (
                legacy_uuid_v7(call, started).bytes,
                server[0],
                endpoint,
                tid,
                _start_us(started),
                duration,
                request,
                response,
                final_code,
                CaptureStatus.LEGACY_UNAVAILABLE,
                None,
            ),
            normalized,
        )


def _map_sessions(
    connection: sqlite3.Connection,
    source: sqlite3.Connection,
    mapping: TextIO,
    *,
    verify: bool,
) -> int:
    connection.execute(
        "CREATE TEMP TABLE legacy_sessions(session TEXT PRIMARY KEY, id INTEGER UNIQUE)"
    )
    count = 0
    for (session,) in source.execute(
        "SELECT DISTINCT session_id FROM calls ORDER BY session_id"
    ):
        if verify:
            record = json.loads(mapping.readline())
            if len(record) != _SESSION_MAP_FIELDS or record[:2] != ["session", session]:
                raise ValueError("legacy session mapping differs")
            server = record[2]
            row = connection.execute(
                "SELECT started_at, stopped_at, git_revision, state FROM server_instances WHERE id=?",
                (server,),
            ).fetchone()
            if row != (None, None, None, _LEGACY_STATE):
                raise ValueError("converted legacy server state differs")
        else:
            server = connection.execute(
                "INSERT INTO server_instances(state) VALUES (?) RETURNING id",
                (_LEGACY_STATE,),
            ).fetchone()[0]
            _write_mapping(mapping, ["session", session, server])
        connection.execute(
            "INSERT INTO temp.legacy_sessions VALUES (?, ?)", (session, server)
        )
        count += 1
    return count


def _transfer(
    source: sqlite3.Connection,
    target: sqlite3.Connection,
    mapping: TextIO,
    *,
    verify: bool,
) -> tuple[int, int, int, int]:
    _check_normalized_ids(source, target)
    sessions = _map_sessions(target, source, mapping, verify=verify)
    completed = normalized = 0
    for old_id, row, was_normalized in _converted(target, source):
        record: list[str | int] = ["call", old_id, UUID(bytes=row[0]).hex]
        if verify:
            if json.loads(mapping.readline()) != record:
                raise ValueError("legacy invocation id mapping differs")
            actual = target.execute(
                _READ_OBSERVATION,
                (row[0],),
            ).fetchone()
            if actual != row:
                raise ValueError("converted observation differs")
        else:
            target.execute(
                _INSERT_OBSERVATION,
                row,
            )
            _write_mapping(mapping, record)
        completed += 1
        normalized += was_normalized
    incomplete = source.execute("SELECT COUNT(*) FROM calls").fetchone()[0] - completed
    if verify and (
        mapping.readline()
        or target.execute("SELECT COUNT(*) FROM observations").fetchone()
        != (completed,)
        or target.execute("SELECT COUNT(*) FROM server_instances").fetchone()
        != (sessions,)
        or target.execute("SELECT COUNT(*) FROM request_payloads").fetchone() != (0,)
        or target.execute("PRAGMA foreign_key_check").fetchone()
    ):
        raise ValueError("converted counts, references, or map length differ")
    return completed, incomplete, normalized, sessions


def _verify(
    archive: Path, stage: Path, mapping: Path, archive_digest: str
) -> MigrationReport:
    stage_digest = _offline_digest(stage)
    with (
        closing(_reader(archive, offline=True)) as source,
        closing(_reader(stage, offline=True)) as target,
        mapping.open(encoding="utf-8") as ids,
    ):
        version = _legacy_version(source)
        _validate_schema(target, initialize=False)
        _integrity(target)
        counts = _transfer(source, target, ids, verify=True)
    if (
        _offline_digest(archive) != archive_digest
        or _offline_digest(stage) != stage_digest
    ):
        raise ValueError("legacy observation archive or staging database changed")
    return MigrationReport(version, archive_digest, _digest(mapping), *counts)


def convert_archive(archive: Path, staging: Path, manifest: Path) -> MigrationReport:
    """Convert a stable archive into verified, absent-only offline outputs."""
    mapping = _mapping_path(manifest)
    _check_outputs(archive, staging, manifest, mapping)
    _reject_sidecars(staging)
    archive_digest = _offline_digest(archive)
    with (
        TemporaryDirectory(prefix=".observations-", dir=staging.parent) as db_dir,
        TemporaryDirectory(
            prefix=".observations-", dir=manifest.parent
        ) as manifest_dir,
    ):
        stage = Path(db_dir) / "stage.sqlite"
        ids = Path(manifest_dir) / "ids.jsonl"
        summary = Path(manifest_dir) / "manifest.json"
        with (
            closing(_reader(archive, offline=True)) as source,
            configured_connection(
                stage, wal=WalMode.PRESERVE, foreign_keys=True
            ) as target,
            ids.open("x", encoding="utf-8") as stream,
            target,
        ):
            _legacy_version(source)
            target.execute(BEGIN_IMMEDIATE_SQL)
            _validate_schema(target, initialize=True)
            _transfer(source, target, stream, verify=False)
        report = _verify(archive, stage, ids, archive_digest)
        summary.write_text(
            json.dumps(asdict(report), indent=2) + "\n", encoding="utf-8"
        )
        _reject_sidecars(staging)
        os.link(stage, staging)
        os.link(ids, mapping)
        os.link(summary, manifest)
    return report


def verify_conversion(archive: Path, staging: Path, manifest: Path) -> MigrationReport:
    """Read and independently reconcile the archive, stage and manifest."""
    with manifest.open(encoding="utf-8") as file:
        record = json.load(file)
    schema = MigrationReport.__annotations__
    if (
        not isinstance(record, dict)
        or record.keys() != schema.keys()
        or any(type(record[key]) is not kind for key, kind in schema.items())
    ):
        raise ValueError("observation conversion manifest is incomplete or malformed")
    expected = MigrationReport(**record)
    if (
        not expected.verified
        or expected.format_version != _FORMAT_VERSION
        or expected.conversion_rule != _RULE
    ):
        raise ValueError("unsupported or incomplete observation conversion manifest")
    report = _verify(archive, staging, _mapping_path(manifest), expected.archive_sha256)
    if report != expected:
        raise ValueError("conversion manifest differs from verified data")
    return report


def main() -> int:
    """Run one offline archive, convert or verify command."""
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    archive_parser = commands.add_parser("archive")
    archive_parser.add_argument("--source", type=Path, required=True)
    archive_parser.add_argument("--archive", type=Path, required=True)
    for command in ("convert", "verify"):
        action = commands.add_parser(command)
        action.add_argument("--archive", type=Path, required=True)
        action.add_argument("--staging", type=Path, required=True)
        action.add_argument("--manifest", type=Path, required=True)
    args = parser.parse_args()
    try:
        if args.command == "archive":
            report = create_archive(args.source, args.archive)
        else:
            operation = (
                convert_archive if args.command == "convert" else verify_conversion
            )
            report = operation(args.archive, args.staging, args.manifest)
    except (ValueError, TypeError) as exc:
        sys.stderr.write(str(exc) + "\n")
        return 2
    except (sqlite3.Error, OSError) as exc:
        sys.stderr.write(str(exc) + "\n")
        return 1
    sys.stdout.write(json.dumps(asdict(report), sort_keys=True) + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
