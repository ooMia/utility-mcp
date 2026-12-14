"""Verify that ASV results come from the trial's intended installs."""

import hashlib
import re
from collections.abc import Mapping, Sequence
from pathlib import Path
from types import MappingProxyType
from typing import Literal, NamedTuple

type EnvironmentKey = tuple[str, str]
type Verdict = Literal["pass", "fail", "unverified"]

_SOURCE_SHA = re.compile(r"[0-9a-f]{40}")
_WHEEL_SHA256 = re.compile(r"[0-9a-f]{64}")
_PYTHON = re.compile(r"([0-9]+\.[0-9]+(?:\.[0-9]+)?)(t?)")
_DISTRIBUTION = re.compile(r"[a-zA-Z0-9]+(?:[-_.]+[a-zA-Z0-9]+)*")
_MISSING = object()


class Decision(NamedTuple):
    """WP-01 environment verdict and diagnostic reasons."""

    verdict: Verdict
    reasons: tuple[str, ...] = ()


class TrialEnvironment(NamedTuple):
    """One logical ASV environment and its physical build directory."""

    directory: str
    native_path: Path
    python: str
    requirements: Mapping[str, str]
    build_env_vars: Mapping[str, str]
    env_vars: Mapping[str, str]


class ExpectedEnvironments(NamedTuple):
    """The environment identities and installation inputs fixed before execution."""

    source_sha: str
    project: str
    env_root: Path
    install_checksum: tuple[object, ...]
    environments: Mapping[EnvironmentKey, TrialEnvironment]


class InstalledWheel(NamedTuple):
    """Local wheel path and SHA-256 from the installed project's pip metadata."""

    path: Path
    sha256: str


class RuntimeInventory(NamedTuple):
    """Facts captured by the original environment's isolated Python process.

    None means the corresponding fact was unavailable. Cache hashes come from
    the runner's view of the wheel bytes, independently of the pip metadata.
    Paths retain their original values when the archive is replayed elsewhere.
    """

    python_version: tuple[int, int, int] | None
    free_threaded: bool | None
    prefix: Path | None
    executable: Path | None
    site_packages: Path | None
    project_origin: Path | None
    distribution_origin: Path | None
    distributions: Sequence[tuple[str, str]] | None
    cached_wheel_hashes: Mapping[str, str]
    installed_wheel: InstalledWheel | None = None


def _digest_name(name: str) -> str:
    return hashlib.md5(name.encode("utf-8"), usedforsecurity=False).hexdigest()


def _inside(path: Path, parent: Path) -> bool:
    return path != parent and path.is_relative_to(parent) and ".." not in path.parts


def _distribution_name(name: str) -> str:
    return re.sub(r"[-_.]+", "-", name).lower()


def _install_checksum(items: Sequence[object]) -> tuple[object, ...]:
    return tuple(tuple(item) if isinstance(item, list) else item for item in items)


def expected_environments(
    trial: Mapping[str, object],
    *,
    machine: str,
    source_sha: str,
    env_root: Path,
) -> ExpectedEnvironments:
    """Expand the pinned ASV uv matrix without creating any environments.

    The caller supplies the resolved machine and original absolute trial env_dir.
    This benchmark group uses CPython selectors and exact distribution pins.
    """
    from asv.config import Config
    from asv.environment import get_env_name, iter_matrix
    from asv.results import get_filename

    if not _SOURCE_SHA.fullmatch(source_sha) or trial.get("branches") != [source_sha]:
        raise ValueError("Invalid trial source SHA")
    if (
        machine in {"", ".", ".."}
        or Path(machine).name != machine
        or not env_root.is_absolute()
        or ".." in env_root.parts
    ):
        raise ValueError("Trial requires a machine and an absolute environment root")
    if trial.get("environment_type") != "uv":
        raise ValueError("Trial requires the ASV uv environment type")
    project = trial.get("project")
    if not isinstance(project, str) or not _DISTRIBUTION.fullmatch(project):
        raise ValueError("Invalid trial project distribution")

    config = Config.from_json(dict(trial))
    expected = {}
    for entry in iter_matrix("uv", config.pythons, config):
        python = entry["python", None]
        if not isinstance(python, str) or not _PYTHON.fullmatch(python):
            raise ValueError("Unsupported Python selector in ASV trial")
        requirements = {
            key: value for (kind, key), value in entry.items() if kind == "req"
        }
        if not all(
            _DISTRIBUTION.fullmatch(name) and isinstance(version, str)
            for name, version in requirements.items()
        ):
            raise ValueError("Trial requirements must use distribution names")
        if len({_distribution_name(name) for name in requirements}) != len(
            requirements
        ):
            raise ValueError("Trial requirements contain a duplicate distribution")
        build = {key: value for (kind, key), value in entry.items() if kind == "env"}
        run = {
            key: value for (kind, key), value in entry.items() if kind == "env_nobuild"
        }
        tagged = {("build", key): value for key, value in build.items()} | {
            ("nobuild", key): value for key, value in run.items()
        }
        name = get_env_name("uv", python, requirements, tagged)
        directory = _digest_name(
            get_env_name("uv", python, requirements, tagged, build=True)
        )
        key = machine, name
        if key in expected:
            raise ValueError(f"Trial has a duplicate ASV environment: {name}")
        expected[key] = TrialEnvironment(
            directory,
            Path(get_filename(machine, source_sha, name)),
            python,
            MappingProxyType(requirements),
            MappingProxyType(build),
            MappingProxyType(build | run),
        )
    if not expected:
        raise ValueError("Trial selects no ASV environments")
    # ASV 0.6.6 Environment._get_install_checksum records these fields in order.
    checksum = _install_checksum(
        [
            config.repo_subdir,
            config.install_timeout,
            config.project,
            config.build_command,
            config.install_command,
            config.uninstall_command,
        ]
    )
    return ExpectedEnvironments(
        source_sha, project, env_root, checksum, MappingProxyType(expected)
    )


class _Checks:
    def __init__(self) -> None:
        self.failures: list[str] = []
        self.missing: list[str] = []

    def match(self, actual: object, expected: object, label: str) -> None:
        if actual is _MISSING:
            self.missing.append(f"{label} unavailable")
        elif actual != expected:
            self.failures.append(f"{label} mismatch")

    def require(self, condition: bool, label: str) -> None:
        if not condition:
            self.failures.append(label)

    def decision(self) -> Decision:
        if self.failures:
            return Decision("fail", tuple(self.failures + self.missing))
        if self.missing:
            return Decision("unverified", tuple(self.missing))
        return Decision("pass")


def _check_native(
    expected: ExpectedEnvironments,
    results: Sequence[tuple[Path, Mapping[str, object]]],
    *,
    require_native: bool,
    checks: _Checks,
) -> None:
    seen: set[EnvironmentKey] = set()
    for path, result in results:
        params = result.get("params")
        machine = params.get("machine") if isinstance(params, Mapping) else None
        name = result.get("env_name")
        if not isinstance(machine, str) or not isinstance(name, str):
            checks.failures.append("Invalid native result machine or environment name")
            continue
        key = machine, name
        label = f"{machine}/{name} native result"
        checks.match(path.parent, Path(machine), f"{label} directory machine")
        checks.require(key not in seen, f"duplicate {label}")
        seen.add(key)
        trial = expected.environments.get(key)
        if trial is None:
            checks.failures.append(f"unexpected {label}")
            continue
        checks.match(path, trial.native_path, f"{label} path")
        checks.match(
            result.get("commit_hash", _MISSING), expected.source_sha, f"{label} commit"
        )
        checks.match(result.get("python", _MISSING), trial.python, f"{label} Python")
        checks.match(
            result.get("requirements", _MISSING),
            trial.requirements,
            f"{label} requirements",
        )
        checks.match(
            result.get("env_vars", _MISSING),
            trial.env_vars,
            f"{label} environment variables",
        )
    if require_native:
        for machine, name in sorted(expected.environments.keys() - seen):
            checks.missing.append(f"{machine}/{name} native result unavailable")


def _check_wheel(
    runtime: RuntimeInventory,
    prefix: Path,
    source_sha: str,
    label: str,
    checks: _Checks,
) -> None:
    wheel = runtime.installed_wheel
    if wheel is None:
        checks.missing.append(f"{label} installed wheel provenance unavailable")
        return
    cache_dir = prefix / "asv-build-cache" / source_sha
    if wheel.path.parent != cache_dir or wheel.path.suffix != ".whl":
        checks.failures.append(
            f"{label} installed wheel path does not match the target cache"
        )
        return
    checks.require(
        bool(_WHEEL_SHA256.fullmatch(wheel.sha256)),
        f"{label} invalid installed wheel hash",
    )
    cache_key = wheel.path.relative_to(prefix).as_posix()
    checks.match(
        runtime.cached_wheel_hashes.get(cache_key, _MISSING),
        wheel.sha256,
        f"{label} cached wheel hash",
    )


def _check_paths(
    runtime: RuntimeInventory, prefix: Path, label: str, checks: _Checks
) -> None:
    checks.match(runtime.prefix or _MISSING, prefix, f"{label} Python prefix")
    checks.match(
        runtime.executable or _MISSING,
        prefix / "bin/python",
        f"{label} Python executable",
    )
    if runtime.site_packages is None:
        checks.missing.append(f"{label} site-packages unavailable")
    else:
        checks.require(
            _inside(runtime.site_packages, prefix),
            f"{label} site-packages is outside the environment",
        )
    if runtime.project_origin is None:
        checks.missing.append(f"{label} project origin unavailable")
    elif runtime.site_packages is not None:
        checks.require(
            _inside(runtime.project_origin, runtime.site_packages),
            f"{label} project origin is outside site-packages",
        )
        checks.match(
            runtime.distribution_origin or _MISSING,
            runtime.project_origin,
            f"{label} installed distribution origin",
        )


def _check_distributions(
    runtime: RuntimeInventory,
    project: str,
    requirements: Mapping[str, str],
    label: str,
    checks: _Checks,
) -> None:
    if runtime.distributions is None:
        checks.missing.append(f"{label} installed distributions unavailable")
        return
    installed = {}
    for name, version in runtime.distributions:
        normalized = _distribution_name(name)
        checks.require(
            normalized not in installed, f"{label} duplicate distribution: {normalized}"
        )
        checks.require(
            bool(_DISTRIBUTION.fullmatch(name) and version),
            f"{label} invalid distribution entry",
        )
        installed[normalized] = version
    checks.require(
        _distribution_name(project) in installed,
        f"{label} project distribution missing: {project}",
    )
    for name, version in requirements.items():
        actual = installed.get(_distribution_name(name))
        checks.require(
            actual is not None and (not version or actual == version),
            f"{label} requires {name + '==' + version if version else name}",
        )


def _check_runtime(
    expected: ExpectedEnvironments,
    trial: TrialEnvironment,
    runtime: RuntimeInventory,
    label: str,
    checks: _Checks,
) -> None:
    version = tuple(int(part) for part in trial.python.removesuffix("t").split("."))
    actual = runtime.python_version
    checks.match(
        actual[: len(version)] if actual is not None else _MISSING,
        version,
        f"{label} Python version",
    )
    flag = runtime.free_threaded
    checks.match(
        _MISSING if flag is None else flag,
        trial.python.endswith("t"),
        f"{label} Python ABI",
    )
    prefix = expected.env_root / trial.directory
    _check_paths(runtime, prefix, label, checks)
    _check_distributions(runtime, expected.project, trial.requirements, label, checks)
    _check_wheel(runtime, prefix, expected.source_sha, label, checks)


def evaluate_environments(
    expected: ExpectedEnvironments,
    *,
    install_status: Mapping[str, Mapping[str, object]],
    env_info: Mapping[str, Mapping[str, object]],
    inventories: Mapping[str, RuntimeInventory],
    native_results: Sequence[tuple[Path, Mapping[str, object]]],
    require_native: bool,
) -> Decision:
    """Validate same-run archive evidence against the pre-run uv matrix.

    The caller verifies archive integrity and rejects duplicate JSON keys before
    constructing these inputs. Metadata and runtime are keyed by ASV directory;
    native rows retain their path relative to results_dir before deduplication.
    Formal requires native results. Smoke can omit them and supplies case execution
    evidence separately. The check profile does not need this install gate.
    """
    checks = _Checks()
    if not expected.environments:
        return Decision("fail", ("Trial selects no ASV environments",))
    directories = {trial.directory for trial in expected.environments.values()}
    for channel, records in (
        ("install status", install_status),
        ("env-info", env_info),
        ("runtime", inventories),
    ):
        for directory in sorted(records.keys() - directories):
            checks.failures.append(f"unexpected {channel} directory: {directory}")

    _check_native(
        expected, native_results, require_native=require_native, checks=checks
    )
    for (machine, name), trial in sorted(expected.environments.items()):
        label = f"{machine}/{name}"
        status = install_status.get(trial.directory, {})
        checks.match(
            status.get("version", _MISSING), 1, f"{label} install status version"
        )
        checks.match(
            status.get("commit_hash", _MISSING),
            expected.source_sha,
            f"{label} install commit",
        )
        checksum = status.get("install_checksum", _MISSING)
        checks.match(
            _install_checksum(checksum) if isinstance(checksum, list) else checksum,
            expected.install_checksum,
            f"{label} install checksum",
        )
        info = env_info.get(trial.directory, {})
        checks.match(info.get("tool_name", _MISSING), "uv", f"{label} env-info tool")
        checks.match(
            info.get("python", _MISSING), trial.python, f"{label} env-info Python"
        )
        checks.match(
            info.get("requirements", _MISSING),
            trial.requirements,
            f"{label} env-info requirements",
        )
        checks.match(
            info.get("build_env_vars", _MISSING),
            trial.build_env_vars,
            f"{label} env-info build environment",
        )
        runtime = inventories.get(trial.directory)
        if runtime is None:
            checks.missing.append(f"{label} runtime unavailable")
        else:
            _check_runtime(expected, trial, runtime, label, checks)
    return checks.decision()
