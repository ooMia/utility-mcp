"""Comparable library primitives; never a product runtime backend selector.

git-text-v1 fixture bytes retained. Core timings exclude MCP authority/ref/
pagination/envelope work; do not compare these numbers to full-product latency.
Each stage timing includes index reset, cooperative lock, private index preparation
and single publication; independent full CLI oracles run OUTSIDE timing.
"""

# ruff: noqa: S603, S607 - fixed Git fixture commands
import base64
import copy
import gc
import hashlib
import io
import json
import os
import platform
import resource
import statistics
import subprocess
import sys
import sysconfig
import tempfile
import time
import uuid
from pathlib import Path

WORKLOAD_ID = "git-library-selection-v1"
SEED = 20261207


def cli(root, *args, data=None):
    return subprocess.run(
        ["git", "-C", str(root), *args], input=data, check=True, capture_output=True
    ).stdout


def original_bytes():
    return b"".join(f"seed {SEED} line {i:04d}\n".encode() for i in range(256))


def build_fixture(root, count):
    root.mkdir(parents=True)
    cli(root, "init", "-q")
    cli(root, "config", "user.name", "Comparison")
    cli(root, "config", "user.email", "comparison@example.invalid")
    cli(root, "config", "core.autocrlf", "false")
    original = original_bytes()
    for n in range(count):
        (root / f"file-{n:04d}.txt").write_bytes(original)
    (root / "preserved.txt").write_bytes(b"base\n")
    cli(root, "add", ".")
    cli(root, "commit", "-qm", "git-text-v1")
    (root / "preserved.txt").write_bytes(b"previously staged\n")
    cli(root, "add", "preserved.txt")
    working = original
    for n in (5, 105, 205):
        working = working.replace(f"line {n:04d}".encode(), f"changed {n:04d}".encode())
    for n in range(count):
        (root / f"file-{n:04d}.txt").write_bytes(working)
    return original, working


class LibraryScenario:
    def __init__(self, root, count, selected, backend, hunks=1):
        self.root, self.count, self.backend, self.hunks = root, count, backend, hunks
        self.original, self.working = build_fixture(root, count)
        self.paths = [f"file-{n:04d}.txt" for n in range(selected)]
        self.index_path = root / ".git/index"
        self.index = self.index_path.read_bytes()
        self.head = cli(root, "rev-parse", "HEAD")
        self.before_entries = cli(root, "ls-files", "--stage", "-z")
        self.expected = self.original
        for n in (5, 105, 205)[:hunks]:
            self.expected = self.expected.replace(
                f"line {n:04d}".encode(), f"changed {n:04d}".encode()
            )

    def expected_status(self):
        return {
            **{f"file-{n:04d}.txt": (False, True, False) for n in range(self.count)},
            "preserved.txt": (True, False, False),
        }

    def status(self):
        if self.backend == "pygit2":
            import pygit2

            repo = pygit2.Repository(str(self.root))
            return {
                p: (bool(f & 31), bool(f & 256), bool(f & 128))
                for p, f in repo.status().items()
            }
        from dulwich import porcelain

        with self.repo() as repo:
            status = porcelain.status(repo, optional_locks=False, untracked_files="all")
        rows = {}
        for paths in status.staged.values():
            for p in paths:
                rows.setdefault(os.fsdecode(p), [False, False, False])[0] = True
        for position, paths in [(1, status.unstaged), (2, status.untracked)]:
            for p in paths:
                rows.setdefault(os.fsdecode(p), [False, False, False])[position] = True
        return {p: tuple(f) for p, f in rows.items()}

    def repo(self, index_file=None):
        from dulwich.repo import Repo

        return Repo(self.root, index_file=index_file)

    def patches(self):
        results = []
        self._patch_buffers = []  # Keep buffer owners alive for libgit2 Patch.create_from.
        if self.backend == "pygit2":
            import pygit2

            repo = pygit2.Repository(str(self.root))
            index = repo.index
            for path in self.paths:
                blob = repo[index[path].id]
                assert isinstance(blob, pygit2.Blob)
                old = blob.data
                new = (self.root / path).read_bytes()
                self._patch_buffers.append((old, new))
                patch = pygit2.Patch.create_from(old, new, path, path)
                results.append((path, patch))
            return results
        from dulwich.index import IndexEntry
        from dulwich.objects import Blob
        from dulwich.patch import parse_unified_diff, write_blob_diff

        with self.repo() as repo:
            index = repo.open_index()
            for path in self.paths:
                key = os.fsencode(path)
                entry = index[key]
                assert isinstance(entry, IndexEntry)
                old = repo.object_store[entry.sha]
                assert isinstance(old, Blob)
                new = Blob.from_string((self.root / path).read_bytes())
                output = io.BytesIO()
                write_blob_diff(output, (key, 0o100644, old), (key, 0o100644, new))
                patches = parse_unified_diff(output.getvalue())
                assert len(patches) == 1
                results.append((path, patches[0]))
        return results

    def metadata(self):
        return [(p, len(patch.hunks)) for p, patch in self.patches()]

    def inspect(self):
        patches = self.patches()
        if self.backend == "pygit2":
            return [
                (
                    path,
                    [
                        base64.b64encode(line.raw_content).decode()
                        for line in patch.hunks[0].lines
                    ],
                )
                for path, patch in patches
            ]
        return [
            (
                path,
                [
                    base64.b64encode(line[1:]).decode()
                    for line in patch.hunks[0].lines
                    if line[:1] in (b" ", b"+", b"-")
                ],
            )
            for path, patch in patches
        ]

    def stage(self):
        lock = self.index_path.with_name("index.lock")
        fd = os.open(lock, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        temporary = self.index_path.with_name("comparison-" + uuid.uuid4().hex)
        try:
            temporary.write_bytes(self.index_path.read_bytes())
            patches = self.patches()
            if self.backend == "pygit2":
                import pygit2

                from utility_mcp.tools.git_operations import GitOperations

                repo = pygit2.Repository(str(self.root))
                index = pygit2.Index(str(temporary))
                for path, patch in patches:
                    entry = index[path]
                    blob = repo[entry.id]
                    assert isinstance(blob, pygit2.Blob)
                    replacement = GitOperations._replacement(
                        blob.data, patch.hunks[: self.hunks]
                    )
                    index.add(
                        pygit2.IndexEntry(
                            path, repo.create_blob(replacement), entry.mode
                        )
                    )
                index.write()
            else:
                from dulwich.index import IndexEntry
                from dulwich.objects import Blob
                from dulwich.patch import apply_patch_hunks

                with self.repo(str(temporary)) as repo:
                    index = repo.open_index()
                    for path, patch in patches:
                        patch = copy.deepcopy(patch)
                        patch.hunks = patch.hunks[: self.hunks]
                        key = os.fsencode(path)
                        entry = copy.copy(index[key])
                        assert isinstance(entry, IndexEntry)
                        old_blob = repo.object_store[entry.sha]
                        assert isinstance(old_blob, Blob)
                        old = old_blob.data
                        # LF-only boundaries, unlike bytes.splitlines().
                        parts = old.split(b"\n")
                        lines = [v + b"\n" for v in parts[:-1]]
                        if parts[-1]:
                            lines.append(parts[-1])
                        replacement = apply_patch_hunks(patch, lines)
                        assert replacement is not None
                        blob = Blob.from_string(b"".join(replacement))
                        repo.object_store.add_object(blob)
                        entry.sha = blob.id
                        index[key] = entry
                    index.write()
            with os.fdopen(fd, "wb") as stream:
                fd = -1
                stream.write(temporary.read_bytes())
                stream.flush()
                os.fsync(stream.fileno())
            lock.replace(self.index_path)
        finally:
            if fd >= 0:
                os.close(fd)
            lock.unlink(missing_ok=True)
            temporary.unlink(missing_ok=True)

    def reset(self):
        self.index_path.write_bytes(self.index)

    def stage_reset(self):
        self.reset()
        self.stage()

    def verify(self):
        original_oid = cli(
            self.root, "hash-object", "--stdin", data=self.original
        ).strip()
        selected_oid = cli(
            self.root, "hash-object", "--stdin", data=self.expected
        ).strip()
        expected = self.before_entries
        for path in self.paths:
            assert cli(self.root, "show", ":" + path) == self.expected
            expected = expected.replace(
                original_oid + b" 0\t" + path.encode(),
                selected_oid + b" 0\t" + path.encode(),
            )
        assert cli(self.root, "ls-files", "--stage", "-z") == expected
        assert cli(self.root, "show", ":preserved.txt") == b"previously staged\n"
        assert cli(self.root, "rev-parse", "HEAD") == self.head
        for n in range(self.count):
            assert (self.root / f"file-{n:04d}.txt").read_bytes() == self.working

    def git_snapshot(self):
        return {
            str(p.relative_to(self.root)): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in (self.root / ".git").rglob("*")
            if p.is_file()
        }


def run(output, pure=False, repeats=5):
    import importlib.metadata

    import pygit2

    results = []
    for count in (1, 16, 64, 256):
        selections = sorted({1, count, *[n for n in (4, 16) if n <= count]})
        for selected in selections:
            for hunks in (1, 3):
                # Balanced backend order; report each paired round independently.
                cases = {}
                with tempfile.TemporaryDirectory(prefix="git-library-") as parent:
                    for backend in ("pygit2", "dulwich"):
                        case = LibraryScenario(
                            Path(parent) / backend, count, selected, backend, hunks
                        )
                        assert case.status() == case.expected_status()
                        assert case.metadata() == [(p, 3) for p in case.paths]
                        before = case.git_snapshot()
                        case.inspect()
                        assert before == case.git_snapshot()
                        case.stage_reset()
                        case.verify()
                        case.reset()
                        cases[backend] = case
                    samples = {
                        (b, op): []
                        for b in cases
                        for op in ("status", "metadata", "inspect", "stage_reset")
                    }
                    fd_before = len(list(Path("/proc/self/fd").iterdir()))
                    for round_number in range(repeats):
                        order = (
                            ("pygit2", "dulwich")
                            if round_number % 2 == 0
                            else ("dulwich", "pygit2")
                        )
                        for backend in order:
                            case = cases[backend]
                            for op in ("status", "metadata", "inspect", "stage_reset"):
                                case.reset()
                                gc.collect()
                                begin = time.perf_counter_ns()
                                getattr(case, op)()
                                elapsed = time.perf_counter_ns() - begin
                                samples[(backend, op)].append(elapsed)
                                if op == "stage_reset":
                                    case.verify()
                    fd_after = len(list(Path("/proc/self/fd").iterdir()))
                    assert fd_after <= fd_before + 1
                    for (backend, op), timings in samples.items():
                        results.append(
                            {
                                "backend": backend
                                + (
                                    "-pure"
                                    if backend == "dulwich" and pure
                                    else "-rust"
                                    if backend == "dulwich"
                                    else ""
                                ),
                                "changed": count,
                                "selected": selected,
                                "hunks": hunks,
                                "operation": op,
                                "samples_ns": timings,
                                "median_ns": statistics.median(timings),
                                "min_ns": min(timings),
                                "max_ns": max(timings),
                                "fd_before": fd_before,
                                "fd_after": fd_after,
                            }
                        )
    extensions = {
        name: module.__file__
        for name, module in sys.modules.items()
        if name.startswith("dulwich.")
        and getattr(module, "__file__", "").endswith(".so")
    }
    if pure:
        assert not extensions
    artifact = {
        "workload": WORKLOAD_ID,
        "fixture": "git-text-v1",
        "seed": SEED,
        "source_digest": hashlib.sha256(original_bytes()).hexdigest(),
        "harness_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
        "python": sys.version,
        "gil_enabled": sys._is_gil_enabled(),
        "Py_GIL_DISABLED": sysconfig.get_config_var("Py_GIL_DISABLED"),
        "dulwich": importlib.metadata.version("dulwich"),
        "extensions": extensions,
        "pygit2": importlib.metadata.version("pygit2"),
        "libgit2": pygit2.LIBGIT2_VERSION,
        "platform": platform.platform(),
        "peak_rss_kib": resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,
        "timing_boundary": "library primitives; stage includes reset+private index+fsync publish; CLI oracle excluded",
        "results": results,
    }
    with Path(output).open("x") as stream:
        json.dump(artifact, stream, indent=2)
    print(
        json.dumps(
            {
                "output": output,
                "cases": len(results),
                "gil": artifact["gil_enabled"],
                "extensions": extensions,
                "peak_rss_kib": artifact["peak_rss_kib"],
            }
        )
    )


if __name__ == "__main__":
    if "--pure" in sys.argv:
        import importlib.abc

        class NoNative(importlib.abc.MetaPathFinder):
            def find_spec(self, fullname, path=None, target=None):
                if fullname in {
                    "dulwich._objects",
                    "dulwich._pack",
                    "dulwich._diff_tree",
                }:
                    raise ImportError(
                        "pure benchmark disables Dulwich native accelerators"
                    )

        sys.meta_path.insert(0, NoNative())
    run(sys.argv[1], pure="--pure" in sys.argv)
