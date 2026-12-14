"""Summarize complete paired batches. Refuse incomplete or reordered blocks."""

import json
import sys
from pathlib import Path
from statistics import median

from .matrix import CHANGES, MODES, blocks


def report(rows):
    orders = {}
    if len(set(r["id"] for r in rows)) != len(rows):
        raise ValueError("duplicate trial")
    data = {}
    for r in rows:
        key = (r["change"], r["pair"])
        orders.setdefault(key, []).append(r["mode"])
        data[(*key, r["mode"])] = r
    if orders != {(c, i): list(order) for c, i, order in blocks()}:
        raise ValueError("invalid block order or incomplete batch")
    result = {}
    for change in CHANGES:
        field = "recovery_ms" if change.endswith("error") else "save_to_success_ms"
        groups = {}
        values = {}
        for mode in MODES:
            series = [data[change, i, mode] for i in range(30)]
            good = {i: r[field] for i, r in enumerate(series) if r["ok"]}
            missing = sum(
                bool(r.get("measurement_missing")) and not r.get("forced_stop", False)
                for r in series
            )
            values[mode] = good
            groups[mode] = dict(
                median_ms=median(good.values()) if good else None,
                failures=len(series) - len(good) - missing,
                missing=missing,
            )
        base = values["preflight-restart"]
        live = values["hmr"]
        paired = base.keys() & live.keys()
        groups["comparison"] = dict(
            pairs=len(paired),
            median_saved_ms=median(base[i] - live[i] for i in paired)
            if paired
            else None,
            median_saved_fraction=median(1 - live[i] / base[i] for i in paired)
            if paired
            else None,
            # Exact one-sided upper bound for zero HMR-only failures.
            zero_event_upper95=1 - 0.05 ** (1 / len(paired))
            if len(paired) == 30
            else None,
        )
        result[change] = groups
    return result


if __name__ == "__main__":
    with Path(sys.argv[1]).open() as stream:
        meta = json.loads(next(stream))
        print(json.dumps(report([json.loads(line) for line in stream]), indent=2))
