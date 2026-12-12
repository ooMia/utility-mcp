"""Explicit configuration assets for the actual application entrypoint."""

from collections.abc import AsyncGenerator
from dataclasses import dataclass
from pathlib import Path

import pytest
from mcp import ClientSession, StdioServerParameters

from integration.client_helpers import connect, production_stdio_params, set_enabled

ISOLATED_ENV = {
    "UTILITY_MCP_SYMBOL_ROOT": "",
    "UTILITY_MCP_RW_ROOT": "",
    "UTILITY_MCP_AST_GREP": "",
    "UTILITY_MCP_TRAIL": "",
    "UTILITY_MCP_SG_PY": "0",
    "UTILITY_MCP_MEASUREMENT_FILE": "",
    "UTILITY_MCP_RUN_ID": "boundary-runtime",
}


@dataclass(frozen=True)
class RuntimeProfile:
    name: str
    env: dict[str, str]
    enabled_tids: tuple[str, ...] | None
    expected_catalog_tids: tuple[str, ...]


@pytest.fixture(scope="module", params=["default", "empty", "symbol-root", "rw-root"])
def runtime_profile(
    request: pytest.FixtureRequest, tmp_path_factory: pytest.TempPathFactory
) -> RuntimeProfile:
    name = request.param
    env = ISOLATED_ENV.copy()
    expected = (
        "calendar.compute.nth_weekday_of_month",
        "measurement.read.calls",
        "measurement.read.statistics",
    )
    if name == "empty":
        return RuntimeProfile(name, env, (), ())
    if name == "symbol-root":
        env["UTILITY_MCP_SYMBOL_ROOT"] = str(tmp_path_factory.mktemp("symbols"))
        expected = (
            "calendar.compute.nth_weekday_of_month",
            "fs.read.symbols.inspect",
            "fs.read.symbols.inspect_change",
            "fs.read.symbols.search",
            "fs.write.symbols.edit",
            "measurement.read.calls",
            "measurement.read.statistics",
        )
    elif name == "rw-root":
        env["UTILITY_MCP_RW_ROOT"] = str(tmp_path_factory.mktemp("workspace"))
        expected = (
            "calendar.compute.nth_weekday_of_month",
            "fs.read.native.discover",
            "fs.read.native.lines",
            "fs.read.native.literal_search",
            "fs.read.native.verify_structure",
            "fs.write.native.replace_lines",
            "measurement.read.calls",
            "measurement.read.statistics",
        )
    return RuntimeProfile(name, env, None, expected)


@pytest.fixture(scope="module")
async def runtime_client(
    runtime_profile: RuntimeProfile,
    tmp_path_factory: pytest.TempPathFactory,
    anyio_backend: str,  # keep async fixture on its module backend
) -> AsyncGenerator[ClientSession]:
    registry = None
    if runtime_profile.enabled_tids is not None:
        registry = tmp_path_factory.mktemp("runtime_registry") / "enabled.json"
        set_enabled(registry, *runtime_profile.enabled_tids)
    params = production_stdio_params(registry)
    params.env = {**(params.env or {}), **runtime_profile.env}
    async with connect(params) as client:
        yield client


@pytest.fixture
def empty_runtime(tmp_path: Path) -> tuple[StdioServerParameters, Path]:
    registry = tmp_path / "enabled.json"
    set_enabled(registry)
    params = production_stdio_params(registry)
    params.env = {
        **(params.env or {}),
        **ISOLATED_ENV,
        "XDG_STATE_HOME": str(tmp_path),
        "UTILITY_MCP_INSTANCE_MODE": "production",
    }
    return params, tmp_path / "utility-mcp" / "production" / "measurement.sqlite3"
