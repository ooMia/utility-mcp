"""Guarded workspace byte-range operations."""

import io
import os
import stat
from difflib import unified_diff
from hashlib import sha256
from pathlib import Path
from tempfile import NamedTemporaryFile
from threading import RLock
from uuid import uuid4

from utility_mcp.registry import Object

MAX_FILE_BYTES = 8 * 1024 * 1024


class RWError(Exception):
    """An independent read/write operation was rejected."""


class Workspace:
    """Constrain existing UTF-8 files and atomically apply observed byte ranges.

    Locks serialize this instance only. The last version check and rename are not
    an OS compare-and-swap against external writers; the root must be trusted.
    """

    def __init__(self, root: Path) -> None:
        self.root = root.resolve(strict=True)
        if not self.root.is_dir():
            raise RWError("invalid_root")
        self.lock = RLock()

    def path(self, path: str) -> Path:
        """Resolve a regular, non-symlink file beneath the workspace."""
        relative = Path(path)
        if (
            not relative.parts
            or relative.is_absolute()
            or any(
                part in ("..", ".git", ".venv", ".aws", ".codex", ".agents")
                or part.startswith(".env")
                for part in relative.parts
            )
        ):
            raise RWError("invalid_path")
        target = self.root / relative
        if target.resolve() != target or not target.is_file():
            raise RWError("invalid_path")
        if target.stat().st_size > MAX_FILE_BYTES:
            raise RWError("file_too_large")
        return target

    def read(self, path: str) -> tuple[bytes, str]:
        """Read original bytes with a whole-file digest."""
        data = self.path(path).read_bytes()
        data.decode("utf-8")
        if b"\0" in data:
            raise RWError("binary_file")
        return data, sha256(data).hexdigest()

    def apply(  # noqa: C901, PLR0912 - guarded transaction
        self, path: str, version: str, edits: list[tuple[int, int, bytes]]
    ) -> Object:
        """Reject stale/overlapping edits, replace atomically, and verify read-back."""
        with self.lock:
            original, current = self.read(path)
            if current != version:
                raise RWError("stale_observation")
            ordered = sorted(edits)
            last = -1
            for start, end, replacement in ordered:
                if not 0 <= start <= end <= len(original):
                    raise RWError("invalid_range")
                if start < last or (start == end == last):
                    raise RWError("overlap")
                original[:start].decode("utf-8")
                original[:end].decode("utf-8")
                replacement.decode("utf-8")
                last = end
            if not ordered:
                raise RWError("empty_candidate")
            updated = original
            for start, end, replacement in reversed(ordered):
                updated = updated[:start] + replacement + updated[end:]
            if len(updated) > MAX_FILE_BYTES:
                raise RWError("file_too_large")
            if b"\0" in updated:
                raise RWError("binary_file")
            if Path(path).suffix == ".py":
                compile(updated, path, "exec", dont_inherit=True)
            target = self.path(path)
            temporary = None
            try:
                if updated != original:
                    with NamedTemporaryFile(dir=target.parent, delete=False) as handle:
                        temporary = Path(handle.name)
                        handle.write(updated)
                        handle.flush()
                        os.fsync(handle.fileno())
                    temporary.chmod(stat.S_IMODE(target.stat().st_mode))
                    if self.read(path)[1] != version:
                        raise RWError("stale_observation")
                    temporary.replace(self.path(path))
                    temporary = None
                try:
                    actual, after = self.read(path)
                except OSError, UnicodeError, RWError:
                    if updated == original:
                        raise
                    actual, after = None, None
            finally:
                if temporary is not None:
                    temporary.unlink(missing_ok=True)
            return {
                "receipt_id": uuid4().hex,
                "path": path,
                "version_before": version,
                "version_after": after,
                "changed": updated != original,
                "verified": actual == updated,
                "outcome": "applied" if actual == updated else "applied_unverified",
                "source": actual.decode("utf-8") if actual is not None else None,
                "diff": "".join(
                    unified_diff(
                        original.decode("utf-8").splitlines(keepends=True),
                        updated.decode("utf-8").splitlines(keepends=True),
                        fromfile=f"a/{path}",
                        tofile=f"b/{path}",
                    )
                ),
                "edit_count": len(ordered),
            }


def line_offsets(data: bytes, start: int, end: int) -> tuple[int, int]:
    """Map one-based inclusive physical lines to a half-open UTF-8 byte range."""
    lines = io.StringIO(data.decode("utf-8"), newline="").readlines()
    if not 1 <= start <= end <= len(lines):
        raise RWError("invalid_lines")
    return len("".join(lines[: start - 1]).encode()), len("".join(lines[:end]).encode())
