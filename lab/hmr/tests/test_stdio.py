import asyncio

from lab.performance.p5.runner import trial


def test_live():
    for change in ("add", "edit", "schema-error", "provider-error"):
        r = asyncio.run(trial(change, "hmr", True))
        assert r["ok"], r
        assert len(r["pids"]) == r["initializes"] == 1
        assert not r["misses"]


def test_restart_uses_distinct_measurement_files():
    result = asyncio.run(trial("schema-error", "restart"))
    assert result["ok"], result
    assert result["persisted"] == result["calls"] > 0
    assert len(result["pids"]) == 3
    assert result["initializes"] == 2
    assert result["startup_errors"] == [["SchemaError"]]


def test_controlled_delay(monkeypatch):
    from lab.performance.p5 import runner

    apply = runner.apply

    async def delayed(*args):
        await asyncio.sleep(0.05)
        await apply(*args)

    monkeypatch.setattr(runner, "apply", delayed)
    result = asyncio.run(trial("add", "hmr"))
    assert result["ok"], result
    assert result["save_to_success_ms"] >= 50
