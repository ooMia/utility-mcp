"""Check planned ASV copies against real Git revisions and dirty inputs."""

import hashlib
import importlib
import shutil
import subprocess
from pathlib import Path
from types import ModuleType

import pytest

pytestmark = pytest.mark.unit

SUITE = "lab/performance/benchmarks"
RUNNER = "lab/performance/run_asv.py"
PRODUCT = "source/src/app.py"
FILES = {
    "uv.lock": b"fixture lock\n",
    "pyproject.toml": b"fixture package\n",
    "lab/performance/asv.conf.jsonc": b"{}",
    RUNNER: b"runner at harness HEAD\n",
    f"{SUITE}/__init__.py": b"",
    f"{SUITE}/selected.py": b"selected at harness HEAD\n",
    f"{SUITE}/other.py": b"excluded by profile\n",
    f"{SUITE}/data.json": b"fixture data\n",
}


def write_files(root: Path, files: dict[str, bytes]) -> None:
    for name, data in files.items():
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)


def git(root: Path, *args: str) -> str:
    executable = shutil.which("git")
    assert executable is not None
    return subprocess.run(  # noqa: S603
        [executable, "-c", "core.hooksPath=/dev/null", *args],
        cwd=root,
        capture_output=True,
        check=True,
        text=True,
    ).stdout.strip()


def commit(root: Path) -> str:
    git(root, "add", "--all")
    git(
        root,
        "-c",
        "user.name=ASV Fixture",
        "-c",
        "user.email=asv@example.test",
        "commit",
        "--no-gpg-sign",
        "-m",
        "ASV snapshot fixture",
    )
    return git(root, "rev-parse", "HEAD")


@pytest.fixture
def snapshot_module(monkeypatch: pytest.MonkeyPatch) -> ModuleType:
    """Load the snapshot module as a standalone Lab script would."""
    monkeypatch.syspath_prepend(
        str(Path(__file__).resolve().parents[1] / "lab/performance")
    )
    return importlib.import_module("asv_snapshot")


@pytest.fixture
def revisions(tmp_path: Path) -> tuple[Path, str, str]:
    repo = tmp_path / "repo"
    repo.mkdir()
    git(repo, "init")
    write_files(
        repo,
        FILES | {"src/app.py": b"fixed source\n", RUNNER: b"runner at source SHA\n"},
    )
    source = commit(repo)
    write_files(repo, {"src/app.py": b"current source\n", RUNNER: FILES[RUNNER]})
    return repo, source, commit(repo)


@pytest.fixture
def copied_snapshot(tmp_path: Path) -> Path:
    snapshot = tmp_path / "snapshot"
    harness = {path: data for path, data in FILES.items() if path != "pyproject.toml"}
    del harness[f"{SUITE}/other.py"]
    write_files(
        snapshot,
        harness
        | {
            PRODUCT: b"fixed source\n",
            "source/pyproject.toml": FILES["pyproject.toml"],
            "source/uv.lock": FILES["uv.lock"],
        },
    )
    return snapshot


@pytest.mark.parametrize(
    ("file", "data"),
    [
        (RUNNER, b"runner at source SHA\n"),
        (PRODUCT, b"current source\n"),
        (f"{SUITE}/selected.py", b"changed after copy\n"),
    ],
)
def test_rejects_copy_bytes_from_another_revision_or_modified_after_copy(
    snapshot_module: ModuleType,
    revisions: tuple[Path, str, str],
    copied_snapshot: Path,
    file: str,
    data: bytes,
) -> None:
    repo, source, harness = revisions
    plan = snapshot_module.plan_snapshot(
        repo,
        source_sha=source,
        harness_head=harness,
        benchmark_modules=("selected.py",),
    )
    assert snapshot_module.verify_snapshot(copied_snapshot, plan) == ()

    write_files(copied_snapshot, {file: data})

    assert snapshot_module.verify_snapshot(copied_snapshot, plan) == (
        f"Snapshot digest mismatch: {file}",
    )


def test_dirty_plan_requires_the_declared_copy_and_exact_path_set(
    snapshot_module: ModuleType, revisions: tuple[Path, str, str], copied_snapshot: Path
) -> None:
    repo, source, harness = revisions
    extra = f"{SUITE}/added.json"
    deleted = f"{SUITE}/data.json"
    changes = {
        RUNNER: hashlib.sha256(b"dirty runner\n").hexdigest(),
        extra: hashlib.sha256(b"new fixture\n").hexdigest(),
        deleted: None,
    }
    plan = snapshot_module.plan_snapshot(
        repo,
        source_sha=source,
        harness_head=harness,
        benchmark_modules=("selected.py",),
        harness_changes=changes,
    )
    assert dict(plan.harness_changes) == changes
    write_files(copied_snapshot, {RUNNER: b"dirty runner\n", extra: b"new fixture\n"})
    (copied_snapshot / deleted).unlink()
    assert snapshot_module.verify_snapshot(copied_snapshot, plan) == ()

    write_files(copied_snapshot, {RUNNER: b"different dirty runner\n", deleted: b"old"})
    (copied_snapshot / extra).unlink()

    assert set(snapshot_module.verify_snapshot(copied_snapshot, plan)) == {
        f"Snapshot digest mismatch: {RUNNER}",
        f"Unexpected snapshot file: {deleted}",
        f"Missing snapshot file: {extra}",
    }


@pytest.mark.parametrize(
    "name", [PRODUCT, f"{SUITE}/../outside.py", f"{SUITE}/other.py"]
)
def test_dirty_plan_cannot_redefine_product_or_excluded_harness_paths(
    snapshot_module: ModuleType, revisions: tuple[Path, str, str], name: str
) -> None:
    repo, source, harness = revisions
    with pytest.raises(ValueError, match="harness path"):
        snapshot_module.plan_snapshot(
            repo,
            source_sha=source,
            harness_head=harness,
            benchmark_modules=("selected.py",),
            harness_changes={name: "a" * 64},
        )


def test_snapshot_rejects_symlink_even_with_correct_referent_bytes(
    snapshot_module: ModuleType, revisions: tuple[Path, str, str], copied_snapshot: Path
) -> None:
    repo, source, harness = revisions
    plan = snapshot_module.plan_snapshot(
        repo,
        source_sha=source,
        harness_head=harness,
        benchmark_modules=("selected.py",),
    )
    (copied_snapshot / RUNNER).unlink()
    (copied_snapshot / RUNNER).symlink_to(repo / RUNNER)

    assert snapshot_module.verify_snapshot(copied_snapshot, plan) == (
        f"Non-regular snapshot file: {RUNNER}",
    )
