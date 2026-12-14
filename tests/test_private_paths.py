"""Keep local state private without hiding example configurations."""

from pathlib import Path

import pygit2
import pytest

pytestmark = pytest.mark.unit
ROOT = Path(__file__).resolve().parents[1]


@pytest.mark.parametrize(
    ("path", "ignored"),
    [
        (".lab/observations/local.jsonl", True),
        ("config/development.toml", True),
        ("config/production.toml", True),
        ("config/development.example.toml", False),
        ("config/production.example.toml", False),
        (".runtime/development/measurement.sqlite3", True),
        (".env", True),
        ("enabled.local.json", True),
        ("config.toml", False),
        ("lab/performance/archive/runs/example/manifest.json", True),
    ],
)
def test_private_paths(tmp_path: Path, path: str, *, ignored: bool) -> None:
    """Test repository-owned rules in an isolated Git repository, without result writes."""
    repository = pygit2.init_repository(str(tmp_path))
    (tmp_path / ".gitignore").write_bytes((ROOT / ".gitignore").read_bytes())
    assert repository.path_is_ignored(path) is ignored
