"""Integration test performance benchmarks for utility-mcp."""

import importlib.util
import os
import shutil
import subprocess
import sys
from pathlib import Path


class IntegrationTestBenchmarks:
    """Benchmark the integration tests of the installed ASV commit."""

    params: list[int]
    param_names: list[str]
    number: int
    repeat: int
    rounds: int
    warmup_time: int
    timeout: int

    def __init__(self) -> None:
        self.params = [2, 3, 4, 5]
        self.param_names = ["workers"]
        self.number = 1
        self.repeat = 7
        self.rounds = 1
        self.warmup_time = 0
        self.timeout = 300

    def setup(self, _workers: int) -> None:
        """Validate the interpreter, installed package and test checkout."""
        env_dir = Path(os.environ["ASV_ENV_DIR"]).resolve()
        commit = os.environ["ASV_COMMIT"]
        # ASV 0.6.6 omits ASV_BUILD_DIR when the commit is already installed.
        self.root = Path(os.environ.get("ASV_BUILD_DIR", env_dir / "project")).resolve()
        if self.root != env_dir / "project":
            raise RuntimeError(f"Unexpected ASV checkout: {self.root}")
        if Path(sys.prefix).resolve() != env_dir:
            raise RuntimeError(f"Unexpected Python environment: {sys.prefix}")

        git = shutil.which("git")
        if git is None:
            raise FileNotFoundError("git executable not found")
        head = subprocess.check_output(  # noqa: S603 - fixed Git command
            [git, "rev-parse", "HEAD"],
            cwd=self.root,
            text=True,
        ).strip()
        if head != commit:
            raise RuntimeError(f"ASV checkout mismatch: expected {commit}, got {head}")
        changes = subprocess.check_output(  # noqa: S603 - fixed Git command
            [git, "status", "--porcelain", "--untracked-files=all"],
            cwd=self.root,
            text=True,
        ).strip()
        if changes:
            raise RuntimeError(f"ASV checkout is dirty: {changes}")
        spec = importlib.util.find_spec("utility_mcp")
        if (
            spec is None
            or spec.origin is None
            or not Path(spec.origin).resolve().is_relative_to(env_dir)
            or Path(spec.origin).resolve().is_relative_to(self.root)
        ):
            raise RuntimeError("utility_mcp must be installed in the ASV environment")

    def _run(self, workers: int, scheduler: str) -> None:
        """Run the target commit's integration tests using ASV's Python."""
        cmd = [
            sys.executable,
            "-m",
            "pytest",
            "-m",
            "integration",
            "-n",
            str(workers),
            f"--dist={scheduler}",
            "-q",
            "--max-worker-restart=0",
            "-o",
            "addopts=",
        ]
        env = {**os.environ, "PYTEST_ADDOPTS": ""}
        env.pop("PYTHONPATH", None)
        completed = subprocess.run(  # noqa: S603 - fixed interpreter and pytest arguments
            cmd,
            cwd=self.root,
            env=env,
            capture_output=True,
            text=True,
            check=False,
        )
        if completed.returncode:
            raise RuntimeError(
                f"pytest exited with {completed.returncode}\n"
                f"{completed.stdout}\n{completed.stderr}"
            )

    def time_integration_tests_loadgroup(self, workers: int) -> None:
        """Time integration tests with loadgroup scheduler."""
        self._run(workers, "loadgroup")

    def time_integration_tests_loadscope(self, workers: int) -> None:
        """Time integration tests with loadscope scheduler."""
        self._run(workers, "loadscope")
