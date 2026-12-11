"""Build a bounded explanation of the effective state at startup."""

import json
import sqlite3
import sys
from collections.abc import Callable, Iterator, Mapping
from hashlib import sha256
from pathlib import Path
from subprocess import SubprocessError
from time import time_ns

from utility_mcp.observation.models import ServerInstanceState

_MAX_FILES = 1024
_MAX_BYTES = 8 * 1024 * 1024
_NS_PER_SECOND = 1_000_000_000
_EFFECTIVE_SCALARS = (
    "symbol_root",
    "rw_root",
    "git_root",
    "observation_enabled",
    "query_limit",
    "query_allow_server",
    "query_allow_payload",
)


def _safe_config(config: Mapping[str, object]) -> dict[str, object]:
    selected = {
        key: config[key]
        for key in _EFFECTIVE_SCALARS
        if key in config and isinstance(config[key], (str, int, bool))
    }
    active_tids = config.get("active_tids")
    if isinstance(active_tids, (list, tuple)) and all(
        isinstance(tid, str) for tid in active_tids
    ):
        selected["active_tids"] = list(active_tids)
    return selected


def _source_paths(root: Path) -> Iterator[Path]:
    package = root / "src/utility_mcp"
    if package.is_dir() and not package.is_symlink():
        yield from package.rglob("*.py")
    for name in ("pyproject.toml", "uv.lock"):
        path = root / name
        if path.is_file():
            yield path


def _source_state(
    root: Path, clock: Callable[[], int], deadline_ns: int
) -> dict[str, object]:
    files: dict[str, str] = {}
    remaining = _MAX_BYTES
    reason = None
    try:
        for path in _source_paths(root):
            if clock() >= deadline_ns:
                reason = "deadline"
                break
            if len(files) >= _MAX_FILES:
                reason = "file_limit"
                break
            if path.is_symlink() or not path.is_file():
                reason = reason or "non_regular_source"
                continue
            with path.open("rb") as stream:
                data = stream.read(remaining + 1)
            if len(data) > remaining:
                reason = "byte_limit"
                break
            if clock() >= deadline_ns:
                reason = "deadline"
                break
            files[path.relative_to(root).as_posix()] = sha256(data).hexdigest()
            remaining -= len(data)
    except OSError:
        reason = "source_unavailable"
    if not files and reason is None:
        return {"status": "unavailable", "reason": "no_source", "files": files}
    return {
        "status": "complete" if reason is None else "partial",
        "reason": reason,
        "files": files,
    }


def capture_start_state(
    config: Mapping[str, object],
    source_root: Path,
    *,
    clock: Callable[[], int],
    deadline_ns: int,
    git_runner: Callable[[Path, float], str | None],
) -> ServerInstanceState:
    """Capture selected effective fields and a bounded source description.

    The Git runner receives the source root and the remaining timeout in seconds.
    """
    started_at_us = time_ns() // 1000
    selected = _safe_config(config)
    revision = None
    if clock() < deadline_ns:
        source = _source_state(source_root, clock, deadline_ns)
        remaining = deadline_ns - clock()
        if remaining > 0:
            try:
                revision = git_runner(source_root, remaining / _NS_PER_SECOND)
            except OSError, SubprocessError:
                revision = None
    else:
        source = {"status": "partial", "reason": "deadline", "files": {}}
    return ServerInstanceState(
        started_at_us,
        revision,
        json.dumps(
            {
                "schema_version": 1,
                "config": selected,
                "source": source,
                "python": sys.version.split()[0],
                "sqlite": sqlite3.sqlite_version,
            },
            sort_keys=True,
            allow_nan=False,
            separators=(",", ":"),
        ),
    )
