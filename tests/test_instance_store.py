import pytest

from utility_mcp.measurement import Measurement

pytestmark = pytest.mark.unit


def test_cutover(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path))
    monkeypatch.delenv("UTILITY_MCP_INSTANCE_MODE", raising=False)
    monkeypatch.delenv("UTILITY_MCP_MEASUREMENT_FILE", raising=False)
    old = tmp_path / "utility-mcp" / "measurement.sqlite3"
    old.parent.mkdir()
    old.write_bytes(b"old history")
    a = Measurement.from_environment()
    b = Measurement.from_environment()
    assert a.path == b.path == old.parent / "production" / old.name
    for meter in (a, b):
        meter.register_names(["exec_tool", "test"])
        meter.record_call("exec_tool", {}, tid="test")
        meter.close()
    assert len(Measurement.from_environment().query_calls()["calls"]) == 2
    assert old.read_bytes() == b"old history"


@pytest.mark.parametrize("mode", ["test", "benchmark", "diagnostic"])
def test_isolation(tmp_path, monkeypatch, mode):
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path))
    monkeypatch.setenv("UTILITY_MCP_INSTANCE_MODE", mode)
    for value in (
        "",
        "relative.db",
        str(tmp_path / "utility-mcp" / "measurement.sqlite3"),
        str(tmp_path / "production" / "live.db"),
    ):
        monkeypatch.setenv("UTILITY_MCP_MEASUREMENT_FILE", value)
        with pytest.raises(ValueError, match="measurement"):
            Measurement.from_environment()
    path = tmp_path / "private.sqlite"
    monkeypatch.setenv("UTILITY_MCP_MEASUREMENT_FILE", str(path))
    assert Measurement.from_environment().path == path
    with pytest.raises(FileExistsError):
        Measurement.from_environment()


@pytest.mark.parametrize("hard", [True, False])
def test_collision(tmp_path, monkeypatch, hard):
    old = tmp_path / "custom.db"
    old.touch()
    new = tmp_path / "production" / old.name
    new.parent.mkdir()
    if hard:
        new.hardlink_to(old)
    else:
        new.symlink_to(old)
    monkeypatch.setenv("UTILITY_MCP_MEASUREMENT_FILE", str(old))
    monkeypatch.setenv("UTILITY_MCP_INSTANCE_MODE", "production")
    with pytest.raises(ValueError, match="measurement"):
        Measurement.from_environment()


def test_observer_and_server_agree_before_first_run(tmp_path, monkeypatch):
    """Run the stdlib-only path resolver without importing the UI server."""
    import runpy
    from pathlib import Path

    targets = runpy.run_path(
        str(Path(__file__).parents[1] / "apps/observer-ui/backend/targets.py")
    )["local_targets"]
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path))
    monkeypatch.delenv("UTILITY_MCP_MEASUREMENT_FILE", raising=False)
    monkeypatch.setenv("UTILITY_MCP_INSTANCE_MODE", "production")
    expected = tmp_path / "utility-mcp/production/measurement.sqlite3"
    assert targets(None)["measurement"].address == str(expected)
    assert not expected.parent.exists()
    assert Measurement.from_environment().path == expected
    custom = tmp_path / "production/custom.db"
    for path in (tmp_path / "custom.db", custom):
        monkeypatch.setenv("UTILITY_MCP_MEASUREMENT_FILE", str(path))
        assert (
            str(Measurement.from_environment().path)
            == targets(None)["measurement"].address
            == str(custom)
        )
    monkeypatch.setenv("UTILITY_MCP_INSTANCE_MODE", "test")
    with pytest.raises(ValueError, match="explicitly"):
        targets(None)
    assert targets(str(custom))["measurement"].address == str(custom)
