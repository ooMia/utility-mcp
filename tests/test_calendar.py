import pytest
from jsonschema.exceptions import ValidationError
from jsonschema.validators import Draft202012Validator

from utility_mcp.registry import Object
from utility_mcp.tools import CALENDAR_TOOL, TOOLS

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
    assert CALENDAR_TOOL.run(*args) == {DATE_KEY: expected}


def test_calendar_manifest_advertises_contract() -> None:
    """The bundled descriptor publishes the usable calendar contract and legacy name."""
    assert CALENDAR_TOOL in TOOLS
    manifest = CALENDAR_TOOL.manifest()
    assert "id" not in manifest
    assert manifest["tid"] == "calendar.compute.nth_weekday_of_month"
    assert manifest["aliases"] == ["calendar.nth_weekday_of_month"]
    assert manifest["example_args"] == EXAMPLE_ARGS
    schema = manifest["input_schema"]
    assert schema["type"] == "object"
    assert schema["required"] == ["year", "month", "ordinal", "weekday"]
    assert schema["additionalProperties"] is False
    assert schema["properties"]["ordinal"] == {
        "type": "integer",
        "minimum": 1,
        "maximum": 5,
    }


def test_calendar_advertised_example_is_valid() -> None:
    """The published example validates and computes its documented date."""
    Draft202012Validator(CALENDAR_TOOL.input_schema).validate(
        CALENDAR_TOOL.example_args
    )
    assert CALENDAR_TOOL.run(**CALENDAR_TOOL.example_args) == EXAMPLE_RESULT


def test_calendar_accepts_integral_json_numbers() -> None:
    """JSON integer-valued numbers remain usable by the calendar handler."""
    args = EXAMPLE_ARGS | {"ordinal": 2.0}
    Draft202012Validator(CALENDAR_TOOL.input_schema).validate(args)
    assert CALENDAR_TOOL.run(**args) == EXAMPLE_RESULT


@pytest.mark.parametrize(
    "overrides",
    [
        pytest.param({"ordinal": True}, id="boolean-not-integer"),
        pytest.param({"ordinal": 0}, id="ordinal-below-minimum"),
        pytest.param({"ordinal": 6}, id="ordinal-above-maximum"),
        pytest.param({"ordinal": 2.5}, id="fractional-number"),
        pytest.param({"ordinal": "2"}, id="numeric-string"),
        pytest.param({"year": 0}, id="year-below-minimum"),
        pytest.param({"year": 10000}, id="year-above-maximum"),
        pytest.param({"month": 0}, id="month-below-minimum"),
        pytest.param({"month": 13}, id="month-above-maximum"),
        pytest.param({"weekday": "x"}, id="invalid-weekday"),
        pytest.param({"extra": "x"}, id="unexpected-property"),
    ],
)
def test_calendar_schema_rejects_invalid_args(overrides: Object) -> None:
    """The bundled calendar schema must reject inputs outside its contract."""
    with pytest.raises(ValidationError):
        Draft202012Validator(CALENDAR_TOOL.input_schema).validate(
            EXAMPLE_ARGS | overrides
        )


@pytest.mark.parametrize("missing", list(EXAMPLE_ARGS))
def test_calendar_schema_requires_each_argument(missing: str) -> None:
    """Every field of the bundled calendar example must be required."""
    args = {name: value for name, value in EXAMPLE_ARGS.items() if name != missing}
    with pytest.raises(ValidationError):
        Draft202012Validator(CALENDAR_TOOL.input_schema).validate(args)
