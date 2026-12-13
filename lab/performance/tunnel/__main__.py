"""Opt-in serial benchmark. Each complete block is committed atomically."""

import argparse
import asyncio
import hashlib
import json
import os
import random
import shutil
import subprocess
import sys
import time
from importlib.metadata import version
from pathlib import Path

from lab.performance.p5 import runner as p5

from . import source
from .scenarios import CHANGES, MODES, trial
from .transport import check

ROOT = Path("lab/performance/runs/tunnel")
DIRECT = {"R0": "restart", "R1": "preflight-restart", "H0": "hmr"}


def manifest(args):
    binary = Path(shutil.which("tunnel-client"))

    def digest(path):
        return hashlib.sha256(path.read_bytes()).hexdigest()

    return dict(
        binary=digest(binary),
        version=subprocess.check_output([str(binary), "--version"], text=True).strip(),  # noqa: S603 - installed CLI
        python=sys.version,
        packages={p: version(p) for p in ("mcp", "httpx2", "fastmcp")},
        lock=digest(Path("uv.lock")),
        files={
            str(p): digest(p)
            for folder in (
                "lab/hmr",
                "lab/performance/tunnel",
                "lab/performance/p5",
                "src/utility_mcp",
            )
            for p in Path(folder).rglob("*.py")
            if "tests" not in p.parts
            and (
                p.name not in {"stress.py", "report.py"}
                or args.phase in ("fault", "load", "confirm")
            )
        },
        seed=513,
        run=vars(args),
    )


def write(path, data):
    tmp = path.with_suffix(".part")
    with tmp.open("w") as f:
        json.dump(data, f)
        f.flush()
        os.fsync(f.fileno())
    tmp.replace(path)


def schedule(name, count, modes):
    rng = random.Random(513)  # noqa: S311 - reproducible order
    changes = list(source.CHANGES if name == "provider" else CHANGES)
    if name == "smoke":
        yield [("L2", "H0", "add")]
        return
    if name == "capability":
        for k in ("add", "schema-error", "provider-error"):
            yield [("L2", m, k) for m in modes]
        return
    for i in range(count):
        rng.shuffle(changes)
        jobs = []
        for k in changes:
            layers = [("L2", modes)]
            if name == "feedback":
                layers.append(("L1", tuple(DIRECT)))
            rng.shuffle(layers)
            for layer, arms in layers:
                order = list(arms)
                random.Random(513 + i // len(order) + sum(map(ord, k))).shuffle(order)  # noqa: S311
                pos = i % len(order)
                jobs.extend((layer, m, k) for m in order[pos:] + order[:pos])
        yield jobs


async def execute(job, name):
    layer, m, k = job
    if layer == "L1":
        r = await p5.trial(k, DIRECT[m])
        if r["ok"]:
            r["ms"] = r.get("recovery_ms", r["save_to_success_ms"])
    else:
        r = await trial(
            m,
            k,
            measure=name != "smoke",
            guard=name == "capability" and m in ("R2", "R3") and k == "add",
            provider=name == "provider",
        )
    return dict(r, layer=layer, arm=m)


async def main():
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "phase",
        choices=[
            "smoke",
            "capability",
            "feedback",
            "load",
            "fault",
            "provider",
            "confirm",
            "report",
        ],
    )
    parser.add_argument("--run-id", required=True)
    parser.add_argument("--without-child", action="store_true")
    args = parser.parse_args()
    check(args.run_id.replace("-", "").isalnum(), "bad id")
    folder = ROOT / args.run_id
    name = args.phase
    if name == "report":
        from .report import report

        print(json.dumps(report(folder), indent=2))
        return
    directory = folder / name
    directory.mkdir(parents=True, exist_ok=True)
    info = manifest(args)
    path = directory / "manifest.json"
    if path.exists():
        check(json.loads(path.read_text()) == info, "different environment")
    else:
        write(path, info)
    if name in ("load", "fault"):
        from .stress import stress

        await stress(directory, name, args.without_child)
        return
    modes = MODES if not args.without_child else ("R0", "R1", "H0")
    if name == "confirm":
        check(not args.without_child, "R3 required")
        from .report import qualify

        qualify(folder)
        modes = ("R3", "H0")
    for index, jobs in enumerate(
        schedule(name, 300 if name == "confirm" else 30, modes)
    ):
        target = directory / f"block-{index:03}.json"
        if target.exists():
            continue
        results = []
        for n, job in enumerate(jobs):
            part = directory / f"trial-{index:03}-{n:02}.json"
            if part.exists():
                record = json.loads(part.read_text())
            else:
                start = time.time()
                record = await execute(job, name)
                record.update(start=start, end=time.time(), block=index)
                write(part, record)
            results.append(record)
            print(
                name, index, n, job, record["ok"], record.get("failure", ""), flush=True
            )
        write(target, results)
        if name in ("smoke", "capability") and any(
            not r["ok"] or r.get("measurement_missing") for r in results
        ):
            raise RuntimeError("capability failed")
        if sum(not r["ok"] for r in results) > 2:
            raise RuntimeError("repeated failures")


if __name__ == "__main__":
    asyncio.run(main())
