"""Bounded, version-bound pygit2 operations for one operator-authorized checkout.

No Git subprocesses. Repository objects are call-local; process locks are shared
by resolved index path. External Git writers are cooperatively excluded during
stage by index.lock, not by an asserted filesystem compare-and-swap.
"""

# ruff: noqa: D102, PLR2004, C901, PLR0912, PLR0915, PLR0911, PLR0913, PLR0917, TRY301, TRY300, FBT001, FBT002
# Guard-heavy byte transaction and positional catalog handlers are deliberate.
import base64
import hashlib
import hmac
import json
import os
import time
from dataclasses import dataclass
from pathlib import Path
from threading import RLock
from uuid import uuid4

import pygit2
from pygit2.enums import FileMode, FileStatus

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


def _blob(repo: pygit2.Repository, oid: pygit2.Oid) -> pygit2.Blob:
    """Require the concrete object type before reading blob bytes or size."""
    obj = repo[oid]
    if not isinstance(obj, pygit2.Blob):
        raise RWError("invalid_git_blob")
    return obj


@dataclass
class ScopedPatch:
    """Own native buffer lifetimes and keep unsupported entries content-free."""

    path: str
    change: str
    reason: str | None
    native: pygit2.Patch | None
    old: bytes
    new: bytes

    @property
    def data(self) -> bytes:
        return (
            self.native.data
            if self.native is not None
            else encoded([self.path, self.change, self.reason])
        )

    @property
    def hunks(self) -> list[pygit2.DiffHunk]:
        return self.native.hunks if self.native is not None else []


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
        if not self.index_path.exists():
            raise RWError("unsupported_unborn_index")
        if self.index_path.stat().st_size > MAX_INPUT:
            raise RWError("index_too_large")
        try:
            repo.index.read()
        except pygit2.GitError:
            raise RWError("unsupported_index_format") from None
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
        if not self.index_path.exists():
            raise RWError("unsupported_unborn_index")
        if self.index_path.stat().st_size > MAX_INPUT:
            raise RWError("index_too_large")
        return [
            self.identity,
            str(repo.head.target) if not repo.head_is_unborn else "unborn",
            digest(self.index_path.read_bytes()),
        ]

    def _sign(self, data: Object) -> str:
        data = {
            **data,
            "backend": "pygit2",
            "protocol": 2,
            "expires": int(time.time() + self.ttl),
        }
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
        if data.get("backend") != "pygit2" or data.get("protocol") != 2:
            raise RWError("invalid_backend_ref")
        if data["expires"] < time.time():
            raise RWError("expired_ref")
        if data["kind"] != kind:
            raise RWError(
                "inspect_complete_hunk_first"
                if kind == "inspected"
                else "invalid_ref_kind"
            )
        return data

    @staticmethod
    def _size(result: Object) -> int:
        return len(
            envelope(result).model_dump_json(by_alias=True, exclude_none=True).encode()
        )

    def _bounded(self, result: Object) -> Object:
        # Include the actual MCP result envelope, including duplicated text content.
        if self._size(result) > self.budget:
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

        def response(count: int) -> Object:
            end = offset + count
            return {
                key: rows[offset:end],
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

        available = min(limit, len(rows) - offset)
        if not available:
            return self._bounded(response(0))
        self._bounded(response(1))
        low, high = 1, available
        while low < high:
            middle = (low + high + 1) // 2
            try:
                # Ref expiry representation has fixed length; final serialization
                # is still checked rather than trusting an estimated byte count.
                self._bounded(response(middle))
                low = middle
            except RWError as error:
                if str(error) != "oversize_response":
                    raise
                high = middle - 1
        return self._bounded(response(low))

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

    def _head_entry(self, repo: pygit2.Repository, path: str) -> tuple:
        if repo.head_is_unborn:
            return None, 0
        try:
            entry = repo.head.peel(pygit2.Commit).tree[path]
            return entry.id, entry.filemode
        except KeyError:
            return None, 0

    def _entry(self, repo: pygit2.Repository, path: str) -> tuple:
        try:
            entry = repo.index[path]
            return entry.id, entry.mode
        except KeyError:
            return None, 0

    def _paths(self, repo: pygit2.Repository, staged: bool, scope: tuple) -> list:
        if len(repo.index) > MAX_TRACKED_FILES:
            raise RWError("input_budget_exceeded")
        flags = (
            31
            if staged
            else (
                FileStatus.WT_MODIFIED
                | FileStatus.WT_DELETED
                | FileStatus.WT_TYPECHANGE
                | FileStatus.WT_RENAMED
                | FileStatus.CONFLICTED
            )
        )
        return [
            path
            for path, value in sorted(repo.status().items())
            if value & flags and self._matches(path, scope)
        ]

    def _preflight(
        self, repo: pygit2.Repository, staged: bool, scope: tuple = ()
    ) -> None:
        if len(repo.index) > MAX_TRACKED_FILES:
            raise RWError("input_budget_exceeded")
        total = 0
        paths = [e.path for e in repo.index if self._matches(e.path, scope)]
        if staged and not repo.head_is_unborn:

            def visit(tree: pygit2.Tree, prefix: str = "") -> None:
                for entry in tree:
                    name = entry.name
                    if name is None:
                        raise RWError("invalid_git_tree_entry")
                    path = prefix + name
                    if entry.filemode == FileMode.TREE:
                        if not scope or any(
                            self._matches(path, (p,)) or self._matches(p, (path,))
                            for p in scope
                        ):
                            subtree = repo[entry.id]
                            if not isinstance(subtree, pygit2.Tree):
                                raise RWError("invalid_git_tree")
                            visit(subtree, path + "/")
                    elif self._matches(path, scope):
                        paths.append(path)

            visit(repo.head.peel(pygit2.Commit).tree)
        paths = sorted(set(paths))
        if len(paths) > MAX_TRACKED_FILES:
            raise RWError("input_budget_exceeded")
        for path in paths:
            oid, mode = self._entry(repo, path)
            old = _blob(repo, oid).size if oid and mode != FileMode.COMMIT else 0
            if staged:
                oid, mode = self._head_entry(repo, path)
                new = _blob(repo, oid).size if oid and mode != FileMode.COMMIT else 0
            else:
                target = self.root / path
                # Do not follow a selected symlink or an ancestor symlink.
                try:
                    target = self._path(path)
                    new = target.lstat().st_size if target.exists() else 0
                except RWError:
                    new = 0
            total += old + new
            if max(old, new) > MAX_INPUT or total > MAX_DIFF_BYTES:
                raise RWError("input_budget_exceeded")

    def _file_patch(
        self, repo: pygit2.Repository, path: str, staged: bool
    ) -> ScopedPatch:
        index_oid, index_mode = self._entry(repo, path)
        if staged:
            old_oid, old_mode = self._head_entry(repo, path)
            new_oid, new_mode = index_oid, index_mode
        else:
            old_oid, old_mode = index_oid, index_mode
            new_oid, new_mode = None, index_mode
        change = "M"
        reason = "unsupported_change" if staged else None
        if not old_oid:
            change, reason = "A", "unsupported_change"
        if FileMode.COMMIT in (old_mode, index_mode):
            return ScopedPatch(path, "M", "unsupported_mode", None, b"", b"")
        try:
            target = self._path(path)
        except RWError:
            return ScopedPatch(path, "T", "unsupported_path", None, b"", b"")
        if not staged:
            if not target.exists():
                new_mode, change, reason = 0, "D", "unsupported_change"
            elif not target.is_file():
                return ScopedPatch(path, "T", "unsupported_file", None, b"", b"")
            else:
                new_mode = (
                    FileMode.BLOB_EXECUTABLE
                    if target.stat().st_mode & 0o111
                    else FileMode.BLOB
                )
                try:
                    trust_mode = repo.config.get_bool("core.filemode")
                except KeyError:
                    trust_mode = True
                if not trust_mode:
                    new_mode = index_mode
        if old_mode not in (0, FileMode.BLOB) or new_mode not in (0, FileMode.BLOB):
            return ScopedPatch(path, change, "unsupported_mode", None, b"", b"")
        if repo.index.conflicts is not None:
            return ScopedPatch(path, "U", "unmerged_index", None, b"", b"")
        # Configuration is screened BEFORE any native diff or filter conversion.
        if self._attributes(repo, path):
            return ScopedPatch(
                path, change, "unsupported_attributes_or_filter", None, b"", b""
            )
        old = _blob(repo, old_oid).data if old_oid else b""
        if staged:
            new = _blob(repo, new_oid).data if new_oid else b""
            if not new_oid:
                change = "D"
        else:
            new = target.read_bytes() if new_mode else b""
        if b"\0" in old or b"\0" in new:
            return ScopedPatch(path, change, "unsupported_binary", None, old, new)
        native = pygit2.Patch.create_from(
            old if old_oid else None,
            new if new_mode else None,
            path,
            path,
            context_lines=3,
            interhunk_lines=0,
        )
        return ScopedPatch(path, change, reason, native, old, new)

    def _snapshot(
        self, _repo: pygit2.Repository, paths: list[str], staged: bool, state: list
    ) -> str:
        # Index digest and HEAD bind old/staged bytes; hash selected working
        # inputs rather than creating another entire diff for pagination.
        inputs = []
        if not staged:
            for path in paths:
                try:
                    target = self._path(path)
                    data = target.read_bytes() if target.is_file() else b""
                    mode = target.lstat().st_mode if target.exists() else 0
                    inputs.append((path, mode, digest(data)))
                except RWError:
                    inputs.append((path, "unsupported_path"))
        return digest(encoded([state, paths, inputs, staged, "pygit2-buffer-v2"]))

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
            self._preflight(repo, staged, scope)
            if staged and repo.head_is_unborn:
                raise RWError("unsupported_unborn_head")
            candidates = self._paths(repo, staged, scope)
            fingerprint = self._snapshot(repo, candidates, staged, state)
            page_scope = ["diff", staged, *scope]
            offset = 0
            if cursor:
                token = self._open(cursor, "cursor")
                if token["snapshot"] != fingerprint or token["scope"] != page_scope:
                    raise RWError("stale_cursor")
                offset = token["offset"]
            # Page contents are created lazily. Complete-file budget probes stop
            # at one lookahead, never materializing all files for each page.
            rows = []
            # Cursor expiry is integer seconds, hence fixed serialized width.
            # Empty/singleton envelopes determine additive row cost exactly;
            # list separators cost three bytes across text+structured copies.
            probe_token = self._sign(
                {
                    "kind": "cursor",
                    "snapshot": fingerprint,
                    "scope": page_scope,
                    "offset": len(candidates),
                }
            )
            empty = {"files": [], "complete": False, "continuation": probe_token}
            empty_size = self._size(empty)
            size = empty_size
            for path in candidates[offset : offset + limit]:
                patch = self._file_patch(repo, path, staged)
                work = digest(patch.new) if patch.reason is None else None
                hs = []
                for n, h in enumerate(patch.hunks):
                    hs.append(
                        {
                            "old_start": h.old_start,
                            "old_lines": h.old_lines,
                            "new_start": h.new_start,
                            "new_lines": h.new_lines,
                            "ref": self._sign(
                                {
                                    "kind": "hunk",
                                    "state": state,
                                    "path": path,
                                    "work": work,
                                    "patch": digest(patch.data),
                                    "hunk": n,
                                    "staged": staged,
                                }
                            ),
                        }
                    )
                row = {
                    "path": path,
                    "change": patch.change,
                    "stageable": patch.reason is None,
                    "reason": patch.reason,
                    "hunks": hs,
                }
                single = {**empty, "files": [row]}
                row_size = self._size(single) - empty_size
                candidate_size = size + row_size + (3 if rows else 0)
                # Conservative cursor allowance even for the complete last page.
                if candidate_size > self.budget:
                    if not rows:
                        self._bounded(single)
                    break
                rows.append(row)
                size = candidate_size
            end = offset + len(rows)
            result = {
                "files": rows,
                "complete": end == len(candidates),
                "continuation": self._sign(
                    {
                        "kind": "cursor",
                        "snapshot": fingerprint,
                        "scope": page_scope,
                        "offset": end,
                    }
                )
                if end < len(candidates)
                else None,
            }
            if (
                self._state(repo) != state
                or self._snapshot(repo, candidates, staged, state) != fingerprint
            ):
                raise RWError("stale_observation")
            return self._bounded(result)

    def _resolve(
        self, repo: pygit2.Repository, data: Object, cache: dict | None = None
    ) -> tuple[ScopedPatch, pygit2.DiffHunk]:
        if self._state(repo) != data["state"]:
            raise RWError("stale_ref")
        self._path(data["path"])
        cache = {} if cache is None else cache
        key = (data["path"], data["staged"])
        if key not in cache:
            self._preflight(repo, data["staged"], (data["path"],))
            cache[key] = self._file_patch(repo, data["path"], data["staged"])
        patch = cache[key]
        if digest(patch.data) != data["patch"] or (
            data["work"] is not None and digest(patch.new) != data["work"]
        ):
            raise RWError("stale_ref")
        try:
            return patch, patch.hunks[data["hunk"]]
        except IndexError:
            raise RWError("stale_ref") from None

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
                if self._state(repo) != d["state"]:
                    raise RWError("stale_ref")
                self._path(d["path"])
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
                cache = {}
                for d in observations:
                    patch, h = self._resolve(repo, d, cache)
                    reason = patch.reason
                    if reason:
                        raise RWError(reason)
                    grouped.setdefault(d["path"], []).append(h)
                    working[d["path"]] = patch.new
                self._bounded(
                    {
                        "outcome": "applied",
                        "paths": sorted(grouped),
                        "index_verified": True,
                        "working_tree_unchanged": True,
                        "head_unchanged": True,
                    }
                )
                temporary.write_bytes(self.index_path.read_bytes())
                index = pygit2.Index(str(temporary))
                before = {e.path: (str(e.id), e.mode) for e in index}
                expected = {}
                for path, hunks in grouped.items():
                    entry = index[path]
                    data = self._replacement(_blob(repo, entry.id).data, hunks)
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
                    _blob(repo, observed[p].id).data == b for p, b in expected.items()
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
