import pytest

from utility_mcp import tools
from utility_mcp.registry import Catalog
from utility_mcp.tools.nth_weekday_of_month import nth_weekday_of_month

pytestmark = pytest.mark.unit

DATE_KEY = "date"
TID = "calendar.nth_weekday_of_month"

CALENDAR_ARGNAMES = ("args", "expected")
CALENDAR_CASES = [
    ((2026, 12, 2, "wednesday"), "2026-12-09"),
    ((2024, 2, 5, "thursday"), "2024-02-29"),
    ((2026, 2, 5, "wednesday"), None),
    ((9999, 12, 5, "friday"), "9999-12-31"),
]
EXAMPLE_ARGS = {"year": 2026, "month": 12, "ordinal": 2, "weekday": "wednesday"}
EXAMPLE_RESULT = {"date": "2026-12-09"}


@pytest.mark.parametrize(CALENDAR_ARGNAMES, CALENDAR_CASES)
def test_nth_weekday(args: tuple[int, int, int, str], expected: str | None) -> None:
    assert nth_weekday_of_month(*args) == {DATE_KEY: expected}


def test_bundled_calendar_registration() -> None:
    catalog = Catalog(None, tools.TOOLS)
    assert (
        catalog.execute(
            TID,
            EXAMPLE_ARGS,
        )
        == EXAMPLE_RESULT
    )
