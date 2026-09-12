import csv
import io
import json

import pytest

from scripts.research.materialize_expanded_kalshi_weather_archive_v1 import (
    authoritative_result_map,
    candle_rows_from_chunk_payload,
    flatten_candle,
    load_collection_manifest,
    terminal_actual_temp,
    write_api_terminal_rows,
)
from scripts.research.kalshi_calendar_coverage_expansion_v1 import REQUIRED_COLUMNS


def _terminal(expiration="85.00"):
    return {
        "series_ticker": "KXHIGHLAX",
        "event_date": "2026-09-11",
        "settlement": {"expiration_values": [expiration]},
        "contracts": [
            {"market_ticker": "A", "result": "no"},
            {"market_ticker": "B", "result": "yes"},
        ],
    }


def test_flatten_candle_preserves_nested_bbo_and_trade_fields():
    candle = {
        "end_period_ts": 1789111440,
        "yes_bid": {
            "open_dollars": "0.1000",
            "high_dollars": "0.2000",
            "low_dollars": "0.0900",
            "close_dollars": "0.1500",
        },
        "yes_ask": {
            "open_dollars": "0.1200",
            "high_dollars": "0.2200",
            "low_dollars": "0.1100",
            "close_dollars": "0.1700",
        },
        "price": {
            "open_dollars": "0.1300",
            "high_dollars": "0.1600",
            "low_dollars": "0.1200",
            "close_dollars": "0.1400",
        },
        "volume_fp": "12.50",
    }
    contract = {
        "market_ticker": "KXHIGHLAX-26SEP11-B84.5",
        "strike_type": "between",
        "floor_strike": 84,
        "cap_strike": 85,
        "result": "yes",
    }
    row = flatten_candle(
        candle,
        city="Los Angeles",
        station="KLAX",
        series="KXHIGHLAX",
        event_date="2026-09-11",
        event_ticker="KXHIGHLAX-26SEP11",
        contract=contract,
        actual_temp=85.0,
    )
    assert row["yes_bid_close"] == pytest.approx(0.15)
    assert row["yes_ask_close"] == pytest.approx(0.17)
    assert row["midpoint"] == pytest.approx(0.16)
    assert row["trade_close"] == pytest.approx(0.14)
    assert row["trade_volume"] == pytest.approx(12.5)
    assert row["actual_temp"] == pytest.approx(85.0)
    assert row["result"] == "yes"


def test_flatten_candle_preserves_historical_bare_ohlc_schema():
    # Shape verified against the preserved KXHIGHLAX-26JUL04 historical API
    # response: historical candles use bare open/high/low/close and volume.
    candle = {
        "end_period_ts": 1783180800,
        "yes_bid": {"open": "0.3000", "high": "0.3200", "low": "0.2900", "close": "0.3100"},
        "yes_ask": {"open": "0.3400", "high": "0.3600", "low": "0.3300", "close": "0.3500"},
        "price": {
            "open": "0.3300",
            "high": "0.3600",
            "low": "0.3200",
            "close": "0.3400",
            "mean": "0.3400",
            "previous": "0.3300",
        },
        "volume": "12.00",
        "open_interest": "20.00",
    }
    contract = {
        "market_ticker": "KXHIGHLAX-26JUL04-B70.5",
        "strike_type": "between",
        "floor_strike": 70,
        "cap_strike": 71,
        "result": "yes",
    }
    row = flatten_candle(
        candle,
        city="Los Angeles",
        station="KLAX",
        series="KXHIGHLAX",
        event_date="2026-07-04",
        event_ticker="KXHIGHLAX-26JUL04",
        contract=contract,
        actual_temp=71.0,
    )
    assert row["yes_bid_open"] == pytest.approx(0.30)
    assert row["yes_bid_close"] == pytest.approx(0.31)
    assert row["yes_ask_close"] == pytest.approx(0.35)
    assert row["midpoint"] == pytest.approx(0.33)
    assert row["trade_open"] == pytest.approx(0.33)
    assert row["trade_close"] == pytest.approx(0.34)
    assert row["trade_volume"] == pytest.approx(12.0)


def test_terminal_helpers_never_infer_weather_outcome():
    terminal = _terminal("")
    assert terminal_actual_temp(terminal) is None
    assert authoritative_result_map(terminal) == {"A": "no", "B": "yes"}


def test_terminal_actual_temp_requires_at_most_one_numeric_value():
    terminal = _terminal()
    assert terminal_actual_temp(terminal) == pytest.approx(85.0)
    terminal["settlement"]["expiration_values"] = ["84.00", "85.00"]
    with pytest.raises(ValueError, match="multiple expiration values"):
        terminal_actual_temp(terminal)


def test_collection_manifest_must_be_exhaustive(tmp_path):
    path = tmp_path / "COLLECTION_MANIFEST.json"
    path.write_text(
        json.dumps(
            {
                "expected_target_count": 19,
                "terminal_rows": 18,
                "missing_or_unexamined": [{"series_ticker": "KXHIGHLAX", "event_date": "2026-09-11"}],
            }
        ),
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match="incomplete"):
        load_collection_manifest(tmp_path)


def test_event_candle_raw_payload_selects_only_requested_market():
    payload = {
        "market_tickers": ["A", "B"],
        "market_candlesticks": [
            [{"end_period_ts": 1, "volume_fp": "1.00"}],
            [{"end_period_ts": 2, "volume_fp": "2.00"}],
        ],
        "adjusted_end_ts": 2,
    }
    chunk = {"raw_payload_format": "event_market_candlesticks_parallel_arrays"}
    assert candle_rows_from_chunk_payload(payload, chunk, "B") == [
        {"end_period_ts": 2, "volume_fp": "2.00"}
    ]
    with pytest.raises(ValueError, match="exactly one"):
        candle_rows_from_chunk_payload(payload, chunk, "C")


def test_api_only_nonaccepted_terminal_is_forced_non_evaluable(monkeypatch, tmp_path):
    candle = {
        "end_period_ts": 1789111440,
        "yes_bid": {"close_dollars": "0.1000"},
        "yes_ask": {"close_dollars": "0.1200"},
        "price": {"close_dollars": "0.1100"},
        "volume_fp": "1.00",
    }
    monkeypatch.setattr(
        "scripts.research.materialize_expanded_kalshi_weather_archive_v1.raw_payload",
        lambda collector_dir, digest: {"candlesticks": [candle]},
    )
    terminal = {
        "station": "KLAX",
        "series_ticker": "KXHIGHLAX",
        "event_date": "2026-09-10",
        "event_ticker": "KXHIGHLAX-26SEP10",
        "terminal_status": "candles_exist_settlement_unresolved",
        "settlement": {"expiration_values": []},
        "contracts": [
            {
                "market_ticker": "KXHIGHLAX-26SEP10-B80.5",
                "strike_type": "between",
                "floor_strike": 80,
                "cap_strike": 81,
                "result": "yes",
                "chunks": [
                    {
                        "status": "ok",
                        "raw_response_sha256": "fake",
                        "candle_count": 1,
                    }
                ],
            }
        ],
    }
    buf = io.StringIO()
    writer = csv.DictWriter(buf, fieldnames=list(REQUIRED_COLUMNS), lineterminator="\n")
    writer.writeheader()
    written, fail_closed = write_api_terminal_rows(writer, tmp_path, terminal, city="Los Angeles")
    assert written == 1
    assert fail_closed == 1
    row = next(csv.DictReader(io.StringIO(buf.getvalue())))
    assert row["result"] == "conflict:candles_exist_settlement_unresolved"
