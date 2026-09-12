from datetime import datetime, timezone

import pytest

from scripts.research.collect_missing_kalshi_weather_candles_v1 import (
    canonical_candle_endpoint,
    canonical_market_endpoint,
    chunk_ranges,
    cutoff_date_from_payload,
    event_ticker,
    local_window,
    parse_target,
    settlement_summary,
    target_dates,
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


def test_cutoff_routes_historical_and_current_endpoints():
    cutoff = cutoff_date_from_payload({"market_settled_ts": "2026-07-14T00:00:00Z"})
    assert canonical_market_endpoint("2026-07-13", cutoff) == "/historical/markets"
    assert canonical_market_endpoint("2026-07-14", cutoff) == "/markets"
    assert canonical_candle_endpoint("KXHIGHLAX", "ABC", "2026-07-13", cutoff) == "/historical/markets/ABC/candlesticks"
    assert canonical_candle_endpoint("KXHIGHLAX", "ABC", "2026-07-14", cutoff) == "/series/KXHIGHLAX/markets/ABC/candlesticks"


def test_target_dates_are_inclusive():
    assert target_dates("2026-01-01", "2026-01-03") == ["2026-01-01", "2026-01-02", "2026-01-03"]


def test_settlement_summary_requires_one_winner_and_common_expiration():
    markets = _ladder()
    for index, market in enumerate(markets):
        market.update(
            {
                "status": "finalized",
                "result": "yes" if index == 0 else "no",
                "expiration_value": "69.00",
                "settlement_ts": "2026-07-05T12:00:00Z",
            }
        )
    summary = settlement_summary(markets)
    assert summary["resolved"] is True
    assert summary["malformed"] is False

    markets[1]["result"] = "yes"
    bad = settlement_summary(markets)
    assert bad["resolved"] is False
    assert bad["malformed"] is True


def test_settlement_summary_detects_bracket_result_conflict():
    markets = _ladder()
    # 75 falls in the B74 contract (74 <= 75 <= 75), so marking the lower tail
    # as the winner must fail closed even if exactly one market says yes.
    for market in markets:
        market.update(
            {
                "status": "finalized",
                "result": "yes" if market["strike_type"] == "less" else "no",
                "expiration_value": "75.00",
                "settlement_ts": "2026-07-05T12:00:00Z",
            }
        )
    summary = settlement_summary(markets)
    assert summary["resolved"] is False
    assert summary["malformed"] is True


def test_settlement_summary_accepts_historical_winner_without_expiration_value():
    markets = _ladder()
    # Historical Kalshi responses can preserve the authoritative winning
    # contract and settlement timestamp while omitting expiration_value.
    for index, market in enumerate(markets):
        market.update(
            {
                "status": "finalized",
                "result": "yes" if index == 0 else "no",
                "expiration_value": "",
                "settlement_ts": "2026-01-02T12:31:55Z",
            }
        )
    summary = settlement_summary(markets)
    assert summary["resolved"] is True
    assert summary["malformed"] is False
    assert summary["scoring_basis"] == "authoritative_winning_contract_result"
