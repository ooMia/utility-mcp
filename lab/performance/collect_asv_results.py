# ruff: noqa: INP001
"""Read published ASV archives without altering source evidence."""

import hashlib
import json
import math
import re
import stat
from datetime import datetime, timedelta
from itertools import product
from pathlib import Path
from typing import Any


class ArchiveValidationError(ValueError):
    """The archive is not a verifiable input to the collector."""


def _require(condition: bool, message: str) -> None:  # noqa: FBT001
    if not condition:
        raise ArchiveValidationError(message)


def _object(value: object, label: str) -> dict[str, Any]:
    _require(isinstance(value, dict), f"Expected object: {label}")
    assert isinstance(value, dict)  # noqa: S101
    return value


def _unique_object(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    value: dict[str, Any] = {}
    for key, item in pairs:
        _require(key not in value, "Duplicate JSON object key")
        value[key] = item
    return value


def _decode(data: bytes, label: str) -> dict[str, Any]:
    try:
        value = json.loads(data, object_pairs_hook=_unique_object)
    except ArchiveValidationError:
        raise
    except (ValueError, RecursionError) as error:
        raise ArchiveValidationError(f"Invalid JSON: {label}") from error
    return _object(value, label)


def _root(archive_dir: Path) -> Path:
    root = archive_dir.absolute()
    for part in (root, *root.parents):
        _require(not part.is_symlink(), "Archive path contains a symlink")
    _require(root.is_dir(), "Archive directory is absent")
    return root.resolve(strict=True)


def _regular(root: Path, name: str) -> Path:
    parts = name.split("/")
    _require(
        all(part and part not in {".", ".."} for part in parts)
        and "\\" not in name
        and ":" not in name
        and "\x00" not in name,
        "Invalid archive-relative path",
    )
    path = root
    for part in parts:
        path /= part
        _require(not path.is_symlink(), "Archive path contains a symlink")
    _require(
        path.is_file() and stat.S_ISREG(path.stat().st_mode),
        "Missing or non-regular archive file",
    )
    _require(path.resolve(strict=True).is_relative_to(root), "Path escaped archive")
    return path


def _digest(path: Path) -> str:
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def _verified_json(root: Path, inventory: dict[str, str], name: str) -> dict[str, Any]:
    _require(name in inventory, f"Unverified JSON input: {name}")
    data = _regular(root, name).read_bytes()
    _require(
        hashlib.sha256(data).hexdigest() == inventory[name],
        f"Checksum mismatch: {name}",
    )
    return _decode(data, name)


def _check_results_inventory(root: Path, inventory: dict[str, str]) -> None:
    results = root / "results"
    _require(not results.is_symlink(), "Symlink in result directory")
    if not results.exists():
        return
    _require(results.is_dir(), "Invalid result directory")
    for path in results.rglob("*"):
        _require(not path.is_symlink(), "Symlink in result directory")
        if path.is_file():
            name = path.relative_to(root).as_posix()
            _require(name in inventory, "Result asset absent from inventory")


def verify_archive(
    archive_dir: Path,
) -> tuple[dict[str, Any], dict[str, str]]:
    """Verify the published inventory and return its manifest and digests.

    Assumes a quiescent, locally authorized archive; this is not an OS sandbox
    against concurrent hostile filesystem replacement.
    """
    try:
        root = _root(archive_dir)
        inventory = _decode(
            _regular(root, "SHA256SUMS.json").read_bytes(), "SHA256SUMS.json"
        )
        _require("manifest.json" in inventory, "Manifest is not in inventory")
        _require("SHA256SUMS.json" not in inventory, "Self-referential inventory")
        for name, expected in inventory.items():
            _require(
                isinstance(expected, str)
                and re.fullmatch(r"[0-9a-f]{64}", expected) is not None,
                "Invalid SHA-256 digest",
            )
            _require(
                _digest(_regular(root, name)) == expected,
                f"Checksum mismatch: {name}",
            )
        _check_results_inventory(root, inventory)
        manifest = _verified_json(root, inventory, "manifest.json")
        recorded = _object(manifest.get("sha256", {}), "manifest input hashes")
        for name, expected in recorded.items():
            asset = name if name == "results/trial-config.json" else f"snapshot/{name}"
            _require(
                isinstance(expected, str) and inventory.get(asset) == expected,
                "Manifest input hash disagrees with published inventory",
            )
    except OSError as error:
        raise ArchiveValidationError("Archive input could not be read") from error
    else:
        return manifest, inventory


_ASV_RESULT_VERSION = 2
_RESULT_PATH_DEPTH = 3
_STATES = ("measured", "failed", "skipped", "missing", "unselected")
_MACHINE_FIELDS = ("machine", "arch", "cpu", "num_cpu", "os", "ram")
_STATS = (
    "ci_99_a",
    "ci_99_b",
    "q_25",
    "q_75",
    "number",
    "repeat",
)
_COLUMNS = {
    "result",
    "params",
    "version",
    "started_at",
    "duration",
    "samples",
    "profile",
    *(f"stats_{key}" for key in _STATS),
}


def _text(value: object, label: str) -> str:
    _require(isinstance(value, str) and bool(value), f"Invalid {label}")
    assert isinstance(value, str)  # noqa: S101
    return value


def _sha(value: object, label: str) -> str:
    value = _text(value, label)
    _require(
        re.fullmatch(r"[0-9a-f]{40}|[0-9a-f]{64}", value) is not None,
        f"Invalid {label}",
    )
    return value


def _number(value: object, label: str) -> int | float:
    _require(type(value) in (int, float), f"Invalid numeric {label}")
    assert isinstance(value, (int, float))  # noqa: S101
    _require(not isinstance(value, float) or math.isfinite(value), f"Nonfinite {label}")
    return value


def _optional_number(value: object, label: str) -> int | float | None:
    return None if value is None else _number(value, label)


def _timestamp(value: object, label: str) -> datetime:
    try:
        parsed = datetime.fromisoformat(_text(value, label))
    except ValueError as error:
        raise ArchiveValidationError(f"Invalid {label}") from error
    _require(parsed.utcoffset() == timedelta(0), f"Expected UTC {label}")
    return parsed


def _axes(value: object, label: str) -> list[list[str]]:
    _require(isinstance(value, list), f"Invalid axes: {label}")
    assert isinstance(value, list)  # noqa: S101
    for axis in value:
        _require(
            isinstance(axis, list)
            and bool(axis)
            and all(isinstance(item, str) for item in axis),
            f"Invalid parameter axis: {label}",
        )
        _require(len(set(axis)) == len(axis), f"Duplicate parameter: {label}")
    return value


def _selected(
    name: str, case: tuple[str, ...], selector: re.Pattern[str] | None
) -> bool:
    rendered = f"{name}({', '.join(case)})" if case else name
    return selector is None or selector.search(rendered) is not None


def _definitions(
    root: Path,
    inventory: dict[str, str],
) -> dict[str, dict[str, Any]] | None:
    path = "results/benchmarks.json"
    if path not in inventory:
        return None
    document = _verified_json(root, inventory, path)
    _require(
        type(document.get("version")) is int
        and document["version"] == _ASV_RESULT_VERSION,
        "Unsupported ASV discovery format",
    )
    definitions = {}
    for name, value in document.items():
        if name == "version":
            continue
        definition = _object(value, "benchmark definition")
        _require(definition.get("name") == name, "Benchmark name mismatch")
        axes = _axes(definition.get("params"), name)
        names = definition.get("param_names")
        _require(
            isinstance(names, list)
            and len(names) == len(axes)
            and all(isinstance(item, str) for item in names),
            "Invalid parameter names",
        )
        definitions[name] = {
            "params": axes,
            "param_names": names,
            "unit": _text(definition.get("unit"), "benchmark unit"),
            "version": _text(definition.get("version"), "benchmark version"),
        }
    return definitions


def _vector(value: object, length: int, label: str) -> list[Any] | None:
    if value is None:
        return None
    _require(
        isinstance(value, list) and len(value) == length,
        f"Invalid vector length: {label}",
    )
    assert isinstance(value, list)  # noqa: S101
    return value


def _case_value(value: object, *, present: bool) -> tuple[str, int | float | None]:
    if not present:
        return "missing", None
    if value is None:
        return "failed", None
    if isinstance(value, float) and math.isnan(value):
        return "skipped", None
    return "measured", _number(value, "result")


def _sample_values(value: object) -> list[int | float] | None:
    if value is None:
        return None
    _require(isinstance(value, list), "Invalid samples")
    assert isinstance(value, list)  # noqa: S101
    return [_number(item, "sample") for item in value]


def _benchmark(
    name: str,
    definition: dict[str, Any],
    row: dict[str, Any],
    selector: re.Pattern[str] | None,
) -> dict[str, Any]:
    version = row.get("version")
    if version is not None:
        version = _text(version, "native benchmark version")
        _require(
            version == definition["version"],
            "Native benchmark version disagrees with discovery",
        )
    axes = definition["params"]
    native_axes = row.get("params")
    if native_axes is not None:
        axes = _axes(native_axes, name)
        expected = definition["params"]
        _require(
            len(axes) == len(expected)
            and all(set(a) == set(b) for a, b in zip(axes, expected, strict=True)),
            "Native parameter axes disagree with discovery",
        )
    else:
        _require(row.get("result") is None, "Native result lacks parameter axes")

    length = math.prod(map(len, axes))
    values = _vector(row.get("result"), length, "result")
    stats = {
        key: _vector(row.get(f"stats_{key}"), length, f"stats_{key}") for key in _STATS
    }
    samples = _vector(row.get("samples"), length, "samples")
    cases = []
    for index, case in enumerate(product(*axes)):
        state, value = _case_value(
            values[index] if values is not None else None, present=values is not None
        )
        selected = _selected(name, case, selector)
        cases.append(
            {
                "params": list(case),
                "state": state if selected else "unselected",
                "value": value,
                "stats": {
                    key: _number(vector[index], f"stats_{key}")
                    for key, vector in stats.items()
                    if vector is not None and vector[index] is not None
                },
                "samples": _sample_values(samples[index])
                if samples is not None
                else None,
            }
        )
    return {
        **definition,
        "params": axes,
        "native_version": version,
        "started_at_ms": _optional_number(row.get("started_at"), "benchmark start"),
        "duration": _optional_number(row.get("duration"), "benchmark duration"),
        "cases": cases,
    }


def _machine_info(
    root: Path, inventory: dict[str, str], machine: str
) -> dict[str, Any]:
    path = f"results/{machine}/machine.json"
    data = _verified_json(root, inventory, path)
    _require(
        type(data.get("version")) is int and data["version"] == 1,
        "Unsupported ASV machine format",
    )
    _require(data.get("machine") == machine, "Machine identity mismatch")
    info = {key: data[key] for key in _MACHINE_FIELDS if key in data}
    for value in info.values():
        _require(
            isinstance(value, str) or type(value) is int, "Invalid machine metadata"
        )
    return info


def _environment(  # noqa: PLR0913, PLR0917
    data: dict[str, Any],
    definitions: dict[str, dict[str, Any]],
    selector: re.Pattern[str] | None,
    source_sha: str | None,
    path: str,
    machine_info: dict[str, Any],
) -> dict[str, Any]:
    _require(
        type(data.get("version")) is int and data["version"] == _ASV_RESULT_VERSION,
        "Unsupported ASV native result format",
    )
    commit = _sha(data.get("commit_hash"), "native commit")
    _require(commit == source_sha, "Native commit disagrees with manifest")
    machine = _text(
        _object(data.get("params"), "environment params").get("machine"),
        "native machine",
    )
    _require(machine == path.split("/")[1], "Native machine disagrees with path")
    env_name = _text(data.get("env_name"), "environment name")
    requirements = _object(data.get("requirements"), "requirements")
    _require(
        all(value is None or isinstance(value, str) for value in requirements.values()),
        "Invalid requirements",
    )
    columns = data.get("result_columns")
    _require(
        isinstance(columns, list)
        and all(isinstance(column, str) and column in _COLUMNS for column in columns)
        and len(set(columns)) == len(columns),
        "Invalid result columns",
    )
    rows = _object(data.get("results"), "native results")
    _require(set(rows) <= set(definitions), "Unknown benchmark in native results")
    counts = dict.fromkeys(_STATES, 0)
    benchmarks = {}
    for name, definition in definitions.items():
        values = rows.get(name, [])
        _require(
            isinstance(values, list) and len(values) <= len(columns),
            "Invalid native result row",
        )
        row = dict(zip(columns, values, strict=False))
        benchmark = _benchmark(name, definition, row, selector)
        benchmarks[name] = benchmark
        for case in benchmark["cases"]:
            counts[case["state"]] += 1
    durations = _object(data.get("durations", {}), "native durations")
    return {
        "machine": machine,
        "machine_info": machine_info,
        "env_name": env_name,
        "commit_hash": commit,
        "commit_date_ms": _optional_number(data.get("date"), "commit date"),
        "python": _text(data.get("python"), "python version"),
        "requirements": requirements,
        "durations": {
            key: _optional_number(value, "duration")
            for key, value in durations.items()
            if key in {"<build>", "<setup>"}
        },
        "native_asset": path,
        "counts": counts,
        "benchmarks": benchmarks,
    }


def _environment_signature(
    data: dict[str, Any],
) -> tuple[str, tuple[tuple[str, str | None], ...]]:
    requirements = _object(data.get("requirements"), "environment requirements")
    _require(
        all(value is None or isinstance(value, str) for value in requirements.values()),
        "Invalid environment requirements",
    )
    return _text(data.get("python"), "environment Python"), tuple(
        sorted(requirements.items())
    )


def _known_environment_coverage(
    root: Path,
    inventory: dict[str, str],
    source_sha: str | None,
    environments: list[dict[str, Any]],
) -> dict[str, int] | None:
    """Compare recorded installs with observed results, not the expected matrix.

    Matching uses Python and requirements with multiplicity. Environment
    variables are deliberately not copied. Missing install evidence cannot
    establish the intended number or identity of all run environments.
    """
    if source_sha is None:
        return None
    available = [_environment_signature(env) for env in environments]
    installed = missing = 0
    for path in sorted(inventory):
        parts = path.split("/")
        if (
            len(parts) != _RESULT_PATH_DEPTH
            or parts[0] != "env"
            or parts[2] != "asv-install-status.json"
        ):
            continue
        status = _verified_json(root, inventory, path)
        if status.get("commit_hash") != source_sha:
            continue
        installed += 1
        info = _verified_json(root, inventory, f"env/{parts[1]}/asv-env-info.json")
        signature = _environment_signature(info)
        if signature in available:
            available.remove(signature)
        else:
            missing += 1
    return {"installed": installed, "missing": missing} if installed else None


def collect_asv_record(archive_dir: Path) -> dict[str, object]:  # noqa: C901, PLR0915
    """Return one offline record, without appending or changing the archive."""
    try:
        root = _root(archive_dir)
        manifest, inventory = verify_archive(root)
        run_id = _text(manifest.get("run_id"), "run ID")
        task = _text(manifest.get("profile"), "profile")
        mode = _text(manifest.get("mode"), "mode")
        _require(mode in {"formal", "smoke", "check"}, "Unknown run mode")
        exit_code = manifest.get("exit_status")
        _require(type(exit_code) is int, "Missing or invalid process exit")
        start = _timestamp(manifest.get("started_at"), "started_at")
        finish = _timestamp(manifest.get("finished_at"), "finished_at")
        _require(finish >= start, "Run timestamps are reversed")
        source = manifest.get("source_sha")
        harness = manifest.get("harness_head")
        config = inventory.get("results/trial-config.json")
        if source is not None:
            source = _sha(source, "source SHA")
        if harness is not None:
            harness = _sha(harness, "harness SHA")
        if exit_code == 0:
            _require(
                source is not None and harness is not None and config is not None,
                "Successful run lacks source provenance",
            )
        if config is not None:
            trial = _verified_json(root, inventory, "results/trial-config.json")
            _require(trial.get("branches") == [source], "Trial source mismatch")
        expression = manifest.get("selector")
        selector = None
        if expression is not None:
            try:
                selector = re.compile(_text(expression, "selector"))
            except (re.error, OverflowError, RecursionError) as error:
                raise ArchiveValidationError("Invalid benchmark selector") from error
        definitions = _definitions(root, inventory)
        selected_cases = (
            None
            if definitions is None
            else sum(
                _selected(name, case, selector)
                for name, definition in definitions.items()
                for case in product(*definition["params"])
            )
        )
        discovery = manifest.get("discovery")
        if discovery is not None:
            count = _object(discovery, "discovery").get("selected_cases")
            _require(
                type(count) is int and count == selected_cases,
                "Discovery selected case count mismatch",
            )

        environments = []
        identities = set()
        for path in sorted(inventory):
            parts = path.split("/")
            if (
                len(parts) != _RESULT_PATH_DEPTH
                or parts[0] != "results"
                or not parts[2].endswith(".json")
                or parts[2] == "machine.json"
            ):
                continue
            _require(definitions is not None, "Native results lack discovery metadata")
            assert definitions is not None  # noqa: S101
            env = _environment(
                _verified_json(root, inventory, path),
                definitions,
                selector,
                source,
                path,
                _machine_info(root, inventory, parts[1]),
            )
            identity = (env["machine"], env["env_name"])
            _require(identity not in identities, "Duplicate native environment")
            identities.add(identity)
            environments.append(env)
        coverage = _known_environment_coverage(root, inventory, source, environments)
        if mode == "formal":
            complete = (
                bool(environments)
                and bool(selected_cases)
                and all(not env["counts"]["missing"] for env in environments)
                and (coverage is None or coverage["missing"] == 0)
            )
            measurement_state = "complete" if complete else "incomplete"
        else:
            measurement_state = "not_recorded"
        record = {
            "schema_version": 1,
            "runner": "asv",
            "run_id": run_id,
            "task": task,
            "mode": mode,
            "started_at": manifest["started_at"],
            "finished_at": manifest["finished_at"],
            "duration_ms": (finish - start) // timedelta(milliseconds=1),
            "source_sha": source,
            "harness_head": harness,
            "config_hash": config,
            "status": "succeeded" if exit_code == 0 else "failed",
            "exit_code": exit_code,
            "result": {
                "native_format_version": 2 if definitions is not None else None,
                "measurement_state": measurement_state,
                "selector": expression,
                "selected_cases": selected_cases,
                "known_environment_coverage": coverage,
                "assets": inventory,
                "benchmarks": definitions or {},
                "environments": environments,
            },
        }
        json.dumps(record, allow_nan=False, ensure_ascii=False, sort_keys=True)
    except (OSError, re.error) as error:
        raise ArchiveValidationError("Could not collect verified ASV record") from error
    return record
