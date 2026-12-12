"""Contract tests for accepting normalized ASV execution evidence."""

import runpy
from pathlib import Path
from typing import TYPE_CHECKING, Literal

import pytest

if TYPE_CHECKING:
    from lab.performance.asv_acceptance import (
        CaseKey,
        CaseOutcome,
        CaseTypes,
        Decision,
        ExpectedCases,
        evaluate_acceptance,
    )
else:
    acceptance_path = (
        Path(__file__).resolve().parents[1] / "lab/performance/asv_acceptance.py"
    )
    acceptance = runpy.run_path(str(acceptance_path))
    CaseOutcome = acceptance["CaseOutcome"]
    Decision = acceptance["Decision"]
    evaluate_acceptance = acceptance["evaluate_acceptance"]

pytestmark = pytest.mark.unit

HOST_ENV = ("host", "virtualenv-py3.15")
SECOND_ENV = ("host", "virtualenv-py3.15t")
CASE: CaseKey = ("suite.TimeOperation.time_operation", ("'native'", "8"))
TRACK_CASE: CaseKey = (
    "measurement_middleware.MiddlewareSaturation.track_missing_completed_pairs",
    (),
)
STATS = {
    "ci_99_a": 1.0,
    "ci_99_b": 3.0,
    "q_25": 1.5,
    "q_75": 2.5,
    "number": 1,
    "repeat": 2,
}
MEASURED = CaseOutcome("measured", 2.0, (1.0, 3.0), STATS)
PASS = Decision("pass")


def test_formal_accepts_complete_measurements_in_each_environment() -> None:
    """Accept finite measurements for the same case in distinct environments."""
    decision = evaluate_acceptance(
        mode="formal",
        policy="strict",
        command_exit=0,
        expected={HOST_ENV: frozenset({CASE}), SECOND_ENV: frozenset({CASE})},
        outcomes={HOST_ENV: {CASE: MEASURED}, SECOND_ENV: {CASE: MEASURED}},
        environments=PASS,
        evidence=PASS,
    )
    assert decision == PASS


def test_formal_accepts_rf01_track_measurement_without_timing_evidence() -> None:
    """The archived RF-01 tracking row records 688 with no timing columns."""
    decision = evaluate_acceptance(
        mode="formal",
        policy="strict",
        command_exit=0,
        expected={HOST_ENV: frozenset({TRACK_CASE}), SECOND_ENV: frozenset({CASE})},
        outcomes={
            HOST_ENV: {TRACK_CASE: CaseOutcome("measured", 688)},
            SECOND_ENV: {CASE: MEASURED},
        },
        environments=PASS,
        evidence=PASS,
        case_types={TRACK_CASE: "scalar", CASE: "timing"},
    )
    assert decision == PASS


@pytest.mark.parametrize("value", [None, True, float("nan"), float("inf")])
def test_formal_scalar_still_requires_finite_measured_value(
    value: int | float | None,
) -> None:
    decision = evaluate_acceptance(
        mode="formal",
        policy="strict",
        command_exit=0,
        expected={HOST_ENV: frozenset({TRACK_CASE})},
        outcomes={HOST_ENV: {TRACK_CASE: CaseOutcome("measured", value)}},
        environments=PASS,
        evidence=PASS,
        case_types={TRACK_CASE: "scalar"},
    )
    assert decision.verdict == "fail"
    assert len(decision.reasons) == 1
    assert "measured value" in decision.reasons[0]


@pytest.mark.parametrize(
    "case_types",
    [{}, {CASE: "scalar", TRACK_CASE: "scalar"}, {CASE: "unknown"}],
)
def test_formal_rejects_inconsistent_case_types(case_types: CaseTypes) -> None:
    decision = evaluate_acceptance(
        mode="formal",
        policy="strict",
        command_exit=0,
        expected={HOST_ENV: frozenset({CASE})},
        outcomes={HOST_ENV: {CASE: MEASURED}},
        environments=PASS,
        evidence=PASS,
        case_types=case_types,
    )
    assert decision.verdict == "fail"
    assert any("case type" in reason for reason in decision.reasons)


def test_formal_exit_zero_without_results_fails() -> None:
    """Require native outcomes for a formal invocation that exited zero."""
    decision = evaluate_acceptance(
        mode="formal",
        policy="strict",
        command_exit=0,
        expected={HOST_ENV: frozenset({CASE})},
        outcomes={},
        environments=PASS,
        evidence=PASS,
    )
    assert decision.verdict == "fail"
    assert any(HOST_ENV[1] in reason for reason in decision.reasons)


def test_formal_one_measured_and_767_skipped_fails() -> None:
    """Check the case outcomes even when all 768 requested IDs are present."""
    outcomes = {
        ("suite.TimeOperation.time_operation", (str(index),)): CaseOutcome("skipped")
        for index in range(1, 768)
    }
    outcomes[("suite.TimeOperation.time_operation", ("0",))] = MEASURED
    decision = evaluate_acceptance(
        mode="formal",
        policy="strict",
        command_exit=0,
        expected={HOST_ENV: frozenset(outcomes)},
        outcomes={HOST_ENV: outcomes},
        environments=PASS,
        evidence=PASS,
    )
    assert decision.verdict == "fail"
    assert any("skipped" in reason for reason in decision.reasons)


@pytest.mark.parametrize(
    "wrong_case",
    [(CASE[0], ("8", "'native'")), ("suite.Other.time_operation", CASE[1])],
)
def test_formal_equal_counts_with_wrong_case_ids_fail(wrong_case: CaseKey) -> None:
    """Compare benchmark names and ordered parameter tuples, including extras."""
    decision = evaluate_acceptance(
        mode="formal",
        policy="strict",
        command_exit=0,
        expected={HOST_ENV: frozenset({CASE})},
        outcomes={HOST_ENV: {wrong_case: MEASURED}},
        environments=PASS,
        evidence=PASS,
    )
    assert decision.verdict == "fail"
    assert any(repr(CASE) in reason for reason in decision.reasons)
    assert any(repr(wrong_case) in reason for reason in decision.reasons)


@pytest.mark.parametrize("second_outcomes", [{}, {SECOND_ENV: {}}])
def test_formal_requires_each_environment_to_finish_its_cases(
    second_outcomes: dict[tuple[str, str], dict[CaseKey, CaseOutcome]],
) -> None:
    """Keep environment identity when checking case coverage."""
    decision = evaluate_acceptance(
        mode="formal",
        policy="strict",
        command_exit=0,
        expected={HOST_ENV: frozenset({CASE}), SECOND_ENV: frozenset({CASE})},
        outcomes={HOST_ENV: {CASE: MEASURED}, **second_outcomes},
        environments=PASS,
        evidence=PASS,
    )
    assert decision.verdict == "fail"
    assert any(repr(SECOND_ENV) in reason for reason in decision.reasons)


def test_formal_rejects_unexpected_environment() -> None:
    """Reject extra native evidence under an unplanned environment key."""
    decision = evaluate_acceptance(
        mode="formal",
        policy="strict",
        command_exit=0,
        expected={HOST_ENV: frozenset({CASE})},
        outcomes={HOST_ENV: {CASE: MEASURED}, SECOND_ENV: {CASE: MEASURED}},
        environments=PASS,
        evidence=PASS,
    )
    assert decision.verdict == "fail"
    assert any(repr(SECOND_ENV) in reason for reason in decision.reasons)


@pytest.mark.parametrize("case_types", [None, {CASE: "timing"}])
@pytest.mark.parametrize(
    ("outcome", "reason"),
    [
        (CaseOutcome("executed"), "executed"),
        (CaseOutcome("missing"), "missing"),
        (MEASURED._replace(value=None), "value"),
        (MEASURED._replace(value=True), "value"),
        (MEASURED._replace(value=float("nan")), "value"),
        (MEASURED._replace(value=float("inf")), "value"),
        (MEASURED._replace(samples=None), "samples"),
        (MEASURED._replace(samples=()), "samples"),
        (MEASURED._replace(samples=(1.0, float("-inf"))), "samples"),
        (MEASURED._replace(samples=(True,)), "samples"),
        (MEASURED._replace(stats=None), "statistics"),
        (MEASURED._replace(stats={"number": 1}), "statistics"),
        (MEASURED._replace(stats={**STATS, "q_25": float("nan")}), "statistics"),
        (MEASURED._replace(stats={**STATS, "repeat": True}), "statistics"),
    ],
)
def test_formal_requires_finite_value_samples_and_statistics(
    outcome: CaseOutcome,
    reason: str,
    case_types: CaseTypes | None,
) -> None:
    """Reject incomplete or invalid formal measurement fields by case."""
    decision = evaluate_acceptance(
        mode="formal",
        policy="strict",
        command_exit=0,
        expected={HOST_ENV: frozenset({CASE})},
        outcomes={HOST_ENV: {CASE: outcome}},
        environments=PASS,
        evidence=PASS,
        case_types=case_types,
    )
    assert decision.verdict == "fail"
    assert any(
        reason in message and repr(CASE) in message for message in decision.reasons
    )


@pytest.mark.parametrize(
    "outcome", [CaseOutcome("executed"), CaseOutcome("measured", 1)]
)
def test_smoke_accepts_actual_completion_without_formal_measurements(
    outcome: CaseOutcome,
) -> None:
    """Allow a real smoke completion without native samples or statistics."""
    assert (
        evaluate_acceptance(
            mode="smoke",
            policy="strict",
            command_exit=0,
            expected={HOST_ENV: frozenset({CASE})},
            outcomes={HOST_ENV: {CASE: outcome}},
            environments=PASS,
            evidence=PASS,
        )
        == PASS
    )


@pytest.mark.parametrize(
    ("outcomes", "verdict"),
    [
        ({}, "unverified"),
        ({CASE: CaseOutcome("missing")}, "unverified"),
        ({CASE: CaseOutcome("skipped")}, "fail"),
        ({CASE: CaseOutcome("failed")}, "fail"),
    ],
)
def test_smoke_exit_zero_cannot_prove_each_case_finished(
    outcomes: dict[CaseKey, CaseOutcome],
    verdict: str,
) -> None:
    """Use case-level dry-run evidence even when ASV exits zero."""
    decision = evaluate_acceptance(
        mode="smoke",
        policy="strict",
        command_exit=0,
        expected={HOST_ENV: frozenset({CASE})},
        outcomes={HOST_ENV: outcomes},
        environments=PASS,
        evidence=PASS,
    )
    assert decision.verdict == verdict
    assert any(repr(CASE) in reason for reason in decision.reasons)


@pytest.mark.parametrize("mode", ["smoke", "formal"])
@pytest.mark.parametrize("expected", [{}, {HOST_ENV: frozenset()}])
def test_strict_rejects_empty_expectations(
    mode: Literal["smoke", "formal"],
    expected: ExpectedCases,
) -> None:
    """Require an independently established nonempty matrix for a run."""
    decision = evaluate_acceptance(
        mode=mode,
        policy="strict",
        command_exit=0,
        expected=expected,
        outcomes={},
        environments=PASS,
        evidence=PASS,
    )
    assert decision.verdict == "unverified"
    assert decision.reasons


@pytest.mark.parametrize(
    ("exit_code", "environments", "evidence", "verdict"),
    [
        (0, PASS, PASS, "pass"),
        (0, Decision("unverified", ("configuration absent",)), PASS, "unverified"),
        (0, PASS, Decision("unverified"), "unverified"),
        (0, PASS, Decision("fail", ("snapshot mismatch",)), "fail"),
        (2, PASS, PASS, "fail"),
    ],
)
def test_check_uses_process_and_provenance_without_case_evidence(
    exit_code: int,
    environments: Decision,
    evidence: Decision,
    verdict: str,
) -> None:
    """Combine check proof without requiring benchmark execution or measurements."""
    decision = evaluate_acceptance(
        mode="check",
        policy="strict",
        command_exit=exit_code,
        expected={},
        outcomes={},
        environments=environments,
        evidence=evidence,
    )
    assert decision.verdict == verdict
    assert bool(decision.reasons) == (verdict != "pass")


def test_strict_failure_takes_precedence_over_unverified_evidence() -> None:
    """Keep both boundary diagnostics when their verdicts differ."""
    decision = evaluate_acceptance(
        mode="smoke",
        policy="strict",
        command_exit=0,
        expected={HOST_ENV: frozenset({CASE})},
        outcomes={HOST_ENV: {CASE: CaseOutcome("executed")}},
        environments=Decision("fail", ("wrong source SHA",)),
        evidence=Decision("unverified", ("snapshot absent",)),
    )
    assert decision.verdict == "fail"
    assert any("wrong source SHA" in reason for reason in decision.reasons)
    assert any("snapshot absent" in reason for reason in decision.reasons)


@pytest.mark.parametrize(
    ("exit_code", "outcomes", "verdict"),
    [
        (0, {}, "unverified"),
        (0, {HOST_ENV: {CASE: CaseOutcome("measured", 2.0)}}, "unverified"),
        (0, {HOST_ENV: {CASE: MEASURED}}, "pass"),
        (0, {HOST_ENV: {CASE: CaseOutcome("failed")}}, "fail"),
        (3, {}, "fail"),
    ],
)
def test_legacy_reports_verification_separately_from_command_exit(
    exit_code: int,
    outcomes: dict[tuple[str, str], dict[CaseKey, CaseOutcome]],
    verdict: str,
) -> None:
    """Report historical gaps as unverified and preserve confirmed failures."""
    decision = evaluate_acceptance(
        mode="formal",
        policy="legacy",
        command_exit=exit_code,
        expected={HOST_ENV: frozenset({CASE})},
        outcomes=outcomes,
        environments=PASS,
        evidence=PASS,
    )
    assert decision.verdict == verdict
    assert bool(decision.reasons) == (verdict != "pass")
