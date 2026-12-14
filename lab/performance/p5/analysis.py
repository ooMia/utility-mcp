"""Validate a complete P5 batch, then print descriptive statistics in ms."""

import json
import sys
from collections import defaultdict
from itertools import groupby
from pathlib import Path
from statistics import median

from .events import summarize
from .runner import schedule


def compare(left, right):
    common = sorted(left.keys() & right.keys())
    deltas = [left[i] - right[i] for i in common if None not in (left[i], right[i])]
    return dict(
        deltas=deltas,
        median=median(deltas) if deltas else None,
        discordant=sum((left[i] is None) != (right[i] is None) for i in common),
        missing=len(left.keys() ^ right.keys()),
    )


def outage(probes):
    """Scheduled failed slots, not exact outage durations."""
    return [
        100 * len(list(g))
        for ok, g in groupby(sorted(probes), key=lambda p: p[3])
        if not ok
    ]


def analyze(rows):
    jobs = [(r["change"], r["mode"], r["pair"], r["label"], r["measure"]) for r in rows]
    if jobs != list(schedule()) or len({r["id"] for r in rows}) != len(jobs):
        raise ValueError("incomplete or duplicated schedule")
    groups = defaultdict(dict)
    probes = {}
    missing = []
    failures = {}
    for r in rows:
        c, m, label = r["change"], r["mode"], r["label"]
        key = c + "/" + m if label in ("pilot", "probe") else label
        if not r["ok"]:
            if (
                r.get("measurement_missing")
                or r.get("failure") == "missing measurements"
            ) and not r.get("forced_stop"):
                missing.append(r["id"])
                continue
            failures[r["id"]] = r.get("failure", "forced stop")
            if label == "probe":
                continue
        if label == "probe":
            probes[key] = dict(
                misses=r["misses"],
                slots=len(r["probes"]),
                outage_slots_ms=outage(r["probes"]),
                max_lag_ms=max((p[1] for p in r["probes"]), default=None),
            )
        else:
            groups[key][r["pair"]] = r
    result = {}
    pairs = {}
    values = {}
    for key, group in groups.items():
        values[key] = {
            i: r["save_to_success_ms"] if r["ok"] else None for i, r in group.items()
        }
        result[key] = summarize(list(values[key].values()), 30000)
        for field in (
            "recovery_ms",
            "change_to_success_ms",
            "discovery_ms",
            "reject_ms",
            "repair_at_ms",
        ):
            data = [r[field] for r in group.values() if r["ok"] and field in r]
            if data:
                result[key][field] = median(data)
    for key in values:
        if key.endswith("/hmr"):
            base = key.split("/")[0]
            for mode in ("restart", "preflight-restart"):
                other = base + "/" + mode
                if other in values:
                    pairs[other + " minus hmr"] = compare(values[other], values[key])
    if "aa1" in values and "aa2" in values:
        pairs["aa"] = compare(values["aa1"], values["aa2"])
    return dict(
        groups=result, pairs=pairs, probes=probes, failures=failures, unusable=missing
    )


if __name__ == "__main__":
    records = [
        json.loads(line)["result"]
        for line in Path("lab/performance/runs/p5-pilot.jsonl").read_text().splitlines()
    ]
    batch = sys.argv[1] if len(sys.argv) > 1 else records[-1]["batch"]
    print(json.dumps(analyze([r for r in records if r["batch"] == batch]), indent=2))
