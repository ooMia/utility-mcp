"""Plan ASV input copies using Git blobs and verify their actual bytes."""

import hashlib
import re
import shutil
import subprocess
from collections.abc import Callable, Mapping
from io import BytesIO
from pathlib import Path, PurePosixPath
from types import MappingProxyType
from typing import NamedTuple

PERFORMANCE = "lab/performance"
BENCHMARKS = f"{PERFORMANCE}/benchmarks"
ORIGINAL_CONFIG = f"{PERFORMANCE}/asv.conf.jsonc"
RUNNER = f"{PERFORMANCE}/run_asv.py"
SOURCE_DIR = "source"

BENCHMARK_INITIALIZER = f"{BENCHMARKS}/__init__.py"
HARNESS_REQUIRED = ("uv.lock", ORIGINAL_CONFIG, RUNNER, BENCHMARK_INITIALIZER)
_PRODUCT_REQUIRED = ("pyproject.toml", "uv.lock")
_PRODUCT_PATHS = ("src", "tests", ".python-version", "README.md", *_PRODUCT_REQUIRED)
_TRANSIENT_DIRS = frozenset({".git", "__pycache__", ".pytest_cache", ".ruff_cache"})
_OID = re.compile(r"[0-9a-f]{40}(?:[0-9a-f]{24})?")
_DIGEST = re.compile(r"[0-9a-f]{64}")


class SnapshotPlan(NamedTuple):
    """SHA-256 digests relative to snapshot/, with product files under source/."""

    source_sha: str
    harness_head: str
    files: Mapping[str, str]
    harness_changes: Mapping[str, str | None]


def _safe_parts(path: str) -> bool:
    return all(
        part and part not in {".", ".."} for part in path.split("/")
    ) and not any(char in path for char in "\\:\x00")


def _module_path(directory: str, module: str) -> str:
    if not _safe_parts(module) or "/" in module or not module.endswith(".py"):
        raise ValueError(f"Invalid ASV module name: {module}")
    return f"{directory}/{module}"


def _benchmark_input(name: str, modules: frozenset[str]) -> bool:
    if not name.startswith(f"{BENCHMARKS}/"):
        return False
    path = PurePosixPath(name)
    if (
        _TRANSIENT_DIRS.intersection(path.parts)
        or path.name == ".env"
        or path.name.startswith(".env.")
        or path.suffix in {".pyc", ".pyo"}
        or path.name.endswith(":Zone.Identifier")
    ):
        return False
    return not modules or name in modules or path.suffix not in {".py", ".so", ".pyd"}


def _git(repository: Path, *args: str, stdin: bytes = b"") -> bytes:
    git = shutil.which("git")
    if git is None:
        raise FileNotFoundError("Git is required to plan the ASV snapshot")
    try:
        return subprocess.run(  # noqa: S603
            [git, "--no-replace-objects", "--literal-pathspecs", *args],
            cwd=repository,
            input=stdin,
            capture_output=True,
            check=True,
            timeout=30,
        ).stdout
    except subprocess.SubprocessError as error:
        raise OSError(f"Could not read Git evidence ({args[0]})") from error


def _git_files(
    repository: Path,
    revision: str,
    roots: tuple[str, ...],
    include: Callable[[str], bool],
) -> dict[str, str]:
    if not _OID.fullmatch(revision):
        raise ValueError("Snapshot revisions must be full Git commit IDs")
    if _git(repository, "cat-file", "-t", revision).strip() != b"commit":
        raise ValueError(f"Snapshot revision is not a Git commit: {revision}")
    entries = _git(repository, "ls-tree", "-rz", "--full-tree", revision, "--", *roots)
    files = {}
    for entry in entries.rstrip(b"\0").split(b"\0") if entries else ():
        metadata, raw_name = entry.split(b"\t", maxsplit=1)
        name = raw_name.decode()
        if not include(name):
            continue
        mode, kind, oid = metadata.split()
        if (
            not _safe_parts(name)
            or kind != b"blob"
            or mode not in {b"100644", b"100755"}
        ):
            raise ValueError(f"Invalid Git snapshot input: {name}")
        files[name] = oid.decode("ascii")
    return files


def _blob_digests(repository: Path, objects: set[str]) -> dict[str, str]:
    ordered = sorted(objects)
    request = "".join(f"{oid}\n" for oid in ordered).encode("ascii")
    stream = BytesIO(_git(repository, "cat-file", "--batch", stdin=request))
    digests = {}
    for oid in ordered:
        header = stream.readline().split()
        if len(header) != 3 or header[:2] != [oid.encode("ascii"), b"blob"]:
            raise OSError(f"Git blob unavailable for the ASV snapshot: {oid}")
        size = int(header[2])
        data = stream.read(size)
        if len(data) != size or stream.read(1) != b"\n":
            raise OSError(f"Incomplete Git blob for the ASV snapshot: {oid}")
        digests[oid] = hashlib.sha256(data).hexdigest()
    return digests


def _apply_harness_changes(
    files: dict[str, str],
    changes: Mapping[str, str | None],
    include: Callable[[str], bool],
) -> None:
    for name, digest in changes.items():
        if not _safe_parts(name) or not include(name):
            raise ValueError(f"Invalid dirty harness path: {name}")
        if digest is not None and not _DIGEST.fullmatch(digest):
            raise ValueError(f"Invalid dirty harness digest: {name}")
        if files.get(name) == digest:
            raise ValueError(f"Declared dirty harness path has no change: {name}")
        if digest is None:
            del files[name]
        else:
            files[name] = digest


def plan_snapshot(
    repository: Path,
    *,
    source_sha: str,
    harness_head: str,
    benchmark_modules: tuple[str, ...] = (),
    harness_modules: tuple[str, ...] = (),
    harness_changes: Mapping[str, str | None] | None = None,
) -> SnapshotPlan:
    """Derive planned paths and digests, independently of the run and archive.

    Callers supply the profile's module allowlist. An empty benchmark list
    selects the entire suite. Additional harness modules are filenames under
    lab/performance. For a dirty run, supply the authorized delta captured
    before copying: a digest for additions or edits, and None for deletions.
    Product inputs always come from source_sha.
    """
    selected = frozenset(_module_path(BENCHMARKS, name) for name in benchmark_modules)
    if selected:
        selected |= {BENCHMARK_INITIALIZER}
    helpers = tuple(_module_path(PERFORMANCE, name) for name in harness_modules)
    fixed = (*HARNESS_REQUIRED, *helpers, "config.toml")

    def include_harness(name: str) -> bool:
        return name in fixed or _benchmark_input(name, selected)

    def include_product(name: str) -> bool:
        return name in _PRODUCT_PATHS or name.startswith(("src/", "tests/"))

    harness = _git_files(
        repository, harness_head, (*fixed, BENCHMARKS), include_harness
    )
    product = _git_files(repository, source_sha, _PRODUCT_PATHS, include_product)
    digests = _blob_digests(repository, set(harness.values()) | set(product.values()))

    files = {name: digests[oid] for name, oid in harness.items()}
    changes = dict(harness_changes or {})
    _apply_harness_changes(files, changes, include_harness)
    missing = set((*HARNESS_REQUIRED, *helpers, *selected)).difference(files) | set(
        _PRODUCT_REQUIRED
    ).difference(product)
    if missing:
        raise ValueError(f"Missing Git snapshot inputs: {', '.join(sorted(missing))}")
    if not any(name.startswith("src/") for name in product):
        raise ValueError("Git snapshot source contains no product files")
    files.update(
        {f"{SOURCE_DIR}/{name}": digests[oid] for name, oid in product.items()}
    )
    return SnapshotPlan(
        source_sha, harness_head, MappingProxyType(files), MappingProxyType(changes)
    )


def _raise_walk_error(error: OSError) -> None:
    raise error


def verify_snapshot(snapshot_dir: Path, plan: SnapshotPlan) -> tuple[str, ...]:
    """Return precise mismatches for a complete copy, before running or after archiving."""
    if not snapshot_dir.is_dir(follow_symlinks=False):
        return ("Missing or non-regular snapshot directory",)
    seen = set()
    reasons = []
    for directory, _, names in snapshot_dir.walk(on_error=_raise_walk_error):
        for name in names:
            path = directory / name
            relative = path.relative_to(snapshot_dir).as_posix()
            seen.add(relative)
            if relative not in plan.files:
                reasons.append(f"Unexpected snapshot file: {relative}")
            elif not path.is_file(follow_symlinks=False):
                reasons.append(f"Non-regular snapshot file: {relative}")
            else:
                with path.open("rb") as stream:
                    digest = hashlib.file_digest(stream, "sha256").hexdigest()
                if digest != plan.files[relative]:
                    reasons.append(f"Snapshot digest mismatch: {relative}")
    reasons.extend(
        f"Missing snapshot file: {name}" for name in plan.files.keys() - seen
    )
    return tuple(sorted(reasons))
