import json
from datetime import date, datetime, timezone

import pytest

from scripts.research.collect_missing_kalshi_weather_candles_v1 import (
    canonical_candle_endpoint,
    canonical_market_endpoint,
    chunk_ranges,
    collect_current_event_candles,
    cutoff_date_from_payload,
    event_ticker,
    fetch_series_market_index,
    full_enumeration_from_series_index,
    local_window,
    parse_target,
    repair_terminal_settlement_classifications,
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


def test_settlement_summary_accepts_expiration_value_only_on_winner():
    markets = _ladder()
    for market in markets:
        winner = market["strike_type"] == "between" and market["floor_strike"] == 74
        market.update(
            {
                "status": "finalized",
                "result": "yes" if winner else "no",
                "expiration_value": "75.00" if winner else "",
                "settlement_ts": "2026-04-16T12:00:00Z",
            }
        )
    summary = settlement_summary(markets)
    assert summary["resolved"] is True
    assert summary["malformed"] is False
    assert summary["expiration_values"] == ["", "75.00"]
    assert summary["scoring_basis"] == "authoritative_result_plus_expiration_value"


def test_repair_stale_malformed_terminal_from_preserved_contract_evidence(tmp_path):
    markets = _ladder("KXHIGHLAX-26APR15")
    for market in markets:
        winner = market["strike_type"] == "between" and market["floor_strike"] == 74
        market.update(
            {
                "status": "finalized",
                "result": "yes" if winner else "no",
                "expiration_value": "75.00" if winner else "",
                "settlement_ts": "2026-04-16T12:00:00Z",
            }
        )
    record = {
        "series_ticker": "KXHIGHLAX",
        "station": "KLAX",
        "event_date": "2026-04-15",
        "event_ticker": "KXHIGHLAX-26APR15",
        "terminal_status": "malformed_or_conflicting_result_state",
        "settlement": {"resolved": False, "malformed": True},
        "contracts": [
            {
                "market_ticker": market["ticker"],
                "strike_type": market["strike_type"],
                "floor_strike": market["floor_strike"],
                "cap_strike": market["cap_strike"],
                "result": market["result"],
                "expiration_value": market["expiration_value"],
                "settlement_ts": market["settlement_ts"],
                "status": market["status"],
                "chunks": [],
            }
            for market in markets
        ],
    }
    path = tmp_path / "terminal" / "KXHIGHLAX" / "2026-04-15.json"
    path.parent.mkdir(parents=True)
    path.write_text(json.dumps(record), encoding="utf-8")
    repaired = repair_terminal_settlement_classifications(tmp_path)
    assert repaired == [
        {
            "series_ticker": "KXHIGHLAX",
            "event_date": "2026-04-15",
            "from": "malformed_or_conflicting_result_state",
            "to": "accepted",
        }
    ]
    updated = json.loads(path.read_text(encoding="utf-8"))
    assert updated["terminal_status"] == "accepted"
    assert updated["settlement"]["resolved"] is True
    assert updated["classification_history"][-1]["from"] == "malformed_or_conflicting_result_state"


def test_bulk_series_market_index_paginates_resumes_and_proves_absence(tmp_path, monkeypatch):
    event = "KXHIGHLAX-26JAN02"
    ladder = _ladder(event)
    responses = [
        {
            "ok": True,
            "status_code": 200,
            "url": "https://example.test/historical/markets?page=1",
            "payload": {"markets": ladder[:3], "cursor": "next-page"},
            "error": "",
        },
        {
            "ok": True,
            "status_code": 200,
            "url": "https://example.test/historical/markets?page=2",
            "payload": {"markets": ladder[3:], "cursor": ""},
            "error": "",
        },
    ]
    calls = []

    def fake_request_json(session, endpoint, params, *, timeout, retries, delay):
        calls.append((endpoint, dict(params)))
        return responses[len(calls) - 1]

    monkeypatch.setattr(
        "scripts.research.collect_missing_kalshi_weather_candles_v1.request_json",
        fake_request_json,
    )
    index = fetch_series_market_index(
        object(),
        "KXHIGHLAX",
        "/historical/markets",
        tmp_path,
        timeout=1,
        retries=1,
        delay=0,
    )
    assert index["page_count"] == 2
    assert index["market_count"] == 6
    assert len(index["events"][event]) == 6
    assert calls == [
        ("/historical/markets", {"series_ticker": "KXHIGHLAX", "limit": 1000}),
        (
            "/historical/markets",
            {"series_ticker": "KXHIGHLAX", "limit": 1000, "cursor": "next-page"},
        ),
    ]

    # A second call must use the durable complete cache and make no API call.
    resumed = fetch_series_market_index(
        object(),
        "KXHIGHLAX",
        "/historical/markets",
        tmp_path,
        timeout=1,
        retries=1,
        delay=0,
    )
    assert resumed["resumed"] is True
    assert len(calls) == 2

    enumeration = full_enumeration_from_series_index(
        "KXHIGHLAX",
        "2026-01-02",
        date(2026, 7, 14),
        resumed,
    )
    assert enumeration["status"] == "ok"
    assert len(enumeration["markets"]) == 6
    assert len(enumeration["receipt"]["source_page_sha256s"]) == 2
    assert enumeration["receipt"]["raw_response_sha256"] is None

    absent = full_enumeration_from_series_index(
        "KXHIGHLAX",
        "2026-01-03",
        date(2026, 7, 14),
        resumed,
    )
    assert absent["status"] == "genuine_no_market"
    # Absence is supported by the complete page set, not an empty evidence set.
    assert len(absent["receipt"]["source_page_sha256s"]) == 2


def test_bulk_series_market_index_accepts_legacy_event_prefix_for_same_series(tmp_path, monkeypatch):
    market = _ladder("HIGHAUS-24OCT23")[0]
    response = {
        "ok": True,
        "status_code": 200,
        "url": "https://example.test/historical/markets",
        "payload": {"markets": [market], "cursor": ""},
        "error": "",
    }

    monkeypatch.setattr(
        "scripts.research.collect_missing_kalshi_weather_candles_v1.request_json",
        lambda *args, **kwargs: response,
    )
    index = fetch_series_market_index(
        object(),
        "KXHIGHAUS",
        "/historical/markets",
        tmp_path,
        timeout=1,
        retries=1,
        delay=0,
    )
    assert "HIGHAUS-24OCT23" in index["events"]


def test_current_event_candles_paginate_all_six_markets_and_resume(tmp_path, monkeypatch):
    tickers = [f"KXHIGHLAX-26SEP10-B{x}" for x in range(6)]
    payloads = [
        {
            "market_tickers": tickers,
            "market_candlesticks": [
                [{"end_period_ts": 1200 + i, "price": {"close_dollars": "0.1000"}}]
                for i in range(6)
            ],
            "adjusted_end_ts": 1500,
        },
        {
            "market_tickers": tickers,
            "market_candlesticks": [
                [{"end_period_ts": 1800 + i, "price": {"close_dollars": "0.2000"}}]
                for i in range(6)
            ],
            "adjusted_end_ts": 2000,
        },
    ]
    calls = []

    def fake_request_json(session, endpoint, params, *, timeout, retries, delay):
        calls.append((endpoint, dict(params)))
        payload = payloads[len(calls) - 1]
        return {
            "ok": True,
            "status_code": 200,
            "url": f"https://example.test/event?page={len(calls)}",
            "payload": payload,
            "error": "",
        }

    monkeypatch.setattr(
        "scripts.research.collect_missing_kalshi_weather_candles_v1.request_json",
        fake_request_json,
    )
    receipt = collect_current_event_candles(
        object(),
        "KXHIGHLAX",
        "2026-09-10",
        tickers,
        tmp_path,
        1000,
        2000,
        timeout=1,
        retries=1,
        delay=0,
    )
    assert receipt["status"] == "ok"
    assert len(receipt["pages"]) == 2
    assert calls[0][1]["start_ts"] == 1000
    assert calls[1][1]["start_ts"] == 1500
    assert all(len(receipt["contract_chunks"][ticker]) == 2 for ticker in tickers)
    hashes = {
        chunk["raw_response_sha256"]
        for chunks in receipt["contract_chunks"].values()
        for chunk in chunks
    }
    assert len(hashes) == 2

    resumed = collect_current_event_candles(
        object(),
        "KXHIGHLAX",
        "2026-09-10",
        tickers,
        tmp_path,
        1000,
        2000,
        timeout=1,
        retries=1,
        delay=0,
    )
    assert resumed["resumed"] is True
    assert len(calls) == 2
