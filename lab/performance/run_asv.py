"""Run one fixed ASV profile and retain evidence for its exact source and harness."""

# ruff: noqa: INP001

import argparse
import hashlib
import json
import os
import platform
import shutil
import sqlite3
import subprocess
import sys
import sysconfig
import tempfile
from collections.abc import Callable, Iterable
from datetime import UTC, datetime
from pathlib import Path
from typing import BinaryIO, NamedTuple

PERFORMANCE = Path("lab/performance")
ORIGINAL_CONFIG = PERFORMANCE / "asv.conf.jsonc"
BENCHMARKS = PERFORMANCE / "benchmarks"
RUNNER = PERFORMANCE / "run_asv.py"
BASELINE_SHA = "71c835aa0414efe40afdcf46525e9a1cd17a72ee"
BASELINE_SUITE = "sqlite_writer|catalog_reads|integration_tests"
TARGET_SUITE = "observation_writer.CompletedWriter|request_payloads|observation_query|integration_tests"
SDK_SUITE = "observation_writer.SDKRequests"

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


PROFILES = {
    "check": Profile("check"),
    "measurement-smoke": Profile("smoke", r"^measurement_middleware\."),
    "baseline-smoke": Profile("smoke", BASELINE_SUITE, BASELINE_SHA),
    "baseline": Profile("formal", BASELINE_SUITE, BASELINE_SHA),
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


def _snapshot_inputs(root: Path, snapshot_dir: Path) -> dict[str, str]:
    paths = [Path("uv.lock"), ORIGINAL_CONFIG, RUNNER]
    paths.extend(path.relative_to(root) for path in _snapshot_files(root / BENCHMARKS))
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
    original: Path, performance: Path, run_dir: Path, source_sha: str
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


def _isolated_asv_executor(run_dir: Path) -> ASVExecutor:
    """Keep ASV machine state per run without relocating uv's Unix storage."""
    original_home = Path.home()
    env = os.environ.copy()
    for key, suffix in (
        ("XDG_CACHE_HOME", ".cache"),
        ("XDG_DATA_HOME", ".local/share"),
        ("XDG_CONFIG_HOME", ".config"),
    ):
        if not env.get(key):
            env[key] = str(original_home / suffix)

    home = run_dir / "home"
    home.mkdir(mode=0o700)
    env["HOME"] = str(home.resolve())

    def execute(
        argv: list[str], cwd: Path, stdout: BinaryIO, stderr: BinaryIO
    ) -> int:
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
    root: Path, run_dir: Path, profile: Profile, manifest: dict[str, object]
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
        harness_dirty_status=_dirty_status(root, "all", *HARNESS_PATHS),
        product_dirty_status=product_status,
        checkout_tracked_dirty_status=_dirty_status(root, "no"),
        host=_host_evidence(root, run_dir),
    )

    snapshot_dir = run_dir / "snapshot"
    hashes = _snapshot_inputs(root, snapshot_dir)
    manifest["sha256"] = hashes
    if profile.mode == "formal" and profile.source_sha is None and product_status:
        raise RuntimeError(
            "Formal target measurement requires clean tracked product inputs."
        )
    return source_sha, hashes


def run_profile(
    name: str, root: Path, *, execute_asv: ASVExecutor | None = None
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
    try:
        source_sha, hashes = _capture_harness(root, run_dir, profile, manifest)

        results = run_dir / "results"
        results.mkdir()
        config = _trial_config(
            run_dir / "snapshot" / ORIGINAL_CONFIG, performance, run_dir, source_sha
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
        try:
            manifest["asv_environment_inventory"] = _inventory_environments(run_dir)
        except OSError as error:
            manifest["asv_environment_inventory_error"] = str(error)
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
        except OSError as error:
            exit_status = exit_status or 1
            manifest.update(exit_status=exit_status, archive_error=str(error))
            _write_json(manifest_path, manifest)

    print(f"ASV {name}: exit {exit_status}; evidence {manifest_path}")  # noqa: T201
    return exit_status


def main() -> int:
    """Accept only a named profile and run it from the repository root."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("profile", choices=PROFILES)
    args = parser.parse_args()
    return run_profile(args.profile, Path(__file__).resolve().parents[2])


if __name__ == "__main__":
    raise SystemExit(main())
