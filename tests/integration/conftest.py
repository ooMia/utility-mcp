from collections.abc import AsyncGenerator
from pathlib import Path

import pytest
from mcp import ClientSession, StdioServerParameters

from .support import connect, production_stdio_params, set_enabled


@pytest.fixture
def anyio_backend() -> str:
    # AnyIO is supplied by the MCP SDK; run only on the supported asyncio backend.
    return "asyncio"


@pytest.fixture
def enabled_tids() -> tuple[str, ...]:
    return ()


@pytest.fixture
def registry(tmp_path: Path, enabled_tids: tuple[str, ...]) -> Path:
    path = tmp_path / "enabled.json"
    set_enabled(path, *enabled_tids)
    return path


@pytest.fixture
def stdio_params(registry: Path) -> StdioServerParameters:
    return production_stdio_params(registry)


@pytest.fixture
async def client(
    stdio_params: StdioServerParameters,
    anyio_backend: str,  # noqa: ARG001 (async fixture on AnyIO test backend)
) -> AsyncGenerator[ClientSession]:
    async with connect(stdio_params) as session:
        yield session
