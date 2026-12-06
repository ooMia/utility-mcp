import pytest

from utility_mcp.tools import TOOLS, provider_tools

pytestmark = pytest.mark.unit


def test_default_factory_contains_only_calendar() -> None:
    assert provider_tools() == TOOLS
    assert provider_tools(tools=()) == ()
