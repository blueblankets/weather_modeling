from datetime import date, datetime, time, timezone

import pandas as pd
import pytest

from scripts.research.kalshi_calendar_coverage_expansion_v1 import (
    _quote_match_detail,
    _quote_match_stats,
    audit_event,
    decision_times,
)


def _event(rows):
    frame = pd.DataFrame(rows)
    frame["_ts"] = pd.to_datetime(frame["candle_ts_utc"], utc=True)
    for c in ("floor_strike", "cap_strike", "yes_bid_close", "yes_ask_close", "actual_temp"):
        frame[c] = pd.to_numeric(frame[c], errors="coerce")
    return frame


def _row(ticker, ts, *, station="KLAX", series="KXHIGHLAX", floor=None, cap=None, kind="between", bid=0.4, ask=0.5):
    epoch = int(pd.Timestamp(ts, tz="UTC").timestamp())
    return {
        "city": "Los Angeles", "nws_station": station, "series_ticker": series,
        "event_date": "2026-01-01", "event_ticker": f"{series}-26JAN01",
        "bracket_ticker": ticker, "strike_type": kind, "floor_strike": floor, "cap_strike": cap,
        "candle_ts_utc": ts, "end_period_ts": epoch,
        "yes_bid_open": bid, "yes_bid_high": bid, "yes_bid_low": bid, "yes_bid_close": bid,
        "yes_ask_open": ask, "yes_ask_high": ask, "yes_ask_low": ask, "yes_ask_close": ask,
        "midpoint": (bid + ask) / 2, "trade_open": None, "trade_high": None,
        "trade_low": None, "trade_close": None, "trade_volume": 0, "actual_temp": None, "result": "no",
    }


def test_decision_surface_is_full_local_day_and_legacy_window_is_explicit():
    values = decision_times(date(2026, 1, 1), "KLAX")
    assert len(values) == 96
    assert values[0].hour == 8  # 00:00 PST
    assert values[-1].hour == 7 and values[-1].day == 2  # 23:45 PST
    legacy = decision_times(date(2026, 1, 1), "KLAX", time(5, 0), time(19, 0))
    assert len(legacy) == 57
    assert legacy[0].hour == 13
    assert legacy[-1].hour == 3 and legacy[-1].day == 2


def test_causal_match_never_uses_later_candle_and_forward_uses_first_later():
    rows = []
    for i in range(6):
        ticker = f"C{i}"
        rows.extend([
            _row(ticker, "2026-01-01 12:59:00", floor=60 + i, cap=60 + i),
            _row(ticker, "2026-01-01 13:02:00", floor=60 + i, cap=60 + i),
            _row(ticker, "2026-01-01 13:05:00", floor=60 + i, cap=60 + i),
        ])
    event = _event(rows)
    stats = _quote_match_stats(event, date(2026, 1, 1), "KLAX", [f"C{i}" for i in range(6)])
    # At 05:00 PST / 13:00 UTC, causal age is one minute, not negative/future.
    assert stats["causal_6c_age_le_0m_buckets"] == 0
    assert stats["causal_6c_age_le_1m_buckets"] >= 1
    # First future quote is +2m; t+5 must not be substituted.
    assert stats["forward_6c_delay_le_1m_buckets"] == 0
    assert stats["forward_6c_delay_le_2m_buckets"] >= 1


def test_exact_causal_age_and_first_forward_delay_are_retained():
    rows = []
    for i in range(6):
        ticker = f"C{i}"
        rows.extend([
            _row(ticker, "2026-01-01 12:59:00", floor=60 + i, cap=60 + i),
            _row(ticker, "2026-01-01 13:02:00", floor=60 + i, cap=60 + i),
            _row(ticker, "2026-01-01 13:05:00", floor=60 + i, cap=60 + i),
        ])
    _, detail = _quote_match_detail(
        _event(rows),
        date(2026, 1, 1),
        "KLAX",
        [f"C{i}" for i in range(6)],
        start=time(5, 0),
        end=time(5, 0),
    )
    assert len(detail) == 1
    assert detail[0]["causal_max_quote_age_min"] == 1.0
    assert detail[0]["forward_max_delay_min"] == 2.0


def test_fail_closed_on_series_station_mapping_mismatch():
    rows = [_row("C0", "2026-01-01 13:00:00", station="KDEN")]
    with pytest.raises(ValueError, match="fail-closed station mapping"):
        audit_event(_event(rows))


def test_contract_definition_change_is_flagged():
    rows = [
        _row("C0", "2026-01-01 13:00:00", floor=60, cap=61),
        _row("C0", "2026-01-01 13:01:00", floor=61, cap=62),
    ]
    audited = audit_event(_event(rows))
    assert audited.definition_conflicts
    assert audited.row["six_contract_complete"] is False


def test_duplicate_key_with_conflicting_quote_is_flagged():
    a = _row("C0", "2026-01-01 13:00:00", floor=60, cap=61, bid=0.4, ask=0.5)
    b = dict(a)
    b["yes_bid_close"] = 0.3
    audited = audit_event(_event([a, b]))
    assert audited.record_conflicts
    assert audited.exact_duplicate_rows == 0


def test_exact_duplicate_is_counted_not_conflicting():
    a = _row("C0", "2026-01-01 13:00:00", floor=60, cap=61)
    audited = audit_event(_event([a, dict(a)]))
    assert not audited.record_conflicts
    assert audited.exact_duplicate_rows == 1
