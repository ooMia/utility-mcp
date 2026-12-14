"""Run with python -m lab.performance.p5.verification from the checkout root."""

import json
import os
import shutil
import subprocess
import sys
from collections import Counter
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter_ns

ROOT = Path(__file__).resolve().parents[3]
MODULES = [
    "tests/integration/test_mcp_catalog_boundary.py",
    "tests/integration/test_catalog_reload_boundary.py",
]
MUTATIONS = {
    "schema": ("validator.validate(args)", "pass"),
    "access": ("access is not None and behavior.access is not access", "False"),
    "reload": ("if self.path is None:", "if True:"),
}


WITNESSES = {
    "schema": (
        MODULES[0] + "::test_schema_failure_is_invalid_args[wrong-type]",
        "unexpected success: exec_tool fixture.base",
    ),
    "access": (
        MODULES[0] + "::test_read_endpoint_denies_before_handler_invocation",
        "unexpected success: exec_read_tool fixture.base",
    ),
    "reload": (
        MODULES[1] + "::test_registry_reload_updates_execution",
        "unexpected success: exec_tool fixture.echo",
    ),
}


def summarize(events, elapsed, code, case="full"):
    diagnostic = None
    phases = Counter()
    fixtures = {}
    diagnostics = []
    outcomes = {}
    first = None
    for ms, (node, phase, outcome, duration, message, dependencies) in events:
        node = node.split("@tests/integration/", 1)[0]
        if phase in outcomes.setdefault(node, {}):
            raise ValueError("duplicate test phase")
        outcomes[node][phase] = [outcome, message if outcome == "skipped" else ""]
        if phase == "setup":
            fixtures[node] = dependencies
        phases[phase] += duration
        if outcome == "failed":
            expected = case not in MUTATIONS or (
                phase == "call" and (node, message) == WITNESSES[case]
            )
            if expected and message and first is None:
                diagnostic = dict(node=node, phase=phase, cause=message)
                first = ms
            diagnostics.append(node)
    return dict(
        verification_ms=elapsed,
        first_diagnostic_ms=first,
        first_diagnostic=diagnostic,
        exit_code=code,
        phase_ms=dict(phases),
        fixtures=fixtures,
        outcomes=outcomes,
        failures=sorted(diagnostics),
        first_setup_end_ms=min(
            (ms for ms, event in events if event[1] == "setup"), default=None
        ),
    )


def compare(left, right):
    for row in (left, right):
        if not row["outcomes"] or row["exit_code"] != int(bool(row["failures"])):
            return False
        for phases in row["outcomes"].values():
            if not {"setup", "teardown"} <= phases.keys() or (
                phases["setup"][0] == "passed" and "call" not in phases
            ):
                return False
    return left["outcomes"] == right["outcomes"]


def measure(cwd, workers, targets, case):
    args = [
        sys.executable,
        "-u",
        "-m",
        "pytest",
        "-p",
        "lab.performance.p5.verification_probe",
        "-q",
        "--tb=short",
        "-n",
        str(workers),
    ]
    if workers:
        args.append("--dist=loadgroup")
    args.extend(["-m", "integration and not packaging", *targets])
    env = {
        **os.environ,
        "PYTHONPATH": os.pathsep.join((str(cwd), str(ROOT))),
        "FASTMCP_CHECK_FOR_UPDATES": "off",
    }
    events = []
    start = perf_counter_ns()
    with subprocess.Popen(  # noqa: S603 - fixed local pytest invocation
        args,
        cwd=cwd,
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
    ) as child:
        for line in child.stdout:
            if line.startswith("P5-REPORT "):
                events.append(
                    (
                        (perf_counter_ns() - start) / 1e6,
                        json.loads(line[len("P5-REPORT ") :]),
                    )
                )
            elif not line.isspace():
                print(line.rstrip(), file=sys.stderr)
    return summarize(events, (perf_counter_ns() - start) / 1e6, child.returncode, case)


def main():
    store = ROOT / "lab/performance/runs"
    store.mkdir(exist_ok=True)
    valid = True
    with (store / f"verification-{perf_counter_ns()}.jsonl").open("x") as stream:
        print(stream.name, flush=True)
        for i, case in enumerate(("full", "control", *MUTATIONS)):
            with TemporaryDirectory() as temp:
                work = ROOT
                if case != "full":
                    work = Path(temp)
                    shutil.copytree(
                        ROOT / "tests",
                        work / "tests",
                        ignore=shutil.ignore_patterns("__pycache__"),
                    )
                    package = work / "utility_mcp"
                    shutil.copytree(
                        ROOT / "src/utility_mcp",
                        package,
                        ignore=shutil.ignore_patterns("__pycache__"),
                    )
                    (work / "tests/integration/fixtures/utility_mcp").symlink_to(
                        package, target_is_directory=True
                    )
                    shutil.copy(ROOT / "pyproject.toml", work)
                    if case in MUTATIONS:
                        path = package / "registry.py"
                        before, after = MUTATIONS[case]
                        source = path.read_text()
                        if source.count(before) != 1:
                            raise RuntimeError("ambiguous mutation")
                        path.write_text(source.replace(before, after))
                pair = []
                for workers in (4, 0) if i % 2 == 0 else (0, 4):
                    row = measure(
                        work, workers, ["tests"] if case == "full" else MODULES, case
                    )
                    pair.append(row)
                    print(
                        json.dumps(dict(case=case, workers=workers, **row)),
                        file=stream,
                        flush=True,
                    )
                    print(
                        case,
                        workers,
                        len(row["outcomes"]),
                        row["verification_ms"],
                        row["first_diagnostic_ms"],
                        len(row["failures"]),
                        row["phase_ms"],
                        flush=True,
                    )
                ok = compare(*pair) and all(
                    (r["first_diagnostic_ms"] is not None) == (case in MUTATIONS)
                    and r["exit_code"] == int(case in MUTATIONS)
                    for r in pair
                )
                if case == "control":
                    baseline = set(pair[0]["outcomes"])
                if case in MUTATIONS:
                    ok &= set(pair[0]["outcomes"]) == baseline
                print("comparable", ok, flush=True)
                valid &= ok
    return int(not valid)


if __name__ == "__main__":
    sys.exit(main())
