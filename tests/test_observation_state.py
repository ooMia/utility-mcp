import json
from pathlib import Path
from time import monotonic_ns

import pytest

from utility_mcp.observation.models import ServerInstanceState
from utility_mcp.observation.state import capture_start_state

pytestmark = pytest.mark.unit


def test_state_is_frozen_and_fingerprint_describes_dirty_source(tmp_path: Path) -> None:
    package = tmp_path / "src/utility_mcp"
    package.mkdir(parents=True)
    source = package / "sample.py"
    source.write_text("value = 1\n")
    config = {"active_tids": ["fixture.read"], "environment": {"TOKEN": "never-copy"}}

    def snapshot() -> ServerInstanceState:
        return capture_start_state(
            config,
            tmp_path,
            clock=monotonic_ns,
            deadline_ns=monotonic_ns() + 1_000_000_000,
            git_runner=lambda _root, _timeout: "a" * 40,
        )

    first = snapshot()
    source.write_text("value = 2\n")
    second = snapshot()
    config["active_tids"].append("fixture.write")
    first_data = json.loads(first.state_json)
    second_data = json.loads(second.state_json)
    assert first.git_revision == second.git_revision == "a" * 40
    assert first_data["source"]["files"] != second_data["source"]["files"]
    assert first_data["config"]["active_tids"] == ["fixture.read"]
    assert "never-copy" not in first.state_json


def test_expired_source_budget_keeps_selected_configuration(tmp_path: Path) -> None:
    def unexpected_git(_root: Path, _timeout: float) -> str:
        pytest.fail("expired snapshot must not start Git")

    snapshot = capture_start_state(
        {"query_limit": 20},
        tmp_path,
        clock=lambda: 10,
        deadline_ns=10,
        git_runner=unexpected_git,
    )
    state = json.loads(snapshot.state_json)
    assert snapshot.git_revision is None
    assert state["config"] == {"query_limit": 20}
    assert state["source"]["status"] == "partial"
    assert state["source"]["files"] == {}
