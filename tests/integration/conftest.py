"""통합 테스트에서 공유하는 pytest fixture와 MCP 세션 및 registry 생명주기 관리."""

from collections.abc import AsyncGenerator, Callable, Generator
from pathlib import Path

import pytest
from mcp import ClientSession, StdioServerParameters

from .client_helpers import connect, production_stdio_params, set_enabled

MODULE_SCOPE = "module"
ANYIO_BACKEND = "asyncio"
SHARED_REGISTRY_PREFIX = "shared_registry"
REGISTRY_FILENAME = "enabled.json"
MUTABLE_REGISTRY_PREFIX = "mutable_registry"


@pytest.hookimpl(tryfirst=True)
def pytest_collection_modifyitems(items: list[pytest.Item]) -> None:
    # Keep each module-scoped MCP session local when using --dist=loadgroup.
    # Tests with independent sessions and databases remain individually schedulable.
    for item in items:
        if not isinstance(item, pytest.Function):
            continue
        for fixture_name in ("shared_client", "mutable_client"):
            if fixture_name in item.fixturenames:
                item.add_marker(
                    pytest.mark.xdist_group(
                        name=f"{item.nodeid.partition('::')[0]}:{fixture_name}"
                    )
                )


@pytest.fixture(scope=MODULE_SCOPE)
def anyio_backend() -> str:
    # AnyIO is supplied by the MCP SDK; run only on the supported asyncio backend.
    return ANYIO_BACKEND


@pytest.fixture(scope=MODULE_SCOPE)
def enabled_tids() -> tuple[str, ...]:
    return ()


@pytest.fixture(scope=MODULE_SCOPE)
def stdio_params_factory() -> Callable[[Path], StdioServerParameters]:
    return production_stdio_params


@pytest.fixture(scope=MODULE_SCOPE)
def shared_registry(
    tmp_path_factory: pytest.TempPathFactory,
    enabled_tids: tuple[str, ...],
) -> Path:
    path = tmp_path_factory.mktemp(SHARED_REGISTRY_PREFIX) / REGISTRY_FILENAME
    set_enabled(path, *enabled_tids)
    return path


@pytest.fixture(scope=MODULE_SCOPE)
async def shared_client(
    shared_registry: Path,
    stdio_params_factory: Callable[[Path], StdioServerParameters],
    anyio_backend: str,  # noqa: ARG001 (async fixture on AnyIO test backend)
) -> AsyncGenerator[ClientSession]:
    async with connect(stdio_params_factory(shared_registry)) as session:
        yield session


@pytest.fixture(scope=MODULE_SCOPE)
def mutable_registry_path(
    tmp_path_factory: pytest.TempPathFactory,
    enabled_tids: tuple[str, ...],
) -> Path:
    path = tmp_path_factory.mktemp(MUTABLE_REGISTRY_PREFIX) / REGISTRY_FILENAME
    set_enabled(path, *enabled_tids)
    return path


@pytest.fixture(scope=MODULE_SCOPE)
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
    path = tmp_path / REGISTRY_FILENAME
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
