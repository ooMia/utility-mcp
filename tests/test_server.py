"""main's environment translation and resource ownership with explicit collaborators."""

from pathlib import Path
from unittest.mock import Mock

import pytest

from utility_mcp import server
from utility_mcp.measurement import Measurement

pytestmark = pytest.mark.unit
CONFIG_KEYS = (
    "UTILITY_MCP_ENABLED_FILE",
    "UTILITY_MCP_SYMBOL_ROOT",
    "UTILITY_MCP_RW_ROOT",
    "UTILITY_MCP_GIT_ROOT",
    "UTILITY_MCP_AST_GREP",
    "UTILITY_MCP_TRAIL",
)


@pytest.mark.parametrize("configured", [False, True], ids=["unset", "configured"])
def test_main_translates_environment(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, *, configured: bool
) -> None:
    """Main translates path settings and forwards optional engine settings to the builder."""
    for key in CONFIG_KEYS:
        monkeypatch.delenv(key, raising=False)
    if configured:
        for key, value in zip(
            CONFIG_KEYS,
            (
                str(tmp_path / "enabled.json"),
                "symbols",
                "workspace",
                "checkout",
                "/fixture/cli",
                "/fixture/graph",
            ),
            strict=True,
        ):
            monkeypatch.setenv(key, value)
    measurement = Mock(spec=Measurement)
    monkeypatch.setattr(
        server.Measurement, "from_environment", Mock(return_value=measurement)
    )
    builder = Mock()
    monkeypatch.setattr(server, "build_server", builder)
    server.main()
    builder.assert_called_once_with(
        (tmp_path / "enabled.json").resolve() if configured else None,
        hmr=False,
        measurement=measurement,
        symbol_root=Path("symbols") if configured else None,
        rw_root=Path("workspace") if configured else None,
        git_root=Path("checkout") if configured else None,
        ast_grep="/fixture/cli" if configured else None,
        trail="/fixture/graph" if configured else None,
    )
    builder.return_value.run.assert_called_once_with(
        transport="stdio", show_banner=False
    )


@pytest.mark.parametrize("raises", [False, True], ids=["normal", "exception"])
def test_main_closes_measurement(
    monkeypatch: pytest.MonkeyPatch, *, raises: bool
) -> None:
    """Main releases its measurement resource after both normal and exceptional server stop."""
    events: list[str] = []
    failure = RuntimeError("fixture stop")

    def run(**_kwargs: object) -> None:
        events.append("run")
        if raises:
            raise failure

    measurement = Mock(spec=Measurement)
    measurement.close.side_effect = lambda: events.append("close")
    application = Mock()
    application.run.side_effect = run
    monkeypatch.setattr(
        server.Measurement, "from_environment", Mock(return_value=measurement)
    )
    monkeypatch.setattr(server, "build_server", Mock(return_value=application))
    if raises:
        with pytest.raises(RuntimeError) as caught:
            server.main()
        assert caught.value is failure
    else:
        server.main()
    assert events == ["run", "close"]
    measurement.close.assert_called_once_with()
