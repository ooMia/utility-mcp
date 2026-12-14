# Lab fixtures and trusted CLI inputs; no production policy exceptions.
"""Boundary: lab async admission ↔ actual Catalog handlers.

Real components: Catalog, dispatch, AnyIO workers. Fixtures: Events and temporary files.
Owns: overlap, exclusion, authority, queued validation and cancellation token lifetime.
"""

import asyncio
from threading import Event

import anyio
import pytest

from lab.performance.rf01.admission import Admission
from utility_mcp.registry import MUTATE, READ, AccessMode, Catalog, Tool

pytestmark = pytest.mark.integration


def tool(tid, run, *, write=False, alias=()):
    return Tool(
        tid,
        "fixture",
        (),
        {"type": "object", "additionalProperties": False},
        {},
        run,
        behavior=MUTATE if write else READ,
        aliases=alias,
    )


async def seen(event):
    assert await asyncio.wait_for(asyncio.to_thread(event.wait, 4), 5)


def hold(entered, release, calls):
    def run():
        calls.append("entered")
        entered.set()
        if not release.wait(5):
            raise TimeoutError("fixture release deadline")
        return {"ok": True}

    return run


def test_independent_actual_handlers_overlap():
    async def case():
        releases = Event()
        a, b = Event(), Event()
        c = Catalog(
            None, (tool("a", hold(a, releases, [])), tool("b", hold(b, releases, [])))
        )
        gate = Admission(c, {"a": "a", "b": "b"}, cap=2)
        tasks = [
            asyncio.create_task(gate.execute(x, {}, AccessMode.READ))
            for x in ("a", "b")
        ]
        try:
            await seen(a)
            await seen(b)
            assert gate.workers.borrowed_tokens == 2
        finally:
            releases.set()
            results = await asyncio.wait_for(asyncio.gather(*tasks), 6)
        assert all(not r.is_error for r in results)

    asyncio.run(case())


@pytest.mark.parametrize("cap", [1, 2, 4, 8])
def test_domain_exclusion_and_global_cap(cap):
    async def case():
        entered, release = Event(), Event()
        c = Catalog(
            None,
            (tool("a", hold(entered, release, [])), tool("b", lambda: {"ok": True})),
        )
        queued = asyncio.Event()
        gate = Admission(
            c,
            {"a": "same", "b": "same"},
            cap=cap,
            on_phase=lambda p, t: queued.set() if p == "queued" and t == "b" else None,
        )
        first = asyncio.create_task(gate.execute("a", {}, None))
        await seen(entered)
        second = asyncio.create_task(gate.execute("b", {}, None))
        await asyncio.wait_for(queued.wait(), 4)
        assert gate.peak_workers == 1
        release.set()
        await asyncio.wait_for(asyncio.gather(first, second), 5)
        assert gate.peak_workers <= cap

    asyncio.run(case())


def test_alias_legacy_access_and_schema_parity():
    async def case():
        calls = []
        c = Catalog(
            None,
            (
                tool(
                    "writer",
                    lambda: calls.append(1) or {"ok": True},
                    write=True,
                    alias=("old",),
                ),
            ),
        )
        gate = Admission(c, {"writer": "write"}, cap=2)
        for tid in ("writer", "old"):
            denied = await gate.execute(tid, {}, AccessMode.READ)
            assert denied.structured_content == {"error": "access_denied"}
        assert calls == []
        for tid in ("writer", "old"):
            for access in (None, AccessMode.WRITE):
                assert not (await gate.execute(tid, {}, access)).is_error
        assert len(calls) == 4
        assert (await gate.execute("old", {"extra": 1}, None)).structured_content == {
            "error": "invalid_args"
        }
        assert (await gate.execute("missing", {}, None)).structured_content == {
            "error": "unknown_tool"
        }
        assert len(calls) == 4

    asyncio.run(case())


def test_queued_activation_rechecked(tmp_path):
    async def case():
        active = tmp_path / "active.json"
        active.write_text('["a","b"]')
        entered, release = Event(), Event()
        calls = []
        c = Catalog(
            active,
            (
                tool("a", hold(entered, release, [])),
                tool("b", lambda: calls.append(1) or {}),
            ),
        )
        queued = asyncio.Event()
        gate = Admission(
            c,
            {"a": "same", "b": "same"},
            cap=2,
            on_phase=lambda p, t: queued.set() if p == "queued" and t == "b" else None,
        )
        first = asyncio.create_task(gate.execute("a", {}, None))
        await seen(entered)
        second = asyncio.create_task(gate.execute("b", {}, None))
        await asyncio.wait_for(queued.wait(), 4)
        active.write_text('["a"]')
        release.set()
        await first
        assert (await second).structured_content == {"error": "unknown_tool"}
        assert calls == []

    asyncio.run(case())


@pytest.mark.parametrize("kind", ["native", "scope", "timeout"])
def test_running_cancellation_retains_tokens_until_actual_mutation(kind, tmp_path):
    async def case():
        entered, release = Event(), Event()
        draining = asyncio.Event()
        target = tmp_path / "bytes"
        target.write_bytes(b"before")

        def run():
            entered.set()
            if not release.wait(5):
                raise TimeoutError("release")
            target.write_bytes(b"after")
            return {"ok": True}

        c = Catalog(None, (tool("a", run, write=True),))
        gate = Admission(
            c,
            {"a": "a"},
            cap=1,
            on_phase=lambda p, t: draining.set() if p == "draining" else None,
        )
        scopes = []

        async def invoke():
            if kind == "native":
                return await gate.execute("a", {}, None)
            with anyio.CancelScope() as scope:
                scopes.append(scope)
                return await gate.execute("a", {}, None)

        first = asyncio.create_task(invoke())
        await seen(entered)
        if kind == "native":
            first.cancel()
        elif kind == "scope":
            scopes[0].cancel()
        else:
            scopes[0].deadline = anyio.current_time()
        await asyncio.wait_for(draining.wait(), 4)
        assert gate.workers.borrowed_tokens == 1
        assert gate.domains["a"].locked()
        assert target.read_bytes() == b"before"
        if kind == "native":
            first.cancel()
        release.set()
        await asyncio.wait_for(asyncio.gather(first, return_exceptions=True), 5)
        assert target.read_bytes() == b"after"
        assert gate.workers.borrowed_tokens == 0
        assert not gate.domains["a"].locked()

    asyncio.run(case())


def test_queued_cancellation_does_not_invoke_handler():
    async def case():
        entered, release = Event(), Event()
        queued = asyncio.Event()
        calls = []
        c = Catalog(
            None,
            (
                tool("a", hold(entered, release, [])),
                tool("b", lambda: calls.append(1) or {}),
            ),
        )
        gate = Admission(
            c,
            {"a": "same", "b": "same"},
            cap=1,
            on_phase=lambda p, t: queued.set() if p == "queued" and t == "b" else None,
        )
        first = asyncio.create_task(gate.execute("a", {}, None))
        await seen(entered)
        second = asyncio.create_task(gate.execute("b", {}, None))
        await asyncio.wait_for(queued.wait(), 4)
        second.cancel()
        await asyncio.gather(second, return_exceptions=True)
        release.set()
        await first
        assert calls == []

    asyncio.run(case())


@pytest.mark.parametrize("cap", [1, 2, 4, 8])
def test_independent_domains_never_exceed_global_worker_cap(cap):
    async def case():
        release = Event()
        entered = [Event() for _ in range(cap + 1)]
        queued = asyncio.Event()
        tids = [str(i) for i in range(cap + 1)]
        c = Catalog(
            None,
            tuple(
                tool(tid, hold(entered[i], release, [])) for i, tid in enumerate(tids)
            ),
        )
        gate = Admission(
            c,
            {x: x for x in tids},
            cap=cap,
            on_phase=lambda p, t: (
                queued.set() if p == "queued" and t == tids[-1] else None
            ),
        )
        tasks = [asyncio.create_task(gate.execute(tid, {}, None)) for tid in tids]
        try:
            for e in entered[:cap]:
                await seen(e)
            await asyncio.wait_for(queued.wait(), 4)
            assert not entered[-1].is_set()
            assert gate.workers.borrowed_tokens == cap
            assert gate.peak_workers == cap
        finally:
            release.set()
            await asyncio.wait_for(asyncio.gather(*tasks), 6)
        assert gate.peak_workers == cap

    asyncio.run(case())


def test_total_outstanding_bound_and_recovery():
    async def case():
        release, entered = Event(), Event()
        queued = asyncio.Event()
        c = Catalog(
            None,
            (tool("a", hold(entered, release, [])), tool("b", lambda: {"ok": True})),
        )
        gate = Admission(
            c,
            {"a": "same", "b": "same"},
            cap=1,
            queue_limit=1,
            on_phase=lambda p, t: queued.set() if p == "queued" and t == "b" else None,
        )
        first = asyncio.create_task(gate.execute("a", {}, None))
        await seen(entered)
        second = asyncio.create_task(gate.execute("b", {}, None))
        await asyncio.wait_for(queued.wait(), 4)
        assert (await gate.execute("b", {}, None)).structured_content == {
            "error": "resource_exhausted"
        }
        release.set()
        await asyncio.gather(first, second)
        assert not (await gate.execute("b", {}, None)).is_error

    asyncio.run(case())


def structured(result):
    content = result.structured_content
    assert isinstance(content, dict)
    return content


@pytest.mark.parametrize("mode", ["B0", "B1", "B2"])
def test_real_server_symbols_bytes_replay_and_observation(mode, tmp_path):
    import sqlite3
    from hashlib import sha256

    from lab.performance.rf01.server import Experiment
    from utility_mcp.measurement import Measurement

    async def case():
        source = b"def target(): return 1\r\n"
        target = tmp_path / "a.py"
        target.write_bytes(source)
        meter = Measurement(tmp_path / "meter.sqlite3")
        ex = Experiment(mode, 2, tmp_path, meter)
        service = ex.build()
        calls = 0

        async def call(tid, args, endpoint="exec_read_tool"):
            nonlocal calls
            calls += 1
            return await service.call_tool(endpoint, {"tid": tid, "args": args})

        try:
            result = await call("search", {"path": "a.py", "name": "target"})
            sid = structured(result)["matches"][0]["symbol_id"]
            inspected = await call("inspect", {"symbol_id": sid})
            ref = structured(inspected)["edit_ref"]
            args = {
                "edit_ref": ref,
                "replacement": "def target(): return 2\r\n",
                "request_id": "one",
            }
            denied = await call("edit", args)
            assert structured(denied) == {"error": "access_denied"}
            assert target.read_bytes() == source
            edited = await call("fs.write.symbols.edit", args, "exec_write_tool")
            assert not edited.is_error
            after = target.stat()
            replay = await call("edit", args, "exec_tool")
            assert structured(replay) == structured(edited)
            assert (
                target.stat().st_ino == after.st_ino
                and target.stat().st_mtime_ns == after.st_mtime_ns
            )
            assert target.read_bytes() == b"def target(): return 2\r\n"
            inspected = await call("inspect", {"path": "a.py"})
            assert (
                structured(inspected)["version"]
                == sha256(target.read_bytes()).hexdigest()
            )
            receipt = await call(
                "inspect_change",
                {"receipt_id": structured(edited)["receipt_id"]},
            )
            assert structured(receipt)["syntax_valid"]
            responses = await asyncio.gather(
                *(call("inspect", {"path": "a.py"}) for _ in range(32))
            )
            assert all(not r.is_error for r in responses)
            stats = "measurement.read.statistics"
            assert (
                ex.classification[stats] == ex.classification["measurement.read.calls"]
            )
            report = await call(stats, {"view": "summary"})
            assert structured(report)["provenance"]["scope"] == "injected"
            denied = await call(stats, {}, "exec_write_tool")
            assert structured(denied) == {"error": "access_denied"}
        finally:
            meter.close()
        with sqlite3.connect(meter.path) as db:
            assert db.execute("select count(*) from calls").fetchone()[0] == calls
            assert db.execute("select count(*) from responses").fetchone()[0] == calls
            assert db.execute("pragma foreign_key_check").fetchall() == []
        assert ex.peak <= 1

    asyncio.run(case())


def test_query_large_oracle_rejects_small_results():
    from lab.performance.rf01.matrix import verify

    with pytest.raises(AssertionError):
        verify("query-large", {"calls": [{}]})


def test_b1_actual_worker_telemetry(tmp_path):
    from lab.performance.rf01.server import Experiment
    from utility_mcp.measurement import Measurement

    async def case():
        meter = Measurement(tmp_path / "meter.sqlite3")
        experiment = Experiment("B1", 2, tmp_path, meter)
        service = experiment.build()
        try:
            await service.call_tool(
                "exec_read_tool",
                {
                    "tid": "calendar.nth_weekday_of_month",
                    "args": {
                        "year": 2026,
                        "month": 12,
                        "ordinal": 2,
                        "weekday": "wednesday",
                    },
                },
            )
            assert experiment.summary()["peak_worker"] == 1
        finally:
            meter.close()

    asyncio.run(case())


def test_actual_symbols_read_write_competition(tmp_path):
    from dataclasses import replace

    from lab.performance.rf01.server import Experiment
    from utility_mcp.measurement import Measurement

    async def case():
        target = tmp_path / "a.py"
        before = b"def target(): return 1\n"
        after = b"def target(): return 2\n"
        target.write_bytes(before)
        meter = Measurement(tmp_path / "meter.sqlite3")
        experiment = Experiment("B2", 2, tmp_path, meter)
        service = experiment.build()

        async def call(tid, args, endpoint="exec_read_tool"):
            return await service.call_tool(endpoint, {"tid": tid, "args": args})

        try:
            searched = await call("search", {"path": "a.py", "name": "target"})
            sid = structured(searched)["matches"][0]["symbol_id"]
            observed = await call("inspect", {"symbol_id": sid})
            ref = structured(observed)["edit_ref"]
            entered, release = Event(), Event()
            queued = asyncio.Event()
            original = experiment.actual_catalog.tools["fs.read.symbols.inspect"]

            def controlled(**args):
                entered.set()
                if not release.wait(5):
                    raise TimeoutError("reader release")
                return original.run(**args)

            experiment.actual_catalog.tools[original.tid] = replace(
                original, run=controlled
            )
            assert experiment.gate is not None
            experiment.gate.on_phase = lambda p, t: (
                queued.set() if p == "queued" and t == "fs.write.symbols.edit" else None
            )
            read = asyncio.create_task(call("inspect", {"path": "a.py"}))
            await seen(entered)
            args = {
                "edit_ref": ref,
                "replacement": after.decode(),
                "request_id": "race",
            }
            write = asyncio.create_task(call("edit", args, "exec_write_tool"))
            await asyncio.wait_for(queued.wait(), 4)
            assert target.read_bytes() == before
            release.set()
            read_result, write_result = await asyncio.gather(read, write)
            assert structured(read_result)["source"].encode() == before
            assert not write_result.is_error
            assert target.read_bytes() == after
        finally:
            meter.close()

    asyncio.run(case())


def test_control_endpoint_schema_parity(tmp_path):
    from lab.performance.rf01.server import Experiment
    from utility_mcp.measurement import Measurement

    async def case():
        surfaces = []
        for mode in ("B0", "B1", "B2"):
            meter = Measurement(tmp_path / (mode + ".sqlite3"))
            try:
                service = Experiment(mode, 2, tmp_path, meter).build()
                surfaces.append(
                    {
                        t.name: (t.parameters, t.annotations)
                        for t in await service.list_tools()
                    }
                )
            finally:
                meter.close()
        assert surfaces[0] == surfaces[1] == surfaces[2]

    asyncio.run(case())


def test_b2_error_serialization_and_observer_failure_isolation(tmp_path, monkeypatch):
    from dataclasses import replace

    from lab.performance.rf01.server import Experiment
    from utility_mcp.measurement import Measurement

    async def case():
        meter = Measurement(tmp_path / "meter.sqlite3")
        experiment = Experiment("B2", 2, tmp_path, meter)
        service = experiment.build()
        tid = "fs.read.symbols.inspect"
        original = experiment.actual_catalog.tools[tid]

        async def call():
            return await service.call_tool(
                "exec_read_tool", {"tid": tid, "args": {"path": "a.py"}}
            )

        def fail(**args):
            raise KeyError("handler fault")

        try:
            experiment.actual_catalog.tools[tid] = replace(original, run=fail)
            assert (await call()).structured_content == {
                "error": "tool_execution_failed"
            }
            experiment.actual_catalog.tools[tid] = replace(
                original, run=lambda **args: {"bad": float("nan")}
            )
            assert (await call()).structured_content == {
                "error": "tool_execution_failed"
            }
            experiment.actual_catalog.tools[tid] = replace(
                original, run=lambda **args: {"ok": True}
            )

            def observer_fail(*args, **kwargs):
                raise OSError("isolated recorder fault")

            with monkeypatch.context() as patcher:
                patcher.setattr(meter, "record_response", observer_fail)
                assert (await call()).structured_content == {"ok": True}
            assert (await call()).structured_content == {"ok": True}
        finally:
            meter.close()

    asyncio.run(case())


def test_cancelled_before_child_starts_releases_outstanding_reservation(monkeypatch):
    import lab.performance.rf01.admission as module

    async def case():
        gate = Admission(
            Catalog(None, (tool("a", lambda: {"ok": True}),)),
            {"a": "a"},
            cap=1,
            queue_limit=1,
        )
        create = asyncio.create_task

        def cancelled_child(coro):
            task = create(coro)
            task.cancel()
            return task

        with monkeypatch.context() as patcher:
            patcher.setattr(module.asyncio, "create_task", cancelled_child)
            with pytest.raises(asyncio.CancelledError):
                await gate.execute("a", {}, None)
        assert gate.pending == 0
        assert not (await gate.execute("a", {}, None)).is_error

    asyncio.run(case())
