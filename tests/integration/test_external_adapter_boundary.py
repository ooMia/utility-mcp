"""Boundary: provider adapters <-> real configured CLI/FFI engines.

Real components: product adapter and the operator-selected executable or parser binding.
Fixture assets: minimal source, expected JSON/artifact/coordinate projections and engine settings.
Owns: one real exchange at each external boundary; tool editing behavior stays in units.
"""

import pytest

from .fixtures.external_engines import ExternalExchange

pytestmark = pytest.mark.integration


def test_json_process_exchange(json_exchange: ExternalExchange) -> None:
    """The configured process returns JSON whose offsets the adapter can consume."""
    assert json_exchange.invoke() == json_exchange.expected


def test_generated_artifact_exchange(artifact_exchange: ExternalExchange) -> None:
    """The configured process writes the graph artifact that the adapter expects."""
    assert artifact_exchange.invoke() == artifact_exchange.expected


def test_binding_coordinate_exchange(binding_exchange: ExternalExchange) -> None:
    """The configured binding and adapter agree on character and byte coordinates."""
    assert binding_exchange.invoke() == binding_exchange.expected
