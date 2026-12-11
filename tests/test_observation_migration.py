import pytest

from utility_mcp.observation.migration import legacy_uuid_v7

pytestmark = pytest.mark.unit


def test_legacy_uuid_golden_vector_is_stable_across_uuid_spellings() -> None:
    time = "2026-12-06T00:00:00.123456Z"
    expected = "01a248a6-7c7b-7a72-bb9c-2e1ac3e6ab6c"
    assert str(legacy_uuid_v7("00112233-4455-4677-8899-aabbccddeeff", time)) == expected
    assert str(legacy_uuid_v7("00112233445546778899AABBCCDDEEFF", time)) == expected


@pytest.mark.parametrize(
    ("legacy_id", "started_at"),
    [
        ("00112233-4455-7677-8899-aabbccddeeff", "2026-12-06T00:00:00Z"),
        ("00112233-4455-4677-8899-aabbccddeeff", "2026-12-06T00:00:00"),
        ("00112233-4455-4677-8899-aabbccddeeff", "1969-12-31T23:59:59Z"),
        ("{00112233-4455-4677-8899-aabbccddeeff}", "2026-12-06T00:00:00Z"),
    ],
)
def test_legacy_uuid_rejects_unspecified_encodings(
    legacy_id: str, started_at: str
) -> None:
    with pytest.raises(ValueError, match="legacy"):
        legacy_uuid_v7(legacy_id, started_at)
