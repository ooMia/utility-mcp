"""Scoped reads and publication failure contracts for the selected provider."""

# ruff: noqa: ANN001, ANN201, ANN202, PLC0415, SLF001, F811, PT018, PLR2004
import pytest
from integration.fixtures.git_checkout import change, checkout, git  # noqa: F401

from utility_mcp.tools.git_operations import GitOperations

pytestmark = pytest.mark.unit


def inspected(p):
    return [
        p.inspect_hunk(h["ref"])["ref"] for f in p.diff()["files"] for h in f["hunks"]
    ]


def test_scope_precedes_patch_content(checkout, monkeypatch):
    (checkout / "large.txt").write_bytes(b"x" * 2000)
    git(checkout, "add", "large.txt")
    (checkout / "large.txt").write_bytes(b"y" * 2000)
    change(checkout)
    import utility_mcp.tools.git_operations as ops

    monkeypatch.setattr(ops, "MAX_DIFF_BYTES", 3500)
    p = GitOperations(checkout)
    assert [f["path"] for f in p.diff(paths=["a.txt"])["files"]] == ["a.txt"]
    with pytest.raises(Exception, match="input_budget"):
        p.diff()


def test_diff_materializes_page_only(checkout, monkeypatch):
    for n in range(16):
        (checkout / f"b{n:02d}.txt").write_bytes(b"old\n")
    git(checkout, "add", ".")
    for n in range(16):
        (checkout / f"b{n:02d}.txt").write_bytes(b"new\n")
    p = GitOperations(checkout)
    calls = []
    original = p._file_patch

    def observe(repo, path, staged):
        calls.append(path)
        return original(repo, path, staged)

    monkeypatch.setattr(p, "_file_patch", observe)
    first = p.diff(limit=1)
    assert len(first["files"]) == 1 and not first["complete"]
    assert len(calls) <= 2
    calls.clear()
    detail = p.inspect_hunk(first["files"][0]["hunks"][0]["ref"])
    assert detail["complete"] and calls == [first["files"][0]["path"]]


def test_stage_unique_file_resolution(checkout, monkeypatch):
    change(checkout)
    p = GitOperations(checkout)
    refs = inspected(p)
    calls = []
    original = p._file_patch

    def observe(repo, path, staged):
        calls.append(path)
        return original(repo, path, staged)

    monkeypatch.setattr(p, "_file_patch", observe)
    assert p.stage_hunks(refs)["outcome"] == "applied"
    assert calls == ["a.txt"]


def test_stage_mid_batch_failure_keeps_real_index(checkout, monkeypatch):
    change(checkout)
    (checkout / "b.txt").write_bytes(b"old\n")
    git(checkout, "add", "b.txt")
    (checkout / "b.txt").write_bytes(b"new\n")
    p = GitOperations(checkout)
    refs = inspected(p)
    before = (checkout / ".git/index").read_bytes()
    original = p._replacement
    calls = 0

    def fail_second(old, hunks):
        nonlocal calls
        calls += 1
        if calls == 2:
            raise OSError("injected second file failure")
        return original(old, hunks)

    monkeypatch.setattr(p, "_replacement", fail_second)
    with pytest.raises(OSError, match="second file"):
        p.stage_hunks(refs)
    assert (checkout / ".git/index").read_bytes() == before
    assert not (checkout / ".git/index.lock").exists()
    assert not list((checkout / ".git").glob("utility-index-*"))


def test_post_publish_uncertainty_is_explicit(checkout, monkeypatch):
    import utility_mcp.tools.git_operations as ops

    change(checkout)
    p = GitOperations(checkout)
    refs = inspected(p)
    original = ops.pygit2.Index
    calls = 0

    def fail_readback(path):
        nonlocal calls
        calls += 1
        if calls == 2:
            raise OSError("readback failed")
        return original(path)

    monkeypatch.setattr(ops.pygit2, "Index", fail_readback)
    result = p.stage_hunks(refs)
    assert result["outcome"] == "applied_unverified"
    assert b"changed 005" in git(checkout, "show", ":a.txt")


def test_linked_checkout_index_is_separate(checkout, tmp_path):
    linked = tmp_path / "linked"
    git(checkout, "worktree", "add", "-qb", "linked", str(linked))
    before = (checkout / ".git/index").read_bytes()
    change(linked)
    p = GitOperations(linked)
    assert p.index_path != checkout / ".git/index"
    assert p.stage_hunks(inspected(p))["outcome"] == "applied"
    assert (checkout / ".git/index").read_bytes() == before
    assert b"changed 005" in git(linked, "show", ":a.txt")


def test_selected_working_edit_during_resolution_is_stale(checkout, monkeypatch):
    change(checkout)
    p = GitOperations(checkout)
    refs = inspected(p)
    before = (checkout / ".git/index").read_bytes()
    original = p._resolve

    def edit_after_resolution(repo, data, cache=None):
        result = original(repo, data, cache)
        (checkout / "a.txt").write_bytes(b"external edit\n")
        return result

    monkeypatch.setattr(p, "_resolve", edit_after_resolution)
    with pytest.raises(Exception, match="stale"):
        p.stage_hunks([refs[0]])
    assert (checkout / ".git/index").read_bytes() == before
    assert (checkout / "a.txt").read_bytes() == b"external edit\n"


@pytest.mark.parametrize("signature", [b"TEST", b"test"])
def test_index_extension_policy(checkout, signature):
    import hashlib
    import struct

    change(checkout)
    index = checkout / ".git/index"
    data = index.read_bytes()[:-20] + signature + struct.pack(">I", 0)
    index.write_bytes(data + hashlib.sha1(data, usedforsecurity=False).digest())
    before = index.read_bytes()
    p = GitOperations(checkout)
    if signature == b"test":
        with pytest.raises(Exception, match="unsupported_index"):
            p.diff()
        assert index.read_bytes() == before
    else:
        previous = git(checkout, "ls-files", "--stage", "-z")
        assert p.stage_hunks(inspected(p))["outcome"] == "applied"
        assert b"changed 005" in git(checkout, "show", ":a.txt")
        assert b"staged.txt" in previous
        assert git(checkout, "show", ":staged.txt") == b"base\n"


def test_split_index_refused_before_write(checkout):
    change(checkout)
    git(checkout, "update-index", "--split-index")
    before = (checkout / ".git/index").read_bytes()
    with pytest.raises(Exception, match="unsupported_index"):
        GitOperations(checkout).diff()
    assert (checkout / ".git/index").read_bytes() == before


def test_unborn_without_index_is_explicit(tmp_path):
    root = tmp_path / "empty"
    root.mkdir()
    git(root, "init", "-q")
    with pytest.raises(Exception, match="unsupported_unborn_index"):
        GitOperations(root).status()


def test_readonly_filter_and_staged_metadata_preserved(checkout):
    change(checkout)
    git(checkout, "config", "filter.marker.clean", "touch marker; cat")
    (checkout / ".gitattributes").write_text("*.txt filter=marker\n")
    p = GitOperations(checkout)
    before = {
        str(f): f.read_bytes() for f in (checkout / ".git").rglob("*") if f.is_file()
    }
    p.status()
    assert all(not row["stageable"] for row in p.diff()["files"])
    p.diff(staged=True)
    after = {
        str(f): f.read_bytes() for f in (checkout / ".git").rglob("*") if f.is_file()
    }
    assert before == after
    assert not (checkout / "marker").exists()


def test_core_filemode_false_preserves_content_stageability(checkout):
    git(checkout, "config", "core.filemode", "false")
    change(checkout)
    (checkout / "a.txt").chmod(0o755)
    p = GitOperations(checkout)
    assert p.diff()["files"][0]["stageable"]
    assert p.stage_hunks(inspected(p))["outcome"] == "applied"
    assert git(checkout, "ls-files", "--stage", "a.txt").startswith(b"100644 ")


def test_absent_core_filemode_uses_git_default(checkout):
    git(checkout, "config", "--unset", "core.filemode")
    change(checkout)
    p = GitOperations(checkout)
    assert p.diff()["files"][0]["stageable"]
    assert p.stage_hunks(inspected(p))["outcome"] == "applied"


def test_index_input_limit_before_native_parse(checkout, monkeypatch):
    import utility_mcp.tools.git_operations as ops

    p = GitOperations(checkout)
    monkeypatch.setattr(ops, "MAX_INPUT", 1)
    with pytest.raises(Exception, match="index_too_large"):
        p.diff()
