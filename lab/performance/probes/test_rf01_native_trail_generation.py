"""Exercise the production Trail adapter with the workspace-installed binary."""

import os
from pathlib import Path
from shutil import which
from subprocess import run

import pytest

from utility_mcp.tools.independent_rw import TrailGraph
from utility_mcp.tools.workspace import RWError, Workspace

pytestmark = pytest.mark.unit


@pytest.fixture
def trail(capsys):
    executable = os.environ.get("UTILITY_MCP_TRAIL") or which("trail")
    if not executable:
        pytest.skip("Trail executable unavailable in the registered job")
    version = run([executable, "--version"], check=True, capture_output=True).stdout  # noqa: S603 - fixed version probe for the configured Trail executable
    with capsys.disabled():
        print(f"Trail fixture engine: {version.decode().strip()}")
    return executable


def _adapter(root: Path, path: str, executable: str):
    (root / "a.py").write_text("def alpha(): return 1\n")
    (root / "b.py").write_text("def beta(): return 2\n")
    workspace = Workspace(root)
    adapter = TrailGraph(workspace, executable)
    old = adapter.build([path])
    return (
        workspace,
        adapter,
        next(
            node["id"]
            for node in old["nodes"]
            if node["path"] == path and node["name"] == "alpha"
        ),
    )


def test_native_source_read_pins_graph_generation(tmp_path, trail, monkeypatch):
    workspace, adapter, old = _adapter(tmp_path, "a.py", trail)
    read = workspace.read
    reads = 0

    def rebuild(path):
        nonlocal reads
        result = read(path)
        if path == "a.py":
            reads += 1
            if reads == 2:
                adapter.build(["b.py"])
        return result

    monkeypatch.setattr(workspace, "read", rebuild)
    observed = adapter.inspect(old)
    assert "return 1" in observed["source"]
    with pytest.raises(RWError, match="unknown"):
        adapter.related(old)


def test_native_failed_publication_preserves_earlier_scope(
    tmp_path, trail, monkeypatch
):
    workspace, adapter, old = _adapter(tmp_path, "a.py", trail)
    before = adapter.inspect(old)
    read = workspace.read
    reads = 0

    def change_source(path):
        nonlocal reads
        if path == "b.py":
            reads += 1
            if reads == 2:
                (tmp_path / "b.py").write_text("def beta(): return 3\n")
        return read(path)

    monkeypatch.setattr(workspace, "read", change_source)
    with pytest.raises(RWError, match="stale_index"):
        adapter.build(["b.py"])
    assert adapter.inspect(old)["source"] == before["source"]
