import sqlite3
from contextlib import closing
from dataclasses import replace
from pathlib import Path
from uuid import UUID

import pytest

from utility_mcp.observation.models import (
    CaptureStatus,
    CompletedObservation,
    MetadataOnly,
    ServerInstanceState,
)
from utility_mcp.observation.store import ObservationStore

pytestmark = pytest.mark.integration

ID_A = UUID("01936fc7-ea00-7000-8000-000000000001")
ID_B = UUID("01936fc7-ea00-7000-8000-000000000002")
ID_C = UUID("01936fc7-ea00-7000-8000-000000000003")
STARTED_AT = 1796515200123456
START = ServerInstanceState(STARTED_AT, None, '{"schema_version":1}')
BUSY_MS = 50


def _event(server_id: int, invocation: UUID) -> CompletedObservation:
    return CompletedObservation(
        invocation,
        server_id,
        "read_local",
        "fixture.read",
        1796515200123456,
        25,
        10,
        12,
        None,
        MetadataOnly(CaptureStatus.NOT_ALLOWED),
    )


def _observed_ids(path: Path) -> list[bytes]:
    with closing(sqlite3.connect(path)) as reader:
        assert reader.execute("PRAGMA foreign_key_check").fetchall() == []
        return [
            row[0] for row in reader.execute("SELECT id FROM observations ORDER BY id")
        ]


def test_failed_batch_rolls_back_and_allows_next_batch(tmp_path: Path) -> None:
    path = tmp_path / "v3.sqlite"
    store = ObservationStore(path)
    binding = store.register_start(START)
    other = store.register_start(START)
    with store.open_writer(binding, busy_timeout_ms=BUSY_MS) as writer:
        assert writer.execute("PRAGMA journal_mode").fetchone() == ("wal",)
        assert writer.execute("PRAGMA synchronous").fetchone() == (1,)
        assert writer.execute("PRAGMA foreign_keys").fetchone() == (1,)
        a = _event(binding.server_instance_id, ID_A)
        b = _event(binding.server_instance_id, ID_B)
        c = _event(binding.server_instance_id, ID_C)
        store.write_batch(writer, binding, [a])
        with pytest.raises(sqlite3.IntegrityError):
            store.write_batch(writer, binding, [b, replace(a, duration_ns=55)])
        assert _observed_ids(path) == [ID_A.bytes]
        with pytest.raises(sqlite3.IntegrityError):
            store.write_batch(
                writer,
                binding,
                [b, replace(c, server_instance_id=other.server_instance_id)],
            )
        assert _observed_ids(path) == [ID_A.bytes]
        store.write_batch(writer, binding, [c])
        store.mark_stopped(writer, binding, STARTED_AT + 1)
        store.mark_stopped(writer, binding, STARTED_AT + 2)
        assert writer.execute(
            "SELECT started_at, stopped_at FROM server_instances WHERE id=?",
            (binding.server_instance_id,),
        ).fetchone() == (START.started_at_us, STARTED_AT + 1)
    assert _observed_ids(path) == [ID_A.bytes, ID_C.bytes]


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("duration_ns", -1),
        ("request_bytes", -1),
        ("response_bytes", -1),
        ("error_code", ""),
    ],
)
def test_invalid_completed_metadata_is_rejected(
    tmp_path: Path, field: str, value: int | str
) -> None:
    path = tmp_path / "v3.sqlite"
    store = ObservationStore(path)
    binding = store.register_start(START)
    with (
        store.open_writer(binding, busy_timeout_ms=BUSY_MS) as writer,
        pytest.raises(sqlite3.IntegrityError),
    ):
        store.write_batch(
            writer,
            binding,
            [replace(_event(binding.server_instance_id, ID_A), **{field: value})],
        )
    assert _observed_ids(path) == []


def test_database_replacement_with_same_server_id_rejects_old_binding(
    tmp_path: Path,
) -> None:
    path = tmp_path / "v3.sqlite"
    replacement = tmp_path / "replacement.sqlite"
    store = ObservationStore(path)
    binding = store.register_start(START)
    new_binding = ObservationStore(replacement).register_start(START)
    assert binding.server_instance_id == new_binding.server_instance_id
    replacement.replace(path)
    with (
        pytest.raises(sqlite3.OperationalError, match="identity"),
        store.open_writer(binding, busy_timeout_ms=BUSY_MS),
    ):
        pytest.fail("the old binding must reject the new database")
    assert _observed_ids(path) == []


def test_unknown_unversioned_database_is_left_intact(tmp_path: Path) -> None:
    path = tmp_path / "legacy.sqlite"
    with closing(sqlite3.connect(path)) as legacy:
        legacy.execute("CREATE TABLE different(id INTEGER)")
        legacy.execute("INSERT INTO different VALUES (1)")
        legacy.commit()
    before = path.read_bytes()
    with pytest.raises(sqlite3.OperationalError, match="schema"):
        ObservationStore(path).register_start(START)
    assert path.read_bytes() == before
    assert not path.with_name("legacy.sqlite-wal").exists()


def test_v3_schema_rejects_invalid_state_payload_and_uuid(tmp_path: Path) -> None:
    path = tmp_path / "v3.sqlite"
    store = ObservationStore(path)
    binding = store.register_start(START)
    with store.open_writer(binding, busy_timeout_ms=BUSY_MS) as writer:
        for invalid in ("[]", "{", "null"):
            with pytest.raises(sqlite3.IntegrityError):
                writer.execute(
                    "INSERT INTO server_instances(state) VALUES (?)", (invalid,)
                )
        digest = b"d" * 32
        for codec, data in ((None, b"x"), (0, None), (1, b"x" * 4097)):
            with pytest.raises(sqlite3.IntegrityError):
                writer.execute(
                    "INSERT INTO request_payloads VALUES (?, ?, ?)",
                    (digest, codec, data),
                )
        writer.execute(
            "INSERT INTO request_payloads VALUES (?, 0, ?)", (digest, b"x" * 4096)
        )
        with pytest.raises(sqlite3.IntegrityError):
            store.write_batch(
                writer,
                binding,
                [
                    _event(
                        binding.server_instance_id,
                        UUID("01936fc7-ea00-4000-8000-000000000001"),
                    )
                ],
            )
    assert _observed_ids(path) == []
