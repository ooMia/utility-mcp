# ruff: noqa: INP001
"""Durable append for trusted local POSIX lab-result stores.

Cooperating writers lock the same stable destination inode. The caller must
provide an existing local directory and retain the source archive until it
has a success receipt. Do not rotate, replace or unlink an active store.
This is not a distributed lock or a guarantee against hostile filesystem
replacement, uncooperative writers, or storage hardware failures.
"""

import errno
import fcntl
import hashlib
import json
import math
import os
import re
import stat
import time
from contextlib import ExitStack
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

_REQUIRED = {
    "schema_version",
    "run_id",
    "runner",
    "task",
    "mode",
    "started_at",
    "finished_at",
    "duration_ms",
    "source_sha",
    "harness_head",
    "config_hash",
    "status",
    "exit_code",
    "result",
}
_DEFAULT_LOCK_TIMEOUT = 5.0
_LOCK_POLL_SECONDS = 0.01


class RunStoreError(Exception):
    """No successful append receipt; retain recovery_path before retrying."""

    def __init__(
        self,
        code: str,
        recovery_path: Path,
        *,
        may_have_appended: bool = False,
    ) -> None:
        self.code = code
        self.recovery_path = recovery_path
        self.may_have_appended = may_have_appended
        super().__init__(f"{code}; preserve source: {recovery_path}")


class _LockTimeoutError(TimeoutError):
    """Cooperative lock could not be acquired within the requested interval."""


def _validate_json(value: object) -> None:
    if value is None or type(value) in (bool, int):
        return
    if isinstance(value, str):
        value.encode("utf-8")
        return
    if type(value) is float and math.isfinite(value):
        return
    if isinstance(value, list):
        for item in value:
            _validate_json(item)
        return
    if isinstance(value, dict):
        for key, item in value.items():
            if not isinstance(key, str):
                raise TypeError("Non-string JSON key")
            key.encode("utf-8")
            _validate_json(item)
        return
    raise ValueError("Invalid JSON value")


def _nonempty_text(value: object, field: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"Invalid {field}")
    return value


def _utc_timestamp(value: object, field: str) -> datetime:
    timestamp = datetime.fromisoformat(_nonempty_text(value, field))
    if timestamp.utcoffset() != timedelta(0):
        raise ValueError(f"Expected UTC {field}")
    return timestamp


def _validate_provenance(value: dict[str, Any], *, succeeded: bool) -> None:
    for field in ("source_sha", "harness_head", "config_hash"):
        digest = value[field]
        if digest is None and not succeeded:
            continue
        pattern = (
            r"[0-9a-f]{64}" if field == "config_hash" else r"[0-9a-f]{40}|[0-9a-f]{64}"
        )
        if not isinstance(digest, str) or re.fullmatch(pattern, digest) is None:
            raise ValueError(f"Invalid {field}")


def _validate_metadata(value: dict[str, Any]) -> None:
    _nonempty_text(value["runner"], "runner")
    _nonempty_text(value["task"], "task")
    mode = _nonempty_text(value["mode"], "mode")
    if mode not in {"formal", "smoke", "check"}:
        raise ValueError("Invalid run mode")
    status = _nonempty_text(value["status"], "status")
    exit_code = value["exit_code"]
    if type(exit_code) is not int or status not in {"succeeded", "failed"}:
        raise ValueError("Invalid process status")
    if (status == "succeeded") != (exit_code == 0):
        raise ValueError("Process status disagrees with exit code")
    duration = value["duration_ms"]
    if type(duration) is not int or duration < 0:
        raise ValueError("Invalid duration")
    started = _utc_timestamp(value["started_at"], "started_at")
    finished = _utc_timestamp(value["finished_at"], "finished_at")
    if finished < started:
        raise ValueError("Run timestamps are reversed")
    _validate_provenance(value, succeeded=status == "succeeded")


def _validate_record(value: object) -> str:
    if not isinstance(value, dict) or not value.keys() >= _REQUIRED:
        raise ValueError("Missing run envelope")
    version = value["schema_version"]
    run_id = value["run_id"]
    if (
        type(version) is not int
        or version != 1
        or not isinstance(run_id, str)
        or not run_id.strip()
        or not isinstance(value["result"], dict)
    ):
        raise ValueError("Invalid run envelope")
    _validate_metadata(value)
    _validate_json(value)
    return run_id


def _unique_object(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("Duplicate JSON key")
        result[key] = value
    return result


def _reject_constant(_value: str) -> None:
    raise ValueError("Nonstandard JSON constant")


def _scan(fd: int) -> tuple[set[str], int]:
    seen: set[str] = set()
    length = 0
    os.lseek(fd, 0, os.SEEK_SET)
    with os.fdopen(os.dup(fd), "rb") as stream:
        for raw in stream:
            if not raw.endswith(b"\n"):
                raise ValueError("Incomplete JSONL line")
            value = json.loads(
                raw.decode("utf-8"),
                object_pairs_hook=_unique_object,
                parse_constant=_reject_constant,
            )
            run_id = _validate_record(value)
            if run_id in seen:
                raise ValueError("Duplicate existing run ID")
            seen.add(run_id)
            length += len(raw)
    return seen, length


def _acquire(fd: int, timeout: float) -> None:
    deadline = time.monotonic() + timeout
    while True:
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as error:
            if error.errno not in {errno.EAGAIN, errno.EACCES}:
                raise
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise _LockTimeoutError from error
            time.sleep(min(remaining, _LOCK_POLL_SECONDS))
        else:
            return


def _verify_inode(fd: int, directory: int, name: str, size: int) -> None:
    actual = os.fstat(fd)
    observed = os.stat(name, dir_fd=directory, follow_symlinks=False)
    if (
        not stat.S_ISREG(actual.st_mode)
        or actual.st_nlink != 1
        or actual.st_size != size
        or (actual.st_dev, actual.st_ino) != (observed.st_dev, observed.st_ino)
    ):
        raise OSError(errno.EIO, "Destination identity or length changed")


def _write_all(fd: int, payload: bytes) -> None:
    remaining = memoryview(payload)
    while remaining:
        count = os.write(fd, remaining)
        if count <= 0 or count > len(remaining):
            raise OSError(errno.EIO, "Invalid write count")
        remaining = remaining[count:]


def append_run_record(
    path: Path,
    record: dict[str, object],
    *,
    recovery_path: Path,
    lock_timeout: float = _DEFAULT_LOCK_TIMEOUT,
) -> dict[str, object]:
    """Append one strict JSONL record and return a verified byte receipt.

    The existing log is validated under the lock before any append. An
    unterminated line or duplicate ID is never silently ignored or repaired.
    A write attempt followed by failure has uncertain persistence: preserve
    the source and inspect the store, rather than retrying automatically.
    """
    try:
        run_id = _validate_record(record)
        payload = (
            json.dumps(
                record,
                ensure_ascii=False,
                allow_nan=False,
                sort_keys=True,
                separators=(",", ":"),
            ).encode("utf-8")
            + b"\n"
        )
        if not math.isfinite(lock_timeout) or lock_timeout < 0:
            raise ValueError("Invalid lock timeout")  # noqa: TRY301
    except (TypeError, ValueError, RecursionError) as error:
        raise RunStoreError("invalid_record", recovery_path) from error

    attempted = False
    try:
        with ExitStack() as stack:
            directory = os.open(
                path.parent, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
            )
            stack.callback(os.close, directory)
            fd = os.open(
                path.name,
                os.O_RDWR | os.O_CREAT | os.O_APPEND | os.O_NOFOLLOW | os.O_NONBLOCK,
                0o600,
                dir_fd=directory,
            )
            stack.callback(os.close, fd)
            _acquire(fd, lock_timeout)
            original_size = os.fstat(fd).st_size
            _verify_inode(fd, directory, path.name, original_size)
            try:
                seen, offset = _scan(fd)
            except (ValueError, RecursionError) as error:
                raise RunStoreError("invalid_store", recovery_path) from error
            if run_id in seen:
                raise RunStoreError("duplicate_run_id", recovery_path)
            if offset != original_size:
                raise OSError(errno.EIO, "Store length changed during scan")  # noqa: TRY301
            _verify_inode(fd, directory, path.name, offset)
            attempted = True
            _write_all(fd, payload)
            os.fsync(fd)
            os.fsync(directory)
            _verify_inode(fd, directory, path.name, offset + len(payload))
            if os.pread(fd, len(payload), offset) != payload:
                raise OSError(errno.EIO, "Append readback mismatch")  # noqa: TRY301
    except _LockTimeoutError as error:
        raise RunStoreError("lock_timeout", recovery_path) from error
    except OSError as error:
        code = "write_uncertain" if attempted else "storage_error"
        raise RunStoreError(code, recovery_path, may_have_appended=attempted) from error
    return {
        "status": "appended",
        "run_id": run_id,
        "offset": offset,
        "bytes_written": len(payload),
        "sha256": hashlib.sha256(payload).hexdigest(),
    }
