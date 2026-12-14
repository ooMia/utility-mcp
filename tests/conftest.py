"""Read-only evidence shared by the collector, publisher and JSONL writer tests."""

import hashlib
import json
from collections.abc import Iterator
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
ARCHIVE = ROOT / "lab/performance/archive/runs/git-best-5nymrw6l"
INVENTORY_SHA = "89f3e5cd77cc052b945b43c3e7fc7d8d6b50991f641968c4f25155a97f57e9ed"


@pytest.fixture
def git_best_archive() -> Iterator[tuple[Path, dict[str, str]]]:
    """Skip only absent evidence. A damaged or modified archive must fail."""
    if not ARCHIVE.exists():
        pytest.skip("Historical local archive is not installed")
    checksum = ARCHIVE / "SHA256SUMS.json"
    raw = checksum.read_bytes()
    assert hashlib.sha256(raw).hexdigest() == INVENTORY_SHA
    inventory = json.loads(raw)
    assert len(inventory) == 27
    paths = set(ARCHIVE.rglob("*"))

    def verify() -> None:
        assert checksum.read_bytes() == raw
        assert set(ARCHIVE.rglob("*")) == paths
        for name, expected in inventory.items():
            with (ARCHIVE / name).open("rb") as stream:
                assert hashlib.file_digest(stream, "sha256").hexdigest() == expected, (
                    name
                )

    verify()
    try:
        yield ARCHIVE, inventory
    finally:
        verify()
