"""통합 테스트에서 공유하는 pytest fixture와 MCP 세션 및 registry 생명주기 관리."""

from collections.abc import AsyncGenerator, Callable, Generator
from pathlib import Path

import pytest
from mcp import ClientSession, StdioServerParameters

from .client_helpers import connect, production_stdio_params, set_enabled


@pytest.fixture(scope="module")
def anyio_backend() -> str:
    # AnyIO is supplied by the MCP SDK; run only on the supported asyncio backend.
    return "asyncio"


@pytest.fixture(scope="module")
def enabled_tids() -> tuple[str, ...]:
    return ()


@pytest.fixture(scope="module")
def stdio_params_factory() -> Callable[[Path], StdioServerParameters]:
    return production_stdio_params


@pytest.fixture(scope="module")
def shared_registry(
    tmp_path_factory: pytest.TempPathFactory,
    enabled_tids: tuple[str, ...],
) -> Path:
    path = tmp_path_factory.mktemp("shared_registry") / "enabled.json"
    set_enabled(path, *enabled_tids)
    return path


@pytest.fixture(scope="module")
async def shared_client(
    shared_registry: Path,
    stdio_params_factory: Callable[[Path], StdioServerParameters],
    anyio_backend: str,  # noqa: ARG001 (async fixture on AnyIO test backend)
) -> AsyncGenerator[ClientSession]:
    async with connect(stdio_params_factory(shared_registry)) as session:
        yield session


@pytest.fixture(scope="module")
def mutable_registry_path(
    tmp_path_factory: pytest.TempPathFactory,
    enabled_tids: tuple[str, ...],
) -> Path:
    path = tmp_path_factory.mktemp("mutable_registry") / "enabled.json"
    set_enabled(path, *enabled_tids)
    return path


@pytest.fixture(scope="module")
async def mutable_client(
    mutable_registry_path: Path,
    stdio_params_factory: Callable[[Path], StdioServerParameters],
    anyio_backend: str,  # noqa: ARG001 (async fixture on AnyIO test backend)
) -> AsyncGenerator[ClientSession]:
    async with connect(stdio_params_factory(mutable_registry_path)) as session:
        yield session


@pytest.fixture
def mutable_registry(
    mutable_registry_path: Path,
    enabled_tids: tuple[str, ...],
) -> Generator[Path]:
    # Restore the allowlist even if a test or its initial reset fails.
    try:
        set_enabled(mutable_registry_path, *enabled_tids)
        yield mutable_registry_path
    finally:
        set_enabled(mutable_registry_path, *enabled_tids)


@pytest.fixture
def registry(tmp_path: Path, enabled_tids: tuple[str, ...]) -> Path:
    path = tmp_path / "enabled.json"
    set_enabled(path, *enabled_tids)
    return path


@pytest.fixture
def stdio_params(
    registry: Path,
    stdio_params_factory: Callable[[Path], StdioServerParameters],
) -> StdioServerParameters:
    return stdio_params_factory(registry)


@pytest.fixture
async def client(
    stdio_params: StdioServerParameters,
    anyio_backend: str,  # noqa: ARG001 (async fixture on AnyIO test backend)
) -> AsyncGenerator[ClientSession]:
    async with connect(stdio_params) as session:
        yield session
