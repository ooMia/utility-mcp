import asyncio
from collections import Counter

import pytest

from lab.hmr.generation import Manager
from lab.performance.tunnel import source
from lab.performance.tunnel.__main__ import schedule, write
from lab.performance.tunnel.report import estimates, summarize
from lab.performance.tunnel.scenarios import MODES
from lab.performance.tunnel.stress import jobs, percentiles
from lab.performance.tunnel.transport import Tunnel


@pytest.mark.parametrize(
    ("name", "total"), [("feedback", 1200), ("provider", 750), ("confirm", 3000)]
)
def test_balance(name, total):
    confirm = name == "confirm"
    groups = list(
        schedule(name, 300 if confirm else 30, ("R3", "H0") if confirm else MODES)
    )
    assert sum(map(len, groups)) == total
    counts = Counter()
    for group in groups:
        assert len(set(group)) == len(group)
        positions = Counter()
        for layer, mode, kind in group:
            counts[layer, kind, mode, positions[layer, kind]] += 1
            positions[layer, kind] += 1
    for (layer, _, _, _), count in counts.items():
        assert count == (150 if confirm else 10 if layer == "L1" else 6)


def test_aggregate():
    assert len(list(jobs("load", False))) == 216
    assert "p99" not in percentiles([1] * 9999)
    assert percentiles([1] * 10000)["p99"] == 1
    good = {"ms": 1000, "ok": True}
    live = {"ms": 20, "ok": True}
    values = estimates([(good, live)] * 30, 2)
    assert values["ci95"] == [[980, 980], [0.98, 0.98]]
    assert estimates([(good, dict(live, measurement_missing=True))], 1)["pairs"] == 0


def test_capability_evidence(tmp_path):
    path = tmp_path / "capability"
    path.mkdir()
    write(path / "manifest.json", {"run": {"without_child": False}})
    for i, block in enumerate(schedule("capability", 30, MODES)):
        rows = [
            dict(layer=lvl, arm=m, change=c, id=f"{m}{i}", block=i, ok=True, ms=12)
            for lvl, m, c in block
        ]
        write(path / f"block-{i:03}.json", rows)
    assert summarize(tmp_path, "capability")["complete"]
    rows[0]["id"] = rows[1]["id"]
    write(path / "block-002.json", rows)
    with pytest.raises(ValueError, match="schedule mismatch"):
        summarize(tmp_path, "capability")


def test_trusted_snapshot_only(tmp_path):
    source.publish(tmp_path, "base", "A")
    manager = Manager(tmp_path)
    try:
        for gen, kind in enumerate(("logic", "edit", "dependency", "repeat"), 2):
            source.publish(tmp_path, kind, "B")
            assert manager.activate() == gen
            with manager.pin() as g:
                args, expected = source.oracle(kind)
                assert g.catalog.execute(source.TID, args) == expected
        (tmp_path / "helper.py").write_text("raise RuntimeError")
        with pytest.raises(ValueError, match="snapshot mismatch"):
            manager.activate()
        with manager.pin() as g:
            assert g.id == 5
    finally:
        manager.close()


def test_bad_rpc_id(tmp_path):
    class Response:
        def raise_for_status(self):
            pass

        def json(self):
            return {"result": {}, "id": 999}

    class Client:
        async def post(self, *args, **kwargs):
            return Response()

    client = Tunnel(tmp_path, {})
    client.url = "local"
    client.http = Client()
    with pytest.raises(ValueError, match="invalid rpc"):
        asyncio.run(client.rpc("tools/list", {}))
