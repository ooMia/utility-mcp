"""통합 테스트에서 공유하는 pytest fixture와 MCP 세션 및 registry 생명주기 관리."""

import pytest

from .fixtures.external_engines import (  # noqa: F401 - pytest fixtures
    artifact_exchange,
    binding_exchange,
    json_exchange,
)
from .fixtures.observations import (  # noqa: F401 - pytest fixtures
    history_rows,
    observed_server,
    recording_marker,
    v1_database,
    writer_gate,
)
from .fixtures.runtime_profiles import (  # noqa: F401 - pytest fixtures
    empty_runtime,
    runtime_client,
    runtime_profile,
)
from .fixtures.tool_assets import advertised_manifest  # noqa: F401 - pytest fixture

MODULE_SCOPE = "module"
ANYIO_BACKEND = "asyncio"


@pytest.hookimpl(tryfirst=True)
def pytest_collection_modifyitems(items: list[pytest.Item]) -> None:
    # Keep each module-scoped MCP session local when using --dist=loadgroup.
    # Tests with independent sessions and databases remain individually schedulable.
    for item in items:
        if not isinstance(item, pytest.Function):
            continue
        for fixture_name in ("shared_client", "mutable_client", "runtime_client"):
            if fixture_name in item.fixturenames:
                profile = getattr(item, "callspec", None)
                suffix = profile.params.get("runtime_profile", "") if profile else ""
                item.add_marker(
                    pytest.mark.xdist_group(
                        name=f"{item.nodeid.partition('::')[0]}:{fixture_name}:{suffix}"
                    )
                )


@pytest.fixture(scope=MODULE_SCOPE)
def anyio_backend() -> str:
    # AnyIO is supplied by the MCP SDK; run only on the supported asyncio backend.
    return ANYIO_BACKEND
