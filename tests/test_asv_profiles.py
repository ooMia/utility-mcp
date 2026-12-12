import json
import re
import runpy
import subprocess
import sys
from itertools import product
from pathlib import Path
from typing import Any

import pytest

pytestmark = pytest.mark.unit

PERFORMANCE = Path(__file__).resolve().parents[1] / "lab/performance"
# Name/params projection from ASV discovery of the Git-exported baseline suite.
BASELINE_DISCOVERY = Path(__file__).with_name("fixtures") / (
    "asv_profiles/baseline-discovery.json"
)
BASELINE_SHA = "71c835aa0414efe40afdcf46525e9a1cd17a72ee"
START_HEAD = "39905d7ff3b7f41ef2b79c191784aece520e4887"
BASELINE_SELECTOR = "sqlite_writer|catalog_reads|integration_tests"
TARGET_SELECTOR = "observation_writer.CompletedWriter|request_payloads|observation_query|integration_tests"
SDK_SELECTOR = "observation_writer.SDKRequests"

type CaseKey = tuple[str, tuple[str, ...]]


def profile_api() -> dict[str, Any]:
    path = PERFORMANCE / "asv_profiles.py"
    assert path.is_file(), "The WP-05 profile contract module is missing"
    return runpy.run_path(str(path))


def case_keys(axes_by_name: dict[str, list[list[str]]]) -> frozenset[CaseKey]:
    return frozenset(
        (name, params)
        for name, axes in axes_by_name.items()
        for params in product(*axes)
    )


@pytest.fixture(scope="module")
def current_discovery_rows(
    tmp_path_factory: pytest.TempPathFactory,
) -> list[dict[str, Any]]:
    pytest.importorskip("asv", reason="Requires the locked benchmark dependency group")
    output = tmp_path_factory.mktemp("asv-profile-discovery") / "discovery.json"
    subprocess.run(  # noqa: S603
        [
            sys.executable,
            "-m",
            "asv.benchmark",
            "discover",
            str(PERFORMANCE / "benchmarks"),
            str(output),
        ],
        check=True,
        capture_output=True,
        text=True,
        timeout=30,
    )
    return json.loads(output.read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def current_discovery(
    current_discovery_rows: list[dict[str, Any]],
) -> frozenset[CaseKey]:
    return case_keys({row["name"]: row["params"] for row in current_discovery_rows})


def test_registry_preserves_runner_profiles() -> None:
    api = profile_api()
    runner = runpy.run_path(str(PERFORMANCE / "run_asv.py"))
    assert set(api["PROFILES"]) == set(runner["PROFILES"])
    for name, profile in api["PROFILES"].items():
        current = runner["PROFILES"][name]
        assert (
            profile.mode,
            profile.selector,
            profile.source_sha,
            profile.discovery_modules,
            profile.required_dependencies,
            profile.required_selectors,
        ) == (
            current.mode,
            current.selector,
            current.source_sha,
            current.discovery_modules,
            current.required_dependencies,
            current.required_selectors,
        )
        assert profile.policy == (
            "legacy"
            if name.startswith(("baseline", "sdk-baseline", "target", "sdk-target"))
            else "strict"
        )


@pytest.mark.parametrize(
    ("name", "selector", "source_sha"),
    [
        ("baseline", BASELINE_SELECTOR, BASELINE_SHA),
        ("sdk-baseline", SDK_SELECTOR, BASELINE_SHA),
        ("target", TARGET_SELECTOR, START_HEAD),
        ("sdk-target", SDK_SELECTOR, START_HEAD),
    ],
)
@pytest.mark.parametrize(
    ("suffix", "run_flags"),
    [("-smoke", ["--quick", "--dry-run"]), ("", ["--record-samples"])],
)
def test_legacy_commands_keep_range_selector_and_mode(
    name: str, selector: str, source_sha: str, suffix: str, run_flags: list[str]
) -> None:
    api = profile_api()
    profile = api["PROFILES"][name + suffix]
    assert api["resolve_source_sha"](profile, START_HEAD) == source_sha
    config = Path("trial config.json")
    python_asv = [sys.executable, "-m", "asv"]
    options = ["--config", str(config)]
    assert api["asv_commands"](profile, config, source_sha) == [
        [*python_asv, "machine", "--yes", *options],
        [
            *python_asv,
            "run",
            *options,
            "--show-stderr",
            "--no-pull",
            "--bench",
            selector,
            *run_flags,
            f"{source_sha}^!",
        ],
    ]


def test_check_executes_the_suite_without_a_case_expectation() -> None:
    api = profile_api()
    profile = api["PROFILES"]["check"]
    assert profile.mode == "check"
    assert profile.selector is None
    assert not profile.expected_case_keys
    assert api["resolve_source_sha"](profile, START_HEAD) == START_HEAD
    config = Path("trial.json")
    assert api["asv_commands"](profile, config, START_HEAD) == [
        [sys.executable, "-m", "asv", "machine", "--yes", "--config", str(config)],
        [sys.executable, "-m", "asv", "check", "--config", str(config)],
    ]


@pytest.mark.parametrize(
    ("name", "case_count"),
    [
        ("measurement-smoke", 9),
        ("rf01-formal", 11),
        ("git-best-smoke", 18),
        ("git-best", 768),
    ],
)
def test_strict_cases_match_real_asv_discovery(
    name: str,
    case_count: int,
    current_discovery: frozenset[CaseKey],
    current_discovery_rows: list[dict[str, Any]],
) -> None:
    api = profile_api()
    profile = api["PROFILES"][name]
    asv_config = pytest.importorskip("asv.config").Config()
    native = pytest.importorskip("asv.benchmarks").Benchmarks(
        asv_config, current_discovery_rows, regex=profile.selector
    )
    asv_selected = {
        (benchmark, params)
        for benchmark, row in native.items()
        for index, params in enumerate(product(*row["params"]))
        if not row["params"] or index in native.benchmark_selection[benchmark]
    }
    assert api["resolve_source_sha"](profile, START_HEAD) == START_HEAD
    assert api["select_cases"](profile, current_discovery) == profile.expected_case_keys
    assert asv_selected == profile.expected_case_keys
    assert len(profile.expected_case_keys) == case_count


@pytest.mark.parametrize("name", ["measurement-smoke", "rf01-formal"])
def test_equal_case_counts_allow_detecting_a_different_case(
    name: str, current_discovery: frozenset[CaseKey]
) -> None:
    api = profile_api()
    profile = api["PROFILES"][name]
    removed = (
        "measurement_middleware.MiddlewareSaturation.track_missing_completed_pairs",
        (),
    )
    changed = ("measurement_middleware.MiddlewareSaturation.track_other_value", ())
    actual = api["select_cases"](profile, (current_discovery - {removed}) | {changed})
    assert len(actual) == len(profile.expected_case_keys)
    assert actual - profile.expected_case_keys == {changed}
    assert profile.expected_case_keys - actual == {removed}


def test_git_best_case_ids_preserve_axis_order_and_asv_representations() -> None:
    api = profile_api()
    name = "git_best_diff.GitBestDiff.time_metadata"
    case = (name, ("'pygit2-buffer'", "16", "'single'"))
    smoke = api["PROFILES"]["git-best-smoke"]
    formal = api["PROFILES"]["git-best"]
    display = api["case_id"](case)
    assert display == f"{name}('pygit2-buffer', 16, 'single')"
    assert re.search(smoke.selector, display)
    assert case in smoke.expected_case_keys <= formal.expected_case_keys
    assert (name, ("'pygit2-buffer'", "16", "'all'")) not in smoke.expected_case_keys


@pytest.mark.parametrize("suffix", ["", "-smoke"])
def test_baseline_revision_distinguishes_present_and_absent_suites(suffix: str) -> None:
    api = profile_api()
    fixture = json.loads(BASELINE_DISCOVERY.read_text(encoding="utf-8"))
    assert fixture["source_sha"] == BASELINE_SHA
    discovered = case_keys(fixture["benchmarks"])
    baseline = api["PROFILES"]["baseline" + suffix]
    sdk = api["PROFILES"]["sdk-baseline" + suffix]
    assert api["legacy_suite_coverage"](baseline, discovered) == ("present", ())
    assert api["legacy_suite_coverage"](sdk, discovered) == ("absent", (SDK_SELECTOR,))


@pytest.mark.parametrize("suffix", ["", "-smoke"])
def test_head_target_suite_is_partial_and_sdk_is_absent(
    suffix: str, current_discovery: frozenset[CaseKey]
) -> None:
    api = profile_api()
    target = api["PROFILES"]["target" + suffix]
    sdk = api["PROFILES"]["sdk-target" + suffix]
    assert api["legacy_suite_coverage"](target, current_discovery) == (
        "partial",
        ("observation_writer.CompletedWriter", "request_payloads", "observation_query"),
    )
    assert api["legacy_suite_coverage"](sdk, current_discovery) == (
        "absent",
        (SDK_SELECTOR,),
    )


def test_unavailable_discovery_is_unverified() -> None:
    api = profile_api()
    profile = api["PROFILES"]["sdk-baseline"]
    assert api["legacy_suite_coverage"](profile, None) == ("unverified", ())
    assert api["legacy_suite_coverage"](profile, ()) == ("absent", (SDK_SELECTOR,))
