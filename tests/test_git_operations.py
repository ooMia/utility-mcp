# ruff: noqa: F811
import pytest
from integration.fixtures.git_checkout import (
    change,
    checkout,  # noqa: F401 - pytest fixture
    git,
)

pytestmark = pytest.mark.unit


def provider(root, **options):
    from utility_mcp.tools.git_operations import GitOperations

    return GitOperations(root, **options)


def refs(p):
    return [
        p.inspect_hunk(h["ref"])["ref"] for f in p.diff()["files"] for h in f["hunks"]
    ]


def test_git01_status(checkout):
    p = provider(checkout)
    change(checkout)
    (checkout / "staged.txt").write_bytes(b"staged\n")
    git(checkout, "add", "staged.txt")
    (checkout / "new").write_bytes(b"new")
    before = (checkout / ".git/index").read_bytes()
    rows = {e["path"]: e for e in p.status()["entries"]}
    assert (
        rows["a.txt"]["unstaged"]
        and rows["staged.txt"]["staged"]
        and rows["new"]["untracked"]
    )
    assert p.status(paths=["a.txt"])["entries"] == [rows["a.txt"]]
    assert (checkout / ".git/index").read_bytes() == before


@pytest.mark.parametrize("selected", [[0], [1], [0, 2], [0, 1, 2]])
def test_git04_05_selection(checkout, selected):
    p = provider(checkout)
    expected = git(checkout, "show", "HEAD:a.txt")
    working = change(checkout)
    (checkout / "staged.txt").write_bytes(b"pre-staged\n")
    git(checkout, "add", "staged.txt")
    rr = refs(p)
    assert len(rr) == 3
    assert p.stage_hunks([rr[i] for i in selected])["outcome"] == "applied"
    for n in selected:
        i = (5, 45, 85)[n]
        expected = expected.replace(
            f"line {i:03d}".encode(), f"changed {i:03d}".encode()
        )
    assert git(checkout, "show", ":a.txt") == expected
    assert git(checkout, "show", ":staged.txt") == b"pre-staged\n"
    assert (checkout / "a.txt").read_bytes() == working
    assert bool(git(checkout, "diff", "--", "a.txt")) == (len(selected) != 3)
    assert git(checkout, "diff", "--cached", "--", "a.txt")


@pytest.mark.parametrize("nl,tail", [(b"\n", b"\n"), (b"\r\n", b"\r\n"), (b"\n", b"")])
def test_git02_bytes(checkout, nl, tail):
    data = nl.join(["한글".encode(), b"middle", b"end"]) + tail
    (checkout / "a.txt").write_bytes(data)
    git(checkout, "add", "a.txt")
    git(checkout, "commit", "-qm", "bytes")
    working = data.replace(b"end", "끝".encode())
    (checkout / "a.txt").write_bytes(working)
    p = provider(checkout)
    h = p.diff()["files"][0]["hunks"][0]
    d = p.inspect_hunk(h["ref"])
    assert d["complete"] and {x["origin"] for x in d["lines"]} >= {"+", "-"}
    assert p.stage_hunks([d["ref"]])["outcome"] == "applied"
    assert git(checkout, "show", ":a.txt") == working


@pytest.mark.parametrize("mutation", ["working", "index", "head"])
def test_git06_stale(checkout, mutation):
    p = provider(checkout)
    change(checkout)
    rr = refs(p)
    if mutation == "working":
        (checkout / "a.txt").write_bytes(b"other\n")
    elif mutation == "index":
        (checkout / "staged.txt").write_bytes(b"other\n")
        git(checkout, "add", "staged.txt")
    else:
        git(checkout, "commit", "--allow-empty", "-qm", "head")
    before = (checkout / ".git/index").read_bytes()
    with pytest.raises(Exception, match="stale"):
        p.stage_hunks([rr[0]])
    assert (checkout / ".git/index").read_bytes() == before


def test_git03_budget_refs(checkout):
    p = provider(checkout, budget=4096)
    f = checkout / "a.txt"
    f.write_bytes(f.read_bytes().replace(b"line 005", b"changed 005"))
    h = p.diff()["files"][0]["hunks"][0]
    with pytest.raises(Exception, match="inspect"):
        p.stage_hunks([h["ref"]])
    (checkout / "a.txt").write_bytes(b"x" * 10000 + b"\n")
    h = p.diff()["files"][0]["hunks"][0]
    with pytest.raises(Exception, match="oversize"):
        p.inspect_hunk(h["ref"])


def test_git03_expiry_restart(checkout):
    change(checkout)
    p = provider(checkout, ttl=-1)
    h = p.diff()["files"][0]["hunks"][0]
    with pytest.raises(Exception, match="expired"):
        p.inspect_hunk(h["ref"])
    p = provider(checkout)
    h = p.diff()["files"][0]["hunks"][0]
    with pytest.raises(Exception, match="ref"):
        provider(checkout).inspect_hunk(h["ref"])


@pytest.mark.parametrize("kind", ["binary", "delete", "mode", "attributes", "symlink"])
def test_git07_unsupported(checkout, kind):
    change(checkout)
    f = checkout / "a.txt"
    if kind == "binary":
        f.write_bytes(b"\0binary")
    elif kind == "delete":
        f.unlink()
    elif kind == "mode":
        f.chmod(0o755)
    elif kind == "attributes":
        (checkout / ".gitattributes").write_text("*.txt text\n")
    else:
        f.unlink()
        f.symlink_to("staged.txt")
    p = provider(checkout)
    before = (checkout / ".git/index").read_bytes()
    assert not next(f for f in p.diff()["files"] if f["path"] == "a.txt")["stageable"]
    assert (checkout / ".git/index").read_bytes() == before


def test_git07_paths_duplicates_lock(checkout):
    p = provider(checkout)
    change(checkout)
    for path in ("../a.txt", "/etc/passwd", ".git/config"):
        with pytest.raises(Exception, match="path"):
            p.status(paths=[path])
    rr = refs(p)
    with pytest.raises(Exception, match="duplicate"):
        p.stage_hunks([rr[0], rr[0]])
    (checkout / ".git/index.lock").write_bytes(b"external")
    with pytest.raises(Exception, match="locked"):
        p.stage_hunks([rr[0]])
    assert (checkout / ".git/index.lock").read_bytes() == b"external"


def test_catalog_opt_in(checkout, monkeypatch):
    from utility_mcp.measurement import Measurement
    from utility_mcp.server import build_server

    def reject_default_store() -> None:
        raise AssertionError("test must explicitly isolate measurement DB")

    monkeypatch.setattr(Measurement, "from_environment", reject_default_store)
    from utility_mcp.tools import provider_tools

    tools = provider_tools(git_root=checkout)
    assert {t.tid for t in tools if "git" in t.labels} == {
        "git.status.pygit2",
        "git.diff.pygit2",
        "git.inspect_hunk.pygit2",
        "git.stage_hunks.pygit2",
    }
    for t in tools:
        if "git" in t.labels:
            a = t.manifest()["annotations"]
            assert a["readOnlyHint"] == (t.behavior.access.value == "read")
            assert a["openWorldHint"] is False
    measurement = Measurement(checkout.parent / "catalog-measurement.sqlite3")
    try:
        assert build_server(git_root=checkout, measurement=measurement)
    finally:
        measurement.close()


def test_pagination_stale_and_foreign(checkout, tmp_path):
    p = provider(checkout)
    change(checkout)
    (checkout / "new").write_text("new")
    first = p.status(limit=1)
    assert not first["complete"] and first["continuation"]
    assert p.status(limit=1, cursor=first["continuation"])["complete"]
    (checkout / "another").write_text("new")
    with pytest.raises(Exception, match="stale_cursor"):
        p.status(cursor=first["continuation"])
    other = tmp_path / "other"
    git(tmp_path, "clone", "-q", str(checkout), str(other))
    rr = refs(p)
    with pytest.raises(Exception, match="ref"):
        provider(other).stage_hunks(rr)


def test_existing_staged_same_file(checkout):
    p = provider(checkout)
    f = checkout / "a.txt"
    original = f.read_bytes()
    staged = original.replace(b"line 005", b"already staged")
    f.write_bytes(staged)
    git(checkout, "add", "a.txt")
    working = staged.replace(b"line 045", b"new change")
    f.write_bytes(working)
    assert p.stage_hunks(refs(p))["outcome"] == "applied"
    assert git(checkout, "show", ":a.txt") == working
    assert f.read_bytes() == working


@pytest.mark.parametrize("kind", ["insert", "remove", "merged"])
def test_coordinate_changes(checkout, kind):
    p = provider(checkout)
    original = git(checkout, "show", "HEAD:a.txt")
    if kind == "insert":
        working = original.replace(b"line 005\n", b"line 005\ninserted\n").replace(
            b"line 085\n", b"tail\nline 085\n"
        )
        expected = original.replace(b"line 085\n", b"tail\nline 085\n")
        selected = 1
    elif kind == "remove":
        working = original.replace(b"line 005\n", b"").replace(b"line 085\n", b"")
        expected = original.replace(b"line 085\n", b"")
        selected = 1
    else:
        working = original.replace(b"line 005", b"one").replace(b"line 009", b"two")
        expected = working
        selected = 0
    (checkout / "a.txt").write_bytes(working)
    rr = refs(p)
    assert len(rr) == (1 if kind == "merged" else 2)
    assert p.stage_hunks([rr[selected]])["outcome"] == "applied"
    assert git(checkout, "show", ":a.txt") == expected
    assert (checkout / "a.txt").read_bytes() == working


def test_readers_preserve_all_git_metadata(checkout):
    change(checkout)
    p = provider(checkout)
    before = {
        str(f.relative_to(checkout)): f.read_bytes()
        for f in (checkout / ".git").rglob("*")
        if f.is_file()
    }
    p.status()
    refs(p)
    after = {
        str(f.relative_to(checkout)): f.read_bytes()
        for f in (checkout / ".git").rglob("*")
        if f.is_file()
    }
    assert after == before


def test_conflict_index_and_staged_new_ref_refused(checkout):
    import pygit2
    from pygit2.enums import FileMode

    p = provider(checkout)
    change(checkout)
    rr = refs(p)
    repo = pygit2.Repository(str(checkout))
    entry = repo.index["a.txt"]
    repo.index.add_conflict(
        entry,
        entry,
        pygit2.IndexEntry("a.txt", repo.create_blob(b"other\n"), FileMode.BLOB),
    )
    repo.index.write()
    before = (checkout / ".git/index").read_bytes()
    with pytest.raises(Exception, match="stale"):
        p.stage_hunks(rr)
    assert (checkout / ".git/index").read_bytes() == before


def test_diff_file_pagination(checkout):
    change(checkout)
    for name in ("second.txt", "third.txt"):
        (checkout / name).write_bytes(b"old\n")
    git(checkout, "add", "second.txt", "third.txt")
    for name in ("second.txt", "third.txt"):
        (checkout / name).write_bytes(b"new\n")
    p = provider(checkout)
    page = p.diff(limit=1)
    paths = []
    while True:
        paths.extend(f["path"] for f in page["files"])
        if page["complete"]:
            break
        page = p.diff(limit=1, cursor=page["continuation"])
    assert paths == ["a.txt", "second.txt", "third.txt"]


def test_diff_preflight_input_budget(checkout, monkeypatch):
    import utility_mcp.tools.git_operations as operations

    change(checkout)
    monkeypatch.setattr(operations, "MAX_DIFF_BYTES", 100, raising=False)
    with pytest.raises(Exception, match="input_budget"):
        provider(checkout).diff()


@pytest.mark.parametrize("side", ["index", "head"])
def test_diff_rejects_non_blob_object(checkout, monkeypatch, side):
    """Fault-inject inconsistent object metadata without changing the real index."""
    import pygit2
    from pygit2.enums import FileMode

    from utility_mcp.tools.workspace import RWError

    change(checkout)
    p = provider(checkout)
    getter = "_entry" if side == "index" else "_head_entry"
    original = getattr(p, getter)

    def wrong_blob(repo, path):
        if path == "a.txt":
            return repo.head.peel(pygit2.Commit).id, FileMode.BLOB
        return original(repo, path)

    monkeypatch.setattr(p, getter, wrong_blob)
    before = {
        str(f.relative_to(checkout)): f.read_bytes()
        for f in (checkout / ".git").rglob("*")
        if f.is_file()
    }
    working = (checkout / "a.txt").read_bytes()
    with pytest.raises(RWError, match=r"^invalid_git_blob$"):
        p.diff(staged=side == "head", paths=["a.txt"])
    after = {
        str(f.relative_to(checkout)): f.read_bytes()
        for f in (checkout / ".git").rglob("*")
        if f.is_file()
    }
    assert after == before
    assert (checkout / "a.txt").read_bytes() == working


def test_gitlink_does_not_break_ordinary_diff(checkout):
    git(
        checkout,
        "update-index",
        "--add",
        "--cacheinfo",
        "160000," + "a" * 40 + ",submodule",
    )
    change(checkout)
    p = provider(checkout)
    assert p.diff(paths=["a.txt"])["files"][0]["stageable"]
    selected = [
        p.inspect_hunk(h["ref"])["ref"]
        for h in p.diff(paths=["a.txt"])["files"][0]["hunks"]
    ]
    assert p.stage_hunks(selected)["outcome"] == "applied"
    assert b"160000 " + b"a" * 40 in git(checkout, "ls-files", "--stage")


@pytest.mark.parametrize("kind", ["replace", "delete"])
def test_staged_head_side_budget(checkout, monkeypatch, kind):
    import utility_mcp.tools.git_operations as operations

    if kind == "replace":
        (checkout / "a.txt").write_bytes(b"tiny\n")
        git(checkout, "add", "a.txt")
    else:
        git(checkout, "rm", "-q", "a.txt")
    monkeypatch.setattr(operations, "MAX_DIFF_BYTES", 500)
    with pytest.raises(Exception, match="input_budget"):
        provider(checkout).diff(staged=True)


@pytest.mark.parametrize("backend", ["pygit2", "cli"])
def test_asv_fixture_reset_is_repeatable(backend):
    import importlib.util
    from pathlib import Path

    path = Path(__file__).parents[1] / "lab/performance/benchmarks/git_workloads.py"
    spec = importlib.util.spec_from_file_location("git_workloads_test", path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    bench = module.GitOperationsBench()
    bench.setup(backend, 1)
    try:
        for _ in range(3):
            assert bench.case.raw_patch()
            assert bench.case.inspect()
            bench.time_stage_hunks(backend, 1)
            bench.case.verify()
            bench.case.reset()
            assert bench.case.inspect()
        bench.time_task(backend, 1)
    finally:
        bench.teardown(backend, 1)
