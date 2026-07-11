"""Quantify temporal-provenance risk in the legacy Open-Meteo forecast corpus.

This deliberately distinguishes an unprovable timestamp from a proven future
value.  Historical Forecast rows do not retain a model initialization or
availability timestamp, so their actual as-of leakage cannot be inferred
after the fact.  The audit counts that exposure exactly and measures numerical
drift against timestamped native NOAA data over the KORD overlap.
"""

from __future__ import annotations

import csv
import json
import re
from datetime import datetime, timedelta, timezone
from pathlib import Path
from statistics import mean
from typing import Any

import requests


ROOT = Path(__file__).resolve().parent.parent.parent
EXTERNAL = ROOT / "data" / "external"
NATIVE = ROOT / "data" / "intraday_weather_model_backfill" / "noaa_native_snapshots_kord_v2.csv"
COMPARE_DIR = ROOT / "data" / "intraday_weather_model_backfill"
REPORT_DIR = ROOT / "reports" / "research" / "data_leakage_audit"
HISTORICAL_ENDPOINT = "https://historical-forecast-api.open-meteo.com/v1/forecast"


def parse_utc(value: str) -> datetime:
    return datetime.fromisoformat(value.replace("Z", "+00:00")).astimezone(timezone.utc)


def csv_row_count(path: Path) -> int:
    with path.open(newline="", encoding="utf-8") as handle:
        return sum(1 for _ in csv.DictReader(handle))


def legacy_corpus() -> dict[str, Any]:
    daily_paths = sorted(EXTERNAL.glob("openmeteo_*_models.csv"))
    hourly_paths = sorted((EXTERNAL / "ensemble_hourly").glob("ensemble_*_hourly.csv"))
    daily_rows = sum(csv_row_count(path) for path in daily_paths)
    hourly_rows = sum(csv_row_count(path) for path in hourly_paths)
    return {
        "daily_model_files": len(daily_paths),
        "daily_model_rows": daily_rows,
        "hourly_ensemble_files": len(hourly_paths),
        "hourly_ensemble_rows": hourly_rows,
        "rows_without_model_run_or_availability_timestamp": daily_rows + hourly_rows,
        "temporal_provenance_exposure_pct": 100.0,
    }


def dependent_research_scripts() -> int:
    pattern = re.compile(r"openmeteo_.*_models|ensemble_hourly|historical-forecast-api", re.IGNORECASE)
    return sum(
        bool(pattern.search(path.read_text(encoding="utf-8", errors="ignore")))
        for path in (ROOT / "scripts" / "research").glob("*.py")
    )


def source_comparison_stats() -> dict[str, Any]:
    results: dict[str, Any] = {}
    for path in sorted(COMPARE_DIR.glob("source_comparison_compare_*.csv")):
        diffs: list[float] = []
        with path.open(newline="", encoding="utf-8") as handle:
            for row in csv.DictReader(handle):
                value = row.get("temperature_diff_f", "")
                if value:
                    diffs.append(float(value))
        model = path.name.split("_compare_")[-1].split("_KORD")[0]
        results[model] = {
            "matched_hourly_values": len(diffs),
            "mean_abs_difference_f": round(mean(abs(value) for value in diffs), 4) if diffs else None,
            "max_abs_difference_f": round(max(abs(value) for value in diffs), 4) if diffs else None,
        }
    return results


def native_timing_stats() -> dict[str, Any]:
    static_lag_minutes = {"hrrr_conus": 105, "gfs_025": 360}
    values: dict[str, list[float]] = {model: [] for model in static_lag_minutes}
    too_early: dict[str, list[float]] = {model: [] for model in static_lag_minutes}
    with NATIVE.open(newline="", encoding="utf-8") as handle:
        for row in csv.DictReader(handle):
            model = row.get("model_key", "")
            if model not in static_lag_minutes or row.get("status") != "ok":
                continue
            actual_minutes = (parse_utc(row["model_availability_time_utc"]) - parse_utc(row["model_init_time_utc"])).total_seconds() / 60
            margin = static_lag_minutes[model] - actual_minutes
            values[model].append(margin)
            if margin < 0:
                too_early[model].append(-margin)
    return {
        model: {
            "native_rows": len(margins),
            "static_lag_minutes": static_lag_minutes[model],
            "mean_static_minus_actual_minutes": round(mean(margins), 2) if margins else None,
            "minimum_static_minus_actual_minutes": round(min(margins), 2) if margins else None,
            "rows_where_static_time_would_be_too_early": len(too_early[model]),
            "maximum_too_early_minutes": round(max(too_early[model]), 2) if too_early[model] else 0.0,
        }
        for model, margins in values.items()
    }


def historical_hrrr_vs_native() -> dict[str, Any]:
    native_rows: list[dict[str, str]] = []
    with NATIVE.open(newline="", encoding="utf-8") as handle:
        for row in csv.DictReader(handle):
            if row.get("model_key") == "hrrr_conus" and row.get("status") == "ok":
                native_rows.append(row)
    if not native_rows:
        return {"status": "no_native_hrrr_rows"}
    start = min(parse_utc(row["forecast_valid_time_utc"]) for row in native_rows).date().isoformat()
    end = max(parse_utc(row["forecast_valid_time_utc"]) for row in native_rows).date().isoformat()
    params = {
        "latitude": "41.9786",
        "longitude": "-87.9048",
        "start_date": start,
        "end_date": end,
        "hourly": "temperature_2m",
        "temperature_unit": "fahrenheit",
        "timezone": "GMT",
        "models": "ncep_hrrr_conus",
    }
    response = requests.get(HISTORICAL_ENDPOINT, params=params, timeout=90)
    response.raise_for_status()
    historical = response.json().get("hourly", {})
    lookup = {
        f"{time}:00Z": value
        for time, value in zip(historical.get("time", []), historical.get("temperature_2m", []))
        if value is not None
    }
    diffs = [
        float(row["temperature_2m_f"]) - float(lookup[row["forecast_valid_time_utc"]])
        for row in native_rows
        if row["forecast_valid_time_utc"] in lookup and row.get("temperature_2m_f") not in ("", None)
    ]
    return {
        "historical_model": "ncep_hrrr_conus",
        "native_rows_matched": len(diffs),
        "mean_abs_difference_f": round(mean(abs(value) for value in diffs), 4) if diffs else None,
        "max_abs_difference_f": round(max(abs(value) for value in diffs), 4) if diffs else None,
        "mean_signed_native_minus_historical_f": round(mean(diffs), 4) if diffs else None,
        "date_window_utc": {"start": start, "end": end},
    }


def main() -> int:
    REPORT_DIR.mkdir(parents=True, exist_ok=True)
    legacy = legacy_corpus()
    report = {
        "generated_at_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "definition": {
            "proven_future_value_leakage": "Cannot be inferred where no availability timestamp was stored.",
            "temporal_provenance_exposure": "Rows lacking model_init_time and availability_time; these cannot support as-of claims.",
        },
        "legacy_corpus": legacy,
        "research_scripts_referencing_legacy_forecast_corpora": dependent_research_scripts(),
        "native_vs_static_lag_sample": native_timing_stats(),
        "historical_forecast_vs_exact_single_run_existing_comparisons": source_comparison_stats(),
        "historical_forecast_vs_native_hrrr_overlap": historical_hrrr_vs_native(),
        "conclusion": {
            "proven_numerical_drift": "Reported in the comparison sections.",
            "proven_asof_leakage_rate": None,
            "reason_proven_asof_rate_is_unavailable": "Legacy rows did not store the information required to compare their availability to a decision timestamp.",
            "temporally_unverifiable_legacy_row_rate_pct": 100.0,
        },
    }
    output = REPORT_DIR / "legacy_forecast_leakage.json"
    output.write_text(json.dumps(report, indent=2, sort_keys=True), encoding="utf-8")
    print(json.dumps({"output": str(output.relative_to(ROOT)), "legacy_rows": legacy["rows_without_model_run_or_availability_timestamp"]}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
