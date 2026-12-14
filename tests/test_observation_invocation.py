from dataclasses import dataclass, field
from typing import Never

import pytest

from utility_mcp.mcp_adapter import result
from utility_mcp.observation.invocation import observe_invocation, safe_envelope_size
from utility_mcp.observation.models import CompletedObservation, StoreBinding

pytestmark = pytest.mark.unit


@dataclass
class Recorder:
    binding: StoreBinding | None = field(
        default_factory=lambda: StoreBinding(1, (1, 2))
    )
    events: list[CompletedObservation] = field(default_factory=list)
    failures: list[str] = field(default_factory=list)
    broken: bool = False

    def try_submit(self, event: CompletedObservation) -> bool:
        if self.broken:
            raise OSError("recording unavailable")
        self.events.append(event)
        return True

    def report_failure(self, reason: str) -> None:
        self.failures.append(reason)


def test_dispatch_result_survives_observation_failure() -> None:
    recorder = Recorder(broken=True)
    expected = result({"error": "invalid_args"}, error=True)
    returned = observe_invocation(
        recorder,
        "read_local",
        {"value": "fixture"},
        lambda _hook: expected,
    )
    assert returned is expected
    assert recorder.failures == ["capture_failed"]


def test_interruption_is_observed_without_swallowing_it() -> None:
    recorder = Recorder()

    def interrupt(_hook: object) -> Never:
        raise KeyboardInterrupt

    with pytest.raises(KeyboardInterrupt):
        observe_invocation(recorder, "read_local", {}, interrupt, tid="fixture.read")
    (event,) = recorder.events
    expected_uuid_version = 7
    assert event.id.version == expected_uuid_version
    assert event.tid == "fixture.read"
    assert event.error_code == "tool_execution_interrupted"
    assert event.response_bytes is None


def test_sizing_respects_budgets_and_json_escaping() -> None:
    expected_utf8_json_size = 12
    assert safe_envelope_size({"x": "😀"}) == expected_utf8_json_size
    assert safe_envelope_size({"x": "\n" * 100}, max_bytes=128) is None
    assert safe_envelope_size({"x": float("nan")}) is None
    assert safe_envelope_size({"x": [["deep"]]}, max_depth=2) is None
    cyclic = []
    cyclic.append(cyclic)
    assert safe_envelope_size({"x": cyclic}) is None


def test_inactive_observer_invokes_the_handler_only_once() -> None:
    recorder = Recorder(binding=None)
    invocations = []

    def fail(_hook: object) -> Never:
        invocations.append("called")
        raise ValueError("handler failed")

    with pytest.raises(ValueError, match="handler failed"):
        observe_invocation(recorder, "read_local", {}, fail)
    assert invocations == ["called"]
    assert recorder.failures == []
