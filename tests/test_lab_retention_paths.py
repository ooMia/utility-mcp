"""Lab generated results must stay untracked without hiding review assets."""

from pathlib import Path

import pygit2
import pytest

pytestmark = pytest.mark.unit
ROOT = Path(__file__).resolve().parents[1]


@pytest.mark.parametrize(
    ("path", "ignored"),
    [
        ("lab/results/runs.jsonl", True),
        ("lab/performance/.asv/p03-validation.jsonl", True),
        ("lab/performance/runs/example/manifest.json", True),
        ("lab/performance/archive/runs/example/manifest.json", True),
        ("lab/results/README.md", False),
        ("lab/performance/reports/example.md", False),
        ("lab/performance/probes/example.py", False),
        ("lab/performance/probes/runs/example.py", False),
        ("lab/performance/reports/runs/example.md", False),
    ],
)
def test_lab_retention_ignore_scope(
    tmp_path: Path, path: str, *, ignored: bool
) -> None:
    """Test repository-owned rules in an isolated Git repository, without result writes."""
    repository = pygit2.init_repository(str(tmp_path))
    (tmp_path / "lab").mkdir()
    for relative in (".gitignore", "lab/.gitignore"):
        (tmp_path / relative).write_bytes((ROOT / relative).read_bytes())
    assert repository.path_is_ignored(path) is ignored
