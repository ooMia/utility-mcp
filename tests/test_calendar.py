import pytest

from utility_mcp.tools.nth_weekday_of_month import nth_weekday_of_month

pytestmark = pytest.mark.unit


@pytest.mark.parametrize(
    ("args", "expected"),
    [
        ((2026, 12, 2, "wednesday"), "2026-12-09"),
        ((2024, 2, 5, "thursday"), "2024-02-29"),
        ((2026, 2, 5, "wednesday"), None),
        ((9999, 12, 5, "friday"), "9999-12-31"),
    ],
)
def test_nth_weekday(args: tuple[int, int, int, str], expected: str | None) -> None:
    assert nth_weekday_of_month(*args) == {"date": expected}
