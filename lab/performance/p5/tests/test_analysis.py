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
