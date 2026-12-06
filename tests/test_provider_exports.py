from dataclasses import replace
from itertools import product
from unittest.mock import Mock

import pytest

from utility_mcp.registry import (
    AccessDeniedError,
    AccessMode,
    Catalog,
    Effect,
    ToolBehavior,
    World,
)
from utility_mcp.server import _mutable_annotations, _register_measurement_names
from utility_mcp.tools import TOOLS, provider_tools

pytestmark = pytest.mark.unit


def test_default_factory_contains_only_calendar() -> None:
    assert provider_tools() == TOOLS
    assert provider_tools(tools=()) == ()


@pytest.mark.parametrize("alias", [False, True])
def test_reserved_measurement_name(*, alias: bool) -> None:
    tool = (
        replace(TOOLS[0], aliases=("exec_read_tool",))
        if alias
        else replace(TOOLS[0], tid="exec_read_tool")
    )
    measurement = Mock()
    with pytest.raises(ValueError, match="conflicts"):
        _register_measurement_names(measurement, Catalog(None, (tool,)))
    measurement.register_names.assert_not_called()


@pytest.mark.parametrize(
    ("read", "destructive", "idempotent", "external"),
    tuple(product((False, True), repeat=4)),
)
def test_closed_endpoint_and_mixed_annotations(
    *, read: bool, destructive: bool, idempotent: bool, external: bool
) -> None:
    effects = {
        (False, False): Effect.APPEND,
        (False, True): Effect.ENSURE,
        (True, False): Effect.MUTATE,
        (True, True): Effect.RECONCILE,
    }
    effect = Effect.READ if read else effects[destructive, idempotent]
    tool = replace(
        TOOLS[0],
        behavior=ToolBehavior(effect, World.OPEN if external else World.CLOSED),
    )
    catalog = Catalog(None, (tool,))
    hints = _mutable_annotations(catalog, closed=False)
    assert hints.destructive_hint == (destructive and not read)
    assert hints.idempotent_hint == (idempotent or read)
    assert hints.open_world_hint == external
    if external:
        with pytest.raises(AccessDeniedError):
            catalog.execute(
                tool.tid,
                tool.example_args,
                access=AccessMode.READ if read else AccessMode.WRITE,
                world=World.CLOSED,
            )
