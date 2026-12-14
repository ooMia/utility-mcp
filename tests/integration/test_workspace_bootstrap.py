"""Boundary: deployment bootstrap script and the Git provider.

Real components: shell entry point, git, GitOperations.
Fixture assets: a disposable workspace and a no-op child process.
Owns: first initialization and preservation of the index across restarts.
"""

import subprocess
from pathlib import Path

import pytest

from utility_mcp.tools.git_operations import GitOperations

pytestmark = pytest.mark.integration
ROOT = Path(__file__).resolve().parents[2]


def test_new_volume_initialization_preserves_index_on_reentry(tmp_path):
    """A restart must not erase staged changes from a previously bootstrapped volume."""
    root = tmp_path / "workspace"
    root.mkdir()
    script = (ROOT / "deploy/start-workspace").read_text()
    isolated = script.replace("= /workspace", '= "$PWD"')

    def launch():
        subprocess.run(  # noqa: S603
            ["/bin/sh", "-c", isolated, "start-workspace", "true"],
            cwd=root,
            check=True,
        )

    launch()
    assert GitOperations(root).status()["entries"] == []
    marker = root / "marker"
    marker.write_text("staged")
    subprocess.run(["git", "add", "marker"], cwd=root, check=True)  # noqa: S607
    index = root / ".git/index"
    staged = index.read_bytes()
    marker.write_text("unstaged")
    launch()
    assert index.read_bytes() == staged
    assert marker.read_text() == "unstaged"
    index.unlink()
    with pytest.raises(subprocess.CalledProcessError):
        launch()
    assert not index.exists()
