"""Acceptance of normalized ASV execution evidence.

The adapter must establish expected IDs independently of actual results. Before
building mappings, it must detect duplicate identities and validate ASV discovery,
axis order, vector positions, and the run and environment provenance. It must
exclude unselected slots, distinguish null (failed), ASV NaN (skipped), and absent
selected values (missing), and keep raw input in the archive. The smoke adapter
may emit ``executed`` only from a successful case result at the execution boundary.
"""

from collections.abc import Iterator, Mapping
from math import isfinite
from typing import Literal, NamedTuple

type CaseKey = tuple[str, tuple[str, ...]]
type EnvironmentKey = tuple[str, str]
type CaseState = Literal["measured", "executed", "failed", "skipped", "missing"]
type ExpectedCases = Mapping[EnvironmentKey, frozenset[CaseKey]]
type CaseTypes = Mapping[CaseKey, Literal["timing", "scalar"]]
type CaseOutcomes = Mapping[EnvironmentKey, Mapping[CaseKey, CaseOutcome]]
type Verdict = Literal["pass", "fail", "unverified"]


class CaseOutcome(NamedTuple):
    """State and optional measurements for a normalized ASV case."""

    state: CaseState
    value: int | float | None = None
    samples: tuple[int | float, ...] | None = None
    stats: Mapping[str, int | float] | None = None


class Decision(NamedTuple):
    """Verification verdict and its diagnostic reasons."""

    verdict: Verdict
    reasons: tuple[str, ...] = ()


_REQUIRED_STATS = frozenset({"ci_99_a", "ci_99_b", "q_25", "q_75", "number", "repeat"})
_VERDICT_PRIORITY: Mapping[Verdict, int] = {"pass": 0, "unverified": 1, "fail": 2}


def _finite_number(value: int | float) -> bool:
    if isinstance(value, int):
        return not isinstance(value, bool)
    return isfinite(value)


def _measurement_decisions(
    label: str, outcome: CaseOutcome, incomplete: Verdict, *, timing: bool
) -> Iterator[Decision]:
    if outcome.value is None:
        yield Decision(incomplete, (f"{label} lacks a measured value",))
    elif not _finite_number(outcome.value):
        yield Decision("fail", (f"{label} has an invalid measured value",))

    if not timing:
        return

    if not outcome.samples:
        yield Decision(incomplete, (f"{label} lacks samples",))
    elif not all(map(_finite_number, outcome.samples)):
        yield Decision("fail", (f"{label} has invalid samples",))

    stats = outcome.stats or {}
    missing = _REQUIRED_STATS - stats.keys()
    if missing:
        yield Decision(incomplete, (f"{label} lacks statistics {sorted(missing)}",))
    invalid = sorted(key for key, value in stats.items() if not _finite_number(value))
    if invalid:
        yield Decision("fail", (f"{label} has invalid statistics {invalid}",))


def _case_type_decisions(
    expected: ExpectedCases, case_types: CaseTypes
) -> Iterator[Decision]:
    expected_cases = {case for cases in expected.values() for case in cases}
    for case in sorted(expected_cases - case_types.keys()):
        yield Decision("fail", (f"Missing case type for {case!r}",))
    for case in sorted(case_types.keys() - expected_cases):
        yield Decision("fail", (f"Unexpected case type for {case!r}",))
    for case, kind in sorted(case_types.items()):
        if kind not in ("timing", "scalar"):
            yield Decision("fail", (f"Invalid case type {kind!r} for {case!r}",))


def _coverage_decisions(
    mode: Literal["smoke", "formal"],
    policy: Literal["strict", "legacy"],
    expected: ExpectedCases,
    outcomes: CaseOutcomes,
    case_types: CaseTypes | None,
) -> Iterator[Decision]:
    if not expected:
        yield Decision("unverified", ("No expected environments established",))
        return

    incomplete: Verdict = (
        "fail" if mode == "formal" and policy == "strict" else "unverified"
    )
    for environment in sorted(outcomes.keys() - expected.keys()):
        yield Decision("fail", (f"Unexpected environment {environment!r}",))

    for environment, cases in sorted(expected.items()):
        if not cases:
            yield Decision("unverified", (f"No expected cases for {environment!r}",))
            continue
        actual = outcomes.get(environment)
        if actual is None:
            yield Decision(incomplete, (f"Missing outcomes for {environment!r}",))
            continue

        for case in sorted(actual.keys() - cases):
            yield Decision("fail", (f"{environment!r}: unexpected case {case!r}",))
        for case in sorted(cases):
            label = f"{environment!r}: case {case!r}"
            outcome = actual.get(case)
            if outcome is None or outcome.state == "missing":
                yield Decision(incomplete, (f"{label} is missing",))
            elif outcome.state in {"failed", "skipped"}:
                yield Decision("fail", (f"{label} was {outcome.state}",))
            elif mode == "formal":
                if outcome.state == "measured":
                    yield from _measurement_decisions(
                        label,
                        outcome,
                        incomplete,
                        timing=case_types is None or case_types.get(case) != "scalar",
                    )
                else:
                    yield Decision(incomplete, (f"{label} was only executed",))


def evaluate_acceptance(
    *,
    mode: Literal["check", "smoke", "formal"],
    policy: Literal["strict", "legacy"],
    command_exit: int,
    expected: ExpectedCases,
    outcomes: CaseOutcomes,
    environments: Decision,
    evidence: Decision,
    case_types: CaseTypes | None = None,
) -> Decision:
    """Evaluate the command, expected coverage, and upstream evidence verdicts.

    Known failures take precedence over gaps in verification. Legacy runs with
    incomplete evidence are unverified. The caller applies exit and JSONL policy
    using this decision, the original ASV exit status, and the append result.

    For formal runs, derive ``case_types`` from validated discovery and the
    selected profile. A supplied mapping must cover the union of expected case
    keys across environments. If omitted, every formal case requires timing evidence.
    """
    decisions: list[Decision] = []
    if command_exit != 0:
        decisions.append(Decision("fail", (f"ASV exited with status {command_exit}",)))
    for scope, decision in (("Environment", environments), ("Archive", evidence)):
        if decision.verdict != "pass":
            reasons = tuple(f"{scope}: {reason}" for reason in decision.reasons)
            decisions.append(
                Decision(decision.verdict, reasons or (f"{scope}: {decision.verdict}",))
            )
    if mode == "formal" and case_types is not None:
        decisions.extend(_case_type_decisions(expected, case_types))
    if mode != "check":
        decisions.extend(
            _coverage_decisions(mode, policy, expected, outcomes, case_types)
        )

    strongest = max(
        decisions,
        key=lambda decision: _VERDICT_PRIORITY[decision.verdict],
        default=Decision("pass"),
    )
    return Decision(
        strongest.verdict,
        tuple(reason for item in decisions for reason in item.reasons),
    )
