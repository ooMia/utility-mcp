"""ASV profile definitions and expectations shared by the Lab verification steps."""

import re
import sys
from collections.abc import Iterable
from itertools import product
from pathlib import Path
from typing import Literal, NamedTuple

type CaseKey = tuple[str, tuple[str, ...]]
type Mode = Literal["check", "smoke", "formal"]
type Policy = Literal["strict", "legacy"]
type SuiteStatus = Literal["present", "partial", "absent", "unverified"]

BASELINE_SHA = "71c835aa0414efe40afdcf46525e9a1cd17a72ee"
BASELINE_SUITE = "sqlite_writer|catalog_reads|integration_tests"
BASELINE_MODULES = ("sqlite_writer.py", "catalog_reads.py", "integration_tests.py")
TARGET_SUITE = "observation_writer.CompletedWriter|request_payloads|observation_query|integration_tests"
SDK_SUITE = "observation_writer.SDKRequests"

MEASUREMENT_SELECTOR = r"^measurement_middleware\."
CATALOG_SELECTOR = r"^catalog_reads\."
MEASUREMENT_MODULES = ("measurement_middleware.py",)
MEASUREMENT_CASES: frozenset[CaseKey] = frozenset(
    (
        f"measurement_middleware.MiddlewareCalls.{name}",
        (endpoint, recording),
    )
    for name, endpoint, recording in product(
        ("time_sequential_calls", "time_concurrent_calls"),
        ("'list_tools'", "'exec_tool'"),
        ("'enabled'", "'disabled'"),
    )
) | {("measurement_middleware.MiddlewareSaturation.track_missing_completed_pairs", ())}
CATALOG_CASES: frozenset[CaseKey] = frozenset(
    {
        ("catalog_reads.KnownTarget.time_read", ("'provider'",)),
        ("catalog_reads.KnownTarget.time_read", ("'catalog'",)),
    }
)

GIT_BEST_NAME = "git_best_diff.GitBestDiff.time_metadata"
GIT_BEST_MODULES = ("git_best_diff.py", "git_backend_comparison.py")
GIT_BEST_VARIANTS = (
    "pygit2-buffer",
    "pygit2-blob",
    "dulwich-roundtrip",
    "dulwich-stream",
    "cli-per-file",
    "cli-batch",
)
HEAD_AST_GREP_DEPENDENCY = ("ast-grep-py", "0.51.3")
GIT_BEST_DEPENDENCIES = (
    ("dulwich", "1.2.22"),
    ("pygit2", "1.21.0"),
    HEAD_AST_GREP_DEPENDENCY,
)
GIT_BEST_PREFIX = rf"^{re.escape(GIT_BEST_NAME)}\("
GIT_BEST_FORMAL = tuple(
    rf"{GIT_BEST_PREFIX}{variant!r}, " for variant in GIT_BEST_VARIANTS
)
GIT_BEST_SMOKE = tuple(
    rf"{GIT_BEST_PREFIX}{variant!r}, (?:1, 'all'|16, 'single'|64, 'all')\)$"
    for variant in GIT_BEST_VARIANTS
)
GIT_BEST_SMOKE_CASES: frozenset[CaseKey] = frozenset(
    (GIT_BEST_NAME, (repr(variant), str(size), repr(selection)))
    for variant in GIT_BEST_VARIANTS
    for size, selection in ((1, "all"), (16, "single"), (64, "all"))
)
GIT_BEST_FORMAL_CASES: frozenset[CaseKey] = frozenset(
    (GIT_BEST_NAME, (repr(variant), str(size), repr(selection)))
    for variant, size, selection in product(
        GIT_BEST_VARIANTS, range(1, 65), ("single", "all")
    )
)


class Profile(NamedTuple):
    """Define the ASV command and the inputs to the acceptance decision."""

    mode: Mode
    selector: str | None = None
    source_sha: str | None = None
    policy: Policy = "strict"
    required_selectors: tuple[str, ...] = ()
    required_dependencies: tuple[tuple[str, str], ...] = ()
    discovery_modules: tuple[str, ...] = ()
    expected_case_keys: frozenset[CaseKey] = frozenset()


PROFILES: dict[str, Profile] = {
    "check": Profile("check"),
    "measurement-smoke": Profile(
        "smoke",
        MEASUREMENT_SELECTOR,
        required_selectors=(MEASUREMENT_SELECTOR,),
        discovery_modules=MEASUREMENT_MODULES,
        expected_case_keys=MEASUREMENT_CASES,
    ),
    "rf01-formal": Profile(
        "formal",
        f"{MEASUREMENT_SELECTOR}|{CATALOG_SELECTOR}",
        required_selectors=(MEASUREMENT_SELECTOR, CATALOG_SELECTOR),
        discovery_modules=(*MEASUREMENT_MODULES, "catalog_reads.py"),
        expected_case_keys=MEASUREMENT_CASES | CATALOG_CASES,
    ),
    "git-best-smoke": Profile(
        "smoke",
        "|".join(GIT_BEST_SMOKE),
        required_selectors=GIT_BEST_SMOKE,
        required_dependencies=GIT_BEST_DEPENDENCIES,
        discovery_modules=GIT_BEST_MODULES,
        expected_case_keys=GIT_BEST_SMOKE_CASES,
    ),
    "git-best": Profile(
        "formal",
        "|".join(GIT_BEST_FORMAL),
        required_selectors=GIT_BEST_FORMAL,
        required_dependencies=GIT_BEST_DEPENDENCIES,
        discovery_modules=GIT_BEST_MODULES,
        expected_case_keys=GIT_BEST_FORMAL_CASES,
    ),
    "baseline-smoke": Profile(
        "smoke",
        BASELINE_SUITE,
        BASELINE_SHA,
        "legacy",
        discovery_modules=BASELINE_MODULES,
    ),
    "baseline": Profile(
        "formal",
        BASELINE_SUITE,
        BASELINE_SHA,
        "legacy",
        discovery_modules=BASELINE_MODULES,
    ),
    "sdk-baseline-smoke": Profile("smoke", SDK_SUITE, BASELINE_SHA, "legacy"),
    "sdk-baseline": Profile("formal", SDK_SUITE, BASELINE_SHA, "legacy"),
    "target-smoke": Profile("smoke", TARGET_SUITE, policy="legacy"),
    "target": Profile("formal", TARGET_SUITE, policy="legacy"),
    "sdk-target-smoke": Profile("smoke", SDK_SUITE, policy="legacy"),
    "sdk-target": Profile("formal", SDK_SUITE, policy="legacy"),
}


def resolve_source_sha(profile: Profile, start_head: str) -> str:
    """Choose the pinned source revision or the HEAD captured at run start."""
    return profile.source_sha or start_head


def asv_commands(profile: Profile, config: Path, source_sha: str) -> list[list[str]]:
    """Build ASV argv using the resolved SHA and the execution mode."""
    prefix = [sys.executable, "-m", "asv"]
    config_args = ["--config", str(config)]
    machine = [*prefix, "machine", "--yes", *config_args]
    if profile.mode == "check":
        return [machine, [*prefix, "check", *config_args]]
    mode_args = (
        ["--quick", "--dry-run"] if profile.mode == "smoke" else ["--record-samples"]
    )
    return [
        machine,
        [
            *prefix,
            "run",
            *config_args,
            "--show-stderr",
            "--no-pull",
            "--bench",
            str(profile.selector),
            *mode_args,
            f"{source_sha}^!",
        ],
    ]


def case_id(case: CaseKey) -> str:
    """Render the string to which ASV applies its --bench regex."""
    name, params = case
    return f"{name}({', '.join(params)})" if params else name


def select_cases(profile: Profile, discovered: Iterable[CaseKey]) -> frozenset[CaseKey]:
    """Apply the CLI selector to already-normalized discovery case keys."""
    matches = re.compile(profile.selector or "").search
    return frozenset(case for case in discovered if matches(case_id(case)))


class SuiteCoverage(NamedTuple):
    """State which legacy selector alternatives had discoverable source cases."""

    status: SuiteStatus
    missing_selectors: tuple[str, ...]


def legacy_suite_coverage(
    profile: Profile, source_cases: Iterable[CaseKey] | None
) -> SuiteCoverage:
    """Describe suite coverage at the resolved source revision.

    Pass None if there is no validated discovery or compatibility fixture for
    that revision. Coverage describes availability and carries no run verdict.
    """
    if profile.policy != "legacy" or profile.selector is None:
        raise ValueError("Suite coverage requires a legacy ASV profile.")
    if source_cases is None:
        return SuiteCoverage("unverified", ())

    # The legacy selectors are flat alternations of the original regexes.
    selectors = profile.selector.split("|")
    names = tuple(map(case_id, source_cases))
    missing = tuple(
        selector
        for selector in selectors
        if not any(re.search(selector, name) for name in names)
    )
    if not missing:
        return SuiteCoverage("present", ())
    status = "absent" if len(missing) == len(selectors) else "partial"
    return SuiteCoverage(status, missing)
