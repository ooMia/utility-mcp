"""Validate published asset coverage independently of the archive's claims."""

from __future__ import annotations

import hashlib
import importlib
import json
from pathlib import Path
from types import ModuleType
from typing import TYPE_CHECKING, Literal

import pytest

if TYPE_CHECKING:
    from lab.performance.asv_evidence import TrialConfigPlan
    from lab.performance.asv_snapshot import SnapshotPlan

pytestmark = pytest.mark.unit

SOURCE = "a" * 40
HARNESS = "b" * 40
BENCHMARK = "snapshot/lab/performance/benchmarks/__init__.py"
BASE = {
    BENCHMARK: b"# benchmark suite\n",
    "snapshot/lab/performance/asv.conf.jsonc": b"{}",
    "snapshot/lab/performance/run_asv.py": b"# runner\n",
    "snapshot/uv.lock": b"# lock\n",
    "snapshot/source/src/app.py": b"# product\n",
    "results/trial-config.json": json.dumps(
        {
            "branches": [SOURCE],
            "benchmark_dir": ".asv/runs/fixture/snapshot/lab/performance/benchmarks",
        }
    ).encode(),
    "logs/01-machine.stdout.log": b"",
    "logs/01-machine.stderr.log": b"",
}
ENVIRONMENT = {
    "results/host/machine.json": b"{}",
    "results/asv-environments.json": b'{"build-first": {"runtime": {}}, "build-second": {"runtime": {}}}',
    "env/build-first/asv-env-info.json": b"{}",
    "env/build-first/asv-install-status.json": b"{}",
    "env/build-second/asv-env-info.json": b"{}",
    "env/build-second/asv-install-status.json": b"{}",
}
TRIAL = "results/trial-config.json"
SMOKE = "results/smoke-execution.json"
FORMAL = {
    "results/benchmarks.json": b"{}",
    "results/host/aaaaaaaa-first.json": b"{}",
    "results/host/aaaaaaaa-second.json": b"{}",
}
type Mode = Literal["check", "smoke", "formal"]


def run_args(
    mode: Mode, *, selector: str = "^fixture$", revision: str = SOURCE
) -> tuple[str, ...]:
    if mode == "check":
        return ()
    options = ("--quick", "--dry-run") if mode == "smoke" else ("--record-samples",)
    return (
        "--show-stderr",
        "--no-pull",
        "--bench",
        selector,
        *options,
        f"{revision}^!",
    )


def fixture_commands(
    mode: Mode,
    *,
    first_config: str = "trial.json",
    second_config: str = "trial.json",
    second_args: tuple[str, ...] | None = None,
) -> tuple[tuple[str, ...], ...]:
    prefix = ("python", "-m", "asv")
    command = "check" if mode == "check" else "run"
    return (
        (*prefix, "machine", "--yes", "--config", first_config),
        (
            *prefix,
            command,
            "--config",
            second_config,
            *(run_args(mode) if second_args is None else second_args),
        ),
    )


def publish(
    archive: Path,
    mode: Mode,
    files: dict[str, bytes],
    *,
    first_config: str = "trial.json",
    second_config: str = "trial.json",
    second_args: tuple[str, ...] | None = None,
) -> None:
    commands = fixture_commands(
        mode,
        first_config=first_config,
        second_config=second_config,
        second_args=second_args,
    )
    manifest = {
        "run_id": "fixture",
        "mode": mode,
        "source_sha": SOURCE,
        "harness_head": HARNESS,
        "harness_changes": {},
        "exit_status": 0,
        "commands": [
            {
                "argv": argv,
                "exit_status": 0,
                "config_sha256": hashlib.sha256(files.get(TRIAL, b"")).hexdigest(),
                "stdout": f"logs/{index:02}-{argv[3]}.stdout.log",
                "stderr": f"logs/{index:02}-{argv[3]}.stderr.log",
            }
            for index, argv in enumerate(commands, start=1)
        ],
        "sha256": {
            name.removeprefix("snapshot/"): hashlib.sha256(contents).hexdigest()
            for name, contents in files.items()
            if name.startswith("snapshot/") or name == "results/trial-config.json"
        },
    }
    assets = files | {"manifest.json": json.dumps(manifest).encode()}
    for name, contents in assets.items():
        path = archive / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(contents)
    inventory = {
        name: hashlib.sha256(contents).hexdigest() for name, contents in assets.items()
    }
    (archive / "SHA256SUMS.json").write_text(json.dumps(inventory), encoding="utf-8")


def files_for(mode: Mode) -> dict[str, bytes]:
    command = "check" if mode == "check" else "run"
    files = BASE | {
        f"logs/02-{command}.{output}.log": b"" for output in ("stdout", "stderr")
    }
    if mode == "check":
        return files
    return files | ENVIRONMENT | ({SMOKE: b"{}"} if mode == "smoke" else FORMAL)


@pytest.fixture
def evidence(monkeypatch: pytest.MonkeyPatch) -> ModuleType:
    """Load the evidence module as a standalone Lab script would."""
    monkeypatch.syspath_prepend(
        str(Path(__file__).resolve().parents[1] / "lab/performance")
    )
    return importlib.import_module("asv_evidence")


@pytest.fixture
def plan(evidence: ModuleType) -> SnapshotPlan:
    """Provide the independently known fixture snapshot plan."""
    return evidence.SnapshotPlan(
        SOURCE,
        HARNESS,
        {
            name.removeprefix("snapshot/"): hashlib.sha256(data).hexdigest()
            for name, data in BASE.items()
            if name.startswith("snapshot/")
        },
        {},
    )


@pytest.fixture
def mode() -> Mode:
    return "check"


@pytest.fixture
def trial_config(evidence: ModuleType, mode: Mode) -> TrialConfigPlan:
    """Provide the config digest and complete argv known before publication."""
    return evidence.TrialConfigPlan(
        "trial.json", hashlib.sha256(BASE[TRIAL]).hexdigest(), fixture_commands(mode)
    )


@pytest.mark.parametrize("mode", ["check", "smoke", "formal"])
def test_mode_requires_its_own_files_and_check_needs_no_environment(
    tmp_path: Path,
    evidence: ModuleType,
    plan: SnapshotPlan,
    trial_config: TrialConfigPlan,
    mode: Mode,
) -> None:
    publish(tmp_path, mode, files_for(mode))

    decision = evidence.evaluate_archive(
        tmp_path,
        mode=mode,
        snapshot=plan,
        trial_config=trial_config,
        environments={
            ("host", "first"): "build-first",
            ("host", "second"): "build-second",
        },
    )

    assert decision == ("pass", ())


@pytest.mark.parametrize(
    ("mode", "missing"),
    [
        ("check", BENCHMARK),
        ("check", "snapshot/lab/performance/asv.conf.jsonc"),
        ("check", "snapshot/source/src/app.py"),
        ("check", "results/trial-config.json"),
        ("check", "logs/02-check.stderr.log"),
        ("smoke", SMOKE),
        ("smoke", "results/asv-environments.json"),
        ("smoke", "results/host/machine.json"),
        ("smoke", "env/build-second/asv-env-info.json"),
        ("smoke", "env/build-second/asv-install-status.json"),
        ("formal", "results/benchmarks.json"),
        ("formal", "results/host/aaaaaaaa-second.json"),
    ],
)
def test_removing_required_file_and_regenerating_both_indexes_cannot_pass(
    tmp_path: Path,
    evidence: ModuleType,
    plan: SnapshotPlan,
    trial_config: TrialConfigPlan,
    mode: Mode,
    missing: str,
) -> None:
    files = files_for(mode)
    del files[missing]
    publish(tmp_path, mode, files)

    decision = evidence.evaluate_archive(
        tmp_path,
        mode=mode,
        snapshot=plan,
        trial_config=trial_config,
        environments={
            ("host", "first"): "build-first",
            ("host", "second"): "build-second",
        },
    )

    assert decision == (
        "unverified",
        (f"Missing required archive evidence: {missing}",),
    )


@pytest.mark.parametrize("rehash", [False, True])
def test_snapshot_bytes_replaced_after_copy_cannot_pass_archive_validation(
    tmp_path: Path,
    evidence: ModuleType,
    plan: SnapshotPlan,
    trial_config: TrialConfigPlan,
    *,
    rehash: bool,
) -> None:
    files = files_for("check")
    publish(tmp_path, "check", files)
    changed = b"# benchmark damaged after copy\n"
    if rehash:
        publish(tmp_path, "check", files | {BENCHMARK: changed})
    else:
        (tmp_path / BENCHMARK).write_bytes(changed)

    decision = evidence.evaluate_archive(
        tmp_path, mode="check", snapshot=plan, trial_config=trial_config
    )

    assert decision.verdict == "fail"
    assert any(
        BENCHMARK.removeprefix("snapshot/") in reason for reason in decision.reasons
    )


def test_archive_with_valid_indexes_can_remain_unverified_without_a_plan(
    tmp_path: Path,
    evidence: ModuleType,
) -> None:

    publish(tmp_path, "check", files_for("check"))

    decision = evidence.evaluate_archive(tmp_path, mode="check", snapshot=None)

    assert decision == ("unverified", ("Snapshot plan is unavailable",))


def test_required_check_paths_include_fixed_harness_inputs_without_git(
    evidence: ModuleType,
) -> None:
    assert {
        BENCHMARK,
        "snapshot/lab/performance/asv.conf.jsonc",
        "snapshot/lab/performance/run_asv.py",
        "snapshot/uv.lock",
    } <= evidence.required_archive_files(mode="check", snapshot=None)


def test_commands_must_reference_the_same_trial_config(
    tmp_path: Path,
    evidence: ModuleType,
    plan: SnapshotPlan,
    trial_config: TrialConfigPlan,
) -> None:
    publish(tmp_path, "check", files_for("check"), second_config="elsewhere.json")

    decision = evidence.evaluate_archive(
        tmp_path, mode="check", snapshot=plan, trial_config=trial_config
    )

    assert decision == ("fail", ("Invalid check command evidence",))


@pytest.mark.parametrize(
    ("mode", "second_args"),
    [
        ("check", ("--help",)),
        ("smoke", run_args("smoke", selector="^other$")),
        ("smoke", run_args("smoke", revision=HARNESS)),
        ("formal", run_args("smoke")),
    ],
    ids=("check-help", "smoke-selector", "smoke-revision", "formal-mode"),
)
def test_rehashed_archive_cannot_substitute_command_arguments(
    tmp_path: Path,
    evidence: ModuleType,
    plan: SnapshotPlan,
    trial_config: TrialConfigPlan,
    mode: Mode,
    second_args: tuple[str, ...],
) -> None:
    publish(tmp_path, mode, files_for(mode), second_args=second_args)

    decision = evidence.evaluate_archive(
        tmp_path,
        mode=mode,
        snapshot=plan,
        trial_config=trial_config,
        environments={
            ("host", "first"): "build-first",
            ("host", "second"): "build-second",
        },
    )

    command = "check" if mode == "check" else "run"
    assert decision == ("fail", (f"Invalid {command} command evidence",))


def test_complete_archive_without_a_command_plan_is_unverified(
    tmp_path: Path,
    evidence: ModuleType,
    plan: SnapshotPlan,
    trial_config: TrialConfigPlan,
) -> None:
    publish(tmp_path, "check", files_for("check"))

    decision = evidence.evaluate_archive(
        tmp_path,
        mode="check",
        snapshot=plan,
        trial_config=evidence.TrialConfigPlan(
            trial_config.argv_path, trial_config.sha256
        ),
    )

    assert decision == ("unverified", ("ASV command plan is unavailable",))


def test_formal_accounts_for_asv_shortening_long_environment_names(
    evidence: ModuleType,
    plan: SnapshotPlan,
) -> None:
    paths = evidence.required_archive_files(
        mode="formal", snapshot=plan, environments={("host", "e" * 128): "build-long"}
    )

    assert "results/host/aaaaaaaa-env-c98024da1bbd194c457134f8fb921848.json" in paths


def test_smoke_requires_independently_expected_environments(
    tmp_path: Path, evidence: ModuleType, plan: SnapshotPlan
) -> None:
    publish(tmp_path, "smoke", files_for("smoke"))

    decision = evidence.evaluate_archive(tmp_path, mode="smoke", snapshot=plan)

    assert decision == ("unverified", ("Expected ASV environments are unavailable",))


def test_commands_cannot_share_a_config_path_outside_the_plan(
    tmp_path: Path,
    evidence: ModuleType,
    plan: SnapshotPlan,
    trial_config: TrialConfigPlan,
) -> None:
    publish(
        tmp_path,
        "check",
        files_for("check"),
        first_config="elsewhere.json",
        second_config="elsewhere.json",
    )

    decision = evidence.evaluate_archive(
        tmp_path, mode="check", snapshot=plan, trial_config=trial_config
    )

    assert decision == ("fail", ("Invalid machine command evidence",))


def test_rehashed_trial_config_cannot_replace_planned_bytes(
    tmp_path: Path,
    evidence: ModuleType,
    plan: SnapshotPlan,
    trial_config: TrialConfigPlan,
) -> None:
    files = files_for("check")
    trial = json.loads(files["results/trial-config.json"])
    trial["repo"] = "elsewhere"
    files["results/trial-config.json"] = json.dumps(trial).encode()
    publish(tmp_path, "check", files)

    decision = evidence.evaluate_archive(
        tmp_path, mode="check", snapshot=plan, trial_config=trial_config
    )

    assert decision == ("fail", ("Trial config digest disagrees with the plan",))


def test_missing_runtime_entry_is_unverified_even_if_the_inventory_exists(
    tmp_path: Path,
    evidence: ModuleType,
    plan: SnapshotPlan,
    trial_config: TrialConfigPlan,
) -> None:
    files = files_for("smoke")
    files["results/asv-environments.json"] = b'{"build-first": {"runtime": {}}}'
    publish(tmp_path, "smoke", files)

    decision = evidence.evaluate_archive(
        tmp_path,
        mode="smoke",
        snapshot=plan,
        trial_config=trial_config,
        environments={
            ("host", "first"): "build-first",
            ("host", "second"): "build-second",
        },
    )

    assert decision == (
        "unverified",
        ("Missing archive runtime evidence: build-second",),
    )
