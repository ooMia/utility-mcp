"""Verify ASV environment provenance against a pre-run trial."""

from __future__ import annotations

import hashlib
import json
import runpy
from pathlib import Path
from types import SimpleNamespace
from typing import TYPE_CHECKING, Any

import pytest

if TYPE_CHECKING:
    from lab.performance import asv_environment as environment
else:
    script = Path(__file__).resolve().parents[1] / "lab/performance/asv_environment.py"
    environment = SimpleNamespace(**runpy.run_path(str(script)))

pytestmark = pytest.mark.unit

SHA = "a" * 40
OTHER_SHA = "b" * 40
WHEEL_HASH = "c" * 64
MACHINE = "wsl-fixture"
ENV_ROOT = Path("/trial/run-1/env")
WHEEL = "utility_mcp-0.1.0-py3-none-any.whl"
REQUIREMENTS = {"fastmcp": "4.2.7", "pytest-xdist": "3.8.0"}
INSTALL_CHECKSUM = ("", 600.0, "utility-mcp", None, None, None)
FIRST = "uv-py3.15t-fastmcp4.2.7-pytest-xdist3.8.0-WP_VARIANTfirst"
SECOND = "uv-py3.15t-fastmcp4.2.7-pytest-xdist3.8.0-WP_VARIANTsecond"


@pytest.fixture
def trial() -> dict[str, Any]:
    """Use the same matrix shape as the trial config with two build variants."""
    return {
        "repo": "../..",
        "branches": [SHA],
        "project": "utility-mcp",
        "environment_type": "uv",
        "pythons": ["3.15t"],
        "matrix": {
            "req": {name: [version] for name, version in REQUIREMENTS.items()},
            "env": {"WP_VARIANT": ["first", "second"]},
        },
    }


@pytest.fixture
def expected() -> environment.ExpectedEnvironments:
    """Fix the evaluator input so its tests also run without the ASV group."""
    environments = {
        (MACHINE, name): environment.TrialEnvironment(
            directory_for(name),
            Path(MACHINE) / f"aaaaaaaa-{name}.json",
            "3.15t",
            REQUIREMENTS.copy(),
            {"WP_VARIANT": variant},
            {"WP_VARIANT": variant},
        )
        for name, variant in ((FIRST, "first"), (SECOND, "second"))
    }
    return environment.ExpectedEnvironments(
        SHA, "utility-mcp", ENV_ROOT, INSTALL_CHECKSUM, environments
    )


def directory_for(name: str) -> str:
    """Use the locked ASV build-name hash for these fixture names."""
    return hashlib.md5(name.encode(), usedforsecurity=False).hexdigest()


@pytest.fixture
def evidence() -> dict[str, Any]:
    """Build a complete normalized archive input independently of the verifier."""
    data: dict[str, Any] = {
        "install_status": {},
        "env_info": {},
        "inventories": {},
        "native_results": [],
        "require_native": True,
    }
    for name, variant in ((FIRST, "first"), (SECOND, "second")):
        directory = directory_for(name)
        prefix = ENV_ROOT / directory
        site_packages = prefix / "lib/python3.15t/site-packages"
        cache_wheel = f"asv-build-cache/{SHA}/{WHEEL}"
        data["env_info"][directory] = {
            "python": "3.15t",
            "tool_name": "uv",
            "requirements": REQUIREMENTS.copy(),
            "build_env_vars": {"WP_VARIANT": variant},
        }
        data["install_status"][directory] = {
            "commit_hash": SHA,
            "version": 1,
            "install_checksum": list(INSTALL_CHECKSUM),
        }
        data["inventories"][directory] = environment.RuntimeInventory(
            python_version=(3, 15, 0),
            free_threaded=True,
            prefix=prefix,
            executable=prefix / "bin/python",
            site_packages=site_packages,
            project_origin=site_packages / "utility_mcp/__init__.py",
            distribution_origin=site_packages / "utility_mcp/__init__.py",
            distributions=(
                ("FastMCP", "4.2.7"),
                ("pytest_xdist", "3.8.0"),
                ("utility_mcp", "0.1.0"),
            ),
            cached_wheel_hashes={cache_wheel: WHEEL_HASH},
            installed_wheel=environment.InstalledWheel(
                prefix / cache_wheel, WHEEL_HASH
            ),
        )
        data["native_results"].append(
            (
                Path(MACHINE) / f"aaaaaaaa-{name}.json",
                {
                    "params": {"machine": MACHINE},
                    "env_name": name,
                    "commit_hash": SHA,
                    "python": "3.15t",
                    "requirements": REQUIREMENTS.copy(),
                    "env_vars": {"WP_VARIANT": variant},
                },
            )
        )
    return data


def test_trial_expands_distinct_names_with_identical_requirements(
    trial: dict[str, Any], expected: environment.ExpectedEnvironments
) -> None:
    pytest.importorskip("asv", reason="Requires benchmark group")
    assert (
        environment.expected_environments(
            trial, machine=MACHINE, source_sha=SHA, env_root=ENV_ROOT
        )
        == expected
    )


@pytest.mark.parametrize(
    ("update", "reason"),
    [
        ({"pythons": []}, "no ASV environments"),
        ({"pythons": ["3.15t", "3.15t"]}, "duplicate ASV environment"),
        ({"branches": [OTHER_SHA]}, "trial source SHA"),
    ],
)
def test_trial_rejects_invalid_expectations(
    trial: dict[str, Any], update: dict[str, Any], reason: str
) -> None:
    pytest.importorskip("asv", reason="Requires benchmark group")
    with pytest.raises(ValueError, match=reason):
        environment.expected_environments(
            trial | update, machine=MACHINE, source_sha=SHA, env_root=ENV_ROOT
        )


def test_runtime_only_variants_share_one_build_directory(trial: dict[str, Any]) -> None:
    pytest.importorskip("asv", reason="Requires benchmark group")
    trial["matrix"]["env_nobuild"] = trial["matrix"].pop("env")
    expected = environment.expected_environments(
        trial, machine=MACHINE, source_sha=SHA, env_root=ENV_ROOT
    )
    assert set(expected.environments) == {(MACHINE, FIRST), (MACHINE, SECOND)}
    build_name = "uv-py3.15t-fastmcp4.2.7-pytest-xdist3.8.0"
    assert {entry.directory for entry in expected.environments.values()} == {
        directory_for(build_name)
    }


def test_trial_metadata_matches_locked_asv(
    trial: dict[str, Any], tmp_path: Path
) -> None:
    config = pytest.importorskip("asv.config", reason="Requires benchmark group")
    asv_environment = pytest.importorskip("asv.environment")
    asv_results = pytest.importorskip("asv.results")
    env_root = tmp_path / "env"
    result_root = tmp_path / "results"
    trial["env_dir"] = str(env_root)
    trial["install_command"] = ["python -m pip install {wheel_file}"]
    trial["matrix"]["env"]["WP_VARIANT"] = ["first", "a" * 80]
    expected = environment.expected_environments(
        trial, machine=MACHINE, source_sha=SHA, env_root=env_root
    )
    actual = list(asv_environment.get_environments(config.Config.from_json(trial), []))
    assert set(expected.environments) == {(MACHINE, item.name) for item in actual}
    for item in actual:
        entry = expected.environments[MACHINE, item.name]
        env_path = env_root / entry.directory
        env_path.mkdir(parents=True)
        assert item.dir_name == entry.directory
        item.save_info_file(env_path)
        info = json.loads((env_path / "asv-env-info.json").read_bytes())
        assert info["requirements"] == entry.requirements
        assert info["build_env_vars"] == entry.build_env_vars
        item._set_installed_commit_hash(SHA)
        status = json.loads((env_path / "asv-install-status.json").read_bytes())
        assert status["install_checksum"] == [
            "",
            600.0,
            "utility-mcp",
            None,
            ["python -m pip install {wheel_file}"],
            None,
        ]
        assert expected.install_checksum == (
            "",
            600.0,
            "utility-mcp",
            None,
            ("python -m pip install {wheel_file}",),
            None,
        )

        result = asv_results.Results(
            {"machine": MACHINE},
            item.requirements,
            SHA,
            0,
            item.python,
            item.name,
            item.env_vars,
        )
        result.save(result_root)
        saved = json.loads((result_root / entry.native_path).read_bytes())
        assert saved["env_name"] == item.name
        assert saved["env_vars"] == entry.env_vars


def test_complete_evidence_passes(
    expected: environment.ExpectedEnvironments, evidence: dict[str, Any]
) -> None:
    assert environment.evaluate_environments(expected, **evidence) == ("pass", ())


def test_smoke_can_pass_without_native_results(
    expected: environment.ExpectedEnvironments, evidence: dict[str, Any]
) -> None:
    evidence.update(native_results=[], require_native=False)
    assert environment.evaluate_environments(expected, **evidence) == ("pass", ())


def test_omitted_environment_is_unverified(
    expected: environment.ExpectedEnvironments, evidence: dict[str, Any]
) -> None:
    missing_dir = directory_for(SECOND)
    for channel in ("install_status", "env_info", "inventories"):
        del evidence[channel][missing_dir]
    evidence["native_results"].pop()
    verdict, reasons = environment.evaluate_environments(expected, **evidence)
    assert verdict == "unverified"
    assert any(SECOND in reason and "runtime" in reason for reason in reasons)
    assert any(SECOND in reason and "native result" in reason for reason in reasons)


@pytest.mark.parametrize(("value", "reason"), [(OTHER_SHA, "commit"), (None, "commit")])
def test_wrong_or_absent_install_fails(
    expected: environment.ExpectedEnvironments,
    evidence: dict[str, Any],
    value: str | None,
    reason: str,
) -> None:
    evidence["install_status"][directory_for(FIRST)]["commit_hash"] = value
    verdict, reasons = environment.evaluate_environments(expected, **evidence)
    assert verdict == "fail"
    assert any(FIRST in item and reason in item for item in reasons)


def test_swapped_env_info_fails_with_identical_requirements(
    expected: environment.ExpectedEnvironments, evidence: dict[str, Any]
) -> None:
    info = evidence["env_info"]
    a, b = directory_for(FIRST), directory_for(SECOND)
    info[a], info[b] = info[b], info[a]
    verdict, reasons = environment.evaluate_environments(expected, **evidence)
    assert verdict == "fail"
    assert any(FIRST in reason and "build environment" in reason for reason in reasons)


@pytest.mark.parametrize(
    ("update", "reason"),
    [
        ({"params": {"machine": "neighbor"}}, "machine"),
        ({"commit_hash": OTHER_SHA}, "commit"),
        ({"env_name": SECOND}, "duplicate"),
        ({"env_name": "unplanned"}, "unexpected"),
        ({"python": "3.15"}, "Python"),
        ({"env_vars": {"WP_VARIANT": "second"}}, "environment variables"),
    ],
)
def test_native_contradictions_fail(
    expected: environment.ExpectedEnvironments,
    evidence: dict[str, Any],
    update: dict[str, object],
    reason: str,
) -> None:
    evidence["native_results"][0][1].update(update)
    verdict, reasons = environment.evaluate_environments(expected, **evidence)
    assert verdict == "fail"
    assert any(reason in item for item in reasons)


def test_native_result_in_other_machine_directory_fails(
    expected: environment.ExpectedEnvironments, evidence: dict[str, Any]
) -> None:
    results = evidence["native_results"]
    path, contents = results[0]
    results[0] = (Path("neighbor") / path.name, contents)
    verdict, reasons = environment.evaluate_environments(expected, **evidence)
    assert verdict == "fail"
    assert any("native result directory" in item for item in reasons)


def test_swapped_native_payloads_cannot_verify_results(
    expected: environment.ExpectedEnvironments, evidence: dict[str, Any]
) -> None:
    native = evidence["native_results"]
    native[0], native[1] = (native[0][0], native[1][1]), (native[1][0], native[0][1])
    verdict, reasons = environment.evaluate_environments(expected, **evidence)
    assert verdict == "fail"
    assert any("native result path" in reason for reason in reasons)


def test_neighboring_runtime_cannot_verify_environment(
    expected: environment.ExpectedEnvironments, evidence: dict[str, Any]
) -> None:
    inventories = evidence["inventories"]
    inventories[directory_for(FIRST)] = inventories[directory_for(SECOND)]
    verdict, reasons = environment.evaluate_environments(expected, **evidence)
    assert verdict == "fail"
    assert any(FIRST in reason and "prefix" in reason for reason in reasons)


def test_shadow_project_inside_site_packages_fails(
    expected: environment.ExpectedEnvironments, evidence: dict[str, Any]
) -> None:
    inventories = evidence["inventories"]
    directory = directory_for(FIRST)
    runtime = inventories[directory]
    inventories[directory] = runtime._replace(
        project_origin=runtime.site_packages / "shadow/utility_mcp/__init__.py"
    )
    verdict, reasons = environment.evaluate_environments(expected, **evidence)
    assert verdict == "fail"
    assert any(
        FIRST in reason and "distribution origin" in reason for reason in reasons
    )


def test_changed_install_commands_invalidate_status(
    expected: environment.ExpectedEnvironments, evidence: dict[str, Any]
) -> None:
    evidence["install_status"][directory_for(FIRST)]["install_checksum"] = [
        "",
        600.0,
        "utility-mcp",
        None,
        ["other install command"],
        None,
    ]
    verdict, reasons = environment.evaluate_environments(expected, **evidence)
    assert verdict == "fail"
    assert any(FIRST in reason and "install checksum" in reason for reason in reasons)


def test_missing_target_cache_hash_is_unverified(
    expected: environment.ExpectedEnvironments, evidence: dict[str, Any]
) -> None:
    inventories = evidence["inventories"]
    directory = directory_for(FIRST)
    inventories[directory] = inventories[directory]._replace(cached_wheel_hashes={})
    verdict, reasons = environment.evaluate_environments(expected, **evidence)
    assert verdict == "unverified"
    assert any(FIRST in reason and "cached wheel hash" in reason for reason in reasons)


@pytest.mark.parametrize(
    ("change", "reason"),
    [
        ({"python_version": (3, 14, 0)}, "Python version"),
        ({"free_threaded": False}, "Python ABI"),
        ({"executable": Path("/usr/bin/python")}, "executable"),
        ({"project_origin": Path("/other/site-packages/utility_mcp")}, "origin"),
        ({"distributions": (("utility-mcp", "0.1.0"),)}, "fastmcp==4.2.7"),
        ({"distributions": (("fastmcp", "0.0.0"),)}, "fastmcp==4.2.7"),
        ({"distributions": (("x_y", "1"), ("X-Y", "1"))}, "duplicate distribution"),
    ],
)
def test_runtime_contradictions_fail(
    expected: environment.ExpectedEnvironments,
    evidence: dict[str, Any],
    change: dict[str, object],
    reason: str,
) -> None:
    inventories = evidence["inventories"]
    directory = directory_for(FIRST)
    inventories[directory] = inventories[directory]._replace(**change)
    verdict, reasons = environment.evaluate_environments(expected, **evidence)
    assert verdict == "fail"
    assert any(FIRST in item and reason in item for item in reasons)


@pytest.mark.parametrize(
    ("revision", "wheel_hash", "want", "reason"),
    [
        (OTHER_SHA, WHEEL_HASH, "fail", "wheel path"),
        (SHA, "d" * 64, "fail", "wheel hash"),
        (None, WHEEL_HASH, "unverified", "installed wheel provenance"),
    ],
)
def test_runtime_wheel_must_match_target_despite_install_status(
    expected: environment.ExpectedEnvironments,
    evidence: dict[str, Any],
    revision: str | None,
    wheel_hash: str,
    want: str,
    reason: str,
) -> None:
    inventories = evidence["inventories"]
    directory = directory_for(FIRST)
    wheel = (
        environment.InstalledWheel(
            ENV_ROOT / directory / "asv-build-cache" / revision / WHEEL, wheel_hash
        )
        if revision is not None
        else None
    )
    inventories[directory] = inventories[directory]._replace(installed_wheel=wheel)
    verdict, reasons = environment.evaluate_environments(expected, **evidence)
    assert verdict == want
    assert any(FIRST in item and reason in item for item in reasons)
