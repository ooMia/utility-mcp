"""Return the Nth occurrence of a weekday in a calendar month."""

from calendar import monthrange
from datetime import date

from utility_mcp.registry import READ, Tool

WEEKDAYS = (
    "monday",
    "tuesday",
    "wednesday",
    "thursday",
    "friday",
    "saturday",
    "sunday",
)


DATE_KEY = "date"
TOOL_TID = "calendar.compute.nth_weekday_of_month"
TOOL_DESCRIPTION = "Find the Nth occurrence of a weekday in a month."
TOOL_LABELS = ("calendar", "date")
TOOL_INPUT_SCHEMA = {
    "type": "object",
    "properties": {
        "year": {"type": "integer", "minimum": 1, "maximum": 9999},
        "month": {"type": "integer", "minimum": 1, "maximum": 12},
        "ordinal": {"type": "integer", "minimum": 1, "maximum": 5},
        "weekday": {"type": "string", "enum": list(WEEKDAYS)},
    },
    "required": ["year", "month", "ordinal", "weekday"],
    "additionalProperties": False,
}
TOOL_EXAMPLE_ARGS = {"year": 2026, "month": 12, "ordinal": 2, "weekday": "wednesday"}


def nth_weekday_of_month(
    year: int,
    month: int,
    ordinal: int,
    weekday: str,
) -> dict[str, str | None]:
    """지정한 연월에서 특정 요일이 N번째로 등장하는 날짜를 계산한다.

    Args:
        year (int): 대상 연도 (1~9999).
        month (int): 대상 월 (1~12).
        ordinal (int): 해당 요일의 등장 순서 (1~5).
        weekday (str): 소문자 영문 요일 이름 (monday~sunday).

    Returns:
        dict[str, str | None]: date 키에 ISO 8601 날짜 문자열(YYYY-MM-DD)을
            담은 사전. 해당 월에 지정한 순서의 요일이 없으면 None을 담는다.

    Raises:
        ValueError: 월 또는 요일이 유효하지 않거나 계산한 날짜가 유효하지
            않은 경우.

    Note:
        입력 범위는 카탈로그의 JSON Schema 검증을 전제로 한다.
        달력의 주차가 아니라 해당 월에서 요일이 등장하는 순서를 계산한다.

    """
    # JSON Schema integers may arrive as integral JSON numbers such as 2.0.
    year, month, ordinal = int(year), int(month), int(ordinal)
    first_weekday, days = monthrange(year, month)
    day = 1 + (WEEKDAYS.index(weekday) - first_weekday) % 7 + 7 * (ordinal - 1)
    return {DATE_KEY: date(year, month, day).isoformat() if day <= days else None}


TOOL = Tool(
    tid=TOOL_TID,
    description=TOOL_DESCRIPTION,
    labels=TOOL_LABELS,
    input_schema=TOOL_INPUT_SCHEMA,
    example_args=TOOL_EXAMPLE_ARGS,
    run=nth_weekday_of_month,
    behavior=READ,
    aliases=("calendar.nth_weekday_of_month",),
)
