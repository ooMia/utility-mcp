"""Pure payload measurement rules; persistence belongs to integration boundaries."""

import pytest

from utility_mcp.measurement import payload_size

pytestmark = pytest.mark.unit


def test_payload_size_counts_compact_utf8_bytes() -> None:
    """Size counts compact UTF-8 bytes instead of characters or ASCII escapes."""
    expected_bytes = 14
    assert payload_size({"text": "한"}) == expected_bytes
