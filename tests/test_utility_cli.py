"""CLI configuration and deployment commands with isolated state and a stubbed Docker CLI."""

import runpy
from pathlib import Path

import pytest

pytestmark = pytest.mark.unit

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


def test_historical_compose_stays_separate():
    root = cli["ROOT"]
    legacy = (root / "compose.yaml").read_text()
    assert "utility-mcp:production" in legacy
    assert "UTILITY_WORKSPACE" in legacy
    assert "compose-profile.yaml" in legacy
    isolated = (root / "deploy/compose.isolated.yaml").read_text()
    assert "workspace:/workspace" in isolated
    assert "UTILITY_WORKSPACE" not in isolated
    assert "docker.sock" not in isolated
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


def test_previous_development_default_preserves_private_config_and_data(tmp_path):
    root = cli["ROOT"]
    script = tmp_path / "utility"
    script.write_bytes((root / "utility").read_bytes())
    profile = tmp_path / "config/development.toml"
    profile.parent.mkdir()
    template = (root / "config/development.example.toml").read_text()
    profile.with_suffix(".example.toml").write_text(template)
    previous = template.replace(
        "${paths.state}/measurement.sqlite3",
        "${paths.state}/production/measurement.sqlite3",
    )
    profile.write_text(previous)
    load = runpy.run_path(str(script))["load"]
    config = load("dev")
    state = tmp_path / ".runtime/development"
    for section in ("mcp", "observer"):
        assert config[section]["measurement_db"] == str(state / "measurement.sqlite3")
    assert profile.read_text() == previous
    old_store = state / "production/measurement.sqlite3"
    old_store.parent.mkdir(parents=True)
    old_store.write_bytes(b"existing history")
    with pytest.raises(ValueError, match="storage boundary"):
        load("dev")
    assert old_store.read_bytes() == b"existing history"
    assert profile.read_text() == previous


@pytest.fixture
def first_run(tmp_path, monkeypatch):
    root = tmp_path / "checkout"
    (root / "config").mkdir(parents=True)
    for source in (cli["ROOT"] / "config").glob("*.example.toml"):
        (root / "config" / source.name).write_bytes(source.read_bytes())
    (root / "utility").write_bytes((cli["ROOT"] / "utility").read_bytes())
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.delenv("CONTROL_PLANE_TUNNEL_ID", raising=False)
    monkeypatch.delenv("UTILITY_MCP_TUNNEL_KEY_FILE", raising=False)
    return runpy.run_path(str(root / "utility"))


def test_no_init_or_generated_settings_needed(first_run):
    root = first_run["ROOT"]
    dev = first_run["load"]("dev")
    assert dev["mcp"]["measurement_db"] == str(
        root / ".runtime/development/measurement.sqlite3"
    )
    assert not (root / "config/development.toml").exists()
    with pytest.raises(ValueError, match="CONTROL_PLANE_TUNNEL_ID"):
        first_run["load"]("prod")


def test_discover_only_unambiguous_production_id(
    first_run, tmp_path, monkeypatch, capsys
):
    private = tmp_path / ".config/utility-mcp"
    private.mkdir(parents=True)
    (private / "runtime.key").write_text("fixture-only")
    profile = private / "compose-profile.yaml"
    profile.write_text(
        'control_plane:\n  base_url: https://api.openai.com\n  tunnel_id: "tunnel_example"\n'
    )
    assert first_run["load"]("prod")["tunnel"]["tunnel_id"] == "tunnel_example"
    first_run["show_config"]("show", "prod")
    output = capsys.readouterr().out
    assert "tunnel_example" not in output and "fixture-only" not in output
    second = private.parent / "tunnel-client/utility-mcp.yaml"
    second.parent.mkdir()
    second.write_text(profile.read_text().replace("tunnel_example", "tunnel_other"))
    with pytest.raises(ValueError, match="CONTROL_PLANE_TUNNEL_ID"):
        first_run["load"]("prod")
    monkeypatch.setenv("CONTROL_PLANE_TUNNEL_ID", "tunnel_selected")
    assert first_run["load"]("prod")["tunnel"]["tunnel_id"] == "tunnel_selected"
    assert not (first_run["ROOT"] / "config/production.toml").exists()


def test_private_production_settings_win(first_run, tmp_path, monkeypatch):
    folder = first_run["ROOT"] / "config"
    source = (folder / "production.example.toml").read_text()
    key = tmp_path / "local.key"
    key.write_text("test")
    profile = source.replace("REPLACE_WITH_TUNNEL_ID", "tunnel_configured").replace(
        "${HOME}/.config/utility-mcp/runtime.key", str(key)
    )
    (folder / "production.toml").write_text(profile)
    monkeypatch.setenv("CONTROL_PLANE_TUNNEL_ID", "tunnel_ambient")
    monkeypatch.setenv("UTILITY_MCP_TUNNEL_KEY_FILE", "/ignored")
    settings = first_run["load"]("prod")["tunnel"]
    assert settings["tunnel_id"] == "tunnel_configured"
    assert settings["key_file"] == str(key)
    assert (folder / "production.toml").read_text() == profile


def test_onboarding_rejects_empty_and_checkout_credentials(
    first_run, tmp_path, monkeypatch
):
    monkeypatch.setenv("CONTROL_PLANE_TUNNEL_ID", "tunnel_example")
    for key, data in [(tmp_path / "empty", ""), (first_run["ROOT"] / "unsafe", "test")]:
        key.write_text(data)
        monkeypatch.setenv("UTILITY_MCP_TUNNEL_KEY_FILE", str(key))
        with pytest.raises(ValueError, match="key"):
            first_run["load"]("prod")


def test_missing_uv_rejects_modified_download(first_run, monkeypatch):
    from io import BytesIO

    namespace = first_run["ensure_uv"].__globals__
    monkeypatch.setattr(namespace["shutil"], "which", lambda _: None)
    monkeypatch.setattr(
        namespace["os"], "uname", lambda: type("Host", (), {"machine": "x86_64"})
    )
    monkeypatch.setattr(
        namespace["urllib"].request, "urlopen", lambda *a, **kw: BytesIO(b"changed")
    )
    first_run["STATE"].mkdir()
    with pytest.raises(ValueError, match="digest mismatch"):
        first_run["ensure_uv"]()
    assert not list(first_run["STATE"].rglob("uv"))


def test_onboarding_launcher_parses_on_system_python():
    import ast

    source = (cli["ROOT"] / "utility").read_text()
    ast.parse(source, feature_version=(3, 11))
