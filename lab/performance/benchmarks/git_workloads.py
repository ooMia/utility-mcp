"""Stable synthetic Git workload v1; CLI is a reference, never a runtime backend.

Both backends project identical semantic results and serialize those projections.
Product refs/security and repository opening remain in the pygit2 timing boundary.
Mutation timings explicitly INCLUDE restoring fixture index bytes each invocation.
Fixture construction and correctness verification are outside micro timings.
E2E includes reset, all five operations, serialization and independent CLI oracle.
"""

# ruff: noqa: S603, S607 - fixed Git fixture commands
import base64
import hashlib
import json
import re
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory

from utility_mcp.tools.git_operations import GitOperations

WORKLOAD_ID = "git-text-v1"
SEED = 20261207
HUNK = re.compile(rb"^@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@")


def cli(root, *args, data=None):
    return subprocess.run(
        ["git", "-C", str(root), *args], input=data, check=True, capture_output=True
    ).stdout


def serialize(value):
    return json.dumps(
        value, sort_keys=True, separators=(",", ":"), ensure_ascii=True
    ).encode()


def build_fixture(root, count):
    root.mkdir(exist_ok=True)
    cli(root, "init", "-q")
    cli(root, "config", "user.name", "ASV fixture")
    cli(root, "config", "user.email", "asv@example.invalid")
    cli(root, "config", "core.autocrlf", "false")
    original = b"".join(f"seed {SEED} line {i:04d}\n".encode() for i in range(256))
    for n in range(count):
        (root / f"file-{n:04d}.txt").write_bytes(original)
    (root / "preserved.txt").write_bytes(b"base\n")
    cli(root, "add", ".")
    cli(root, "commit", "-qm", WORKLOAD_ID)
    (root / "preserved.txt").write_bytes(b"previously staged\n")
    cli(root, "add", "preserved.txt")
    working = original
    for i in (5, 105, 205):
        working = working.replace(f"line {i:04d}".encode(), f"changed {i:04d}".encode())
    for n in range(count):
        (root / f"file-{n:04d}.txt").write_bytes(working)
    return {
        "id": WORKLOAD_ID,
        "seed": SEED,
        "files": count,
        "lines": 256,
        "hunks_per_file": 3,
        "source_digest": hashlib.sha256(original).hexdigest(),
        "working_digest": hashlib.sha256(working).hexdigest(),
    }


class Scenario:
    def __init__(self, root, count, backend):
        self.root, self.backend = root, backend
        self.fixture = build_fixture(root, count)
        self.api = GitOperations(root)
        self.index = (root / ".git/index").read_bytes()
        self.target = "file-0000.txt"
        self.original = cli(root, "show", "HEAD:" + self.target)
        self.expected = self.original.replace(b"line 0005", b"changed 0005")
        self.working = (root / self.target).read_bytes()
        self.head = cli(root, "rev-parse", "HEAD")
        original_oid = cli(root, "rev-parse", ":" + self.target).strip()
        expected_oid = cli(root, "hash-object", "--stdin", data=self.expected).strip()
        self.expected_entries = cli(root, "ls-files", "--stage", "-z").replace(
            original_oid + b" 0\t" + self.target.encode(),
            expected_oid + b" 0\t" + self.target.encode(),
        )
        self.calls = 0
        self.response_bytes = 0
        self.prepared = self.prepare()

    def reset(self):
        (self.root / ".git/index").write_bytes(self.index)

    def record(self, value):
        self.calls += 1
        self.response_bytes += len(serialize(value))
        return value

    def status(self):
        if self.backend == "pygit2":
            rows = []
            cursor = None
            while True:
                page = self.api.status(cursor=cursor)
                rows.extend(page["entries"])
                self.record(page)
                cursor = page["continuation"]
                if cursor is None:
                    break
        else:
            rows = []
            for item in cli(
                self.root, "status", "--porcelain=v1", "-z", "--untracked-files=all"
            ).split(b"\0"):
                if not item:
                    continue
                code = item[:2].decode()
                rows.append(
                    {
                        "path": item[3:].decode(),
                        "staged": code[0] not in (" ", "?"),
                        "unstaged": code[1] not in (" ", "?"),
                        "untracked": code == "??",
                        "conflicted": False,
                    }
                )
            self.record({"entries": rows, "complete": True, "continuation": None})
        return sorted(rows, key=lambda x: x["path"])

    def raw_patch(self):
        return cli(
            self.root,
            "diff",
            "--no-ext-diff",
            "--no-textconv",
            "--no-renames",
            "--unified=3",
            "--",
            self.target,
        )

    def metadata(self):
        if self.backend == "pygit2":
            files = []
            cursor = None
            while True:
                page = self.api.diff(cursor=cursor)
                files.extend(page["files"])
                self.record(page)
                cursor = page["continuation"]
                if cursor is None:
                    break
            first = files[0]["hunks"][0]
            self.hunk_ref = first["ref"]
            return [
                {
                    "path": f["path"],
                    "hunks": [
                        {k: v for k, v in h.items() if k != "ref"} for h in f["hunks"]
                    ],
                }
                for f in files
            ]
        raw = cli(
            self.root,
            "diff",
            "--no-ext-diff",
            "--no-textconv",
            "--no-renames",
            "--unified=3",
        )
        files = []
        for section in raw.split(b"diff --git ")[1:]:
            lines = section.splitlines()
            path = lines[0].split(b" b/", 1)[1].decode()
            hunks = []
            for line in lines:
                m = HUNK.match(line)
                if m:
                    a, b, c, d = m.groups()
                    hunks.append(
                        dict(
                            zip(
                                ("old_start", "old_lines", "new_start", "new_lines"),
                                map(int, (a, b or b"1", c, d or b"1")),
                                strict=True,
                            )
                        )
                    )
            files.append({"path": path, "hunks": hunks})
        self.record({"files": files, "complete": True, "continuation": None})
        return files

    def prepare(self):
        if self.backend == "pygit2":
            h = self.api.diff(paths=[self.target])["files"][0]["hunks"][0]
            self.hunk_ref = h["ref"]
            return self.api.inspect_hunk(self.hunk_ref)["ref"]
        raw = self.raw_patch()
        offset = raw.index(b"@@ ")
        end = raw.find(b"\n@@ ", offset + 3)
        return raw[: end + 1] if end != -1 else raw

    def inspect(self):
        if self.backend == "pygit2":
            result = self.api.inspect_hunk(self.hunk_ref)
            self.record(result)
            self.prepared = result["ref"]
            return [
                {"origin": x["origin"], "raw_base64": x["raw_base64"]}
                for x in result["lines"]
            ]
        patch = self.raw_patch()
        offset = patch.index(b"@@ ")
        end = patch.find(b"\n@@ ", offset + 3)
        lines = (patch[offset : end + 1] if end != -1 else patch[offset:]).splitlines(
            keepends=True
        )[1:]
        self.prepared = patch[: end + 1] if end != -1 else patch
        result = [
            {"origin": x[:1].decode(), "raw_base64": base64.b64encode(x[1:]).decode()}
            for x in lines
        ]
        self.record({"lines": result, "complete": True})
        return result

    def stage(self):
        if self.backend == "pygit2":
            assert isinstance(self.prepared, str)
            result = self.api.stage_hunks([self.prepared])
            if result["outcome"] != "applied":
                raise AssertionError(result)
        else:
            assert isinstance(self.prepared, bytes)
            cli(self.root, "apply", "--cached", "--check", "-", data=self.prepared)
            cli(self.root, "apply", "--cached", "-", data=self.prepared)
            if (
                cli(self.root, "ls-files", "--stage", "-z") != self.expected_entries
                or cli(self.root, "show", ":" + self.target) != self.expected
                or (self.root / self.target).read_bytes() != self.working
                or cli(self.root, "rev-parse", "HEAD") != self.head
            ):
                raise AssertionError("CLI read-back mismatch")
            result = {"outcome": "applied", "paths": [self.target]}
        self.record(result)
        return result["outcome"]

    def verify(self):
        assert cli(self.root, "show", ":" + self.target) == self.expected
        assert cli(self.root, "show", ":preserved.txt") == b"previously staged\n"
        assert (self.root / self.target).read_bytes() == self.working
        assert cli(self.root, "diff", "--", self.target)
        return True

    def task(self):
        self.reset()
        result = [
            self.status(),
            self.metadata(),
            self.inspect(),
            self.stage(),
            self.verify(),
        ]
        return serialize(result)


class GitOperationsBench:
    params = (["pygit2", "cli"], [1, 16, 64])
    param_names = ["backend", "changed_files"]
    number = 1
    repeat = 5
    rounds = 1
    warmup_time = 0
    timeout = 120

    def setup(self, backend, count):
        self.temp = TemporaryDirectory(prefix="git-asv-")
        self.case = Scenario(Path(self.temp.name), count, backend)
        # Independent parity validation before any measured method.
        other_temp = TemporaryDirectory(prefix="git-oracle-")
        try:
            other = Scenario(
                Path(other_temp.name), count, "cli" if backend == "pygit2" else "pygit2"
            )
            assert self.case.status() == other.status()
            assert self.case.metadata() == other.metadata()
            assert self.case.inspect() == other.inspect()
            self.case.stage()
            self.case.verify()
            self.case.reset()
            # Reset must recreate an observable diff, not merely the old OIDs.
            assert self.case.raw_patch()
            assert self.case.metadata() == other.metadata()
        finally:
            other_temp.cleanup()

    def teardown(self, backend, count):
        self.temp.cleanup()

    def time_status(self, backend, count):
        serialize(self.case.status())

    def time_diff_hunk_metadata(self, backend, count):
        serialize(self.case.metadata())

    def time_inspect_hunk(self, backend, count):
        serialize(self.case.inspect())

    def time_stage_hunks(self, backend, count):
        # Restores exactly the original index on EVERY invocation, inside timing.
        self.case.reset()
        serialize(self.case.stage())

    def time_task(self, backend, count):
        self.case.task()

    def time_repo_open(self, backend, count):
        if backend == "pygit2":
            self.case.api._repo()
        else:
            cli(self.case.root, "rev-parse", "--git-dir")
