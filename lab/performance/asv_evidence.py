"""Make an ASV archive evidence decision from independent run expectations."""

import hashlib
import re
from collections.abc import Mapping
from pathlib import Path
from typing import Literal, NamedTuple

if __package__:
    from .asv_snapshot import (
        BENCHMARKS,
        HARNESS_REQUIRED,
        SnapshotPlan,
        verify_snapshot,
    )
    from .collect_asv_results import _verified_json, verify_archive
else:
    from asv_snapshot import BENCHMARKS, HARNESS_REQUIRED, SnapshotPlan, verify_snapshot
    from collect_asv_results import _verified_json, verify_archive

type Mode = Literal["check", "smoke", "formal"]
type EnvironmentKey = tuple[str, str]
type Verdict = Literal["pass", "fail", "unverified"]

CHECKSUMS = "SHA256SUMS.json"
MANIFEST = "manifest.json"
TRIAL_CONFIG = "results/trial-config.json"
SMOKE_EXECUTION = "results/smoke-execution.json"
RUNTIME_INVENTORY = "results/asv-environments.json"
DISCOVERY = "results/benchmarks.json"
_ASV_MAX_ENV_NAME = 128
_COMPONENT = re.compile(r"[^\\/:\x00-\x1f\x7f]+")


class Decision(NamedTuple):
    """Archive evidence verdict, in the shape defined by the WP-01 contract."""

    verdict: Verdict
    reasons: tuple[str, ...] = ()


class TrialConfigPlan(NamedTuple):
    """Config path and digest plus complete argv fixed before execution."""

    argv_path: str
    sha256: str
    commands: tuple[tuple[str, ...], ...] = ()


def _component(name: object) -> bool:
    return (
        isinstance(name, str)
        and name not in {".", ".."}
        and _COMPONENT.fullmatch(name) is not None
    )


def _command_logs(mode: Mode) -> tuple[tuple[str, str, str], ...]:
    return tuple(
        (
            command,
            f"logs/{index:02}-{command}.stdout.log",
            f"logs/{index:02}-{command}.stderr.log",
        )
        for index, command in enumerate(
            ("machine", "check" if mode == "check" else "run"), 1
        )
    )


def _native_result(machine: str, environment: str, source_sha: str) -> str:
    # ASV 0.6.6 uses this hash only to shorten the filename component.
    if len(environment) >= _ASV_MAX_ENV_NAME:
        environment = (
            "env-"
            + hashlib.md5(environment.encode(), usedforsecurity=False).hexdigest()
        )
    return f"results/{machine}/{source_sha[:8]}-{environment}.json"


def required_archive_files(
    *,
    mode: Mode,
    snapshot: SnapshotPlan | None,
    environments: Mapping[EnvironmentKey, str] | None = None,
) -> frozenset[str]:
    """Compute required assets. Environments map logical identities to ASV directories."""
    if mode not in {"check", "smoke", "formal"}:
        raise ValueError(f"Unknown ASV evidence mode: {mode}")

    files = {MANIFEST, CHECKSUMS, TRIAL_CONFIG}
    files.update(f"snapshot/{name}" for name in HARNESS_REQUIRED)
    files.update(
        path for _, stdout, stderr in _command_logs(mode) for path in (stdout, stderr)
    )
    if snapshot is not None:
        files.update(f"snapshot/{name}" for name in snapshot.files)
    if mode == "check":
        return frozenset(files)

    files.update((RUNTIME_INVENTORY, SMOKE_EXECUTION if mode == "smoke" else DISCOVERY))
    for (machine, environment), directory in (environments or {}).items():
        if not all(_component(name) for name in (machine, environment, directory)):
            raise ValueError(
                "Invalid expected ASV machine, environment or directory name"
            )
        files.update(
            (
                f"results/{machine}/machine.json",
                f"env/{directory}/asv-env-info.json",
                f"env/{directory}/asv-install-status.json",
            )
        )
        if mode == "formal" and snapshot is not None:
            files.add(_native_result(machine, environment, snapshot.source_sha))
    return frozenset(files)


def _command_config(argv: object, command: str) -> str | None:
    if (
        not isinstance(argv, list)
        or argv[1:4] != ["-m", "asv", command]
        or argv.count("--config") != 1
    ):
        return None
    index = argv.index("--config") + 1
    config = argv[index : index + 1]
    if (
        config
        and isinstance(config[0], str)
        and config[0]
        and not config[0].startswith("-")
    ):
        return config[0]
    return None


def _command_evidence(
    manifest: Mapping[str, object], mode: Mode, trial_config: TrialConfigPlan
) -> Decision:
    exit_status = manifest.get("exit_status")
    commands = manifest.get("commands")
    expected = _command_logs(mode)
    if (
        not isinstance(commands, list)
        or len(commands) != len(expected)
        or exit_status is None
    ):
        return Decision("unverified", ("Command results are incomplete",))
    if type(exit_status) is not int:
        return Decision("fail", ("Invalid ASV process exit status",))
    if len(trial_config.commands) != len(expected):
        return Decision("unverified", ("ASV command plan is unavailable",))
    for row, (command, stdout, stderr), argv in zip(
        commands, expected, trial_config.commands, strict=True
    ):
        if not isinstance(row, dict):
            return Decision("fail", (f"Invalid {command} command evidence",))
        status = row.get("exit_status")
        if status is None:
            return Decision("unverified", (f"Missing {command} command exit status",))
        if "config_sha256" not in row:
            return Decision("unverified", (f"Missing {command} command config digest",))
        if (
            type(status) is not int
            or (exit_status == 0 and status != 0)
            or row.get("argv") != list(argv)
            or _command_config(row.get("argv"), command) != trial_config.argv_path
            or row.get("config_sha256") != trial_config.sha256
            or row.get("stdout") != stdout
            or row.get("stderr") != stderr
        ):
            return Decision("fail", (f"Invalid {command} command evidence",))
    return Decision("pass")


def _verify_snapshot_evidence(
    archive: Path,
    manifest: Mapping[str, object],
    inventory: dict[str, str],
    snapshot: SnapshotPlan,
) -> Decision:
    if (
        manifest.get("source_sha") != snapshot.source_sha
        or manifest.get("harness_head") != snapshot.harness_head
    ):
        return Decision("fail", ("Snapshot Git revisions disagree with manifest",))
    if "harness_changes" not in manifest:
        return Decision("unverified", ("Missing harness snapshot declaration",))
    if manifest["harness_changes"] != snapshot.harness_changes:
        return Decision("fail", ("Snapshot harness changes disagree with the plan",))

    trial = _verified_json(archive, inventory, TRIAL_CONFIG)
    run_id = manifest.get("run_id")
    if (
        not _component(run_id)
        or trial.get("benchmark_dir") != f".asv/runs/{run_id}/snapshot/{BENCHMARKS}"
    ):
        return Decision(
            "fail", ("Trial config does not name the intended benchmark snapshot",)
        )
    if trial.get("branches") != [snapshot.source_sha]:
        return Decision(
            "fail", ("Trial config source disagrees with the snapshot plan",)
        )

    reasons = verify_snapshot(archive / "snapshot", snapshot)
    return Decision("fail", reasons) if reasons else Decision("pass")


def _missing_runtime(
    archive: Path, inventory: dict[str, str], directories: set[str]
) -> tuple[str, ...]:
    recorded = _verified_json(archive, inventory, RUNTIME_INVENTORY)
    reasons = []
    for directory in sorted(directories):
        row = recorded.get(directory)
        if not isinstance(row, dict) or not isinstance(row.get("runtime"), dict):
            reasons.append(f"Missing archive runtime evidence: {directory}")
    return tuple(reasons)


def evaluate_archive(
    archive: Path,
    *,
    mode: Mode,
    snapshot: SnapshotPlan | None,
    trial_config: TrialConfigPlan | None = None,
    environments: Mapping[EnvironmentKey, str] | None = None,
) -> Decision:
    """Verify archive coverage, checksums and provenance without changing the archive.

    The caller supplies the pre-run trial configuration and complete argv
    from the profile. The runner records the invoked argv and the config_sha256
    digest of the config on disk. Legacy archives can be read by the
    existing collector when this evidence decision is unverified. Case and
    environment semantics are checked by their respective evaluators.
    """
    try:
        required = required_archive_files(
            mode=mode, snapshot=snapshot, environments=environments
        )
        missing_controls = [
            name
            for name in (MANIFEST, CHECKSUMS)
            if not (archive / name).exists(follow_symlinks=False)
        ]
        if missing_controls:
            return Decision(
                "unverified",
                tuple(
                    f"Missing required archive evidence: {name}"
                    for name in sorted(missing_controls)
                ),
            )
        manifest, inventory = verify_archive(archive)
        if manifest.get("mode") != mode:
            return Decision("fail", ("Archive mode disagrees with the expected mode",))

        missing = required.difference(inventory, (CHECKSUMS,))
        if missing:
            return Decision(
                "unverified",
                tuple(
                    f"Missing required archive evidence: {name}"
                    for name in sorted(missing)
                ),
            )
        if snapshot is None:
            return Decision("unverified", ("Snapshot plan is unavailable",))
        if mode != "check":
            if not environments:
                return Decision(
                    "unverified", ("Expected ASV environments are unavailable",)
                )
            if missing_runtime := _missing_runtime(
                archive, inventory, set(environments.values())
            ):
                return Decision("unverified", missing_runtime)
        if trial_config is None:
            return Decision("unverified", ("Trial config plan is unavailable",))
        if inventory[TRIAL_CONFIG] != trial_config.sha256:
            return Decision("fail", ("Trial config digest disagrees with the plan",))

        recorded = manifest.get("sha256", {})
        if missing_hashes := (set(snapshot.files) | {TRIAL_CONFIG}).difference(
            recorded
        ):
            return Decision(
                "unverified",
                tuple(
                    f"Missing manifest input digest: {name}"
                    for name in sorted(missing_hashes)
                ),
            )
        provenance = _verify_snapshot_evidence(archive, manifest, inventory, snapshot)
        if provenance.verdict != "pass":
            return provenance
        return _command_evidence(manifest, mode, trial_config)
    except (OSError, ValueError) as error:
        return Decision("fail", (str(error),))
