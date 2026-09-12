import csv
import hashlib
import json
from types import SimpleNamespace

from scripts.research.normalize_kalshi_pre2026_candles_v1 import (
    event_actual_temp,
    midpoint,
    normalized_row,
    resolve_raw_path,
    run,
)


def _store(root, payload):
    raw = json.dumps(payload, separators=(",", ":")).encode()
    digest = hashlib.sha256(raw).hexdigest()
    path = root / "raw" / "sha256" / digest[:2] / f"{digest}.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(raw)
    return {
        "raw_response_path": str(path),
        "raw_response_sha256": digest,
        "raw_response_bytes": len(raw),
    }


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


def test_normalizer_separates_any_candle_from_all_six_stream_usable(tmp_path):
    raw_root = tmp_path / "rawroot"
    output_root = tmp_path / "normalized"
    report_dir = tmp_path / "report"
    event = "HIGHNY-24JAN01"
    enum_markets = []
    receipts = []
    start_ts = 1704085200
    close_ts = 1704171540
    for index, suffix in enumerate(("T42", "B42.5", "B44.5", "B46.5", "B48.5", "T49")):
        ticker = f"{event}-{suffix}"
        result = "yes" if index == 3 else "no"
        enum_markets.append({"ticker": ticker, "event_ticker": event, "result": result})
        candles = [] if index == 0 else [{
            "end_period_ts": start_ts,
            "yes_bid": {"open": "0.1000", "high": "0.1000", "low": "0.1000", "close": "0.1000"},
            "yes_ask": {"open": "0.2000", "high": "0.2000", "low": "0.2000", "close": "0.2000"},
            "price": {"open": None, "high": None, "low": None, "close": None},
            "volume": "0.00",
            "open_interest": "0.00",
        }]
        receipt = _store(raw_root, {"ticker": ticker, "candlesticks": candles})
        receipt.update({
            "status": "ok_empty" if not candles else "ok",
            "market_ticker": ticker,
            "period_interval_minutes": 1,
            "market_close_ts": close_ts,
            "result": result,
            "expiration_value": "47.00",
            "strike_type": "between",
            "floor_strike": index,
            "cap_strike": index + 1,
            "acquired_at_utc": "2026-09-12T00:00:00Z",
        })
        receipts.append(receipt)
    enum_receipt = _store(raw_root, {"markets": enum_markets, "cursor": ""})
    terminal = {
        "terminal_status": "accepted_with_empty_candles",
        "series_ticker": "KXHIGHNY",
        "station": "KNYC",
        "event_date": "2024-01-01",
        "event_ticker": event,
        "period_interval_minutes": 1,
        "market_enumeration": enum_receipt,
        "markets": receipts,
    }
    (raw_root / "terminal_ledger.jsonl").parent.mkdir(parents=True, exist_ok=True)
    (raw_root / "terminal_ledger.jsonl").write_text(json.dumps(terminal) + "\n", encoding="utf-8")
    result = run(SimpleNamespace(raw_root=raw_root, output_root=output_root, report_dir=report_dir))
    assert result["validated_recovered_station_dates"] == 1
    assert result["any_candle_recovered_station_dates"] == 1
    assert result["usable_recovered_station_dates"] == 0
    assert result["strict_synchronized_quote_surface_station_dates"] == 0
    with (report_dir / "COVERAGE_BY_STATION_DATE.csv").open("r", encoding="utf-8", newline="") as handle:
        coverage = next(csv.DictReader(handle))
    assert coverage["recovered_station_date_with_any_candles"] == "True"
    assert coverage["usable_recovered_station_date"] == "False"
    assert coverage["strict_synchronized_quote_surface_station_date"] == "False"
