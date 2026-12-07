"""Bounded, version-bound pygit2 operations for one operator-authorized checkout.

No Git subprocesses. Repository objects are call-local; process locks are shared
by resolved index path. External Git writers are cooperatively excluded during
stage by index.lock, not by an asserted filesystem compare-and-swap.
"""

# ruff: noqa: D102, PLR2004, C901, PLR0912, PLR0915, PLR0911, PLR0913, PLR0917, TRY301, FBT001, FBT002
# Guard-heavy byte transaction and positional catalog handlers are deliberate.
import base64
import hashlib
import hmac
import json
import os
import time
from pathlib import Path
from threading import RLock
from uuid import uuid4

import pygit2
from pygit2.enums import DeltaStatus, FileMode, FileStatus

from utility_mcp.mcp_adapter import result as envelope
from utility_mcp.registry import MUTATE, READ, Object, Tool
from utility_mcp.tools.workspace import RWError

MAX_INPUT = 8 * 1024 * 1024
MAX_DIFF_BYTES = 64 * 1024 * 1024
MAX_TRACKED_FILES = 10000
BUDGET = 32 * 1024
_LOCKS = {}
_LOCKS_GUARD = RLock()


def encoded(value: object) -> bytes:
    """Encode deterministic signed payloads."""
    return json.dumps(value, ensure_ascii=True, separators=(",", ":")).encode()


def digest(data: bytes) -> str:
    """Hash raw bytes without text conversion."""
    return hashlib.sha256(data).hexdigest()


class GitTool(Tool):
    """Expose catalog hints separately from aggregate transport annotations."""

    def manifest(self) -> Object:
        read = self.behavior.access.value == "read"
        return {
            **super().manifest(),
            "annotations": {
                "readOnlyHint": read,
                "openWorldHint": False,
                **({} if read else {"destructiveHint": True, "idempotentHint": False}),
            },
        }


class GitOperations:
    """Authorize exactly one checkout; signed refs expire without retaining patches."""

    def __init__(self, root: Path, *, budget: int = BUDGET, ttl: float = 1800) -> None:
        self.root = root.resolve(strict=True)
        repo = pygit2.Repository(str(self.root))
        if repo.is_bare or Path(repo.workdir).resolve() != self.root:
            raise RWError("invalid_git_root")
        self.gitdir = Path(repo.path).resolve()
        self.index_path = self.gitdir / "index"
        self.identity = digest(str((self.root, self.gitdir)).encode())
        self.key = os.urandom(32)
        self.budget, self.ttl = budget, ttl
        with _LOCKS_GUARD:
            self.lock = _LOCKS.setdefault(str(self.index_path), RLock())

    def _repo(self) -> pygit2.Repository:
        repo = pygit2.Repository(str(self.root))
        if (
            Path(repo.path).resolve() != self.gitdir
            or Path(repo.workdir).resolve() != self.root
        ):
            raise RWError("checkout_changed")
        return repo

    def _path(self, path: str) -> Path:
        p = Path(path)
        if (
            not p.parts
            or p.is_absolute()
            or any(
                x in ("..", ".git", ".aws", ".codex", ".agents", ".venv")
                or x.startswith(".env")
                for x in p.parts
            )
            or "\\" in path
            or any(
                ord(x) < 32 or ord(x) > 0x10FFFF or 0xD800 <= ord(x) <= 0xDFFF
                for x in path
            )
        ):
            raise RWError("invalid_path")
        target = self.root / p
        if target.resolve() != target:
            raise RWError("unsupported_path")
        return target

    def _scope(self, paths: list[str] | None) -> tuple[str, ...]:
        for p in paths or []:
            self._path(p)
        return tuple(paths or [])

    @staticmethod
    def _matches(path: str, paths: tuple[str, ...]) -> bool:
        return not paths or any(
            path == p or path.startswith(p.rstrip("/") + "/") for p in paths
        )

    def _state(self, repo: pygit2.Repository) -> list[str]:
        if self.index_path.stat().st_size > MAX_INPUT:
            raise RWError("index_too_large")
        return [
            self.identity,
            str(repo.head.target) if not repo.head_is_unborn else "unborn",
            digest(self.index_path.read_bytes()),
        ]

    def _sign(self, data: Object) -> str:
        data = {**data, "expires": time.time() + self.ttl}
        body = base64.urlsafe_b64encode(encoded(data)).decode()
        return body + "." + hmac.new(self.key, body.encode(), "sha256").hexdigest()

    def _open(self, ref: str, kind: str) -> Object:
        try:
            if len(ref) > 4096:
                raise ValueError
            body, mac = ref.rsplit(".", 1)
            if not hmac.compare_digest(
                mac, hmac.new(self.key, body.encode(), "sha256").hexdigest()
            ):
                raise ValueError
            data = json.loads(base64.urlsafe_b64decode(body))
        except ValueError, TypeError:
            raise RWError("invalid_ref_or_restart") from None
        if data["expires"] < time.time():
            raise RWError("expired_ref")
        if data["kind"] != kind:
            raise RWError(
                "inspect_complete_hunk_first"
                if kind == "inspected"
                else "invalid_ref_kind"
            )
        return data

    def _bounded(self, result: Object) -> Object:
        # Include the actual MCP result envelope, including duplicated text content.
        size = len(
            envelope(result).model_dump_json(by_alias=True, exclude_none=True).encode()
        )
        if size > self.budget:
            raise RWError("oversize_response")
        return result

    def _page(
        self,
        rows: list[Object],
        key: str,
        fingerprint: str,
        scope: list,
        limit: int,
        cursor: str | None,
    ) -> Object:
        offset = 0
        if cursor:
            c = self._open(cursor, "cursor")
            if c["snapshot"] != fingerprint or c["scope"] != scope:
                raise RWError("stale_cursor")
            offset = c["offset"]
        selected = []
        for row in rows[offset : offset + limit]:
            candidate = [*selected, row]
            end = offset + len(candidate)
            token = (
                self._sign(
                    {
                        "kind": "cursor",
                        "snapshot": fingerprint,
                        "scope": scope,
                        "offset": end,
                    }
                )
                if end < len(rows)
                else None
            )
            try:
                self._bounded(
                    {
                        key: candidate,
                        "complete": end == len(rows),
                        "continuation": token,
                    }
                )
            except RWError:
                if not selected:
                    raise
                break
            selected = candidate
        end = offset + len(selected)
        return self._bounded(
            {
                key: selected,
                "complete": end == len(rows),
                "continuation": self._sign(
                    {
                        "kind": "cursor",
                        "snapshot": fingerprint,
                        "scope": scope,
                        "offset": end,
                    }
                )
                if end < len(rows)
                else None,
            }
        )

    def status(
        self,
        paths: list[str] | None = None,
        limit: int = 100,
        cursor: str | None = None,
    ) -> Object:
        with self.lock:
            repo = self._repo()
            scope = self._scope(paths)
            state = self._state(repo)
            rows = []
            for path, flags in sorted(repo.status().items()):
                if not self._matches(path, scope):
                    continue
                self._path(path)
                rows.append(
                    {
                        "path": path,
                        "staged": bool(flags & 31),
                        "unstaged": bool(
                            flags
                            & (
                                FileStatus.WT_MODIFIED
                                | FileStatus.WT_DELETED
                                | FileStatus.WT_TYPECHANGE
                                | FileStatus.WT_RENAMED
                            )
                        ),
                        "untracked": bool(flags & FileStatus.WT_NEW),
                        "conflicted": bool(flags & FileStatus.CONFLICTED),
                    }
                )
            if self._state(repo) != state:
                raise RWError("stale_observation")
            return self._page(
                rows,
                "entries",
                digest(encoded([state, rows])),
                ["status", *scope],
                limit,
                cursor,
            )

    def _attributes(self, repo: pygit2.Repository, path: str) -> bool:
        # MVP rejects attribute semantics rather than claiming conversion equivalence.
        target = self.root / path
        for parent in [target.parent, *target.parent.parents]:
            if not parent.is_relative_to(self.root):
                break
            if (parent / ".gitattributes").exists():
                return True
        if (self.gitdir / "info/attributes").exists():
            return True
        if any(
            repo.get_attr(path, name) is not None
            for name in (
                "filter",
                "text",
                "eol",
                "working-tree-encoding",
                "ident",
                "diff",
            )
        ):
            return True
        return any(
            e.name.startswith("filter.")
            or e.name == "core.attributesfile"
            or (
                e.name in ("core.autocrlf", "core.safecrlf")
                and e.value not in ("false", "0")
            )
            for e in repo.config
        )

    def _supported(
        self, repo: pygit2.Repository, patch: pygit2.Patch, staged: bool
    ) -> str | None:
        d = patch.delta
        if staged or d.status != DeltaStatus.MODIFIED or d.is_binary or not patch.hunks:
            return "unsupported_change"
        if d.old_file.mode != d.new_file.mode or d.old_file.mode != FileMode.BLOB:
            return "unsupported_mode"
        path = d.new_file.path
        try:
            f = self._path(path)
        except RWError:
            return "unsupported_path"
        if not f.is_file() or f.stat().st_size > MAX_INPUT:
            return "unsupported_file"
        if repo.index.conflicts is not None:
            return "unmerged_index"
        if self._attributes(repo, path):
            return "unsupported_attributes_or_filter"
        data = f.read_bytes()
        old = repo[repo.index[path].id].data
        if len(old) > MAX_INPUT or b"\0" in old or b"\0" in data:
            return "unsupported_binary"
        return None

    def _preflight(self, repo: pygit2.Repository, staged: bool) -> None:
        sizes: dict[str, list[int]] = {}
        total = 0
        if len(repo.index) > MAX_TRACKED_FILES:
            raise RWError("input_budget_exceeded")
        for entry in repo.index:
            # Gitlink OIDs belong to another ODB; never dereference them here.
            if entry.mode == FileMode.COMMIT:
                continue
            target = self.root / entry.path
            size = target.lstat().st_size if target.exists() and not staged else 0
            obj = repo[entry.id]
            old_size = obj.size if isinstance(obj, pygit2.Blob) else 0
            sizes[entry.path] = [old_size, size]
            total += old_size + size
            if max(old_size, size) > MAX_INPUT or total > MAX_DIFF_BYTES:
                raise RWError("input_budget_exceeded")
        if staged and not repo.head_is_unborn:

            def visit(tree: pygit2.Tree, prefix: str = "") -> None:
                nonlocal total
                for entry in tree:
                    path = prefix + entry.name
                    if entry.filemode == FileMode.COMMIT:
                        continue
                    obj = repo[entry.id]
                    if isinstance(obj, pygit2.Tree):
                        visit(obj, path + "/")
                    elif isinstance(obj, pygit2.Blob):
                        sizes.setdefault(path, [0, 0])[1] = obj.size
                        total += obj.size
                        if (
                            len(sizes) > MAX_TRACKED_FILES
                            or obj.size > MAX_INPUT
                            or sum(sum(pair) for pair in sizes.values())
                            > MAX_DIFF_BYTES
                        ):
                            raise RWError("input_budget_exceeded")

            visit(repo.head.peel(pygit2.Commit).tree)
        if (
            len(sizes) > MAX_TRACKED_FILES
            or any(max(pair) > MAX_INPUT for pair in sizes.values())
            or total > MAX_DIFF_BYTES
        ):
            raise RWError("input_budget_exceeded")

    def _diff(self, repo: pygit2.Repository, staged: bool) -> pygit2.Diff:
        self._preflight(repo, staged)
        if staged:
            if repo.head_is_unborn:
                raise RWError("unsupported_unborn_head")
            return repo.diff("HEAD", cached=True, context_lines=3, interhunk_lines=0)
        return repo.diff(context_lines=3, interhunk_lines=0)

    def diff(
        self,
        staged: bool = False,
        paths: list[str] | None = None,
        limit: int = 100,
        cursor: str | None = None,
    ) -> Object:
        with self.lock:
            repo = self._repo()
            state = self._state(repo)
            scope = self._scope(paths)
            rows = []
            for patch in self._diff(repo, staged):
                path = patch.delta.new_file.path
                if not self._matches(path, scope):
                    continue
                # Symlink changes are reported, never read through the link.
                reason = self._supported(repo, patch, staged)
                work = (
                    digest((self.root / path).read_bytes()) if reason is None else None
                )
                patch_hash = digest(patch.data)
                hs = []
                for n, h in enumerate(patch.hunks):
                    token = self._sign(
                        {
                            "kind": "hunk",
                            "state": state,
                            "path": path,
                            "work": work,
                            "patch": patch_hash,
                            "hunk": n,
                            "staged": staged,
                        }
                    )
                    hs.append(
                        {
                            "old_start": h.old_start,
                            "old_lines": h.old_lines,
                            "new_start": h.new_start,
                            "new_lines": h.new_lines,
                            "ref": token,
                        }
                    )
                rows.append(
                    {
                        "path": path,
                        "change": patch.delta.status_char(),
                        "stageable": reason is None,
                        "reason": reason,
                        "hunks": hs,
                    }
                )
            if self._state(repo) != state:
                raise RWError("stale_observation")
            # Expiry-bearing refs are excluded from the snapshot fingerprint.
            shape = [
                {
                    **f,
                    "hunks": [
                        {k: v for k, v in h.items() if k != "ref"} for h in f["hunks"]
                    ],
                }
                for f in rows
            ]
            fingerprint = digest(
                encoded(
                    [
                        state,
                        shape,
                        [
                            (p.delta.new_file.path, digest(p.data))
                            for p in self._diff(repo, staged)
                        ],
                    ]
                )
            )
            return self._page(
                rows, "files", fingerprint, ["diff", staged, *scope], limit, cursor
            )

    def _resolve(
        self, repo: pygit2.Repository, data: Object
    ) -> tuple[pygit2.Patch, pygit2.DiffHunk]:
        if self._state(repo) != data["state"]:
            raise RWError("stale_ref")
        self._path(data["path"])
        for patch in self._diff(repo, data["staged"]):
            if patch.delta.new_file.path == data["path"]:
                if digest(patch.data) != data["patch"]:
                    raise RWError("stale_ref")
                if (
                    data["work"] is not None
                    and digest(self._path(data["path"]).read_bytes()) != data["work"]
                ):
                    raise RWError("stale_ref")
                return patch, patch.hunks[data["hunk"]]
        raise RWError("stale_ref")

    def inspect_hunk(self, ref: str) -> Object:
        with self.lock:
            repo = self._repo()
            data = self._open(ref, "hunk")
            _patch, h = self._resolve(repo, data)
            response = {
                "path": data["path"],
                "old_start": h.old_start,
                "old_lines": h.old_lines,
                "new_start": h.new_start,
                "new_lines": h.new_lines,
                "complete": True,
                "lines": [
                    {
                        "origin": line.origin,
                        "old_lineno": line.old_lineno,
                        "new_lineno": line.new_lineno,
                        "raw_base64": base64.b64encode(line.raw_content).decode(),
                    }
                    for line in h.lines
                ],
                "ref": self._sign({**data, "kind": "inspected"}),
            }
            if self._state(repo) != data["state"]:
                raise RWError("stale_ref")
            return self._bounded(response)

    @staticmethod
    def _replacement(old: bytes, hunks: list[pygit2.DiffHunk]) -> bytes:
        # Only LF separates Git lines; splitlines would also split arbitrary bytes.
        lines = old.split(b"\n")
        lines = [x + b"\n" for x in lines[:-1]] + ([lines[-1]] if lines[-1] else [])
        last = -1
        for h in sorted(hunks, key=lambda h: h.old_start, reverse=True):
            start = h.old_start - 1 if h.old_lines else h.old_start
            end = start + h.old_lines
            if last >= 0 and end > last:
                raise RWError("overlapping_hunks")
            expected = b"".join(
                line.raw_content for line in h.lines if line.origin in (" ", "-")
            )
            replacement = b"".join(
                line.raw_content for line in h.lines if line.origin in (" ", "+")
            )
            if b"".join(lines[start:end]) != expected:
                raise RWError("ambiguous_hunk")
            lines[start:end] = [replacement]
            last = start
        return b"".join(lines)

    def stage_hunks(self, refs: list[str]) -> Object:
        if not refs or len(refs) > 100:
            raise RWError("invalid_refs")
        with self.lock:
            observations = [self._open(x, "inspected") for x in refs]
            identities = [(d["path"], d["patch"], d["hunk"]) for d in observations]
            if len(set(identities)) != len(identities):
                raise RWError("duplicate_hunk")
            repo = self._repo()
            # Validate before obtaining any write handle.
            for d in observations:
                self._resolve(repo, d)
            lock_path = self.index_path.with_name("index.lock")
            try:
                fd = os.open(lock_path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
            except FileExistsError:
                raise RWError("index_locked") from None
            temporary = self.gitdir / ("utility-index-" + uuid4().hex)
            published = False
            try:
                state = self._state(repo)
                grouped = {}
                working = {}
                for d in observations:
                    patch, h = self._resolve(repo, d)
                    reason = self._supported(repo, patch, d["staged"])
                    if reason:
                        raise RWError(reason)
                    grouped.setdefault(d["path"], []).append(h)
                    working[d["path"]] = self._path(d["path"]).read_bytes()
                temporary.write_bytes(self.index_path.read_bytes())
                index = pygit2.Index(str(temporary))
                before = {e.path: (str(e.id), e.mode) for e in index}
                expected = {}
                for path, hunks in grouped.items():
                    entry = index[path]
                    data = self._replacement(repo[entry.id].data, hunks)
                    expected[path] = data
                    index.add(
                        pygit2.IndexEntry(path, repo.create_blob(data), entry.mode)
                    )
                index.write()
                if self._state(repo) != state or any(
                    self._path(p).read_bytes() != b for p, b in working.items()
                ):
                    raise RWError("stale_ref")
                with os.fdopen(fd, "wb") as stream:
                    fd = -1
                    stream.write(temporary.read_bytes())
                    stream.flush()
                    os.fsync(stream.fileno())
                lock_path.replace(self.index_path)
                published = True
                observed = pygit2.Index(str(self.index_path))
                actual = {e.path: (str(e.id), e.mode) for e in observed}
                wanted = {
                    **before,
                    **{
                        p: (str(pygit2.hash(b)), before[p][1])
                        for p, b in expected.items()
                    },
                }
                verified = actual == wanted and all(
                    repo[observed[p].id].data == b for p, b in expected.items()
                )
                unchanged = all(
                    self._path(p).read_bytes() == b for p, b in working.items()
                )
                head_same = self._state(self._repo())[1] == state[1]
                return self._bounded(
                    {
                        "outcome": "applied"
                        if verified and unchanged and head_same
                        else "applied_unverified",
                        "paths": sorted(expected),
                        "index_verified": verified,
                        "working_tree_unchanged": unchanged,
                        "head_unchanged": head_same,
                    }
                )
            except Exception:
                if published:
                    return {
                        "outcome": "applied_unverified",
                        "reason": "post_write_verification_failed",
                    }
                raise
            finally:
                if fd >= 0:
                    os.close(fd)
                if not published:
                    lock_path.unlink(missing_ok=True)
                temporary.unlink(missing_ok=True)

    def tools(self) -> tuple[Tool, ...]:
        common = {
            "paths": {"type": "array", "items": {"type": "string"}, "maxItems": 100},
            "limit": {"type": "integer", "minimum": 1, "maximum": 100},
            "cursor": {"type": ["string", "null"], "maxLength": 4096},
        }
        specs = [
            ("status", self.status, common, {}, READ),
            ("diff", self.diff, {**common, "staged": {"type": "boolean"}}, {}, READ),
            (
                "inspect_hunk",
                self.inspect_hunk,
                {"ref": {"type": "string", "maxLength": 4096}},
                {"ref": "observed-ref"},
                READ,
            ),
            (
                "stage_hunks",
                self.stage_hunks,
                {
                    "refs": {
                        "type": "array",
                        "minItems": 1,
                        "maxItems": 100,
                        "items": {"type": "string", "maxLength": 4096},
                    }
                },
                {"refs": ["inspected-ref"]},
                MUTATE,
            ),
        ]
        return tuple(
            GitTool(
                tid="git." + name + ".pygit2",
                description="Checkout-scoped Git " + name,
                labels=("git", "pygit2"),
                input_schema={
                    "type": "object",
                    "properties": props,
                    "required": list(example),
                    "additionalProperties": False,
                },
                example_args=example,
                run=run,
                behavior=behavior,
            )
            for name, run, props, example, behavior in specs
        )
