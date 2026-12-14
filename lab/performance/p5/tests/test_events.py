import pytest

from lab.performance.p5.events import summarize, validate


def test_trace():
    events = [("a", "save", 1), ("a", "found", 11), ("a", "success", 31)]
    assert validate(events, "a", True, [1], [1]) == 30
    for bad in (
        events[:-1],
        events + events,
        events[::-1],
        [("b", "save", 0), *events[1:]],
    ):
        with pytest.raises(ValueError, match="invalid trace"):
            validate(bad, "a", True, [1], [1])
    with pytest.raises(ValueError, match="invalid trace"):
        validate(events, "a", False, [1], [1])
    with pytest.raises(ValueError, match="invalid trace"):
        validate(events, "a", True, [1, 2], [1, 2])


def test_failure_cost():
    assert summarize([100, None], 300)["capped_mean"] == 200
