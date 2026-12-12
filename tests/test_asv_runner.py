import hashlib
import json
import re
import runpy
import shutil
import subprocess
import sys
import tomllib
import venv
from collections.abc import Callable
from pathlib import Path
from typing import Any, BinaryIO

import pytest

pytestmark = pytest.mark.unit

RUNNER = Path(__file__).resolve().parents[1] / "lab/performance/run_asv.py"
PERFORMANCE = Path("lab/performance")
BASELINE = "71c835aa0414efe40afdcf46525e9a1cd17a72ee"
FIXTURE_BINDING_VERSION = "0.51.4"


def git(root: Path, *args: str) -> str:
    executable = shutil.which("git")
    assert executable is not None
    return subprocess.run(  # noqa: S603
        [executable, "-c", "core.hooksPath=/dev/null", *args],
        cwd=root,
        capture_output=True,
        text=True,
        check=True,
    ).stdout.strip()


@pytest.fixture
def checkout(tmp_path: Path) -> tuple[Path, str]:
    harness = tmp_path / PERFORMANCE
    (harness / "benchmarks").mkdir(parents=True)
    (tmp_path / "src").mkdir()
    (tmp_path / "src/product.py").write_text("VALUE = 1\n", encoding="utf-8")
    (tmp_path / "uv.lock").write_text(
        'version = 1\n[[package]]\nname = "ast-grep-py"\n'
        f'version = "{FIXTURE_BINDING_VERSION}"\n',
        encoding="utf-8",
    )
    (harness / "benchmarks/sample.py").write_text("VALUE = 1\n", encoding="utf-8")
    for name in (
        "__init__.py",
        "sqlite_writer.py",
        "catalog_reads.py",
        "integration_tests.py",
    ):
        (harness / "benchmarks" / name).write_text("VALUE = 1\n", encoding="utf-8")
    (harness / "run_asv.py").write_text("# fixture harness\n", encoding="utf-8")
    write_json(
        harness / "asv.conf.jsonc",
        {
            "version": 1,
            "repo": "../..",
            "benchmark_dir": "benchmarks",
            "branches": ["main"],
        },
    )
    git(tmp_path, "init", "-b", "main")
    git(tmp_path, "add", ".")
    git(
        tmp_path,
        "-c",
        "user.name=ASV Test",
        "-c",
        "user.email=asv-test@example.test",
        "commit",
        "--no-gpg-sign",
        "-m",
        "Fixture checkout",
    )
    return tmp_path, git(tmp_path, "rev-parse", "HEAD")


def write_json(path: Path, data: object) -> None:
    path.write_text(json.dumps(data), encoding="utf-8")


def read_json(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def asv_config(argv: list[str]) -> tuple[Path, dict[str, Any]]:
    path = Path(argv[argv.index("--config") + 1])
    return path, read_json(path)


def simulate_asv(argv: list[str], cwd: Path, stdout: BinaryIO, stderr: BinaryIO) -> int:
    path, config = asv_config(argv)
    assert path.parent == cwd / PERFORMANCE
    assert argv[:3] == [sys.executable, "-m", "asv"]
    stdout.write(f"stdout {argv[3]}\n".encode())
    stderr.write(f"stderr {argv[3]}\n".encode())
    if argv[3] == "run":
        result_dir = path.parent / str(config["results_dir"])
        write_json(result_dir / "observed.json", {"commit": config["branches"][0]})
        selector = argv[argv.index("--bench") + 1]
        if selector == r"^measurement_middleware\.":
            name = "measurement_middleware.Sample.time_measure"
            write_json(
                result_dir / "benchmarks.json",
                {
                    "version": 2,
                    name: {"name": name, "params": [[str(i) for i in range(9)]]},
                },
            )
    return 0


def run_profile(profile: str, root: Path, *, execute_asv: Callable[..., int]) -> int:
    assert RUNNER.is_file(), "The ASV runner entry point is missing."
    run = runpy.run_path(str(RUNNER))["run_profile"]
    return run(profile, root, execute_asv=execute_asv)


def local_runs(root: Path) -> list[Path]:
    return sorted((root / PERFORMANCE / ".asv/runs").iterdir())


def prepare_measurement_suite(root: Path) -> None:
    suite = root / PERFORMANCE / "benchmarks"
    for name in ("__init__.py", "measurement_middleware.py"):
        (suite / name).write_text("VALUE = 1\n", encoding="utf-8")


@pytest.mark.parametrize(
    ("profile", "selector", "baseline", "mode"),
    [
        ("check", None, False, "check"),
        ("measurement-smoke", r"^measurement_middleware\.", False, "smoke"),
        (
            "baseline-smoke",
            "sqlite_writer|catalog_reads|integration_tests",
            True,
            "smoke",
        ),
        ("baseline", "sqlite_writer|catalog_reads|integration_tests", True, "formal"),
        ("sdk-baseline-smoke", "observation_writer.SDKRequests", True, "smoke"),
        ("sdk-baseline", "observation_writer.SDKRequests", True, "formal"),
        (
            "target-smoke",
            "observation_writer.CompletedWriter|request_payloads|observation_query|integration_tests",
            False,
            "smoke",
        ),
        (
            "target",
            "observation_writer.CompletedWriter|request_payloads|observation_query|integration_tests",
            False,
            "formal",
        ),
        ("sdk-target-smoke", "observation_writer.SDKRequests", False, "smoke"),
        ("sdk-target", "observation_writer.SDKRequests", False, "formal"),
    ],
)
def test_runs_only_fixed_profile_at_selected_commit(
    checkout: tuple[Path, str],
    profile: str,
    selector: str | None,
    baseline: bool,
    mode: str,
) -> None:
    root, harness_head = checkout
    if profile == "measurement-smoke":
        prepare_measurement_suite(root)
    assert run_profile(profile, root, execute_asv=simulate_asv) == 0
    (run_dir,) = local_runs(root)
    manifest = read_json(run_dir / "manifest.json")
    config = read_json(run_dir / "results/trial-config.json")
    source = BASELINE if baseline else harness_head
    assert manifest["profile"] == profile
    assert manifest["mode"] == mode
    assert manifest["selector"] == selector
    assert manifest["source_sha"] == source
    assert manifest["harness_head"] == harness_head
    assert config["branches"] == [source]
    assert config["repo"] == "../.."
    requirements = config.get("matrix", {}).get("req", {})
    if baseline:
        assert "ast-grep-py" not in requirements
    else:
        assert requirements["ast-grep-py"] == [FIXTURE_BINDING_VERSION]
    machine, measure = [command["argv"] for command in manifest["commands"]]
    assert machine[3] == "machine"
    assert "--yes" in machine
    tmp_config = machine[machine.index("--config") + 1]
    assert not Path(tmp_config).exists()
    assert measure[3] == ("check" if selector is None else "run")
    if selector is not None:
        assert measure[measure.index("--bench") + 1] == selector
        assert measure[-1] == f"{source}^!"
        assert "--show-stderr" in measure
        assert "--no-pull" in measure
        assert ("--dry-run" in measure) == (mode == "smoke")
        assert ("--quick" in measure) == (mode == "smoke")
        assert ("--record-samples" in measure) == (mode == "formal")


def test_separate_runs_preserve_existing_results_and_verify_archive(
    checkout: tuple[Path, str],
) -> None:
    root, _ = checkout
    performance = root / PERFORMANCE
    existing = performance / ".asv/results"
    existing.mkdir(parents=True)
    (existing / "old.json").write_bytes(b"older measurement")
    harness = performance / "run_asv.py"
    harness.write_bytes(b"# dirty fixture harness\n")

    for _ in range(2):
        assert run_profile("baseline", root, execute_asv=simulate_asv) == 0

    first, second = local_runs(root)
    assert first != second
    assert (existing / "old.json").read_bytes() == b"older measurement"
    outputs = []
    for run_dir in (first, second):
        archive = performance / "archive/runs" / run_dir.name
        assert (archive / "results/observed.json").is_file()
        assert (archive / "logs/02-run.stdout.log").read_bytes() == b"stdout run\n"
        assert (
            archive / "snapshot/lab/performance/run_asv.py"
        ).read_bytes() == harness.read_bytes()
        assert (archive / "manifest.json").read_bytes() == (
            run_dir / "manifest.json"
        ).read_bytes()
        manifest = read_json(archive / "manifest.json")
        assert "run_asv.py" in str(manifest["harness_dirty_status"])
        hashes = read_json(archive / "SHA256SUMS.json")
        assert set(hashes) == {
            str(path.relative_to(archive))
            for path in archive.rglob("*")
            if path.is_file() and path.name != "SHA256SUMS.json"
        }
        for path, digest in hashes.items():
            assert hashlib.sha256((archive / path).read_bytes()).hexdigest() == digest
        trial = read_json(archive / "results/trial-config.json")
        outputs.append(
            tuple(trial[key] for key in ("env_dir", "results_dir", "html_dir"))
        )
    assert all(a != b for a, b in zip(*outputs, strict=True))


def test_measurement_smoke_job_uses_fixed_argv() -> None:
    with (RUNNER.parents[2] / "config.toml").open("rb") as config_file:
        job = tomllib.load(config_file)["jobs"]["asv_measurement_smoke"]
    assert job == {
        "kind": "lint",
        "permission": "uv.run.asv",
        "argv": [
            "uv",
            "run",
            "--locked",
            "--group",
            "benchmark",
            "python",
            "lab/performance/run_asv.py",
            "measurement-smoke",
        ],
        "timeout_seconds": 900,
    }


@pytest.mark.parametrize("profile", ["sdk-baseline-smoke", "measurement-smoke"])
def test_asv_failure_is_archived_and_propagated(
    checkout: tuple[Path, str], profile: str
) -> None:
    root, _ = checkout
    if profile == "measurement-smoke":
        prepare_measurement_suite(root)

    def fail_run(argv: list[str], cwd: Path, stdout: BinaryIO, stderr: BinaryIO) -> int:
        simulate_asv(argv, cwd, stdout, stderr)
        return 2 if argv[3] == "run" else 0

    expected_exit_status = 2
    assert run_profile(profile, root, execute_asv=fail_run) == expected_exit_status
    (run_dir,) = local_runs(root)
    archive = root / PERFORMANCE / "archive/runs" / run_dir.name
    manifest = read_json(archive / "manifest.json")
    assert manifest["mode"] == "smoke"
    assert manifest["exit_status"] == expected_exit_status
    assert manifest["failed_command"][3] == "run"
    assert [command["argv"][3] for command in manifest["commands"]] == [
        "machine",
        "run",
    ]
    assert manifest["started_at"] <= manifest["finished_at"]
    assert (archive / "logs/02-run.stderr.log").read_bytes() == b"stderr run\n"


def test_occupied_archive_is_preserved(checkout: tuple[Path, str]) -> None:
    root, _ = checkout

    def occupy_archive(
        argv: list[str], cwd: Path, stdout: BinaryIO, stderr: BinaryIO
    ) -> int:
        path, config = asv_config(argv)
        if argv[3] == "machine":
            run_id = Path(str(config["results_dir"])).parent.name
            archive = path.parent / "archive/runs" / run_id
            archive.mkdir(parents=True)
            (archive / "manifest.json").write_bytes(b"older archive")
        return simulate_asv(argv, cwd, stdout, stderr)

    assert run_profile("baseline-smoke", root, execute_asv=occupy_archive) != 0
    (run_dir,) = local_runs(root)
    manifest = read_json(run_dir / "manifest.json")
    assert manifest["exit_status"] != 0
    assert manifest["archive_error"]
    archive = root / PERFORMANCE / "archive/runs" / run_dir.name
    assert (archive / "manifest.json").read_bytes() == b"older archive"
    assert list(archive.iterdir()) == [archive / "manifest.json"]


def test_formal_target_refuses_dirty_tracked_product(
    checkout: tuple[Path, str],
) -> None:
    root, head = checkout
    (root / "src/product.py").write_text("VALUE = 2\n", encoding="utf-8")

    assert run_profile("sdk-target", root, execute_asv=simulate_asv) != 0
    (run_dir,) = local_runs(root)
    manifest = read_json(run_dir / "manifest.json")
    assert manifest["source_sha"] == head
    assert manifest["exit_status"] != 0
    assert "src/product.py" in str(manifest["product_dirty_status"])
    assert manifest["commands"] == []


def test_archives_inventory_from_the_installed_environment(
    checkout: tuple[Path, str],
) -> None:
    root, _ = checkout

    def install_fixture(
        argv: list[str], cwd: Path, stdout: BinaryIO, stderr: BinaryIO
    ) -> int:
        path, config = asv_config(argv)
        if argv[3] == "check":
            env = path.parent / config["env_dir"] / "fixture"
            venv.EnvBuilder(with_pip=False).create(env)
            (site_packages,) = env.glob("lib/python*/site-packages")
            (site_packages / "utility_mcp.py").write_bytes(b"# fixture install")
            metadata = site_packages / "fixture_package-1.0.dist-info"
            metadata.mkdir()
            (metadata / "METADATA").write_bytes(
                b"Name: fixture-package\nVersion: 1.0\n"
            )
            write_json(env / "asv-env-info.json", {"python": "fixture"})
        return simulate_asv(argv, cwd, stdout, stderr)

    assert run_profile("check", root, execute_asv=install_fixture) == 0
    (run_dir,) = local_runs(root)
    archive = root / PERFORMANCE / "archive/runs" / run_dir.name
    manifest = read_json(archive / "manifest.json")
    inventory = read_json(archive / manifest["asv_environment_inventory"])
    runtime = inventory["fixture"]["runtime"]
    assert runtime["distributions"] == [["fixture-package", "1.0"]]
    assert runtime["python_prefix"] == str(run_dir / "env/fixture")
    assert runtime["utility_mcp_origin"].endswith("/site-packages/utility_mcp.py")
    assert runtime["sqlite_version"]
    assert (archive / "env/fixture/asv-env-info.json").is_file()
    assert not (archive / "env/fixture/bin").exists()


def test_asv_runs_frozen_suite_after_live_benchmark_changes(
    checkout: tuple[Path, str],
) -> None:
    root, _ = checkout
    live_suite = root / PERFORMANCE / "benchmarks"
    (live_suite / "workload.json").write_bytes(b'{"input": 1}')
    (live_suite / "__pycache__").mkdir()
    (live_suite / "__pycache__/sample.pyc").write_bytes(b"transient")

    def read_suite(
        argv: list[str], cwd: Path, stdout: BinaryIO, stderr: BinaryIO
    ) -> int:
        if argv[3] == "run":
            (live_suite / "sqlite_writer.py").write_bytes(b"VALUE = 2\n")
            (live_suite / "workload.json").unlink()
            (live_suite / "extra.py").write_bytes(b"VALUE = 3\n")
            path, config = asv_config(argv)
            suite = path.parent / config["benchmark_dir"]
            observed = {
                entry.name: entry.read_text(encoding="utf-8")
                for entry in suite.iterdir()
                if entry.is_file()
            }
            results = path.parent / config["results_dir"]
            write_json(results / "executed-suite.json", observed)
        return simulate_asv(argv, cwd, stdout, stderr)

    assert run_profile("baseline", root, execute_asv=read_suite) == 0
    (run_dir,) = local_runs(root)
    archive = root / PERFORMANCE / "archive/runs" / run_dir.name
    assert read_json(archive / "results/executed-suite.json") == {
        "__init__.py": "VALUE = 1\n",
        "sqlite_writer.py": "VALUE = 1\n",
        "catalog_reads.py": "VALUE = 1\n",
        "integration_tests.py": "VALUE = 1\n",
        "workload.json": '{"input": 1}',
    }
    manifest = read_json(archive / "manifest.json")
    suite_snapshot = root / manifest["benchmark_snapshot"]
    assert (suite_snapshot / "workload.json").read_bytes() == b'{"input": 1}'
    assert not (suite_snapshot / "__pycache__").exists()
    assert (archive / "snapshot/lab/performance/benchmarks/workload.json").is_file()
    assert (
        manifest["sha256"]["lab/performance/benchmarks/workload.json"]
        == hashlib.sha256(b'{"input": 1}').hexdigest()
    )


def test_failed_checksum_publication_leaves_no_success_manifest(
    checkout: tuple[Path, str], monkeypatch: pytest.MonkeyPatch
) -> None:
    root, _ = checkout
    write_text = Path.write_text

    def fail_checksum_write(
        path: Path,
        data: str,
        encoding: str | None = None,
        errors: str | None = None,
        newline: str | None = None,
    ) -> int:
        if "SHA256SUMS.json" in path.name:
            write_text(path, '{"incomplete":', encoding="utf-8")
            raise OSError("fixture checksum write failure")
        return write_text(path, data, encoding=encoding, errors=errors, newline=newline)

    monkeypatch.setattr(Path, "write_text", fail_checksum_write)
    assert run_profile("baseline", root, execute_asv=simulate_asv) != 0
    (run_dir,) = local_runs(root)
    archive = root / PERFORMANCE / "archive/runs" / run_dir.name
    manifest = read_json(run_dir / "manifest.json")
    assert manifest["exit_status"] != 0
    assert "fixture checksum write failure" in manifest["archive_error"]
    assert (archive / "results/observed.json").is_file()
    assert not (archive / "manifest.json").exists()
    assert not (archive / "SHA256SUMS.json").exists()


L03_GIT_BENCHMARK = "git_best_diff.GitBestDiff.time_metadata"
L03_GIT_VARIANTS = (
    "pygit2-buffer",
    "pygit2-blob",
    "dulwich-roundtrip",
    "dulwich-stream",
    "cli-per-file",
    "cli-batch",
)
L03_LEGACY_PROFILES = {
    "check",
    "measurement-smoke",
    "baseline-smoke",
    "baseline",
    "sdk-baseline-smoke",
    "sdk-baseline",
    "target-smoke",
    "target",
    "sdk-target-smoke",
    "sdk-target",
}
L03_NEW_PROFILES = {"git-best-smoke", "git-best", "rf01-formal"}


def _l03_git_discovery() -> dict[str, Any]:
    return {
        "version": 2,
        L03_GIT_BENCHMARK: {
            "name": L03_GIT_BENCHMARK,
            "params": [
                [repr(variant) for variant in L03_GIT_VARIANTS],
                [str(size) for size in range(1, 65)],
                ["'single'", "'all'"],
            ],
            "param_names": ["variant", "changed_files", "selection"],
        },
    }


def _l03_profile(name: str) -> tuple[dict[str, Any], Any]:
    runner = runpy.run_path(str(RUNNER))
    assert name in runner["PROFILES"], f"missing required profile: {name}"
    return runner, runner["PROFILES"][name]


def test_l03_profiles_preserve_legacy_contracts() -> None:
    runner = runpy.run_path(str(RUNNER))
    assert set(runner["PROFILES"]) == L03_LEGACY_PROFILES | L03_NEW_PROFILES
    # The existing parametrized profile test pins each legacy mode, selector and SHA.
    with (RUNNER.parents[2] / "config.toml").open("rb") as stream:
        jobs = tomllib.load(stream)["jobs"]
    expected = {
        "git_best_lint",
        "git_best_format_check",
        "git_best_unit",
        "asv_git_best_smoke",
        "asv_git_best",
        "asv_rf01_formal",
    }
    assert expected <= jobs.keys()
    for job in jobs.values():
        argv = job.get("argv", [])
        if "lab/performance/run_asv.py" in argv:
            name = argv[argv.index("lab/performance/run_asv.py") + 1]
            assert name in runner["PROFILES"]


@pytest.mark.parametrize(
    ("name", "expected_count"), [("git-best-smoke", 18), ("git-best", 768)]
)
def test_l03_git_best_profile_selects_intended_cases(
    tmp_path: Path, name: str, expected_count: int
) -> None:
    runner, profile = _l03_profile(name)
    pairs = (
        ((1, "all"), (16, "single"), (64, "all"))
        if name == "git-best-smoke"
        else tuple(
            (size, selection)
            for size in range(1, 65)
            for selection in ("single", "all")
        )
    )
    expected = {
        (variant, size, selection)
        for variant in L03_GIT_VARIANTS
        for size, selection in pairs
    }
    actual = {
        (variant, size, selection)
        for variant in L03_GIT_VARIANTS
        for size in range(1, 65)
        for selection in ("single", "all")
        if re.search(
            profile.selector,
            f"{L03_GIT_BENCHMARK}({variant!r}, {size}, {selection!r})",
        )
    }
    assert actual == expected
    assert len(actual) == expected_count
    write_json(tmp_path / "benchmarks.json", _l03_git_discovery())
    assert runner["_validate_discovery"](profile, tmp_path) == {
        "selected_cases": expected_count
    }


@pytest.mark.parametrize(
    "scenario",
    [
        "missing",
        "invalid_json",
        "invalid_version",
        "invalid_params",
        "missing_variant",
        "duplicate_axis",
        "same_count_wrong_size",
        "same_count_wrong_selection",
    ],
)
def test_l03_git_best_rejects_invalid_discovery(tmp_path: Path, scenario: str) -> None:
    runner, profile = _l03_profile("git-best")
    catalog = _l03_git_discovery()
    axes = catalog[L03_GIT_BENCHMARK]["params"]
    path = tmp_path / "benchmarks.json"
    if scenario == "invalid_version":
        catalog["version"] = 99
    elif scenario == "invalid_params":
        catalog[L03_GIT_BENCHMARK]["params"] = "invalid"
    elif scenario == "missing_variant":
        axes[0].remove("'dulwich-stream'")
    elif scenario == "duplicate_axis":
        axes[1].append("64")
    elif scenario == "same_count_wrong_size":
        axes[1][-1] = "65"
    elif scenario == "same_count_wrong_selection":
        axes[2][-1] = "'other'"
    if scenario == "invalid_json":
        path.write_text("{", encoding="utf-8")
    elif scenario != "missing":
        write_json(path, catalog)
    with pytest.raises((OSError, ValueError)):
        runner["_validate_discovery"](profile, tmp_path)


@pytest.mark.parametrize(
    "scenario",
    [
        "missing_dulwich",
        "wrong_dulwich",
        "missing_pygit2",
        "wrong_pygit2",
        "unavailable",
        "empty",
        "malformed",
        "second_env_mismatch",
    ],
)
def test_l03_git_best_requires_actual_pinned_dependencies(
    tmp_path: Path, scenario: str
) -> None:
    runner, profile = _l03_profile("git-best-smoke")
    valid = [
        ["dulwich", "1.2.22"],
        ["pygit2", "1.21.0"],
        ["ast-grep-py", "0.51.3"],
    ]
    inventory = {"env-a": {"runtime": {"distributions": valid}}}
    write_json(tmp_path / "inventory.json", inventory)
    runner["_validate_dependencies"](profile, tmp_path, "inventory.json")
    path = "inventory.json"
    if scenario == "missing_dulwich":
        valid[:] = [item for item in valid if item[0] != "dulwich"]
    elif scenario == "wrong_dulwich":
        valid[0][1] = "0.0.0"
    elif scenario == "missing_pygit2":
        valid[:] = [item for item in valid if item[0] != "pygit2"]
    elif scenario == "wrong_pygit2":
        valid[1][1] = "0.0.0"
    elif scenario == "unavailable":
        path = runner["UNAVAILABLE"]
    elif scenario == "empty":
        inventory.clear()
    elif scenario == "malformed":
        inventory["env-a"]["runtime"]["distributions"] = [["dulwich"]]
    elif scenario == "second_env_mismatch":
        inventory["env-b"] = {
            "runtime": {"distributions": [["dulwich", "0.0.0"], ["pygit2", "1.21.0"]]}
        }
    write_json(tmp_path / "inventory.json", inventory)
    expected_message = {
        "missing_dulwich": r"env-a requires dulwich==1\.2\.22; found missing\.",
        "wrong_dulwich": r"env-a requires dulwich==1\.2\.22; found 0\.0\.0\.",
        "missing_pygit2": r"env-a requires pygit2==1\.21\.0; found missing\.",
        "wrong_pygit2": r"env-a requires pygit2==1\.21\.0; found 0\.0\.0\.",
        "unavailable": "Required ASV environment inventory unavailable",
        "empty": "Invalid or empty ASV environment inventory",
        "malformed": "Invalid ASV distribution inventory: env-a",
        "second_env_mismatch": r"env-b requires dulwich==1\.2\.22; found 0\.0\.0\.",
    }[scenario]
    with pytest.raises(ValueError, match=expected_message):
        runner["_validate_dependencies"](profile, tmp_path, path)


def test_l03_git_best_trial_matrix_is_profile_local(tmp_path: Path) -> None:
    runner, profile = _l03_profile("git-best-smoke")
    original = RUNNER.parent / "asv.conf.jsonc"
    before = original.read_bytes()
    performance = tmp_path / PERFORMANCE
    run_dir = performance / ".asv/runs/fixture"
    snapshot = performance / ".asv/runs/fixture/snapshot"
    snapshot.mkdir(parents=True)
    shutil.copyfile(RUNNER.parents[2] / "uv.lock", snapshot / "uv.lock")
    trial = json.loads(
        runner["_trial_config"](
            original, performance, run_dir, BASELINE, profile=profile
        )
    )
    required = dict(json.loads(before)["matrix"]["req"])
    required["dulwich"] = ["1.2.22"]
    required["pygit2"] = ["1.21.0"]
    required["ast-grep-py"] = ["0.51.3"]
    assert trial["matrix"]["req"] == required
    assert original.read_bytes() == before


def test_l03_git_best_snapshot_requires_helpers(checkout: tuple[Path, str]) -> None:
    runner, profile = _l03_profile("git-best-smoke")
    root, _ = checkout
    suite = root / PERFORMANCE / "benchmarks"
    (suite / "__init__.py").write_text("", encoding="utf-8")
    (suite / "git_best_diff.py").write_text("VALUE = 1\n", encoding="utf-8")
    with pytest.raises(ValueError, match="git_backend_comparison"):
        runner["_snapshot_inputs"](root, root / "snapshot", profile=profile)
    (suite / "git_backend_comparison.py").write_text("VALUE = 1\n", encoding="utf-8")
    (suite / "fixture.txt").write_text("fixture\n", encoding="utf-8")
    hashes = runner["_snapshot_inputs"](root, root / "snapshot", profile=profile)
    expected = {
        "__init__.py",
        "git_best_diff.py",
        "git_backend_comparison.py",
        "fixture.txt",
    }
    assert {
        p.name for p in (root / "snapshot" / PERFORMANCE / "benchmarks").iterdir()
    } == expected
    for name in expected:
        assert (PERFORMANCE / "benchmarks" / name).as_posix() in hashes


@pytest.mark.parametrize(
    ("name", "expected_count"), [("measurement-smoke", 9), ("rf01-formal", 11)]
)
def test_l03_measurement_and_rf01_discovery(
    tmp_path: Path, name: str, expected_count: int
) -> None:
    runner, profile = _l03_profile(name)
    measurement = "measurement_middleware.Sample.time_measure"
    catalog = "catalog_reads.Sample.time_read"
    discovery = {
        "version": 2,
        measurement: {"name": measurement, "params": [[str(i) for i in range(9)]]},
        catalog: {"name": catalog, "params": [["1", "2"]]},
    }
    path = tmp_path / "benchmarks.json"
    write_json(path, discovery)
    assert runner["_validate_discovery"](profile, tmp_path) == {
        "selected_cases": expected_count
    }
    del discovery[catalog if name == "rf01-formal" else measurement]
    write_json(path, discovery)
    with pytest.raises(ValueError, match="Required ASV selector matched no cases:"):
        runner["_validate_discovery"](profile, tmp_path)


@pytest.mark.parametrize(
    ("scenario", "expected_exit"),
    [("valid", 0), ("missing_variant", 1), ("wrong_pin", 1)],
)
def test_l03_git_best_run_guards_and_archive(
    checkout: tuple[Path, str], scenario: str, expected_exit: int
) -> None:
    root, head = checkout
    suite = root / PERFORMANCE / "benchmarks"
    for name in ("__init__.py", "git_best_diff.py", "git_backend_comparison.py"):
        (suite / name).write_text("VALUE = 1\n", encoding="utf-8")

    def execute(argv: list[str], cwd: Path, stdout: BinaryIO, stderr: BinaryIO) -> int:
        code = simulate_asv(argv, cwd, stdout, stderr)
        if argv[3] != "run":
            return code
        path, config = asv_config(argv)
        catalog = _l03_git_discovery()
        if scenario == "missing_variant":
            catalog[L03_GIT_BENCHMARK]["params"][0].remove("'dulwich-stream'")
        write_json(path.parent / config["results_dir"] / "benchmarks.json", catalog)
        env = path.parent / config["env_dir"] / "fixture"
        venv.EnvBuilder(with_pip=False).create(env)
        (site_packages,) = env.glob("lib/python*/site-packages")
        packages = {
            "pygit2": "1.21.0",
            "dulwich": "0.0.0" if scenario == "wrong_pin" else "1.2.22",
            "ast-grep-py": "0.51.3",
        }
        for name, version in packages.items():
            metadata = site_packages / f"{name}-{version}.dist-info"
            metadata.mkdir()
            (metadata / "METADATA").write_text(
                f"Name: {name}\nVersion: {version}\n", encoding="utf-8"
            )
        return code

    assert run_profile("git-best-smoke", root, execute_asv=execute) == expected_exit
    (run_dir,) = local_runs(root)
    archive = root / PERFORMANCE / "archive/runs" / run_dir.name
    manifest = read_json(archive / "manifest.json")
    assert manifest["source_sha"] == head
    assert manifest["exit_status"] == expected_exit
    assert manifest["commands"][-1]["exit_status"] == 0
    assert "--quick" in manifest["commands"][-1]["argv"]
    assert "--dry-run" in manifest["commands"][-1]["argv"]
    assert (archive / "SHA256SUMS.json").is_file()
    assert not (root / "lab/results/runs.jsonl").exists()
    if scenario == "valid":
        assert manifest["discovery"] == {"selected_cases": 18}
        assert "error" not in manifest
    else:
        assert "error" in manifest


@pytest.mark.parametrize("name", ["baseline-smoke", "baseline"])
def test_l03_baseline_snapshot_excludes_unselected_imports(
    checkout: tuple[Path, str], name: str
) -> None:
    root, _ = checkout
    suite = root / PERFORMANCE / "benchmarks"
    (suite / "git_workloads.py").write_text(
        "from utility_mcp.tools.git_operations import GitOperations\n",
        encoding="utf-8",
    )
    (suite / "fixture.json").write_text("{}", encoding="utf-8")
    runner, profile = _l03_profile(name)
    hashes = runner["_snapshot_inputs"](root, root / "snapshot", profile=profile)
    expected = {
        "__init__.py",
        "sqlite_writer.py",
        "catalog_reads.py",
        "integration_tests.py",
        "fixture.json",
    }
    snapshot = root / "snapshot" / PERFORMANCE / "benchmarks"
    assert {path.name for path in snapshot.iterdir()} == expected
    assert profile.selector == "sqlite_writer|catalog_reads|integration_tests"
    assert profile.source_sha == BASELINE
    for filename in expected:
        assert (PERFORMANCE / "benchmarks" / filename).as_posix() in hashes


@pytest.mark.parametrize("name", ["baseline-smoke", "baseline"])
def test_l03_baseline_snapshot_requires_selected_modules(
    checkout: tuple[Path, str], name: str
) -> None:
    root, _ = checkout
    (root / PERFORMANCE / "benchmarks/sqlite_writer.py").unlink()
    runner, profile = _l03_profile(name)
    with pytest.raises(
        ValueError, match=r"Required ASV discovery files missing:.*sqlite_writer"
    ):
        runner["_snapshot_inputs"](root, root / "snapshot", profile=profile)


@pytest.mark.parametrize(
    ("name", "requires_binding"),
    [
        ("check", True),
        ("measurement-smoke", True),
        ("rf01-formal", True),
        ("git-best-smoke", True),
        ("git-best", True),
        ("target-smoke", True),
        ("target", True),
        ("sdk-target-smoke", True),
        ("sdk-target", True),
        ("baseline-smoke", False),
        ("baseline", False),
        ("sdk-baseline-smoke", False),
        ("sdk-baseline", False),
    ],
)
def test_adoption_trial_matrix(
    tmp_path: Path, name: str, *, requires_binding: bool
) -> None:
    runner, profile = _l03_profile(name)
    original = RUNNER.parent / "asv.conf.jsonc"
    performance = tmp_path / PERFORMANCE
    snapshot = performance / ".asv/runs/fixture/snapshot"
    snapshot.mkdir(parents=True)
    shutil.copyfile(RUNNER.parents[2] / "uv.lock", snapshot / "uv.lock")
    trial = json.loads(
        runner["_trial_config"](
            original,
            performance,
            performance / ".asv/runs/fixture",
            profile.source_sha or "0" * 40,
            profile=profile,
        )
    )
    requirements = trial["matrix"]["req"]
    if requires_binding:
        with (RUNNER.parents[2] / "uv.lock").open("rb") as stream:
            lock = tomllib.load(stream)
        (locked,) = (
            item["version"] for item in lock["package"] if item["name"] == "ast-grep-py"
        )
        assert requirements["ast-grep-py"] == [locked]
    else:
        assert "ast-grep-py" not in requirements


@pytest.mark.parametrize("binding", [None, "0.0.0"])
def test_adoption_binding_inventory(tmp_path: Path, binding: str | None) -> None:
    runner, profile = _l03_profile("git-best-smoke")
    distributions = [
        ["dulwich", "1.2.22"],
        ["pygit2", "1.21.0"],
    ]
    if binding is not None:
        distributions.append(["ast-grep-py", binding])
    write_json(
        tmp_path / "inventory.json",
        {"env-a": {"runtime": {"distributions": distributions}}},
    )
    with pytest.raises(ValueError, match="ast-grep-py"):
        runner["_validate_dependencies"](profile, tmp_path, "inventory.json")


@pytest.mark.parametrize("mode", ["default", "explicit"])
def test_adoption_isolated_rust_home(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, mode: str
) -> None:
    original_home = tmp_path / "operator"
    original_home.mkdir()
    monkeypatch.setenv("HOME", str(original_home))

    expected = {}
    for name, suffix in (
        ("CARGO_HOME", ".cargo"),
        ("RUSTUP_HOME", ".rustup"),
    ):
        monkeypatch.delenv(name, raising=False)
        value = original_home / suffix
        if mode == "explicit":
            value = tmp_path / name
            monkeypatch.setenv(name, str(value))
        expected[name] = str(value)

    run_dir = tmp_path / "run"
    run_dir.mkdir()
    runner = runpy.run_path(str(RUNNER))
    execute = runner["_isolated_asv_executor"](run_dir)
    output = tmp_path / "child.json"
    errors = tmp_path / "child.stderr"

    with output.open("wb") as stdout, errors.open("wb") as stderr:
        code = execute(
            [
                sys.executable,
                "-c",
                (
                    "import os,json; print(json.dumps({k:os.environ.get(k) "
                    "for k in ('HOME','CARGO_HOME','RUSTUP_HOME')}))"
                ),
            ],
            tmp_path,
            stdout,
            stderr,
        )

    assert code == 0
    assert read_json(output) == {
        "HOME": str((run_dir / "home").resolve()),
        **expected,
    }
    assert Path.home() == original_home
