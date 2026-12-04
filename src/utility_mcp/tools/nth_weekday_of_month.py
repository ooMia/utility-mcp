"""Return the Nth occurrence of a weekday in a calendar month."""

from calendar import monthrange
from datetime import date

from utility_mcp.registry import Utility

WEEKDAYS = (
    "monday",
    "tuesday",
    "wednesday",
    "thursday",
    "friday",
    "saturday",
    "sunday",
)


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
    return {"date": date(year, month, day).isoformat() if day <= days else None}


UTILITY = Utility(
    tid="calendar.nth_weekday_of_month",
    description="Find the Nth occurrence of a weekday in a month.",
    labels=("calendar", "date"),
    input_schema={
        "type": "object",
        "properties": {
            "year": {"type": "integer", "minimum": 1, "maximum": 9999},
            "month": {"type": "integer", "minimum": 1, "maximum": 12},
            "ordinal": {"type": "integer", "minimum": 1, "maximum": 5},
            "weekday": {"type": "string", "enum": list(WEEKDAYS)},
        },
        "required": ["year", "month", "ordinal", "weekday"],
        "additionalProperties": False,
    },
    example_args={"year": 2026, "month": 12, "ordinal": 2, "weekday": "wednesday"},
    run=nth_weekday_of_month,
)
