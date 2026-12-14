"""Version-bound verification comparisons; dirty existing environment only."""

import json
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter_ns
from typing import ClassVar, TypedDict

from utility_mcp.tools.independent_rw import NativeFiles
from utility_mcp.tools.verify_structure import _evaluate
from utility_mcp.tools.workspace import Workspace


class _ReadArgs(TypedDict):
    path: str


CHECKS = [
    {"id": "syntax", "kind": "python.compiles", "expected": True},
    {
        "id": "calls",
        "kind": "python.direct_call_count",
        "callee": "target",
        "expected": 4,
    },
]


def compact(value: object) -> int:
    """Count compact UTF8 JSON bytes at a named boundary."""
    return len(
        json.dumps(
            value, ensure_ascii=False, separators=(",", ":"), allow_nan=False
        ).encode()
    )


def fixture(size: int) -> bytes:
    """Return exact-sized source with independent literal call oracle of four."""
    source = b'@target()\ndef nested():\n    target()\n    if False: target()\nobj.target()\ns = "target()" # target()\ntarget()\n'
    blocks = [source]
    used = len(source)
    index = 0
    while True:
        block = f"def filler_{index}(): return {index}\n".encode()
        if used + len(block) + 1 > size:
            break
        blocks.append(block)
        used += len(block)
        index += 1
    return b"".join(blocks) + b"#" + b"x" * (size - used - 1)


class Scenario:
    """Hold original bytes as in an edit response; no source execution."""

    def __init__(self, root: Path, size: int) -> None:
        self.data = fixture(size)
        self.path = root / "sample.py"
        self.path.write_bytes(self.data)
        self.version = sha256(self.data).hexdigest()
        self.native = NativeFiles(Workspace(root))
        self.args = {
            "path": "sample.py",
            "expected_version": self.version,
            "checks": CHECKS,
        }

    def baseline(self, workload: str) -> tuple[dict, int, int]:
        """Use held source or native lines plus the identical evaluator/version gate."""
        request_bytes = response_bytes = 0
        if workload == "B02":
            initial = sha256(self.path.read_bytes()).hexdigest()
            data = self.data
        else:
            args: _ReadArgs = {"path": "sample.py"}
            response = NativeFiles(Workspace(self.path.parent)).read_lines(**args)
            initial = response["version"]
            data = response["source"].encode()
            request_bytes, response_bytes = compact(args), compact(response)
        rows = _evaluate(data, "sample.py", CHECKS)
        final = sha256(self.path.read_bytes()).hexdigest()
        verdict = (
            "UNKNOWN"
            if initial != self.version or final != self.version
            else "PASS"
            if all(r["verdict"] == "PASS" for r in rows)
            else "FAIL"
        )
        return {"verdict": verdict, "checks": rows}, request_bytes, response_bytes

    def run(self, workload: str, method: str) -> dict:
        """Measure one adapter task, validate independent oracle and preserved source."""
        before = self.path.stat()
        start = perf_counter_ns()
        if method == "baseline":
            result, request_bytes, response_bytes = self.baseline(workload)
        else:
            native = (
                NativeFiles(Workspace(self.path.parent))
                if workload == "B03"
                else self.native
            )
            result = native.verify_structure(**self.args)
            request_bytes, response_bytes = compact(self.args), compact(result)
        elapsed = perf_counter_ns() - start
        changed = (
            self.path.read_bytes() != self.data
            or self.path.stat().st_ino != before.st_ino
            or self.path.stat().st_mtime_ns != before.st_mtime_ns
        )
        correct = (
            result["verdict"] == "PASS"
            and result["checks"][1]["actual"] == CHECKS[1]["expected"]
        )
        if not correct or changed:
            raise AssertionError("literal oracle or source preservation failed")
        return {
            "task_ns": elapsed,
            "request_bytes": request_bytes,
            "response_bytes": response_bytes,
            "false_pass": 0,
            "source_changes": int(changed),
            "boundary": "adapter",
        }


# ASV requires the same parameter signature for setup/timing/teardown.
class VerifyStructure:
    """Small existing-env ASV task comparisons, no clean-commit build claim."""

    params: ClassVar = [
        [4096, 65536, 262144],
        ["B01", "B02", "B03"],
        ["baseline", "verify"],
    ]
    param_names: ClassVar = ["bytes", "workload", "method"]
    repeat = 3
    number = 1
    rounds = 1

    def setup(self, size: int, workload: str, method: str) -> None:  # ASV signature
        """Create a fresh exact fixture outside timed calls."""
        self.temporary = TemporaryDirectory()
        self.scenario = Scenario(Path(self.temporary.name), size)

    def time_task(self, size: int, workload: str, method: str) -> None:  # ASV signature
        """Include evaluator and version observations at adapter boundary."""
        self.scenario.run(workload, method)

    def teardown(self, size: int, workload: str, method: str) -> None:  # ASV signature
        """Remove only the suite-owned temporary fixture."""
        self.temporary.cleanup()
