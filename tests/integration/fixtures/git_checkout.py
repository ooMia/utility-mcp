# ruff: noqa: ANN001, ANN002, ANN201, S603, S607
import subprocess

import pytest


def git(root, *args):
    return subprocess.run(
        ["git", "-C", str(root), *args], check=True, capture_output=True
    ).stdout


@pytest.fixture
def checkout(tmp_path):
    root = tmp_path / "repo"
    root.mkdir()
    git(root, "init", "-q")
    git(root, "config", "user.name", "Fixture")
    git(root, "config", "user.email", "fixture@example.invalid")
    git(root, "config", "core.autocrlf", "false")
    (root / "a.txt").write_bytes(
        b"".join(f"line {i:03d}\n".encode() for i in range(100))
    )
    (root / "staged.txt").write_bytes(b"base\n")
    git(root, "add", ".")
    git(root, "commit", "-qm", "fixture")
    return root


def change(root):
    data = (root / "a.txt").read_bytes()
    for i in (5, 45, 85):
        data = data.replace(f"line {i:03d}".encode(), f"changed {i:03d}".encode())
    (root / "a.txt").write_bytes(data)
    return data
