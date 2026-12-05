from collections.abc import Callable
from pathlib import Path

import pytest
from mcp import ClientSession, StdioServerParameters

from .client_helpers import execute, fixture_stdio_params

pytestmark = [pytest.mark.integration, pytest.mark.anyio]


@pytest.fixture(scope="module")
def enabled_tids() -> tuple[str, ...]:
    return ("fixture.base",)


@pytest.fixture(scope="module")
def stdio_params_factory() -> Callable[[Path], StdioServerParameters]:
    return fixture_stdio_params


@pytest.mark.parametrize(
    "text", ["__raise_key_error__", "__raise_validation_error__", "__raise__"]
)
async def test_handler_failure_is_not_catalog_failure(
    shared_client: ClientSession, text: str
) -> None:
    assert await execute(shared_client, "fixture.base", {"text": text}, error=True) == {
        "error": "tool_execution_failed"
    }
    assert await execute(shared_client, "fixture.base", {"text": "ok"}) == {
        "text": "ok"
    }


async def test_schema_failure_is_invalid_args(shared_client: ClientSession) -> None:
    assert await execute(shared_client, "fixture.base", {"text": 42}, error=True) == {
        "error": "invalid_args"
    }
