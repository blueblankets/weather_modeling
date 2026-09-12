from scripts.research.summarize_kalshi_weather_calendar_backfill_v1 import compact_row


def test_compact_row_sums_api_candles_and_preserves_terminal_reason():
    record = {
        "station": "KLAX",
        "series_ticker": "KXHIGHLAX",
        "event_date": "2026-09-11",
        "event_ticker": "KXHIGHLAX-26SEP11",
        "terminal_status": "accepted",
        "existing_archive_candles": False,
        "market_count": 6,
        "candle_source": "kalshi_public_api",
        "enumeration": {"endpoint": "/markets", "status_code": 200, "raw_response_sha256": "a" * 64},
        "settlement": {
            "resolved": True,
            "malformed": False,
            "scoring_basis": "authoritative_result_plus_expiration_value",
            "result_counts": {"no": 5, "yes": 1},
            "expiration_values": ["85.00"],
            "settlement_ts": ["2026-09-12T14:21:18Z"],
        },
        "contracts": [
            {"chunks": [{"status": "ok", "candle_count": 10}]},
            {"chunks": [{"status": "ok_empty", "candle_count": 0}]},
        ],
    }
    row = compact_row(record)
    assert row["terminal_status"] == "accepted"
    assert row["api_chunk_count"] == 2
    assert row["api_candle_rows"] == 10
    assert row["api_empty_chunks"] == 1
    assert row["settlement_resolved"] is True
