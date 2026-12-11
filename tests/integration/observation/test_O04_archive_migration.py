import hashlib
import json
import sqlite3
import subprocess
import sys
from contextlib import closing
from pathlib import Path

import pytest
from integration.fixtures.observations import V1_DATABASE

from utility_mcp.observation.migration import (
    convert_archive,
    create_archive,
    verify_conversion,
)

pytestmark = pytest.mark.integration
LEGACY_V2 = 2
START = "2026-12-06T00:00:00.123456Z"
CALLS = (
    "00112233-4455-4677-8899-aabbccddeeff",
    "01112233-4455-4677-8899-aabbccddeeff",
    "02112233-4455-4677-8899-aabbccddeeff",
)


def _seed(connection: sqlite3.Connection, version: int) -> None:
    connection.executescript(V1_DATABASE)
    connection.execute("DELETE FROM responses")
    connection.execute("DELETE FROM calls")
    connection.executemany(
        "INSERT INTO calls VALUES (?, ?, NULL, 'exec-id', 'tool-id', 'exec_tool', 'a.alias', ?, 13)",
        [(CALLS[0], "A", START), (CALLS[1], "A", START), (CALLS[2], "B", START)],
    )
    connection.executemany(
        "INSERT INTO responses VALUES (?, ?, 42, 5, ?, NULL)",
        [(CALLS[0], START, "success"), (CALLS[1], START, "error")],
    )
    if version == LEGACY_V2:
        connection.executescript(
            """
            ALTER TABLE tool_names ADD COLUMN is_canonical BOOLEAN NOT NULL DEFAULT FALSE;
            ALTER TABLE tool_names ADD COLUMN bound_at TEXT;
            CREATE TABLE tool_renames (
                id TEXT PRIMARY KEY NOT NULL,
                tool_id TEXT NOT NULL REFERENCES tool_identities(id),
                old_name TEXT NOT NULL,
                new_name TEXT NOT NULL,
                renamed_at TEXT NOT NULL
            );
            INSERT INTO tool_renames VALUES ('one', 'tool-id', 'z.original', 'a.alias', '2026-12-06');
            PRAGMA user_version = 2;
            """,
        )
    connection.commit()


def _read(path: Path, sql: str) -> list[tuple]:
    with closing(sqlite3.connect(path)) as connection:
        return connection.execute(sql).fetchall()


@pytest.mark.parametrize("version", [1, 2])
def test_archive_includes_live_wal_and_deterministically_converts(
    tmp_path: Path, version: int
) -> None:
    origin, archive, staging, manifest = (
        tmp_path / name
        for name in ("origin.db", "archive.db", "stage.db", "manifest.json")
    )
    with closing(sqlite3.connect(origin)) as source:
        source.execute("PRAGMA journal_mode=WAL")
        source.execute("PRAGMA wal_autocheckpoint=0")
        _seed(source, version)
        assert origin.with_name("origin.db-wal").stat().st_size > 0
        report = create_archive(origin, archive)
        assert report.source_version == version
        assert _read(origin, "PRAGMA user_version") == [(version,)]
    assert _read(archive, "SELECT COUNT(*) FROM calls") == [(3,)]
    if version == LEGACY_V2:
        assert _read(archive, "SELECT new_name FROM tool_renames") == [("a.alias",)]
    report = convert_archive(archive, staging, manifest)
    assert (report.completed, report.incomplete, report.normalized_errors) == (2, 1, 1)
    assert verify_conversion(archive, staging, manifest) == report
    assert _read(staging, "PRAGMA foreign_key_check") == []
    assert _read(staging, "SELECT COUNT(*) FROM server_instances") == [(2,)]
    assert _read(
        staging,
        "SELECT endpoint, tid, started_at, error_code, request_capture_status FROM observations ORDER BY error_code",
    ) == [
        ("exec_tool", "a.alias", 1796515200123456, None, "legacy_unavailable"),
        (
            "exec_tool",
            "a.alias",
            1796515200123456,
            "tool_execution_failed",
            "legacy_unavailable",
        ),
    ]


@pytest.mark.parametrize("failure", ["uuid", "orphan", "unsupported"])
def test_invalid_legacy_archive_never_exposes_normal_outputs(
    tmp_path: Path, failure: str
) -> None:
    origin, archive, staging, manifest = (
        tmp_path / name
        for name in ("origin.db", "archive.db", "stage.db", "manifest.json")
    )
    with closing(sqlite3.connect(origin)) as source:
        _seed(source, 1)
        if failure == "uuid":
            source.execute(
                "UPDATE responses SET call_id='invalid' WHERE call_id=?", (CALLS[0],)
            )
            source.execute(
                "UPDATE calls SET call_id='invalid' WHERE call_id=?", (CALLS[0],)
            )
        if failure == "orphan":
            source.execute("DELETE FROM calls WHERE call_id=?", (CALLS[0],))
        if failure == "unsupported":
            source.execute("PRAGMA user_version=42")
        source.commit()
    before = hashlib.sha256(origin.read_bytes()).digest()
    create_archive(origin, archive)
    result = subprocess.run(  # noqa: S603
        [
            sys.executable,
            "-m",
            "utility_mcp.observation.migration",
            "convert",
            "--archive",
            str(archive),
            "--staging",
            str(staging),
            "--manifest",
            str(manifest),
        ],
        capture_output=True,
        check=False,
    )
    assert result.returncode != 0
    assert hashlib.sha256(origin.read_bytes()).digest() == before
    assert archive.is_file()
    assert not staging.exists()
    assert not manifest.exists()


def test_output_alias_is_rejected_before_archive_is_modified(tmp_path: Path) -> None:
    archive = tmp_path / "manifest.json.ids.jsonl"
    manifest = tmp_path / "manifest.json"
    archive.write_bytes(b"archive input")
    with pytest.raises(ValueError, match="output"):
        convert_archive(archive, tmp_path / "stage.db", manifest)
    assert archive.read_bytes() == b"archive input"


@pytest.mark.parametrize("artifact", ["archive", "staging"])
def test_offline_conversion_rejects_sqlite_sidecars(
    tmp_path: Path, artifact: str
) -> None:
    origin = tmp_path / "origin.db"
    archive = tmp_path / "archive.db"
    stage = tmp_path / "stage.db"
    manifest = tmp_path / "manifest.json"
    with closing(sqlite3.connect(origin)) as source:
        _seed(source, 1)
    create_archive(origin, archive)
    database = archive if artifact == "archive" else stage
    sidecar = database.with_name(database.name + "-wal")
    sidecar.write_bytes(b"sidecar owned by another process")
    with pytest.raises(ValueError, match="sidecar"):
        convert_archive(archive, stage, manifest)
    assert sidecar.read_bytes() == b"sidecar owned by another process"
    assert not stage.exists()
    assert not manifest.exists()


def test_duplicate_normalized_legacy_id_rejected_before_outputs(tmp_path: Path) -> None:
    source = tmp_path / "old.db"
    archive = tmp_path / "archive.db"
    stage = tmp_path / "stage.db"
    manifest = tmp_path / "manifest.json"
    compact = CALLS[0].replace("-", "")
    other_time = START.replace("123456", "124456")
    with closing(sqlite3.connect(source)) as legacy:
        _seed(legacy, 1)
        legacy.execute(
            "INSERT INTO calls VALUES (?, 'A', NULL, 'exec-id', 'tool-id', 'exec_tool', 'a.alias', ?, 13)",
            (compact, other_time),
        )
        legacy.execute(
            "INSERT INTO responses VALUES (?, ?, 42, 5, 'success', NULL)",
            (compact, other_time),
        )
        legacy.commit()
    create_archive(source, archive)
    with pytest.raises(ValueError, match="duplicate normalized"):
        convert_archive(archive, stage, manifest)
    assert not stage.exists()
    assert not manifest.exists()


@pytest.mark.parametrize("key", ["verified", "format_version", "conversion_rule"])
def test_verify_requires_explicit_manifest_completion_fields(
    tmp_path: Path, key: str
) -> None:
    source = tmp_path / "old.db"
    archive = tmp_path / "archive.db"
    stage = tmp_path / "stage.db"
    manifest = tmp_path / "manifest.json"
    with closing(sqlite3.connect(source)) as legacy:
        _seed(legacy, 1)
    create_archive(source, archive)
    convert_archive(archive, stage, manifest)
    data = json.loads(manifest.read_text())
    data.pop(key)
    manifest.write_text(json.dumps(data))
    with pytest.raises(ValueError, match="manifest"):
        verify_conversion(archive, stage, manifest)


def test_v2_label_cannot_make_an_unrecognized_layout_convertible(
    tmp_path: Path,
) -> None:
    source = tmp_path / "old.db"
    archive = tmp_path / "archive.db"
    stage = tmp_path / "stage.db"
    manifest = tmp_path / "manifest.json"
    with closing(sqlite3.connect(source)) as legacy:
        _seed(legacy, 1)
        legacy.executescript(
            "CREATE TABLE tool_renames(dummy); PRAGMA user_version = 2;"
        )
    create_archive(source, archive)
    with pytest.raises(ValueError, match="schema"):
        convert_archive(archive, stage, manifest)
    assert not stage.exists()
