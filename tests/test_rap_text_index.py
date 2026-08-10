from __future__ import annotations

import sys
from datetime import datetime, timezone
from pathlib import Path

import pytest


ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts" / "research"))

import rap_text_index  # noqa: E402


def test_select_tmp2m_allows_shared_message_offsets() -> None:
    payload = b"\n".join(
        [
            b"1:0:d=2024041516:UGRD:100 mb:1 hour fcst:",
            b"1.1:0:d=2024041516:VGRD:100 mb:1 hour fcst:",
            b"2:100:d=2024041516:TMP:2 m above ground:1 hour fcst:",
            b"3:175:d=2024041516:POT:2 m above ground:1 hour fcst:",
        ]
    )
    selected = rap_text_index.select_tmp2m(
        payload,
        datetime(2024, 4, 15, 16, tzinfo=timezone.utc),
        1,
    )
    assert selected.byte_range == "100-174"


def test_select_tmp2m_rejects_wrong_cycle() -> None:
    payload = b"\n".join(
        [
            b"1:0:d=2024041516:TMP:2 m above ground:1 hour fcst:",
            b"2:100:d=2024041516:POT:2 m above ground:1 hour fcst:",
        ]
    )
    with pytest.raises(
        rap_text_index.TextIndexError, match="cycle mismatch"
    ):
        rap_text_index.select_tmp2m(
            payload,
            datetime(2024, 4, 15, 15, tzinfo=timezone.utc),
            1,
        )


def test_select_tmp2m_rejects_decreasing_offsets() -> None:
    payload = b"\n".join(
        [
            b"1:100:d=2024041516:TMP:2 m above ground:1 hour fcst:",
            b"2:99:d=2024041516:POT:2 m above ground:1 hour fcst:",
        ]
    )
    with pytest.raises(
        rap_text_index.TextIndexError, match="not monotonic"
    ):
        rap_text_index.select_tmp2m(
            payload,
            datetime(2024, 4, 15, 16, tzinfo=timezone.utc),
            1,
        )
