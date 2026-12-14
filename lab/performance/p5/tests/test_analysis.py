import pytest

from lab.performance.p5.analysis import compare, outage
from lab.performance.p5.runner import schedule


def test_scheduled_blocks():
    jobs = list(schedule())
    assert len(jobs) == len(set(jobs)) == 82
    orders = [
        tuple(
            m
            for c, m, p, label, _ in jobs
            if label == "pilot" and c == "schema-error" and p == i
        )
        for i in range(6)
    ]
    assert len(set(orders)) == 6


def test_pairs_not_independent_samples():
    assert compare({0: 100, 1: None, 2: 1}, {0: 20, 1: 5, 3: 3}) == dict(
        deltas=[80], median=80, discordant=1, missing=2
    )


def test_two_separate_interruptions():
    assert outage(
        [
            [100 * i, 0, 100 * i + 1, v]
            for i, v in enumerate([True, False, True, False, False, True])
        ]
    ) == [100, 200]


def test_reject_incomplete_batch():
    from lab.performance.p5.analysis import analyze

    with pytest.raises(ValueError, match="incomplete"):
        analyze([])


def test_source_and_harness(monkeypatch):
    from lab.performance.p5 import runner

    def output(command, *, text):
        assert text
        if command == ["git", "rev-parse", "HEAD"]:
            return "1" * 40
        assert command[:3] == ["git", "status", "--porcelain"]
        assert command[-5:] == [
            "src",
            "uv.lock",
            "pyproject.toml",
            "lab/hmr",
            "lab/performance/p5",
        ]
        return dirty

    dirty = ""
    monkeypatch.setattr(runner.subprocess, "check_output", output)
    assert runner.revisions() == ("1" * 40, "1" * 40)
    dirty = "?? src/untracked.py"
    import pytest

    with pytest.raises(ValueError, match="inputs differ"):
        runner.revisions()


def test_wrong_rejection_fails_preflight(tmp_path, monkeypatch):
    import asyncio
    from types import SimpleNamespace

    from lab.performance.p5 import runner

    def wrong(root):
        raise ImportError("unrelated")

    monkeypatch.setattr(runner, "Manager", wrong)
    wire = SimpleNamespace(
        root=tmp_path, row=dict(change="schema-error", mode="preflight-restart")
    )
    with pytest.raises(ImportError):
        asyncio.run(runner.apply(wire, True))


def test_failure_counts_but_missing_does_not(monkeypatch):
    from lab.performance.p5 import analysis

    jobs = [("add", "hmr", i, "pilot", True) for i in range(3)]
    monkeypatch.setattr(analysis, "schedule", lambda: jobs)
    rows = [
        dict(
            change=c,
            mode=m,
            pair=i,
            label=label,
            measure=b,
            id=str(i),
            ok=False,
            failure=f,
        )
        for (c, m, i, label, b), f in zip(
            jobs,
            ["TimeoutError()", "wrong output", "missing measurements"],
            strict=True,
        )
    ]
    report = analysis.analyze(rows)
    groups = report["groups"]
    assert isinstance(groups, dict)
    assert groups["add/hmr"]["n"] == 2
    assert set(report["failures"]) == {"0", "1"}
    assert report["unusable"] == ["2"]


def test_balanced_matrix_and_precision():
    from lab.performance.p5.matrix import blocks
    from lab.performance.p5.report import report

    rows = [
        dict(
            id=f"{change}-{pair}-{mode}",
            change=change,
            pair=pair,
            mode=mode,
            ok=True,
            save_to_success_ms=10 if mode == "hmr" else 1100,
            recovery_ms=12,
        )
        for change, pair, order in blocks()
        for mode in order
    ]
    assert len(rows) == 450
    summary = report(rows)
    assert summary["edit"]["comparison"]["median_saved_ms"] == 1090
    assert summary["logic"]["comparison"]["zero_event_upper95"] > 0.09
    assert summary["provider-error"]["hmr"]["median_ms"] == 12
    with pytest.raises(ValueError, match="incomplete"):
        report(rows[:-1])
