"""Emit the final fail-closed integrity report for the certified KORD backfill."""

from __future__ import annotations

import csv
import json
from datetime import datetime
from pathlib import Path


ROOT = Path(__file__).resolve().parent.parent.parent
MARKET_DIR = ROOT / "data" / "market_candles"
DATA_DIR = ROOT / "data" / "intraday_weather_model_backfill"
REPORT = ROOT / "reports" / "research" / "intraday_weather_model_data_quality" / "certified_backfill_final_audit.json"

STRICT = MARKET_DIR / "kalshi_strict_candles.csv"
REPAIRS = MARKET_DIR / "kalshi_api_candle_repairs.csv"
NATIVE_MANIFEST = DATA_DIR / "noaa_native_snapshots_kord_canonical_manifest.json"
ASOF_AUDIT = ROOT / "reports" / "research" / "intraday_weather_model_data_quality" / "kord_noaa_native_asof_audit.json"


def key(row: dict[str, str]) -> tuple[str, str, str]:
    return (row.get("event_ticker", ""), row.get("bracket_ticker", ""), row.get("target_hours_before", ""))


def valid_timestamp(value: str) -> bool:
    try:
        datetime.fromisoformat(value.replace("Z", "+00:00"))
        return True
    except ValueError:
        return False


def positive_integer(value: str) -> bool:
    try:
        number = float(value)
        return number > 0 and number.is_integer()
    except ValueError:
        return False


def main() -> int:
    strict_rows: list[dict[str, str]] = []
    with STRICT.open(newline="", encoding="utf-8") as handle:
        strict_rows = list(csv.DictReader(handle))
    strict_keys = {key(row) for row in strict_rows}
    invalid_strict = [
        row for row in strict_rows
        if not valid_timestamp(row.get("candle_ts_utc", ""))
        or not positive_integer(row.get("target_hours_before", ""))
        or row.get("source_kind") not in {"kalshi_api_candle_collector_legacy_verified", "kalshi_api_candle_repair"}
    ]

    successful_repairs: set[tuple[str, str, str]] = set()
    unsuccessful: dict[tuple[str, str, str], dict[str, str]] = {}
    with REPAIRS.open(newline="", encoding="utf-8") as handle:
        for row in csv.DictReader(handle):
            row_key = key(row)
            if row.get("status") == "ok":
                successful_repairs.add(row_key)
            else:
                unsuccessful[row_key] = row
    unresolved = [
        {
            "event_ticker": row["event_ticker"],
            "bracket_ticker": row["bracket_ticker"],
            "target_hours_before": row["target_hours_before"],
            "reason": row["error"],
            "treatment": "excluded from strict inputs; no timestamp or price was inferred",
        }
        for row_key, row in sorted(unsuccessful.items())
        if row_key not in successful_repairs and row_key not in strict_keys
    ]

    native = json.loads(NATIVE_MANIFEST.read_text(encoding="utf-8"))
    asof = json.loads(ASOF_AUDIT.read_text(encoding="utf-8"))
    expected_candle_keys = len(strict_keys) + len(unresolved)
    report = {
        "certified_no_leakage_path": (
            not invalid_strict
            and not native["incomplete_runs_excluded"]
            and asof["certified_native_kord_asof_path"]
            and asof["counts"]["future_daily_feature_violations"] == 0
        ),
        "strict_kalshi_candles": {
            "canonical_rows": len(strict_rows),
            "canonical_unique_keys": len(strict_keys),
            "invalid_or_unproven_rows_admitted": len(invalid_strict),
            "unresolved_api_404_keys_excluded": unresolved,
            "coverage_gap_pct_of_identified_keys": round(100 * len(unresolved) / expected_candle_keys, 6) if expected_candle_keys else 0,
        },
        "native_noaa": {
            "canonical_forecast_hour_rows": native["canonical_rows"],
            "complete_runs": native["complete_runs"],
            "incomplete_runs_excluded": len(native["incomplete_runs_excluded"]),
        },
        "asof_join": asof["counts"],
        "policy": "Strict Kalshi rows require a documented candle timestamp and positive target offset. NOAA features require native S3 Last-Modified availability no later than the Kalshi candle. Missing source data is excluded rather than estimated.",
    }
    REPORT.parent.mkdir(parents=True, exist_ok=True)
    REPORT.write_text(json.dumps(report, indent=2, sort_keys=True), encoding="utf-8")
    print(json.dumps({"certified_no_leakage_path": report["certified_no_leakage_path"], "output": str(REPORT.relative_to(ROOT))}, indent=2))
    return 0 if report["certified_no_leakage_path"] else 2


if __name__ == "__main__":
    raise SystemExit(main())
