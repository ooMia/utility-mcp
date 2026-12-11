import hashlib
import json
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


def write_json(path: Path, data: dict[str, object]) -> None:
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
    return 0


def run_profile(profile: str, root: Path, *, execute_asv: Callable[..., int]) -> int:
    assert RUNNER.is_file(), "The ASV runner entry point is missing."
    run = runpy.run_path(str(RUNNER))["run_profile"]
    return run(profile, root, execute_asv=execute_asv)


def local_runs(root: Path) -> list[Path]:
    return sorted((root / PERFORMANCE / ".asv/runs").iterdir())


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
    baseline: bool,  # noqa: FBT001
    mode: str,
) -> None:
    root, harness_head = checkout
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
            (live_suite / "sample.py").write_bytes(b"VALUE = 2\n")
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
        "sample.py": "VALUE = 1\n",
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
