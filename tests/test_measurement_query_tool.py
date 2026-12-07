"""The history-query tool's descriptor and bound-call contract."""

from pathlib import Path
from unittest.mock import Mock

import pytest
from jsonschema.validators import Draft202012Validator

from utility_mcp.measurement import Measurement
from utility_mcp.registry import AccessMode, Effect, World

pytestmark = pytest.mark.unit


def test_query_tool_legacy_alias_contract(tmp_path: Path) -> None:
    """The history tool publishes its canonical name, legacy alias and read-only schema."""
    tool = Measurement(tmp_path / "unused.sqlite").query_tool()
    assert tool.tid == "measurement.read.calls"
    assert tool.aliases == ("measurement.query_calls",)
    assert tool.labels == ("measurement", "observation")
    assert tool.behavior.access is AccessMode.READ
    assert tool.behavior.effect is Effect.READ
    assert tool.behavior.world is World.CLOSED
    assert tool.input_schema == {
        "type": "object",
        "properties": {
            "name": {"type": "string", "minLength": 1},
            "run_id": {"type": "string", "minLength": 1},
            "limit": {"type": "integer", "minimum": 1, "maximum": 100},
        },
        "additionalProperties": False,
    }
    Draft202012Validator(tool.input_schema).validate(tool.example_args)


def test_query_tool_forwards_filters(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The registered handler forwards name/run/limit to the owning history query."""
    store = Measurement(tmp_path / "unused.sqlite")
    rows = {
        "calls": [
            {"call_id": "fixture-call", "tid": "fixture.old", "outcome": "success"}
        ]
    }
    query = Mock(return_value=rows)
    monkeypatch.setattr(store, "query_calls", query)
    tool = store.query_tool()
    assert tool.run(name="fixture.old", run_id="fixture-run", limit=3) == rows
    query.assert_called_once_with(name="fixture.old", run_id="fixture-run", limit=3)
