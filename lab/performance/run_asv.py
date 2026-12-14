"""Run one fixed ASV profile and retain evidence for its exact source and harness."""

import argparse
import hashlib
import json
import os
import platform
import re
import shutil
import sqlite3
import subprocess
import sys
import sysconfig
import tempfile
import tomllib
from collections.abc import Callable, Iterable
from datetime import UTC, datetime
from itertools import product
from pathlib import Path
from typing import BinaryIO, NamedTuple

PERFORMANCE = Path("lab/performance")
ORIGINAL_CONFIG = PERFORMANCE / "asv.conf.jsonc"
BENCHMARKS = PERFORMANCE / "benchmarks"
RUNNER = PERFORMANCE / "run_asv.py"
PUBLICATION_INPUTS = tuple(
    PERFORMANCE / name
    for name in (
        "publish_asv_record.py",
        "collect_asv_results.py",
        "append_run_record.py",
    )
)
BASELINE_SHA = "71c835aa0414efe40afdcf46525e9a1cd17a72ee"
BASELINE_SUITE = "sqlite_writer|catalog_reads|integration_tests"
BASELINE_MODULES = ("sqlite_writer.py", "catalog_reads.py", "integration_tests.py")
TARGET_SUITE = "observation_writer.CompletedWriter|request_payloads|observation_query|integration_tests"
SDK_SUITE = "observation_writer.SDKRequests"
DISCOVERY_VERSION = 2
DISTRIBUTION_ENTRY_SIZE = 2
MEASUREMENT_SELECTOR = r"^measurement_middleware\."
CATALOG_SELECTOR = r"^catalog_reads\."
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
GIT_BEST_SMOKE_CASES = frozenset(
    f"{GIT_BEST_NAME}({variant!r}, {size}, {selection!r})"
    for variant in GIT_BEST_VARIANTS
    for size, selection in ((1, "all"), (16, "single"), (64, "all"))
)
GIT_BEST_FORMAL_CASES = frozenset(
    f"{GIT_BEST_NAME}({variant!r}, {size}, {selection!r})"
    for variant in GIT_BEST_VARIANTS
    for size in range(1, 65)
    for selection in ("single", "all")
)

PRODUCT_PATHS = (
    "src",
    "tests",
    "pyproject.toml",
    "uv.lock",
    ".python-version",
    "README.md",
    ":(exclude)tests/test_asv_runner.py",
)
HARNESS_PATHS = ("config.toml", str(ORIGINAL_CONFIG), str(BENCHMARKS), str(RUNNER))
ENV_METADATA = ("*/asv-env-info.json", "*/asv-install-status.json")
UNAVAILABLE = "unavailable"
PUBLICATION_OUTPUT_LIMIT = 4096
PROBE_LIMIT = 65_536

ENV_INVENTORY_SCRIPT = """
import json
import sqlite3
import sys
import sysconfig
from importlib import metadata, util

spec = util.find_spec("utility_mcp")
print(json.dumps({
    "python_version": sys.version,
    "python_executable": sys.executable,
    "python_prefix": sys.prefix,
    "python_free_thread_build_flag": sysconfig.get_config_var("Py_GIL_DISABLED"),
    "sqlite_version": sqlite3.sqlite_version,
    "utility_mcp_origin": spec.origin if spec and spec.origin else "unavailable",
    "distributions": sorted(
        (dist.metadata["Name"], dist.version)
        for dist in metadata.distributions()
        if dist.metadata["Name"] and dist.version
    ),
}))
"""


class Profile(NamedTuple):
    """Measure a fixed source and suite, or check the active suite."""

    mode: str
    selector: str | None = None
    source_sha: str | None = None
    required_selectors: tuple[str, ...] = ()
    expected_cases: int | None = None
    required_dependencies: tuple[tuple[str, str], ...] = ()
    discovery_modules: tuple[str, ...] = ()
    expected_case_names: frozenset[str] = frozenset()


PROFILES = {
    "check": Profile("check"),
    "measurement-smoke": Profile(
        "smoke",
        MEASUREMENT_SELECTOR,
        required_selectors=(MEASUREMENT_SELECTOR,),
        expected_cases=9,
        discovery_modules=("measurement_middleware.py",),
    ),
    "rf01-formal": Profile(
        "formal",
        f"{MEASUREMENT_SELECTOR}|{CATALOG_SELECTOR}",
        required_selectors=(MEASUREMENT_SELECTOR, CATALOG_SELECTOR),
        expected_cases=11,
        discovery_modules=("measurement_middleware.py", "catalog_reads.py"),
    ),
    "git-best-smoke": Profile(
        "smoke",
        "|".join(GIT_BEST_SMOKE),
        required_selectors=GIT_BEST_SMOKE,
        expected_cases=18,
        required_dependencies=GIT_BEST_DEPENDENCIES,
        discovery_modules=GIT_BEST_MODULES,
        expected_case_names=GIT_BEST_SMOKE_CASES,
    ),
    "git-best": Profile(
        "formal",
        "|".join(GIT_BEST_FORMAL),
        required_selectors=GIT_BEST_FORMAL,
        expected_cases=768,
        required_dependencies=GIT_BEST_DEPENDENCIES,
        discovery_modules=GIT_BEST_MODULES,
        expected_case_names=GIT_BEST_FORMAL_CASES,
    ),
    "baseline-smoke": Profile(
        "smoke", BASELINE_SUITE, BASELINE_SHA, discovery_modules=BASELINE_MODULES
    ),
    "baseline": Profile(
        "formal", BASELINE_SUITE, BASELINE_SHA, discovery_modules=BASELINE_MODULES
    ),
    "sdk-baseline-smoke": Profile("smoke", SDK_SUITE, BASELINE_SHA),
    "sdk-baseline": Profile("formal", SDK_SUITE, BASELINE_SHA),
    "target-smoke": Profile("smoke", TARGET_SUITE),
    "target": Profile("formal", TARGET_SUITE),
    "sdk-target-smoke": Profile("smoke", SDK_SUITE),
    "sdk-target": Profile("formal", SDK_SUITE),
}

type ASVExecutor = Callable[[list[str], Path, BinaryIO, BinaryIO], int]


def _timestamp() -> str:
    return datetime.now(UTC).isoformat()


def _write_json(path: Path, data: object) -> None:
    path.write_text(json.dumps(data, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def _sha256(path: Path) -> str:
    with path.open("rb") as file:
        return hashlib.file_digest(file, "sha256").hexdigest()


def _git(root: Path, *args: str) -> str:
    git = shutil.which("git")
    if git is None:
        raise FileNotFoundError("git is required to identify the checkout.")
    return subprocess.run(  # noqa: S603
        [git, *args],
        cwd=root,
        check=True,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=30,
    ).stdout.rstrip("\n")


def _dirty_status(root: Path, untracked: str, *paths: str) -> list[str]:
    return _git(
        root,
        "status",
        "--porcelain=v1",
        f"--untracked-files={untracked}",
        "--ignore-submodules=none",
        "--",
        *paths,
    ).splitlines()


def _probe(program: str, *args: str) -> str:
    executable = shutil.which(program)
    if executable is None:
        return UNAVAILABLE
    try:
        output = subprocess.run(  # noqa: S603
            [executable, *args],
            check=True,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=5,
        ).stdout.strip()
    except OSError, subprocess.SubprocessError:
        return UNAVAILABLE
    return output if 0 < len(output) <= PROBE_LIMIT else UNAVAILABLE


def _cpu_model() -> str:
    try:
        with Path("/proc/cpuinfo").open(encoding="utf-8") as cpuinfo:
            for line in cpuinfo.read(65_536).splitlines():
                name, _, model = line.partition(":")
                if name.strip() in {"model name", "Hardware"} and model.strip():
                    return model.strip()
    except OSError:
        pass
    return platform.processor() or UNAVAILABLE


def _affinity() -> list[int] | None:
    try:
        return sorted(os.sched_getaffinity(0))
    except AttributeError, OSError:
        return None


def _governor(cpu: int) -> str:
    path = Path(f"/sys/devices/system/cpu/cpu{cpu}/cpufreq/scaling_governor")
    try:
        with path.open(encoding="utf-8") as governor:
            return governor.read(256).strip() or UNAVAILABLE
    except OSError:
        return UNAVAILABLE


def _filesystem(path: Path) -> str:
    return _probe(
        "findmnt", "--noheadings", "--output", "TARGET,FSTYPE", "--target", str(path)
    )


def _host_evidence(root: Path, run_dir: Path) -> dict[str, object]:
    affinity = _affinity()
    governor_cpu = affinity[0] if affinity else 0
    return {
        "python_version": sys.version,
        "python_executable": sys.executable,
        "python_free_thread_build_flag": sysconfig.get_config_var("Py_GIL_DISABLED"),
        "sqlite_version": sqlite3.sqlite_version,
        "platform": platform.platform(),
        "cpu_count": os.cpu_count(),
        "cpu_model": _cpu_model(),
        "cpu_affinity": affinity if affinity is not None else UNAVAILABLE,
        "governor_cpu": governor_cpu,
        "cpu_governor": _governor(governor_cpu),
        "filesystem_target_and_type": {
            "repo": _filesystem(root),
            "run": _filesystem(run_dir),
        },
        "uv_version": _probe("uv", "--version"),
    }


def _snapshot_files(root: Path) -> Iterable[Path]:
    transients = {".git", "__pycache__", ".pytest_cache", ".ruff_cache"}
    for directory, dirs, files in root.walk():
        dirs[:] = sorted(name for name in dirs if name not in transients)
        for name in sorted(files):
            path = directory / name
            if (
                name != ".env"
                and not name.startswith(".env.")
                and not name.endswith((".pyc", ".pyo", ":Zone.Identifier"))
                and path.is_file(follow_symlinks=False)
            ):
                yield path


def _snapshot_inputs(
    root: Path,
    snapshot_dir: Path,
    publication_inputs: tuple[Path, ...] = (),
    *,
    profile: Profile | None = None,
) -> dict[str, str]:
    paths = [Path("uv.lock"), ORIGINAL_CONFIG, RUNNER, *publication_inputs]
    suite = [path.relative_to(root) for path in _snapshot_files(root / BENCHMARKS)]
    if profile is not None and profile.discovery_modules:
        required = {
            BENCHMARKS / "__init__.py",
            *(BENCHMARKS / name for name in profile.discovery_modules),
        }
        missing = required.difference(suite)
        if missing:
            names = ", ".join(path.as_posix() for path in sorted(missing))
            raise ValueError(f"Required ASV discovery files missing: {names}")
        # ASV imports modules before applying selectors. Keep required code and data.
        suite = [
            path
            for path in suite
            if path in required or path.suffix not in {".py", ".so", ".pyd"}
        ]
    paths.extend(suite)
    if (root / "config.toml").is_file():
        paths.append(Path("config.toml"))
    hashes = {}
    for path in paths:
        target = snapshot_dir / path
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(root / path, target)
        hashes[path.as_posix()] = _sha256(target)
    return hashes


def _trial_config(
    original: Path,
    performance: Path,
    run_dir: Path,
    source_sha: str,
    *,
    profile: Profile | None = None,
) -> bytes:
    # The repository's original config uses JSON syntax with the .jsonc extension.
    config = json.loads(original.read_bytes())
    if config.get("repo") != "../.." or config.get("benchmark_dir") != "benchmarks":
        raise ValueError(
            "The ASV config must point to the repository and benchmark suite."
        )
    config["branches"] = [source_sha]
    config["benchmark_dir"] = (
        (run_dir / "snapshot" / BENCHMARKS).relative_to(performance).as_posix()
    )
    for kind in ("env", "results", "html"):
        config[f"{kind}_dir"] = (run_dir.relative_to(performance) / kind).as_posix()
    if profile is not None:
        dependencies = dict(profile.required_dependencies)
        if profile.source_sha is None and "ast-grep-py" not in dependencies:
            with (run_dir / "snapshot" / "uv.lock").open("rb") as lockfile:
                packages = tomllib.load(lockfile).get("package", [])
            for package in packages:
                if package["name"] == "ast-grep-py":
                    dependencies["ast-grep-py"] = package["version"]
                    break
        if dependencies:
            requirements = config.setdefault("matrix", {}).setdefault("req", {})
            for name, version in dependencies.items():
                requirements[name] = [version]
    return (json.dumps(config, indent=2, sort_keys=True) + "\n").encode()


def _asv_commands(profile: Profile, config: Path, source_sha: str) -> list[list[str]]:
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


def _unique_json_object(pairs: list[tuple[str, object]]) -> dict[str, object]:
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"Duplicate JSON key: {key}")
        result[key] = value
    return result


def _discovered_cases(metadata: object) -> set[str]:
    if not isinstance(metadata, dict) or metadata.get("version") != DISCOVERY_VERSION:
        raise ValueError("Invalid benchmarks.json version or structure.")
    cases: set[str] = set()
    for name, benchmark in metadata.items():
        if name == "version":
            continue
        if not isinstance(benchmark, dict) or benchmark.get("name") != name:
            raise ValueError(f"Invalid benchmarks.json entry: {name}")
        params = benchmark.get("params")
        if not isinstance(params, list) or any(
            not isinstance(axis, list)
            or not axis
            or not all(isinstance(value, str) for value in axis)
            or len(set(axis)) != len(axis)
            for axis in params
        ):
            raise ValueError(f"Invalid or duplicate benchmarks.json params: {name}")
        generated = (
            [f"{name}({', '.join(values)})" for values in product(*params)]
            if params
            else [name]
        )
        if len(set(generated)) != len(generated) or cases.intersection(generated):
            raise ValueError(f"Duplicate ASV cases: {name}")
        cases.update(generated)
    return cases


def _validate_discovery(profile: Profile, results: Path) -> dict[str, int]:
    metadata = json.loads(
        (results / "benchmarks.json").read_bytes(),
        object_pairs_hook=_unique_json_object,
    )
    cases = _discovered_cases(metadata)
    selected = set()
    for selector in profile.required_selectors:
        matches = {case for case in cases if re.search(selector, case)}
        if not matches:
            raise ValueError(f"Required ASV selector matched no cases: {selector}")
        selected.update(matches)
    actual = {case for case in cases if re.search(profile.selector or "", case)}
    if selected != actual:
        raise ValueError("Required ASV selectors disagree with the CLI selector.")
    if profile.expected_cases is not None and len(selected) != profile.expected_cases:
        raise ValueError(
            f"Expected {profile.expected_cases} ASV cases, found {len(selected)}."
        )
    if profile.expected_case_names and selected != profile.expected_case_names:
        raise ValueError("Discovered Git Best case set differs from the expected set.")
    return {"selected_cases": len(selected)}


def _isolated_asv_executor(run_dir: Path) -> ASVExecutor:
    """Keep ASV machine state isolated without relocating toolchain storage."""
    original_home = Path.home()
    env = os.environ.copy()
    for key, suffix in (
        ("XDG_CACHE_HOME", ".cache"),
        ("XDG_DATA_HOME", ".local/share"),
        ("XDG_CONFIG_HOME", ".config"),
        ("CARGO_HOME", ".cargo"),
        ("RUSTUP_HOME", ".rustup"),
    ):
        if not env.get(key):
            env[key] = str(original_home / suffix)

    home = run_dir / "home"
    home.mkdir(mode=0o700)
    env["HOME"] = str(home.resolve())

    def execute(argv: list[str], cwd: Path, stdout: BinaryIO, stderr: BinaryIO) -> int:
        return subprocess.run(  # noqa: S603
            argv,
            cwd=cwd,
            env=env,
            stdin=subprocess.DEVNULL,
            stdout=stdout,
            stderr=stderr,
            check=False,
        ).returncode

    return execute


def _inventory_environments(run_dir: Path) -> str:
    env_root = run_dir / "env"
    inventories = {}
    for env in sorted(env_root.glob("*/")):
        if not env.is_dir():
            continue
        output = _probe(str(env / "bin/python"), "-I", "-B", "-c", ENV_INVENTORY_SCRIPT)
        try:
            runtime = json.loads(output)
        except json.JSONDecodeError:
            runtime = UNAVAILABLE
        if isinstance(runtime, dict) and runtime.get("python_prefix") != str(env):
            runtime = UNAVAILABLE
        inventories[env.name] = {
            "runtime": runtime,
            "build_cache_wheel_sha256": {
                path.relative_to(env).as_posix(): _sha256(path)
                for path in sorted(env.glob("asv-build-cache/*/*.whl"))
            },
        }
    if not inventories:
        return UNAVAILABLE
    path = "results/asv-environments.json"
    _write_json(run_dir / path, inventories)
    return path


class ASVInventoryError(ValueError):
    """Reject missing, malformed or incompatible ASV environment evidence."""


def _installed_distributions(details: object, env_name: str) -> dict[str, str]:
    runtime = details.get("runtime") if isinstance(details, dict) else None
    if not isinstance(runtime, dict):
        raise ASVInventoryError(f"ASV environment inventory unavailable: {env_name}")
    distributions = runtime.get("distributions")
    if not isinstance(distributions, list):
        raise ASVInventoryError(f"Invalid ASV distribution inventory: {env_name}")
    installed = {}
    for entry in distributions:
        if (
            not isinstance(entry, list)
            or len(entry) != DISTRIBUTION_ENTRY_SIZE
            or not all(isinstance(value, str) and value for value in entry)
        ):
            raise ASVInventoryError(f"Invalid ASV distribution inventory: {env_name}")
        name, version = entry
        normalized = re.sub(r"[-_.]+", "-", name).lower()
        if normalized in installed:
            raise ASVInventoryError(
                f"Duplicate ASV distribution: {env_name}/{normalized}"
            )
        installed[normalized] = version
    return installed


def _validate_dependencies(
    profile: Profile, run_dir: Path, inventory_path: str
) -> None:
    if inventory_path == UNAVAILABLE:
        raise ASVInventoryError("Required ASV environment inventory unavailable.")
    inventory = json.loads(
        (run_dir / inventory_path).read_bytes(), object_pairs_hook=_unique_json_object
    )
    if not isinstance(inventory, dict) or not inventory:
        raise ASVInventoryError("Invalid or empty ASV environment inventory.")
    for env_name, details in inventory.items():
        installed = _installed_distributions(details, env_name)
        for name, version in profile.required_dependencies:
            actual = installed.get(name)
            if actual != version:
                raise ASVInventoryError(
                    f"ASV environment {env_name} requires {name}=={version}; "
                    f"found {actual or 'missing'}."
                )


def _archive_files(run_dir: Path) -> Iterable[Path]:
    for directory in ("results", "logs"):
        yield from (run_dir / directory).rglob("*")
    yield from _snapshot_files(run_dir / "snapshot")
    for pattern in ENV_METADATA:
        yield from (run_dir / "env").glob(pattern)
    yield run_dir / "manifest.json"


def _copy_verified(source: Path, destination: Path) -> str:
    digest = _sha256(source)
    shutil.copyfile(source, destination)
    if _sha256(destination) != digest:
        raise OSError(f"Archive digest does not match for {source.name}.")
    return digest


def _archive_run(run_dir: Path, archive: Path) -> None:
    archive.parent.mkdir(parents=True, exist_ok=True)
    archive.mkdir()
    hashes = {}
    manifest = archive / "manifest.json"
    checksums = archive / "SHA256SUMS.json"
    manifest_pending = archive / ".manifest.json.tmp"
    checksums_pending = archive / ".SHA256SUMS.json.tmp"
    try:
        for source in _archive_files(run_dir):
            if not source.is_file():
                continue
            path = source.relative_to(run_dir)
            destination = (
                manifest_pending
                if source == run_dir / "manifest.json"
                else archive / path
            )
            destination.parent.mkdir(parents=True, exist_ok=True)
            hashes[path.as_posix()] = _copy_verified(source, destination)
        _write_json(checksums_pending, hashes)
        checksums_pending.replace(checksums)
        # Publish the verified manifest last, once both evidence files are ready.
        manifest_pending.replace(manifest)
    except OSError:
        checksums.unlink(missing_ok=True)
        manifest_pending.unlink(missing_ok=True)
        checksums_pending.unlink(missing_ok=True)
        raise


def _run_commands(
    argvs: list[list[str]],
    root: Path,
    run_dir: Path,
    manifest: dict[str, object],
    execute_asv: ASVExecutor,
) -> int:
    commands: list[dict[str, object]] = []
    manifest["commands"] = commands
    logs = run_dir / "logs"
    logs.mkdir()
    for index, argv in enumerate(argvs, start=1):
        stdout_log = logs / f"{index:02}-{argv[3]}.stdout.log"
        stderr_log = logs / f"{index:02}-{argv[3]}.stderr.log"
        command: dict[str, object] = {
            "argv": argv,
            "started_at": _timestamp(),
            "exit_status": None,
            "stdout": stdout_log.relative_to(run_dir).as_posix(),
            "stderr": stderr_log.relative_to(run_dir).as_posix(),
        }
        commands.append(command)
        _write_json(run_dir / "manifest.json", manifest)
        try:
            with stdout_log.open("wb") as stdout, stderr_log.open("wb") as stderr:
                returncode = execute_asv(argv, root, stdout, stderr)
        except BaseException:
            manifest["failed_command"] = argv
            raise
        finally:
            command["finished_at"] = _timestamp()
        command["exit_status"] = returncode
        if returncode:
            manifest["failed_command"] = argv
            return 128 - returncode if returncode < 0 else returncode
    return 0


def _capture_harness(
    root: Path,
    run_dir: Path,
    profile: Profile,
    manifest: dict[str, object],
    *,
    publication_inputs: tuple[Path, ...] = (),
) -> tuple[str, dict[str, str]]:
    head = _git(root, "rev-parse", "--verify", "HEAD^{commit}")
    source_sha = profile.source_sha or head
    product_status = _dirty_status(root, "no", *PRODUCT_PATHS)
    manifest.update(
        source_sha=source_sha,
        harness_head=head,
        benchmark_source=BENCHMARKS.as_posix(),
        benchmark_snapshot=(run_dir / "snapshot" / BENCHMARKS)
        .relative_to(root)
        .as_posix(),
        harness_dirty_status=_dirty_status(
            root, "all", *HARNESS_PATHS, *map(str, publication_inputs)
        ),
        product_dirty_status=product_status,
        checkout_tracked_dirty_status=_dirty_status(root, "no"),
        host=_host_evidence(root, run_dir),
    )

    snapshot_dir = run_dir / "snapshot"
    hashes = _snapshot_inputs(root, snapshot_dir, publication_inputs, profile=profile)
    manifest["sha256"] = hashes
    if profile.mode == "formal" and profile.source_sha is None and product_status:
        raise RuntimeError(
            "Formal target measurement requires clean tracked product inputs."
        )
    return source_sha, hashes


def _publication_failure(
    recovery: Path,
    code: str,
    *,
    stage: str = "publication",
    may_have_appended: bool = False,
) -> dict[str, object]:
    return {
        "status": "failed",
        "stage": stage,
        "code": code,
        "recovery_path": str(recovery),
        "may_have_appended": may_have_appended,
    }


def _valid_publication_success(
    result: dict[str, object], manifest: dict[str, object]
) -> bool:
    """Validate the child receipt contract, not the already verified store bytes."""
    if set(result) != {
        "status",
        "mode",
        "process_exit_code",
        "measurement_state",
        "measurement_succeeded",
        "case_counts",
        "receipt",
    }:
        return False
    if (
        result["status"] != "persisted"
        or type(result["process_exit_code"]) is not int
        or result["process_exit_code"] != manifest["exit_status"]
        or result["mode"] != manifest["mode"]
    ):
        return False
    receipt = result["receipt"]
    if not isinstance(receipt, dict) or set(receipt) != {
        "status",
        "run_id",
        "offset",
        "bytes_written",
        "sha256",
    }:
        return False
    if (
        receipt["status"] != "appended"
        or receipt["run_id"] != manifest["run_id"]
        or type(receipt["offset"]) is not int
        or receipt["offset"] < 0
        or type(receipt["bytes_written"]) is not int
        or receipt["bytes_written"] <= 0
        or not isinstance(receipt["sha256"], str)
        or re.fullmatch(r"[0-9a-f]{64}", receipt["sha256"]) is None
    ):
        return False
    counts = result["case_counts"]
    if not isinstance(counts, dict) or set(counts) != {
        "measured",
        "failed",
        "skipped",
        "missing",
        "unselected",
    }:
        return False
    if any(type(count) is not int or count < 0 for count in counts.values()):
        return False
    state = result["measurement_state"]
    if manifest["mode"] != "formal":
        return state == "not_recorded" and result["measurement_succeeded"] is None
    if state not in ("complete", "incomplete"):
        return False
    if state == "complete" and counts["missing"]:
        return False
    expected = (
        manifest["exit_status"] == 0
        and state == "complete"
        and counts["measured"] > 0
        and counts["failed"] == 0
    )
    return result["measurement_succeeded"] is expected


def _publish_structured_record(
    archive: Path, store: Path, manifest: dict[str, object]
) -> dict[str, object]:
    """Use the captured adapter generation, without modifying the archive."""
    hashes = manifest.get("sha256")
    try:
        if not isinstance(hashes, dict) or any(
            hashes.get(path.as_posix()) != _sha256(archive / "snapshot" / path)
            for path in PUBLICATION_INPUTS
        ):
            return _publication_failure(archive, "publication_sources_unavailable")
    except OSError:
        return _publication_failure(archive, "publication_sources_unavailable")

    try:
        child = subprocess.run(  # noqa: S603
            [
                sys.executable,
                "-E",
                "-B",
                str((archive / "snapshot" / PUBLICATION_INPUTS[0]).absolute()),
                str(archive.absolute()),
                str(store.absolute()),
            ],
            stdin=subprocess.DEVNULL,
            capture_output=True,
            check=False,
            timeout=60,
        )
    except OSError, subprocess.SubprocessError:
        return _publication_failure(
            archive, "publication_outcome_unknown", may_have_appended=True
        )

    try:
        if child.stderr or len(child.stdout) > PUBLICATION_OUTPUT_LIMIT:
            raise ValueError("Invalid publication output")
        result = json.loads(child.stdout)
        if not isinstance(result, dict):
            raise TypeError("Invalid publication receipt")
        if child.returncode == 1 and result.get("status") == "failed":
            if (
                set(result)
                != {
                    "status",
                    "stage",
                    "code",
                    "recovery_path",
                    "may_have_appended",
                }
                or not isinstance(result.get("stage"), str)
                or not isinstance(result.get("code"), str)
                or result.get("recovery_path") != str(archive.absolute())
                or type(result.get("may_have_appended")) is not bool
            ):
                raise ValueError("Invalid publication failure receipt")
            return result
        if child.returncode != 0 or not _valid_publication_success(result, manifest):
            raise ValueError("Invalid publication success receipt")
        return result
    except ValueError, TypeError:
        return _publication_failure(
            archive, "invalid_publication_receipt", may_have_appended=True
        )
    else:
        return result


def _finalize_environment_inventory(
    profile: Profile,
    run_dir: Path,
    manifest: dict[str, object],
    exit_status: int,
) -> int:
    """Capture runtime evidence without overriding an existing command failure."""
    try:
        manifest["asv_environment_inventory"] = _inventory_environments(run_dir)
    except OSError as error:
        manifest["asv_environment_inventory_error"] = str(error)
        if exit_status == 0 and profile.required_dependencies:
            return 1
    if exit_status == 0 and profile.required_dependencies:
        try:
            _validate_dependencies(
                profile, run_dir, str(manifest["asv_environment_inventory"])
            )
        except (OSError, ValueError) as error:
            exit_status = 1
            manifest["error"] = f"{type(error).__name__}: {error}"
    return exit_status


def run_profile(
    name: str,
    root: Path,
    *,
    execute_asv: ASVExecutor | None = None,
    result_store: Path | None = None,
) -> int:
    """Run a profile, returning an ASV failure or a setup/archive failure code."""
    profile = PROFILES[name]
    performance = root / PERFORMANCE
    run_root = performance / ".asv/runs"
    run_root.mkdir(parents=True, exist_ok=True)
    run_dir = Path(tempfile.mkdtemp(prefix=f"{name}-", dir=run_root))
    archive = performance / "archive/runs" / run_dir.name
    manifest_path = run_dir / "manifest.json"
    manifest: dict[str, object] = {
        "run_id": run_dir.name,
        "profile": name,
        "mode": profile.mode,
        "selector": profile.selector,
        "started_at": _timestamp(),
        "finished_at": None,
        "exit_status": None,
        "failed_command": None,
        "source_sha": profile.source_sha,
        "harness_head": None,
        "harness_dirty_status": None,
        "product_dirty_status": None,
        "checkout_tracked_dirty_status": None,
        "host": None,
        "asv_environment_inventory": UNAVAILABLE,
        "sha256": {},
        "commands": [],
        "archive_path": archive.relative_to(root).as_posix(),
    }
    _write_json(manifest_path, manifest)

    trial = None
    exit_status = 1
    archive_ready = False
    try:
        source_sha, hashes = _capture_harness(
            root,
            run_dir,
            profile,
            manifest,
            publication_inputs=PUBLICATION_INPUTS if result_store is not None else (),
        )

        results = run_dir / "results"
        results.mkdir()
        config = _trial_config(
            run_dir / "snapshot" / ORIGINAL_CONFIG,
            performance,
            run_dir,
            source_sha,
            profile=profile,
        )
        with tempfile.NamedTemporaryFile(
            dir=performance, prefix=".asv-trial-", suffix=".json", delete=False
        ) as file:
            trial = Path(file.name)
            file.write(config)
        trial_snapshot = results / "trial-config.json"
        shutil.copyfile(trial, trial_snapshot)
        hashes["results/trial-config.json"] = _sha256(trial_snapshot)

        if execute_asv is None:
            execute_asv = _isolated_asv_executor(run_dir)
        exit_status = _run_commands(
            _asv_commands(profile, trial, source_sha),
            root,
            run_dir,
            manifest,
            execute_asv,
        )
        if exit_status == 0 and profile.required_selectors:
            manifest["discovery"] = _validate_discovery(profile, results)
    except (
        OSError,
        RuntimeError,
        ValueError,
        subprocess.SubprocessError,
        KeyboardInterrupt,
    ) as error:
        exit_status = 130 if isinstance(error, KeyboardInterrupt) else 1
        manifest["error"] = f"{type(error).__name__}: {error}"
    finally:
        exit_status = _finalize_environment_inventory(
            profile, run_dir, manifest, exit_status
        )
        if trial is not None:
            try:
                trial.unlink(missing_ok=True)
            except OSError as error:
                manifest["cleanup_error"] = str(error)
                exit_status = exit_status or 1
        manifest.update(exit_status=exit_status, finished_at=_timestamp())
        _write_json(manifest_path, manifest)
        try:
            _archive_run(run_dir, archive)
            archive_ready = True
        except OSError as error:
            exit_status = exit_status or 1
            manifest.update(exit_status=exit_status, archive_error=str(error))
            _write_json(manifest_path, manifest)

    if result_store is not None:
        store = result_store if result_store.is_absolute() else root / result_store
        publication = (
            _publish_structured_record(archive, store, manifest)
            if archive_ready
            else _publication_failure(run_dir, "archive_failed", stage="archive")
        )
        print(
            "ASV_PUBLICATION "
            + json.dumps(publication, allow_nan=False, sort_keys=True)
        )
        if (
            publication["status"] != "persisted"
            or publication.get("measurement_succeeded") is False
        ):
            exit_status = exit_status or 1

    print(f"ASV {name}: exit {exit_status}; evidence {manifest_path}")
    return exit_status


def main() -> int:
    """Accept only a named profile and run it from the repository root."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("profile", choices=PROFILES)
    parser.add_argument(
        "--result-store",
        type=Path,
        help="Opt in to JSONL publication; existing parent, trusted local POSIX path",
    )
    args = parser.parse_args()
    return run_profile(
        args.profile,
        Path(__file__).resolve().parents[2],
        result_store=args.result_store,
    )


if __name__ == "__main__":
    raise SystemExit(main())
