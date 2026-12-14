"""Paired development feedback trials with isolated stdio children."""

import asyncio
import itertools
import json
import random
import sys
from hashlib import sha256
from pathlib import Path

from .runner import revisions, trial

MODES = ("restart", "preflight-restart", "hmr")
CHANGES = ("add", "edit", "logic", "schema-error", "provider-error")


def blocks():
    rng = random.Random(513)  # noqa: S311 - reproducible order
    jobs = []
    for change in CHANGES:
        orders = list(itertools.permutations(MODES)) * 5
        rng.shuffle(orders)
        jobs.extend((change, i, order) for i, order in enumerate(orders))
    rng.shuffle(jobs)
    return jobs


async def run(path):
    queue = asyncio.Queue()
    for job in blocks():
        queue.put_nowait(job)
    with path.open("x") as out:
        print(
            json.dumps(
                dict(
                    revisions=revisions(),
                    python=sys.version,
                    workers=6,
                    hashes={
                        str(p): sha256(p.read_bytes()).hexdigest()
                        for d in ("lab/hmr", "lab/performance/p5")
                        for p in Path(d).rglob("*.py")
                    },
                )
            ),
            file=out,
            flush=True,
        )

        async def worker():
            while not queue.empty():
                change, pair, order = queue.get_nowait()
                for mode in order:
                    row = await trial(change, mode)
                    print(json.dumps(dict(pair=pair, **row)), file=out, flush=True)

        await asyncio.gather(*(worker() for _ in range(6)))


if __name__ == "__main__":
    asyncio.run(run(Path(sys.argv[1])))
