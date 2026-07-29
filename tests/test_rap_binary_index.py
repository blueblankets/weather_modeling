from __future__ import annotations

import sys
from datetime import datetime, timezone
from pathlib import Path

import pytest


ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts" / "research"))

import rap_binary_index as binary_index  # noqa: E402


def section(number: int, payload: bytes) -> bytes:
    length = 5 + len(payload)
    return length.to_bytes(4, "big") + bytes([number]) + payload


def fixture_index(
    *,
    forecast_hour: int = 1,
    parameter_number: int = 0,
) -> bytes:
    section1_payload = bytearray(16)
    section1_payload[7:9] = (2024).to_bytes(2, "big")
    section1_payload[9:14] = bytes([4, 15, 16, 0, 0])
    section1 = section(1, bytes(section1_payload))
    section3 = section(3, b"\x00" * 9)

    section4_payload = bytearray(29)
    section4_payload[2:4] = (0).to_bytes(2, "big")
    section4_payload[4] = 0
    section4_payload[5] = parameter_number
    section4_payload[12] = 1
    section4_payload[13:17] = forecast_hour.to_bytes(4, "big")
    section4_payload[17] = 103
    section4_payload[18] = 0
    section4_payload[19:23] = (2).to_bytes(4, "big")
    section4 = section(4, bytes(section4_payload))

    record = bytearray(44)
    record[4:8] = (171030077).to_bytes(4, "big")
    record[32:40] = (474067).to_bytes(8, "big")
    record[40] = 2
    record[41] = 0
    record[42:44] = (651).to_bytes(2, "big")
    record.extend(section1)
    record.extend(section3)
    record.extend(section4)
    record.extend(b"\x00" * 6)
    record[0:4] = len(record).to_bytes(4, "big")

    header1 = bytearray(b" " * 81)
    header1[:7] = b"!GFHDR!"
    header1[80] = 10
    header2 = bytearray(b" " * 81)
    header2[:8] = b"IX1FORM:"
    header2[8:18] = f"{162:10d}".encode("ascii")
    header2[18:28] = f"{len(record):10d}".encode("ascii")
    header2[28:38] = f"{1:10d}".encode("ascii")
    header2[80] = 10
    return bytes(header1 + header2 + record)


def test_select_tmp2m_returns_exact_message_range() -> None:
    selected = binary_index.select_tmp2m(
        fixture_index(),
        datetime(2024, 4, 15, 16, tzinfo=timezone.utc),
        1,
    )
    assert selected.record_number == 1
    assert selected.byte_range == "171030077-171504143"
    assert selected.field_number == 651


def test_select_tmp2m_rejects_wrong_parameter() -> None:
    with pytest.raises(
        binary_index.BinaryIndexError,
        match="candidate count is 0",
    ):
        binary_index.select_tmp2m(
            fixture_index(parameter_number=1),
            datetime(2024, 4, 15, 16, tzinfo=timezone.utc),
            1,
        )


def test_parse_rejects_trailing_bytes() -> None:
    with pytest.raises(
        binary_index.BinaryIndexError, match="record bytes mismatch"
    ):
        binary_index.parse_binary_index(fixture_index() + b"x")
