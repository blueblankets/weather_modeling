from __future__ import annotations

import importlib.util
from pathlib import Path

import pytest


ROOT = Path(__file__).resolve().parent.parent
PROGRAM = ROOT / "scripts/research/validate_intraday_dual_target_labels_v1.py"
SPEC = importlib.util.spec_from_file_location("validate_dual_target_labels", PROGRAM)
assert SPEC and SPEC.loader
VALIDATOR = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(VALIDATOR)


def fixture_values() -> tuple[dict[str, str], dict[str, str], dict[str, str]]:
    weather = {
        "settlement_max_temp_f": "62.0",
        "label_available_at_utc": "2026-01-06T08:00:00Z",
        "source_artifact_sha256": "a" * 64,
    }
    event = {
        "market_event_ticker": "KXHIGHLAX-26JAN04",
        "market_payout_f": "63.0",
        "market_payout_status": "captured_settled",
        "market_payout_exact": "1",
        "market_record_set_sha256": "b" * 64,
    }
    row = {
        "weather_proxy_acis_f": "62.0",
        "weather_proxy_available_at_utc": "2026-01-06T08:00:00Z",
        "weather_proxy_status": "non_authoritative_for_kalshi",
        "weather_proxy_source_artifact_sha256": "a" * 64,
        "market_event_ticker": "KXHIGHLAX-26JAN04",
        "market_payout_f": "63.0",
        "market_payout_status": "captured_settled",
        "market_payout_exact": "1",
        "targets_agree": "0",
        "market_minus_weather_proxy_f": "1.0",
        "market_record_set_sha256": "b" * 64,
    }
    return weather, event, row


def test_validate_row_accepts_explicit_disagreement() -> None:
    weather, event, row = fixture_values()
    VALIDATOR.validate_row(row, weather, event)


def test_validate_row_rejects_market_payout_replaced_by_proxy() -> None:
    weather, event, row = fixture_values()
    row["market_payout_f"] = "62.0"
    row["targets_agree"] = "1"
    row["market_minus_weather_proxy_f"] = "0.0"
    with pytest.raises(
        VALIDATOR.DualTargetValidationError,
        match="market reconstruction mismatch: market_payout_f",
    ):
        VALIDATOR.validate_row(row, weather, event)


def test_validate_row_rejects_missing_payout_imputation() -> None:
    weather, _, row = fixture_values()
    row.update(
        {
            "market_event_ticker": "",
            "market_payout_f": "",
            "market_payout_status": "not_captured",
            "market_payout_exact": "0",
            "targets_agree": "1",
            "market_minus_weather_proxy_f": "0.0",
            "market_record_set_sha256": "",
        }
    )
    with pytest.raises(
        VALIDATOR.DualTargetValidationError,
        match="missing market payout was implicitly filled",
    ):
        VALIDATOR.validate_row(row, weather, None)
