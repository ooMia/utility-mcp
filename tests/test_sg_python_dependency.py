"""Dependency-closure characterization for the native ast-grep provider."""

import json
import platform
import re
import subprocess
import sys
import sysconfig
import tomllib
from email.parser import Parser
from importlib.metadata import distribution
from importlib.util import find_spec
from pathlib import Path

import pytest
from packaging.requirements import Requirement
from packaging.tags import parse_tag, sys_tags
from packaging.version import Version

pytestmark = pytest.mark.unit

ROOT = Path(__file__).resolve().parents[1]
NAME = "ast-grep-py"


def _lock() -> dict:
    return tomllib.loads((ROOT / "uv.lock").read_text(encoding="utf-8"))


def _locked_package(name: str) -> dict:
    (package,) = (item for item in _lock()["package"] if item["name"] == name)
    return package


def _required_binding(requirements: list[str]) -> Requirement:
    (binding,) = (
        requirement
        for value in requirements
        if (requirement := Requirement(value)).name == NAME
    )
    assert binding.marker is None
    assert not binding.extras
    assert binding.url is None
    return binding


def test_sgpy_required_dependency_matches_lock() -> None:
    project = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    declared = _required_binding(project["project"]["dependencies"])
    root = _locked_package(project["project"]["name"])
    assert any(dependency["name"] == NAME for dependency in root["dependencies"])
    (metadata,) = (
        item for item in root["metadata"]["requires-dist"] if item["name"] == NAME
    )
    assert metadata.get("marker") is None
    assert declared.specifier == Requirement(NAME + metadata["specifier"]).specifier
    package = _locked_package(NAME)
    assert Version(package["version"]) in declared.specifier
    assert package["source"].get("registry")
    artifacts = [package["sdist"], *package["wheels"]]
    assert package["wheels"]
    for artifact in artifacts:
        assert re.fullmatch(r"sha256:[0-9a-f]{64}", artifact["hash"])
        assert artifact["url"]
        assert type(artifact["size"]) is int
        assert artifact["size"] > 0


def test_sgpy_installed_distribution_matches_lock() -> None:
    package = _locked_package(NAME)
    installed = distribution(NAME)
    assert installed.version == package["version"]
    project = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    declared = _required_binding(project["project"]["dependencies"])
    metadata = distribution(project["project"]["name"])
    assert _required_binding(metadata.requires or []) == declared


def test_sgpy_installed_native_artifact_matches_interpreter(
    capsys: pytest.CaptureFixture[str],
) -> None:
    installed = distribution(NAME)
    wheel_text = installed.read_text("WHEEL")
    assert wheel_text is not None
    wheel = Parser().parsestr(wheel_text)
    tags = wheel.get_all("Tag", [])
    assert tags
    supported = set(sys_tags())
    assert any(parse_tag(tag) & supported for tag in tags)
    suffix = sysconfig.get_config_var("EXT_SUFFIX")
    assert isinstance(suffix, str)
    assert suffix
    files = []
    for file in installed.files or ():
        location = installed.locate_file(file)
        assert isinstance(location, Path), (
            "Native distribution must reside on the filesystem"
        )
        files.append(location.resolve())
    native = [file for file in files if file.name.endswith(suffix)]
    assert native
    assert all(file.is_file() for file in native)
    spec = find_spec("ast_grep_py")
    assert spec is not None
    assert spec.origin is not None
    assert Path(spec.origin).resolve() in files
    with capsys.disabled():
        print(  # verification evidence
            "INT061_ENV "
            + json.dumps(
                {
                    "python": platform.python_version(),
                    "implementation": platform.python_implementation(),
                    "platform": sys.platform,
                    "machine": platform.machine(),
                    "executable": sys.executable,
                    "prefix": sys.prefix,
                    "py_gil_disabled": sysconfig.get_config_var("Py_GIL_DISABLED"),
                    "gil_enabled_at_observation": sys._is_gil_enabled(),  # CPython diagnostic
                    "soabi": sysconfig.get_config_var("SOABI"),
                    "extension_suffix": suffix,
                    "installed_distribution": installed.version,
                    "installer": (installed.read_text("INSTALLER") or "").strip(),
                    "wheel_generator": wheel.get("Generator"),
                    "wheel_tags": tags,
                    "native_files": sorted(file.name for file in native),
                    "direct_url_metadata_present": installed.read_text(
                        "direct_url.json"
                    )
                    is not None,
                },
                sort_keys=True,
            )
        )


@pytest.mark.skipif(
    sysconfig.get_config_var("Py_GIL_DISABLED") != 1,
    reason="verifies GIL state on free-threaded CPython",
)
def test_sgpy_import_preserves_free_threaded_gil_state(
    capsys: pytest.CaptureFixture[str],
) -> None:
    """A fresh interpreter must not acquire the GIL merely by importing sgpy."""
    probe = """
import json
import sys
import sysconfig
from importlib.metadata import version

assert "ast_grep_py" not in sys.modules
before = sys._is_gil_enabled()
from ast_grep_py import SgRoot
after = sys._is_gil_enabled()
node = SgRoot("x = 1", "python").root().find(pattern="x = 1")
assert node is not None and node.text() == "x = 1"
print(json.dumps({
    "python_major_minor": list(sys.version_info[:2]),
    "py_gil_disabled": sysconfig.get_config_var("Py_GIL_DISABLED"),
    "gil_before_import": before,
    "gil_after_import": after,
    "gil_after_query": sys._is_gil_enabled(),
    "distribution": version("ast-grep-py"),
    "gil_override": "gil" in sys._xoptions,
}, sort_keys=True))
"""
    process = subprocess.run(  # noqa: S603 - fixed interpreter diagnostic
        [sys.executable, "-I", "-c", probe],
        capture_output=True,
        text=True,
        check=False,
        timeout=30,
    )
    assert process.returncode == 0, process.stdout + process.stderr
    observed = json.loads(process.stdout)
    with capsys.disabled():
        print("INT061_GIL " + json.dumps(observed, sort_keys=True))
    assert observed["python_major_minor"] == [3, 15]
    assert observed["py_gil_disabled"] == 1
    assert observed["gil_override"] is False
    assert observed["gil_before_import"] is False
    assert observed["gil_after_import"] is False
    assert observed["gil_after_query"] is False
    assert observed["distribution"] == _locked_package(NAME)["version"]
