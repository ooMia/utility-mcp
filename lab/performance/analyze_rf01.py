# ruff: noqa: INP001, ANN201, ANN001, D103, S101, S311, T201, PLR2004, C901, PLR0915, PT018, ANN202
"""Analyze frozen RF01 raw results without changing the preregistered gates."""

import gzip
import hashlib
import itertools
import json
import math
import random
import statistics
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
E = ROOT / "lab/performance/rf01/evidence"
SEED = 6101


def q(values, fraction):
    return sorted(values)[max(0, __import__("math").ceil(len(values) * fraction) - 1)]


def interval(values):
    rng = random.Random(SEED)
    samples = [
        statistics.median(rng.choices(values, k=len(values))) for _ in range(10000)
    ]
    return [q(samples, 0.025), q(samples, 0.975)]


def paired(base, candidate, field):
    b = {r["trial"]: r[field] for r in base}
    c = {r["trial"]: r[field] for r in candidate}
    assert set(b) == set(c) == set(range(5))
    ratios = [c[i] / b[i] for i in range(5)]
    return {
        "paired_ratios": ratios,
        "median_ratio": statistics.median(ratios),
        "bootstrap_95": interval(ratios),
        "base_median": statistics.median(b.values()),
        "candidate_median": statistics.median(c.values()),
    }


def peak(intervals):
    active = 0
    maximum = 0
    for _, change in sorted(
        [(a, 1) for a, b in intervals] + [(b, -1) for a, b in intervals]
    ):
        active += change
        maximum = max(maximum, active)
    assert active == 0
    return maximum


def main():
    paths = sorted((E / "corrected" / "matrix").glob("*.json.gz"))
    assert len(paths) == 75, len(paths)
    assert not list((E / "corrected" / "matrix").glob("*-failure.json"))
    groups = defaultdict(list)
    total_calls = 0
    measured = 0
    expected_events = 0
    diagnostics = []
    source_files = {}
    for path in paths:
        result = json.loads(gzip.decompress(path.read_bytes()))
        source_files[str(path.relative_to(E))] = hashlib.sha256(
            path.read_bytes()
        ).hexdigest()
        calls = result["rpc_calls"]
        total_calls += calls
        assert calls == sum(c["count"] + c["warmup"] for c in result["cells"])
        assert result["db_counts"] == [calls + 128, calls + 128]
        telemetry = result["telemetry"]
        events = telemetry["events"]
        assert telemetry["normal_return"]
        assert len(events) == calls
        assert len({r["id"] for r in events}) == calls
        assert telemetry["peak_worker"] <= result["cap"]
        for domain, prefix in (
            ("symbols", "fs.read.symbols"),
            ("symbols-write", "fs.write.symbols"),
            ("measurement", "measurement"),
            ("native", "fs.read.native"),
        ):
            selected = [
                (r["handler_start_ns"], r["handler_end_ns"])
                for r in events
                if r["tid"].startswith(prefix)
            ]
            assert peak(selected) <= 1, (path, domain)
        # Read/write symbols share one domain, irrespective of effect.
        symbols = [
            (r["handler_start_ns"], r["handler_end_ns"])
            for r in events
            if ".symbols." in r["tid"]
        ]
        assert peak(symbols) <= 1
        for cell in result["cells"]:
            assert (
                cell["count"]
                == len(cell["latency_ns"])
                == len(cell["response_bytes"])
                == 256
            )
            assert cell["warmup"] == 16 and cell["errors"] == cell["cancelled"] == 0
            for fraction, field in (
                (0.5, "p50_ns"),
                (0.95, "p95_ns"),
                (0.99, "p99_ns"),
            ):
                assert cell[field] == q(cell["latency_ns"], fraction)
            assert math.isclose(
                cell["throughput"],
                cell["count"] / (cell["wall_ns"] / 1e9),
                rel_tol=1e-12,
            )
            selected = [
                r
                for r in events
                if cell["start_ns"] <= r["queued_ns"]
                and r["finished_ns"] <= cell["end_ns"]
            ]
            assert len(selected) == 256, (
                path,
                cell["workload"],
                cell["concurrency"],
                len(selected),
            )
            for r in selected:
                assert (
                    r["queued_ns"]
                    <= r["admitted_ns"]
                    <= r["handler_start_ns"]
                    <= r["handler_end_ns"]
                    <= r["finished_ns"]
                )
            cell["session_rss_peak_kib"] = telemetry["rss_peak_kib"]
            cell["queue_admission_p95_ns"] = q(
                [r["admitted_ns"] - r["queued_ns"] for r in selected], 0.95
            )
            cell["handler_p95_ns"] = q(
                [r["handler_end_ns"] - r["handler_start_ns"] for r in selected], 0.95
            )
            cell["serialization_p95_ns"] = q(
                [r["serialization_ns"] for r in selected], 0.95
            )
            cell["handler_cpu_total_ns"] = sum(r["handler_cpu_ns"] for r in selected)
            cell["response_bytes_total"] = sum(cell["response_bytes"])
            samples = cell["cpu_samples"]
            cpu_rates = [
                (b[1] - a[1]) / ((b[0] - a[0]) / 1e9)
                for a, b in itertools.pairwise(samples)
                if b[0] > a[0]
            ]
            cell["sampled_cpu_peak_cores"] = max(cpu_rates, default=None)
            summary = {
                k: v
                for k, v in cell.items()
                if k not in ("latency_ns", "response_bytes", "cpu_samples")
            }
            key = (cell["mode"], cell["cap"], cell["concurrency"], cell["workload"])
            groups[key].append(summary)
            measured += 256
        diagnostics.append({k: v for k, v in telemetry.items() if k != "events"})
        expected_events += calls
    assert len(groups) == 132, len(groups)
    assert all(len(v) == 5 for v in groups.values())
    comparisons = []
    for (mode, cap, width, workload), candidate in sorted(groups.items()):
        if mode == "B0":
            continue
        baseline = groups[("B0", cap, width, workload)]
        comparisons.append(
            {
                "mode": mode,
                "cap": cap,
                "concurrency": width,
                "workload": workload,
                **{
                    field: paired(baseline, candidate, field)
                    for field in (
                        "throughput",
                        "p50_ns",
                        "p95_ns",
                        "p99_ns",
                        "sampled_rss_peak_kib",
                        "session_rss_peak_kib",
                    )
                },
            }
        )

    def comparison(mode, workload, width=4):
        return next(
            c
            for c in comparisons
            if c["mode"] == mode
            and c["cap"] == 2
            and c["workload"] == workload
            and c["concurrency"] == width
        )

    decisions = {}
    for mode in ("B1", "B2"):
        primary = comparison(mode, "mixed")
        serial = comparison(mode, "calendar", 1)
        dense = comparison(mode, "native-dense")
        gain = (
            primary["throughput"]["bootstrap_95"][0] >= 1.15
            or primary["p95_ns"]["bootstrap_95"][1] <= 0.85
        )
        budgets = (
            serial["p95_ns"]["bootstrap_95"][1] <= 1.05
            and dense["throughput"]["bootstrap_95"][0] >= 0.95
            and primary["session_rss_peak_kib"]["bootstrap_95"][1] <= 1.20
        )
        no_effect = (
            primary["throughput"]["bootstrap_95"][1] < 1.15
            and primary["p95_ns"]["bootstrap_95"][0] > 0.85
        )
        regression = (
            serial["p95_ns"]["bootstrap_95"][0] > 1.05
            or dense["throughput"]["bootstrap_95"][1] < 0.95
            or primary["session_rss_peak_kib"]["bootstrap_95"][0] > 1.20
        )
        decisions[mode] = {
            "primary": primary,
            "serial": serial,
            "dense": dense,
            "gain_supported": gain,
            "all_budget_intervals_pass": budgets,
            "practical_ruling": "SUPPORTED"
            if gain and budgets
            else "REFUTED"
            if no_effect or regression
            else "INSUFFICIENT",
        }
    output = {
        "budget_scope": "mixed cap2 width4; Calendar serial cap2 width1; Native dense cap2 width4; full-session peak RSS for primary",
        "sessions": len(paths),
        "cells": len(groups) * 5,
        "trials_per_cell": 5,
        "calls_per_trial_cell": 256,
        "measured_calls": measured,
        "rpc_calls_including_warmup": total_calls,
        "seed_observations": 128 * len(paths),
        "completed_observations": total_calls + 128 * len(paths),
        "normal_workload_observation_loss": 0,
        "correctness_violations_in_measured_cells": 0,
        "seed": SEED,
        "bootstrap_resamples": 10000,
        "decisions": decisions,
        "comparisons": comparisons,
        "cell_summaries": [r for rows in groups.values() for r in rows],
        "session_diagnostics": diagnostics,
        "raw_file_sha256": source_files,
        "scope": "Measured cells and named tests only; excludes unverified Trail/native writes/process-wide cancellation.",
    }
    (E / "analysis.json").write_text(json.dumps(output, indent=2) + "\n")
    print(
        json.dumps(
            {
                k: v
                for k, v in output.items()
                if k
                not in (
                    "comparisons",
                    "cell_summaries",
                    "session_diagnostics",
                    "raw_file_sha256",
                    "decisions",
                )
            },
            indent=2,
        )
    )
    for mode, d in decisions.items():
        print(
            mode,
            d["practical_ruling"],
            "throughput",
            d["primary"]["throughput"],
            "p95",
            d["primary"]["p95_ns"],
            "serial",
            d["serial"]["p95_ns"],
            "dense",
            d["dense"]["throughput"],
            "RSS",
            d["primary"]["session_rss_peak_kib"],
        )


if __name__ == "__main__":
    main()
