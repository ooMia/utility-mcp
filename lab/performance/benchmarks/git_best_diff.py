"""git-best-diff-v1: selected tracked text metadata, not the product contract.

Reuse git-text-v1 fixture bytes; each candidate returns the same ordered path
and hunk-coordinate projection. Time fresh per-call repository/index access,
diff generation and projection. No persistent cache, signing, pagination or
MCP transport. Only synthetic ASCII paths and ordinary LF text are supported.
"""

# ruff: noqa: S603, S607
import hashlib
import importlib.util
import io
import re
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory

from .git_backend_comparison import build_fixture

VARIANTS = (
    "pygit2-buffer",
    "pygit2-blob",
    "dulwich-roundtrip",
    "dulwich-stream",
    "cli-per-file",
    "cli-batch",
)
MAX_CHANGED_FILES = 64
HUNK = re.compile(rb"^@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@")


def coordinates(lines):
    """Extract coordinates without constructing hunk bodies (fixture only)."""
    result = []
    for line in lines:
        match = HUNK.match(line)
        if match:
            a, b, c, d = match.groups()
            result.append((int(a), int(b or b"1"), int(c), int(d or b"1")))
    return tuple(result)


class DiffScenario:
    def __init__(self, root, changed, selection) -> None:
        if not 1 <= changed <= MAX_CHANGED_FILES or selection not in ("single", "all"):
            raise ValueError("invalid fixture size or selection")
        self.root = root
        build_fixture(root, changed)
        count = 1 if selection == "single" else changed
        self.paths = [f"file-{i:04d}.txt" for i in range(count)]

    def git_snapshot(self):
        return {
            str(path.relative_to(self.root)): hashlib.sha256(
                path.read_bytes()
            ).hexdigest()
            for path in self.root.rglob("*")
            if path.is_file()
        }

    def metadata(self, variant):
        if variant.startswith("pygit2"):
            return self.pygit2_metadata(variant)
        if variant.startswith("dulwich"):
            return self.dulwich_metadata(variant)
        if variant == "cli-per-file":
            return [(path, self.cli_metadata([path])[0][1]) for path in self.paths]
        if variant == "cli-batch":
            return self.cli_metadata(self.paths)
        raise ValueError(f"unknown variant: {variant}")

    def pygit2_metadata(self, variant):
        import pygit2

        repo = pygit2.Repository(str(self.root))
        index = repo.index
        rows = []
        for path in self.paths:
            blob = repo[index[path].id]
            assert isinstance(blob, pygit2.Blob)
            old = blob.data if variant == "pygit2-buffer" else blob
            new = (self.root / path).read_bytes()
            patch = pygit2.Patch.create_from(
                old, new, path, path, context_lines=3, interhunk_lines=0
            )
            rows.append(
                (
                    path,
                    tuple(
                        (h.old_start, h.old_lines, h.new_start, h.new_lines)
                        for h in patch.hunks
                    ),
                )
            )
        return rows

    def dulwich_metadata(self, variant):
        from dulwich.index import IndexEntry
        from dulwich.objects import Blob
        from dulwich.patch import parse_unified_diff, unified_diff, write_blob_diff
        from dulwich.repo import Repo

        rows = []
        with Repo(self.root) as repo:
            index = repo.open_index()
            for path in self.paths:
                key = path.encode("ascii")
                entry = index[key]
                assert isinstance(entry, IndexEntry)
                old = repo.object_store[entry.sha]
                assert isinstance(old, Blob)
                new = (self.root / path).read_bytes()
                if variant == "dulwich-roundtrip":
                    output = io.BytesIO()
                    write_blob_diff(
                        output,
                        (key, 0o100644, old),
                        (key, 0o100644, Blob.from_string(new)),
                    )
                    patches = parse_unified_diff(output.getvalue())
                    assert len(patches) == 1
                    hunks = tuple(
                        (h.old_start, h.old_count, h.new_start, h.new_count)
                        for h in patches[0].hunks
                    )
                else:
                    # Fixture is LF-only ASCII. This is NOT a general patch parser.
                    # Exhaust the generator: count diff generation, not lazy creation.
                    hunks = coordinates(
                        unified_diff(
                            old.data.splitlines(keepends=True),
                            new.splitlines(keepends=True),
                            n=3,
                        )
                    )
                rows.append((path, hunks))
        return rows

    def cli_metadata(self, paths):
        raw = subprocess.run(
            [
                "git",
                "--no-optional-locks",
                "--literal-pathspecs",
                "-C",
                str(self.root),
                "diff",
                "--no-ext-diff",
                "--no-textconv",
                "--no-renames",
                "--no-color",
                "--unified=3",
                "--inter-hunk-context=0",
                "--src-prefix=a/",
                "--dst-prefix=b/",
                "--",
                *paths,
            ],
            check=True,
            capture_output=True,
            timeout=30,
        ).stdout
        rows = []
        path = None
        lines = []
        for line in raw.split(b"\n"):
            if line.startswith(b"diff --git "):
                if path is not None:
                    rows.append((path, coordinates(lines)))
                # Only known ASCII fixture names with no quoting or spaces.
                _, _, old_name, new_name = line.split(b" ")
                path = old_name.removeprefix(b"a/").decode("ascii")
                assert new_name == b"b/" + path.encode("ascii")
                lines = []
            elif path is not None:
                lines.append(line)
        if path is not None:
            rows.append((path, coordinates(lines)))
        assert [name for name, _ in rows] == paths
        return rows


class GitBestDiff:
    params = (list(VARIANTS), list(range(1, MAX_CHANGED_FILES + 1)), ["single", "all"])
    param_names = ["variant", "changed_files", "selection"]
    number = 1
    repeat = 5
    rounds = 1
    warmup_time = 0
    timeout = 120

    def setup(self, variant, changed_files, selection):
        if (
            variant.startswith("dulwich")
            and importlib.util.find_spec("dulwich") is None
        ):
            raise NotImplementedError("git-experimental dependency absent")
        self.temp = TemporaryDirectory(prefix="git-best-diff-")
        self.case = DiffScenario(
            Path(self.temp.name) / "repo", changed_files, selection
        )
        before = self.case.git_snapshot()
        oracle = [
            (path, ((3, 7, 3, 7), (103, 7, 103, 7), (203, 7, 203, 7)))
            for path in self.case.paths
        ]
        assert self.case.metadata("cli-batch") == oracle
        assert self.case.metadata(variant) == oracle
        assert self.case.git_snapshot() == before

    def teardown(self, variant, changed_files, selection):
        if hasattr(self, "temp"):
            self.temp.cleanup()

    def time_metadata(self, variant, changed_files, selection):
        self.case.metadata(variant)
