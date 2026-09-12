import json

from scripts.research.normalize_kalshi_pre2026_candles_v1 import (
    event_actual_temp,
    midpoint,
    normalized_row,
    resolve_raw_path,
)


def test_historical_nested_candle_maps_to_accepted_2026_semantics():
    terminal = {
        "series_ticker": "KXHIGHNY",
        "station": "KNYC",
        "event_date": "2024-01-01",
        "event_ticker": "HIGHNY-24JAN01",
    }
    market = {
        "market_ticker": "HIGHNY-24JAN01-B46.5",
        "strike_type": "between",
        "floor_strike": 46,
        "cap_strike": 47,
        "result": "yes",
        "period_interval_minutes": 1,
        "raw_response_sha256": "abc",
        "acquired_at_utc": "2026-09-12T00:00:00Z",
    }
    candle = {
        "end_period_ts": 1704085200,
        "yes_bid": {"open": "0.2200", "high": "0.2400", "low": "0.2100", "close": "0.2300"},
        "yes_ask": {"open": "0.2500", "high": "0.2600", "low": "0.2400", "close": "0.2500"},
        "price": {"open": "0.2400", "high": "0.2600", "low": "0.2300", "close": "0.2600"},
        "volume": "9.00",
        "open_interest": "9.00",
    }
    row = normalized_row(terminal, market, candle, "47.00")
    assert row["event_ticker"] == "HIGHNY-24JAN01"
    assert row["yes_bid_close"] == "0.2300"
    assert row["yes_ask_close"] == "0.2500"
    assert row["midpoint"] == "0.2400"
    assert row["trade_close"] == "0.2600"
    assert row["trade_volume"] == "9.00"
    assert row["open_interest"] == "9.00"
    assert row["candle_ts_utc"] == "2024-01-01 05:00"
    assert row["actual_temp"] == "47.00"
    assert row["source_type"] == "official_kalshi_historical_candlestick_api"


def test_trade_nulls_are_not_substituted_with_quotes():
    terminal = {"series_ticker": "KXHIGHNY", "station": "KNYC", "event_date": "2024-01-01", "event_ticker": "HIGHNY-24JAN01"}
    market = {"market_ticker": "M", "period_interval_minutes": 1}
    candle = {
        "end_period_ts": 1704085200,
        "yes_bid": {"close": "0.2000"},
        "yes_ask": {"close": "0.3000"},
        "price": {"open": None, "high": None, "low": None, "close": None},
        "volume": "0.00",
        "open_interest": "0.00",
    }
    row = normalized_row(terminal, market, candle, "")
    assert row["midpoint"] == "0.2500"
    assert row["trade_open"] == ""
    assert row["trade_close"] == ""
    assert row["trade_volume"] == "0.00"


def test_event_actual_temperature_requires_unique_nonempty_expiration_value():
    assert event_actual_temp([{"expiration_value": "58.00"}, {"expiration_value": ""}]) == ("58.00", "unique_expiration_value")
    assert event_actual_temp([{"expiration_value": ""}, {"expiration_value": None}]) == ("", "unavailable")
    assert event_actual_temp([{"expiration_value": "58"}, {"expiration_value": "59"}]) == ("", "conflicting_expiration_values")


def test_midpoint_fails_blank_when_side_missing():
    assert midpoint("0.2", "0.4") == "0.3000"
    assert midpoint("", "0.4") == ""


def test_resolve_raw_path_can_reconstruct_from_content_addressed_root(tmp_path):
    raw = b'{"candlesticks":[]}'
    import hashlib
    digest = hashlib.sha256(raw).hexdigest()
    path = tmp_path / "raw" / "sha256" / digest[:2] / f"{digest}.json"
    path.parent.mkdir(parents=True)
    path.write_bytes(raw)
    receipt = {
        "raw_response_path": "C:/definitely/missing/or/moved.json",
        "raw_response_sha256": digest,
        "raw_response_bytes": len(raw),
    }
    assert resolve_raw_path(receipt, tmp_path) == path
