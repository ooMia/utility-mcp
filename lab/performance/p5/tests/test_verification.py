from lab.performance.p5.verification import compare, summarize


def test_diagnostic_records_external_arrival():
    events = [
        (22, ["foo", "setup", "passed", 10, "", ["abc"]]),
        (50, ["foo", "call", "failed", 20, "AssertionError", []]),
        (51, ["foo", "teardown", "passed", 1, "", []]),
    ]
    result = summarize(events, 55, 1)
    assert result["first_diagnostic_ms"] == 50
    assert result["phase_ms"] == {"setup": 10, "call": 20, "teardown": 1}
    assert result["failures"] == ["foo"]
    assert result["fixtures"] == {"foo": ["abc"]}
    assert compare(result, result)
    assert not compare(result, summarize([], 50, 1))
    assert not compare(result, summarize(events[:-1], 50, 1))


def test_comparison_preserves_skip_reason_and_normalizes_worker_suffix():
    def result(suffix, reason):
        node = "test_name" + suffix
        return summarize(
            [
                (1, [node, "setup", "skipped", 1, reason, []]),
                (2, [node, "teardown", "passed", 1, "", []]),
            ],
            3,
            0,
        )

    grouped = result("@tests/integration/test.py:client:", "missing engine")
    assert compare(grouped, result("", "missing engine"))
    assert not compare(grouped, result("", "different reason"))
    assert grouped["first_diagnostic_ms"] is None


def test_empty_or_broken_collection_cannot_pass():
    empty = summarize([], 15, 5)
    assert not compare(empty, empty)
    error = summarize([(1, ["test", "setup", "failed", 1, "error", []])], 15, 1)
    assert not compare(error, error)


def test_only_expected_call_failure_with_specific_cause_is_a_witness():
    from lab.performance.p5.verification import WITNESSES

    for case, (node, cause) in WITNESSES.items():
        for other, phase, message in [
            ("unrelated", "call", cause),
            (node, "setup", cause),
            (node, "teardown", cause),
            (node, "call", "TimeoutError"),
            (node, "call", ""),
        ]:
            row = summarize([(1, [other, phase, "failed", 1, message, []])], 2, 1, case)
            assert row["first_diagnostic_ms"] is None
        row = summarize(
            [
                (1, ["unrelated", "call", "failed", 1, "TimeoutError", []]),
                (3, [node, "call", "failed", 1, cause, []]),
            ],
            4,
            1,
            case,
        )
        assert row["first_diagnostic_ms"] == 3
        assert row["first_diagnostic"] == dict(node=node, phase="call", cause=cause)


def test_extract_cause_from_real_helper_without_stdio():
    import asyncio
    from types import SimpleNamespace
    from unittest.mock import create_autospec

    import pytest
    from mcp import ClientSession

    from lab.performance.p5.verification_probe import failure_cause
    from tests.integration.client_helpers import call

    client = create_autospec(ClientSession, instance=True)
    client.call_tool.return_value = SimpleNamespace(is_error=False)
    with pytest.raises(AssertionError) as caught:
        asyncio.run(call(client, "exec_tool", {"tid": "fixture.base"}, error=True))
    assert (
        failure_cause(ExceptionGroup("nested", [caught.value]))
        == "unexpected success: exec_tool fixture.base"
    )
    assert failure_cause(TimeoutError()) == "TimeoutError"
