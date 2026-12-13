import asyncio
import json
from dataclasses import replace

import pytest
from jsonschema import SchemaError, ValidationError

from lab.hmr import generation as g
from utility_mcp.registry import (
    MUTATE,
    AccessDeniedError,
    AccessMode,
    Effect,
    InvalidToolArgumentsError,
    ToolBehavior,
    ToolUnavailableError,
    World,
)


def save(root, kind="base", revision="A"):
    (root / "candidate.json").write_text(json.dumps(dict(kind=kind, token=revision)))


@pytest.fixture
def manager(tmp_path):
    save(tmp_path)
    instance = g.Manager(tmp_path)
    yield instance
    instance.close()


def test_new_handler_and_edit(manager, tmp_path):
    with manager.pin() as a:
        with pytest.raises(ToolUnavailableError):
            a.catalog.execute("fixture.hmr.read", {"text": "abc"})
        save(tmp_path, "add", "B")
        manager.activate()
        with manager.pin() as b:
            assert b.catalog.execute("fixture.hmr.read", {"text": "abc"}) == {
                "echo": "abc",
                "token": "B",
            }
            assert b.catalog.execute("fixture.stable", {}) == {"ok": True}
        save(tmp_path, "edit", "C")
        manager.activate()
        with manager.pin() as c:
            with pytest.raises(InvalidToolArgumentsError):
                c.catalog.execute("fixture.edit", {"text": "abc"})
            assert c.catalog.execute("fixture.edit", {"value": "abc"}) == {
                "echo": "abc",
                "token": "C",
            }
            with pytest.raises(AccessDeniedError):
                c.catalog.execute("fixture.stable", {}, access=AccessMode.WRITE)
        assert a.catalog.execute("fixture.edit", {"text": "abc"}) == {
            "token": "A",
            "echo": "abc",
        }
    with pytest.raises(RuntimeError, match="closed"):
        a.catalog.execute("fixture.stable", {})


@pytest.mark.parametrize(
    ("kind", "error"),
    [
        ("malformed", ValueError),
        ("invalid", ValueError),
        ("schema-error", SchemaError),
        ("provider-error", ImportError),
    ],
)
def test_rejection(manager, tmp_path, kind, error):
    save(tmp_path, kind)
    if kind == "malformed":
        (tmp_path / "candidate.json").write_text("{")
    with pytest.raises(error):
        manager.activate()
    assert_still_active(manager)


def assert_still_active(manager):
    with manager.pin() as current:
        assert current.id == 1
        assert current.catalog.execute("fixture.stable", {}) == {"ok": True}
        assert not current.catalog.search("fixture.hmr.read")


@pytest.mark.parametrize(
    ("change", "error"),
    [
        (dict(aliases=("fixture.stable",)), ValueError),
        (dict(tid="fixture.stable"), ValueError),
        (dict(aliases=("exec_tool",)), ValueError),
        (dict(tid="list_tools"), ValueError),
        (dict(example_args={}), ValidationError),
        (dict(behavior=MUTATE), ValueError),
        (dict(behavior=ToolBehavior(Effect.READ, World.OPEN)), ValueError),
    ],
)
def test_reject_before_execution(manager, tmp_path, monkeypatch, change, error):
    save(tmp_path, "add")
    original = g._tools

    def malformed(*args):
        *others, new = original(*args)
        return (*others, replace(new, run=lambda **kw: pytest.fail("ran"), **change))

    monkeypatch.setattr(g, "_tools", malformed)
    with pytest.raises(error):
        manager.activate()
    assert_still_active(manager)


def test_cancel_and_drain(manager, tmp_path):
    async def run():
        started = asyncio.Event()

        async def invocation():
            with manager.pin() as gen:
                started.set()
                await asyncio.Event().wait()
            return gen

        with manager.pin() as old:
            task = asyncio.create_task(invocation())
            await started.wait()
            save(tmp_path, "add")
            manager.activate()
            save(tmp_path)
            manager.activate()
            manager.close()
            with pytest.raises(RuntimeError, match="closed"), manager.pin():
                pytest.fail("admitted after close")
        assert not old.provider.closed
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
        assert old.provider.closed
        assert manager.completed == [1, 1]

    asyncio.run(run())


def test_concurrent_handler_pins_a1_through_b_and_a2(manager, tmp_path):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Event

    admitted = Event()
    release = Event()

    def delayed():
        with manager.pin() as old:
            admitted.set()
            assert release.wait(5)
            return old.catalog.execute("fixture.edit", {"text": "test"})

    with ThreadPoolExecutor(1) as pool:
        job = pool.submit(delayed)
        try:
            assert admitted.wait(5)
            save(tmp_path, "add", "B")
            manager.activate()
            with manager.pin() as second:
                assert second.catalog.execute("fixture.edit", {"text": "test"}) == {
                    "echo": "test",
                    "token": "B",
                }
            save(tmp_path)
            manager.activate()
            with manager.pin() as latest:
                assert latest.catalog.execute("fixture.edit", {"text": "test"}) == {
                    "echo": "test",
                    "token": "A",
                }
        finally:
            release.set()
        assert job.result() == {"echo": "test", "token": "A"}
        assert manager.completed == [2, 3, 1]


def test_active_while_preparing_broken_candidate(manager, tmp_path, monkeypatch):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Event

    started = Event()
    release = Event()
    attempted = []

    def broken(provider, kind):
        attempted.append(provider)
        started.set()
        assert release.wait(5)
        raise ValueError("abort")

    monkeypatch.setattr(g, "_tools", broken)
    save(tmp_path, "add")
    with ThreadPoolExecutor(1) as pool:
        job = pool.submit(manager.activate)
        try:
            assert started.wait(5)
            assert_still_active(manager)
        finally:
            release.set()
        with pytest.raises(ValueError, match="abort"):
            job.result()
        assert attempted[0].closed
        assert_still_active(manager)


def test_candidate_cannot_choose_external_source(manager, tmp_path):
    (tmp_path / "candidate.json").write_text(
        '{"token":"B","kind":"add","provider":"../module.py"}'
    )
    with pytest.raises(ValueError, match="invalid candidate"):
        manager.activate()
    assert_still_active(manager)


def test_workspace_and_legacy_policy_survive_rejection(tmp_path, monkeypatch):
    from utility_mcp.execution import dispatch
    from utility_mcp.tools.workspace import Workspace

    root = tmp_path / "workspace"
    root.mkdir()
    (tmp_path / "outside").write_text("outside")
    workspace = Workspace(root)
    original = g._tools
    called = []

    def restricted():
        called.append("provider")
        workspace.read("../outside")
        pytest.fail("escaped")

    def tools(*args):
        stable, *others = original(*args)
        return (replace(stable, run=restricted), *others)

    monkeypatch.setattr(g, "_tools", tools)
    save(tmp_path)
    live = g.Manager(tmp_path)
    for i in (0, 1):
        with live.pin() as gen:
            assert gen.id == 1
            denied = dispatch(gen.catalog, "fixture.stable", {}, AccessMode.WRITE)
            assert denied.structured_content == {"error": "access_denied"}
            assert len(called) == 2 * i
            for access in (None, AccessMode.READ):
                result = dispatch(gen.catalog, "fixture.stable", {}, access)
                assert result.structured_content == {"error": "invalid_path"}
        save(tmp_path, "provider-error")
        with pytest.raises(ImportError):
            live.activate()
    live.close()
