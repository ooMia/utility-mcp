"""Validate evidence and report paired estimates, with no extrapolation to hosted MCP."""

import json
import random
from collections import defaultdict
from statistics import correlation, median

from .__main__ import MODES, schedule, write
from .stress import jobs
from .transport import check


def usable(r):
    return r["ok"] and not r.get("measurement_missing") and not r.get("forced_stop")


def estimates(pairs, span):
    clean = [(a["ms"], b["ms"]) for a, b in pairs if usable(a) and usable(b)]
    out = {
        "pairs": len(clean),
        "hmr_only_failures": sum(usable(a) and not b["ok"] for a, b in pairs),
    }
    if not clean:
        return out
    raw = [(a - b, 1 - b / a) for a, b in clean]
    out.update(saved_ms=median(d for d, _ in raw), fraction=median(f for _, f in raw))
    if len(clean) != len(pairs) or len(clean) < 30:
        return out
    rng = random.Random(513)  # noqa: S311 - fixed bootstrap
    groups = [raw[i : i + span] for i in range(0, len(raw), span)]
    draws = []
    for _ in range(2000):
        selected = [
            item for group in rng.choices(groups, k=len(groups)) for item in group
        ]
        draws.append(tuple(map(median, zip(*selected, strict=True))))
    out["ci95"] = [[sorted(v)[49], sorted(v)[1950]] for v in zip(*draws, strict=True)]
    return out


def summarize(folder, name, span=1):
    directory = folder / name
    manifest = json.loads((directory / "manifest.json").read_text())
    subset = manifest["run"]["without_child"]
    modes = (
        ("R3", "H0") if name == "confirm" else (("R0", "R1", "H0") if subset else MODES)
    )
    grouped = defaultdict(list)
    ids = set()
    total = 0
    count = 300 if name == "confirm" else 30
    for index, expected in enumerate(schedule(name, count, modes)):
        total += 1
        path = directory / f"block-{index:03}.json"
        if not path.exists():
            continue
        block = json.loads(path.read_text())
        for r, job in zip(block, expected, strict=True):
            check(
                (r["layer"], r["arm"], r["change"]) == job
                and r["block"] == index
                and r["id"] not in ids,
                "schedule mismatch",
            )
            ids.add(r["id"])
            grouped[job].append(r)
    cells = {}
    paired = {}
    lags = []
    for (layer, m, k), rows in grouped.items():
        valid = [r["ms"] for r in rows if usable(r)]
        cells[f"{layer}/{m}/{k}"] = dict(
            n=len(rows),
            success=len(valid),
            missing=sum(bool(r.get("measurement_missing")) for r in rows),
            median_ms=median(valid) if valid else None,
        )
        if layer == "L2":
            timings = defaultdict(list)
            for r in rows:
                if not usable(r) or not r.get("times"):
                    continue
                t = r["times"][-1]
                if "validation" in t:
                    timings["validation"].append((t["validation"] - t["save"]) / 1e6)
                t2 = t.get("activated")
                if t2 is None:
                    starts = [
                        e[3]
                        for e in r["events"]
                        if e[0] == "spawn" and t["save"] <= e[3] <= t["protocol"]
                    ]
                    if starts:
                        t2 = starts[-1]
                if t2 is not None:
                    timings["activation"].append(
                        (t2 - t.get("validation", t["save"])) / 1e6
                    )
                    if m != "H0":
                        timings["protocol_recovery"].append((t["protocol"] - t2) / 1e6)
                timings["discovery"].append((t["found"] - t["protocol"]) / 1e6)
                timings["invoke"].append((t["end"] - t["invoke"]) / 1e6)
            cells[f"{layer}/{m}/{k}"]["stages_ms"] = {
                key: median(values) for key, values in timings.items()
            }
        if m == "H0" and name not in ("smoke", "capability"):
            baseline = "R3" if layer == "L2" and not subset else "R1"
            pairs = list(zip(grouped[layer, baseline, k], rows, strict=True))
            paired[f"{layer}/{baseline}-H0/{k}"] = estimates(pairs, span)
            deltas = [a["ms"] - b["ms"] for a, b in pairs if usable(a) and usable(b)]
            if (
                layer == "L2"
                and len(deltas) >= 30
                and len(set(deltas[:-1])) > 1
                and len(set(deltas[1:])) > 1
            ):
                lags.append(correlation(deltas[:-1], deltas[1:]))
    return dict(
        cells=cells,
        paired=paired,
        trials=len(ids),
        complete=len(list(directory.glob("block-*.json"))) == total
        and all(
            len(g) == (1 if name == "capability" else total) for g in grouped.values()
        )
        and bool(ids),
        max_lag1=max(lags, default=0),
        clean=all(usable(r) for g in grouped.values() for r in g),
    )


def stress_summary(folder, name):
    directory = folder / name
    args = json.loads((directory / "manifest.json").read_text())["run"]
    cases = []
    expected = list(jobs(name, args["without_child"]))
    for i, job in enumerate(expected):
        path = directory / f"case-{i:03}.json"
        if not path.exists():
            continue
        r = json.loads(path.read_text())
        check(tuple(r["job"]) == job, "case mismatch")
        stats = r.get("stats", [])
        item = {
            k: r[k]
            for k in (
                "job",
                "ok",
                "measurement_missing",
                "rps",
                "p50",
                "p95",
                "p99",
                "errors",
                "unreceived_observations",
            )
            if k in r
        }
        if stats:
            item.update(
                peak_rss=max(sum(p["rss"] for p in s["processes"]) for s in stats),
                cpu_s=sum(p["cpu"] for p in stats[-1]["processes"])
                - sum(p["cpu"] for p in stats[0]["processes"]),
            )
        if "probes" in r:
            item["missed_slots"] = sum(not p[-1] for p in r["probes"])
        if "outcomes" in r:
            item["timeouts_or_errors"] = sum(v != "ok" for _, v in r["outcomes"])
        if job[3] == "repeat":
            item["process_delta"] = [
                {k: after[k] - before[k] for k in ("rss", "fds", "cpu")}
                for before, after in zip(r["samples"][0], r["samples"][-1], strict=True)
            ]
        if job[4]:
            successes = len(r["samples"])
            item.update(
                max_ms=max(r["samples"]),
                successes=successes,
                success_rate=successes / (successes + sum(r["errors"].values())),
            )
        cases.append(item)
    return dict(complete=len(cases) == len(expected), cases=cases)


def qualify(folder):
    for name in ("capability", "feedback", "provider"):
        evidence = summarize(folder, name)
        check(
            evidence["complete"] and evidence["clean"],
            "review failed or missing evidence: " + name,
        )
    for name in ("load", "fault"):
        evidence = stress_summary(folder, name)
        check(
            evidence["complete"] and all(c["ok"] for c in evidence["cases"]),
            "incomplete " + name,
        )
    pilot = summarize(folder, "feedback")
    span = 2 if pilot["max_lag1"] > 0.3 else 1
    write(
        folder / "confirm" / "design.json",
        dict(
            cluster_span=span,
            pilot_max_lag1=pilot["max_lag1"],
            minimum_blocks=299 * span,
            scheduled=300,
        ),
    )


def report(folder):
    result = {}
    for name in (
        "smoke",
        "capability",
        "feedback",
        "provider",
        "fault",
        "load",
        "confirm",
    ):
        if not (folder / name / "manifest.json").exists():
            continue
        if name in ("load", "fault"):
            result[name] = stress_summary(folder, name)
        elif name == "confirm":
            design = folder / name / "design.json"
            if not design.exists():
                continue
            span = json.loads(design.read_text())["cluster_span"]
            summary = summarize(folder, name, span)
            clusters = 300 // span
            if summary["complete"] and summary["clean"]:
                summary["conditional_upper95"] = 1 - 0.05 ** (1 / clusters)
                summary["conditional_thresholds_met"] = (
                    clusters >= 299
                    and summary["max_lag1"] <= 0.3
                    and all(
                        p["saved_ms"] >= 500 and p["fraction"] >= 0.30
                        for p in summary["paired"].values()
                    )
                )
            result[name] = summary
        else:
            result[name] = summarize(folder, name)
    write(folder / "summary.json", result)
    render(folder, result)
    return result


def render(folder, result):
    lines = [
        "# P5 터널 측정",
        "",
        "완료 블록만 집계한다. 오류 작업의 지연은 수정본 저장부터 측정한다.",
    ]
    for name, summary in result.items():
        lines.extend(
            ["", f"## {name} · " + ("완료" if summary["complete"] else "진행 중"), ""]
        )
        if "cells" in summary:
            lines += [
                "| 작업 | 성공 / 시도 | 관측 결측 | 중앙값 ms |",
                "|---|---:|---:|---:|",
            ]
            for key, c in sorted(summary["cells"].items()):
                lines.append(
                    f"| {key} | {c['success']} / {c['n']} | {c['missing']} | {round(c['median_ms'], 2) if c['median_ms'] is not None else '—'} |"
                )
            for key, p in summary["paired"].items():
                if p["pairs"]:
                    lines.append(
                        f"\n{key} · {p['pairs']}쌍 · 절감 중앙값 {p['saved_ms']:.2f} ms ({p['fraction']:.1%})"
                    )
        elif name == "load":
            lines += [
                "| 조건 | req/s | p50 ms | p95 ms | p99 ms | 성공률 |",
                "|---|---:|---:|---:|---:|---:|",
            ]
            for c in summary["cases"]:
                lines.append(
                    f"| {c['job']} | {c['rps']:.1f} | {c['p50']} | {c['p95']} | {c.get('p99', '—')} | {c['success_rate']:.2%} |"
                )
        else:
            lines.extend(f"- {case}" for case in summary["cases"])
    confirmation = result.get("confirm", {})
    lines += ["", "## 검토 결론", ""]
    if "conditional_upper95" in confirmation:
        lines.append(
            f"독립 블록을 가정한 HMR 단독 실패 확률의 단측 95% 상한은 {confirmation['conditional_upper95']:.3%}다."
        )
    eligible = (
        confirmation.get("conditional_thresholds_met")
        and all(section["complete"] for section in result.values())
        and all(
            not c.get("measurement_missing") and not c.get("errors")
            for n in ("fault", "load")
            for c in result[n]["cases"]
        )
    )
    lines.append(
        "개발용 HMR 후보로 검토한다. 장시간 자원 추세와 블록 독립성 검토가 남아 있다."
        if eligible
        else "채택 보류. 완료 여부, 실패 및 결측, 군집 효과와 성능 기준을 확인한다."
    )
    lines.append("로컬 Control Plane 결과이며 운영 전환과 Hosted E2E는 별도 결정한다.")
    (folder / "report.md").write_text("\n".join(lines) + "\n")
