import runpy
from pathlib import Path

import pytest

cli = runpy.run_path(str(Path(__file__).resolve().parents[1] / "utility"))
resolve = cli["resolve"]


def test_nested():
    assert (
        resolve({"a": {"b": "${a.c}/db", "c": "${a.d}", "d": "root"}})["a"]["b"]
        == "root/db"
    )


@pytest.mark.parametrize("value", ["${a.b}", "${a.missing}", "${a.b"])
def test_invalid(value):
    with pytest.raises((ValueError, KeyError)):
        resolve({"a": {"b": value}})


def test_workspace_isolation():
    compose = (cli["ROOT"] / "deploy/compose.isolated.yaml").read_text()
    assert "workspace:/workspace" in compose
    assert "UTILITY_WORKSPACE" not in compose
    assert "docker.sock" not in compose


def test_historical_compose_stays_separate():
    root = cli["ROOT"]
    legacy = (root / "compose.yaml").read_text()
    assert "utility-mcp:production" in legacy
    assert "UTILITY_WORKSPACE" in legacy
    assert "compose-profile.yaml" in legacy
    isolated = (root / "deploy/compose.isolated.yaml").read_text()
    assert "name: utility-isolated" in isolated
    assert "read_only: true" in isolated
    assert "UTILITY_MCP_HMR" not in legacy + isolated
    assert (
        "UTILITY_MCP_INSTANCE_MODE: production" in legacy
        and "UTILITY_MCP_INSTANCE_MODE: production" in isolated
    )


@pytest.fixture
def release(tmp_path, monkeypatch):
    namespace = cli["activate"].__globals__
    monkeypatch.setitem(namespace, "STATE", tmp_path)
    monkeypatch.setitem(namespace, "output", lambda *args: "")
    candidate = tmp_path / ("c" * 40 + "-candidate")
    candidate.mkdir()
    (candidate / "compose.json").write_text("{}")
    return namespace, candidate


@pytest.mark.parametrize("previous", [False, True])
def test_failed_activation_retains_previous_or_cleans_only_new_project(
    release, previous, monkeypatch
):
    namespace, candidate = release
    active = candidate.parent / "active"
    old = candidate.parent / ("a" * 40 + "-previous")
    if previous:
        old.mkdir()
        (old / "compose.json").write_text("{}")
        active.symlink_to(old)
    actions = []

    def compose(folder, *args):
        actions.append((folder, args))
        if folder == candidate and args[0] == "up":
            raise RuntimeError("health failed")

    monkeypatch.setitem(namespace, "compose", compose)
    with pytest.raises(RuntimeError, match="health failed"):
        cli["activate"](candidate, 120)
    assert actions[0][0] == candidate
    assert "--wait" in actions[0][1]
    assert len(actions) == 2
    if previous:
        assert active.resolve() == old
        assert actions[1] == (old, actions[0][1])
    else:
        assert not active.is_symlink()
        assert actions[1] == (candidate, ("down",))


def test_activation_refuses_running_legacy_then_switches_after_health(
    release, monkeypatch
):
    namespace, candidate = release
    called = []
    monkeypatch.setitem(namespace, "compose", lambda *args: called.append(args))
    monkeypatch.setitem(
        namespace, "output", lambda *args: "legacy" if "-q" in args else ""
    )
    with pytest.raises(ValueError, match="legacy"):
        cli["activate"](candidate, 120)
    assert called == []
    monkeypatch.setitem(namespace, "output", lambda *args: "")
    cli["activate"](candidate, 120)
    assert cli["active_release"]() == candidate
    assert len(called) == 1


def test_development_commands_are_isolated(tmp_path, monkeypatch):
    namespace = cli["development"].__globals__
    config = {
        "observer": {"measurement_db": str(tmp_path / "measurement.sqlite3")},
        "paths": {"state": str(tmp_path)},
    }
    monkeypatch.setitem(namespace, "load", lambda _: config)
    monkeypatch.setitem(namespace, "run", lambda *args, **kw: None)
    monkeypatch.setenv("UTILITY_MCP_HMR", "1")
    monkeypatch.setenv("UTILITY_MCP_RW_ROOT", "/forbidden")
    monkeypatch.setenv("UTILITY_MCP_ENABLED_FILE", str(tmp_path / "allow.json"))
    monkeypatch.setenv("CONTROL_PLANE_API_KEY", "sentinel")
    commands = []
    monkeypatch.setattr(namespace["os"], "execve", lambda *cmd: commands.append(cmd))
    monkeypatch.setattr(namespace["shutil"], "which", lambda _: "/bin/tunnel-client")
    cli["development"](["mcp"])
    cli["development"](["tunnel", "--hmr"])
    for _, _command, env in commands:
        assert "UTILITY_MCP_RW_ROOT" not in env
        assert "CONTROL_PLANE_API_KEY" not in env
        assert env["UTILITY_MCP_ENABLED_FILE"] == str(tmp_path / "allow.json")
        assert env["UTILITY_MCP_INSTANCE_MODE"] == "development"
        assert (
            env["UTILITY_MCP_MEASUREMENT_FILE"] == config["observer"]["measurement_db"]
        )
    assert commands[0][2]["UTILITY_MCP_HMR"] == "0"
    assert commands[1][2]["UTILITY_MCP_HMR"] == "1"
    assert commands[1][1][1:3] == ["dev", "proxy"]
    assert commands[1][1].count("127.0.0.1:0") == 2


def test_new_volume_initialization_preserves_index_on_reentry(tmp_path):
    import subprocess

    from utility_mcp.tools.git_operations import GitOperations

    root = tmp_path / "workspace"
    root.mkdir()
    script = (cli["ROOT"] / "deploy/start-workspace").read_text()
    isolated = script.replace("= /workspace", '= "$PWD"')

    def launch():
        subprocess.run(  # noqa: S603
            ["/bin/sh", "-c", isolated, "start-workspace", "true"],
            cwd=root,
            check=True,
        )

    launch()
    assert GitOperations(root).status()["entries"] == []
    marker = root / "marker"
    marker.write_text("staged")
    subprocess.run(["git", "add", "marker"], cwd=root, check=True)  # noqa: S607
    index = root / ".git/index"
    staged = index.read_bytes()
    marker.write_text("unstaged")
    launch()
    assert index.read_bytes() == staged
    assert marker.read_text() == "unstaged"
    index.unlink()
    with pytest.raises(subprocess.CalledProcessError):
        launch()
    assert not index.exists()
