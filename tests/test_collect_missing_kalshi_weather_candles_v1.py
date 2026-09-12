from datetime import datetime, timezone

import pytest

from scripts.research.collect_missing_kalshi_weather_candles_v1 import (
    chunk_ranges,
    event_ticker,
    local_window,
    parse_target,
    validate_six_contract_ladder,
)


def _ladder(event="KXHIGHLAX-26JUL04"):
    return [
        {"ticker": f"{event}-T70", "event_ticker": event, "strike_type": "less", "floor_strike": None, "cap_strike": 70},
        *[
            {"ticker": f"{event}-B{x}", "event_ticker": event, "strike_type": "between", "floor_strike": x, "cap_strike": x + 1}
            for x in (70, 72, 74, 76)
        ],
        {"ticker": f"{event}-T78", "event_ticker": event, "strike_type": "greater", "floor_strike": 78, "cap_strike": None},
    ]


def test_event_ticker_and_target_parser():
    assert parse_target("KXHIGHLAX:2026-07-04") == ("KXHIGHLAX", "2026-07-04")
    assert event_ticker("KXHIGHLAX", "2026-07-04") == "KXHIGHLAX-26JUL04"


def test_unknown_series_fails_closed():
    with pytest.raises(ValueError, match="unknown series"):
        parse_target("KXNOTREAL:2026-07-04")


def test_six_contract_ladder_accepts_expected_shape():
    markets = validate_six_contract_ladder(_ladder(), "KXHIGHLAX-26JUL04")
    assert len(markets) == 6


def test_contract_definition_change_fails_closed():
    markets = _ladder()
    markets[-1]["strike_type"] = "between"
    with pytest.raises(ValueError, match="contract-definition change"):
        validate_six_contract_ladder(markets, "KXHIGHLAX-26JUL04")


def test_wrong_event_identity_fails_closed():
    markets = _ladder()
    markets[0]["event_ticker"] = "KXHIGHLAX-26JUL05"
    with pytest.raises(ValueError, match="ambiguous event identity"):
        validate_six_contract_ladder(markets, "KXHIGHLAX-26JUL04")


def test_chunk_ranges_have_no_overlap_or_gap():
    chunks = chunk_ranges(0, 14_340, 60)
    assert chunks[0] == (0, 3540)
    for previous, current in zip(chunks, chunks[1:]):
        assert current[0] == previous[1] + 60
    assert chunks[-1][1] == 14_340


def test_bounded_local_window_is_exact_requested_minutes():
    start, end = local_window("2026-07-04", "KLAX", "12:00", 240)
    assert (end - start) // 60 + 1 == 240
