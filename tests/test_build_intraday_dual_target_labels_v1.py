from __future__ import annotations

import importlib.util
from pathlib import Path

import pytest


ROOT = Path(__file__).resolve().parent.parent
PROGRAM = ROOT / "scripts/research/build_intraday_dual_target_labels_v1.py"
SPEC = importlib.util.spec_from_file_location("dual_target_labels", PROGRAM)
assert SPEC and SPEC.loader
BUILDER = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(BUILDER)


def market_record(ticker: str, value: str) -> dict[str, object]:
    return {
        "event_ticker": "EVENT",
        "event_date": "2026-01-04",
        "market_ticker": ticker,
        "market_record_sha256": ticker.lower().ljust(64, "0")[:64],
        "expiration_value": value,
    }


def test_summarize_market_event_preserves_exact_payout() -> None:
    result = BUILDER.summarize_market_event(
        [market_record("A", "63.00"), market_record("B", "63.00")]
    )
    assert result["market_payout_f"] == "63.0"
    assert result["market_payout_status"] == "captured_settled"
    assert result["market_payout_exact"] == "1"
    assert len(result["market_record_set_sha256"]) == 64


def test_summarize_market_event_preserves_missing_payout() -> None:
    result = BUILDER.summarize_market_event([market_record("A", "")])
    assert result["market_payout_f"] == ""
    assert result["market_payout_status"] == "captured_missing_expiration"
    assert result["market_payout_exact"] == "0"


def test_summarize_market_event_rejects_conflicting_payouts() -> None:
    with pytest.raises(BUILDER.DualTargetError, match="conflicting market payout"):
        BUILDER.summarize_market_event(
            [market_record("A", "62.00"), market_record("B", "63.00")]
        )


def test_build_rows_never_fills_missing_market_payout() -> None:
    key = ("KLAX", "2026-01-04")
    label = {
        "settlement_max_temp_f": "62.0",
        "label_available_at_utc": "2026-01-06T08:00:00Z",
        "source_artifact_sha256": "a" * 64,
    }
    event = {
        "event_ticker": "KXHIGHLAX-26JAN04",
        "market_payout_f": "",
        "market_payout_status": "captured_missing_expiration",
        "market_payout_exact": "0",
        "market_record_set_sha256": "b" * 64,
    }
    row = BUILDER.build_rows({key: label}, {key: event})[0]
    assert row["weather_proxy_acis_f"] == "62.0"
    assert row["market_payout_f"] == ""
    assert row["targets_agree"] == ""
    assert row["market_minus_weather_proxy_f"] == ""


def test_build_rows_keeps_disagreement_explicit() -> None:
    key = ("KLAX", "2026-01-04")
    label = {
        "settlement_max_temp_f": "62.0",
        "label_available_at_utc": "2026-01-06T08:00:00Z",
        "source_artifact_sha256": "a" * 64,
    }
    event = {
        "event_ticker": "KXHIGHLAX-26JAN04",
        "market_payout_f": "63.0",
        "market_payout_status": "captured_settled",
        "market_payout_exact": "1",
        "market_record_set_sha256": "b" * 64,
    }
    row = BUILDER.build_rows({key: label}, {key: event})[0]
    assert row["targets_agree"] == "0"
    assert row["market_minus_weather_proxy_f"] == "1.0"


def test_write_rows_is_byte_deterministic(tmp_path: Path) -> None:
    row = {field: "" for field in BUILDER.FIELDS}
    row.update({"station": "KLAX", "event_local_date": "2026-01-04"})
    first = tmp_path / "first.csv.gz"
    second = tmp_path / "second.csv.gz"
    BUILDER.write_rows(first, [row])
    BUILDER.write_rows(second, [row])
    assert first.read_bytes() == second.read_bytes()
