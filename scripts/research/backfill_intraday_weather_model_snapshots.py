"""
backfill_intraday_weather_model_snapshots.py
============================================
Backfill historical intraday weather-model snapshots for Kalshi weather-market
research using Open-Meteo's Single Runs API.

This fills the historical side of the live collector:
  - one row per station/model run/forecast-valid hour
  - model_init_time_utc from the requested run
  - queried_at_utc set to an estimated model availability time, so rows can be
    forward-filled onto historical Kalshi candle/orderbook timestamps

Important limitation:
  Open-Meteo Single Runs currently covers model runs from 2026-04-02 onward.
  Earlier exact run-by-run backfills require decoding NOAA archive GRIB files.

Examples:
  .venv/Scripts/python.exe scripts/research/backfill_intraday_weather_model_snapshots.py --start 2026-04-23 --end 2026-04-23 --cities KORD,KNYC --models hrrr_conus,gfs_013
  .venv/Scripts/python.exe scripts/research/backfill_intraday_weather_model_snapshots.py --from-market-candles --end 2026-06-29 --models hrrr_conus,nbm_conus,gfs_013
  .venv/Scripts/python.exe scripts/research/backfill_intraday_weather_model_snapshots.py --compare-sources --compare-city KORD --compare-model gfs_013 --compare-run 2026-04-23T00:00
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import requests

sys.path.insert(0, str(Path(__file__).resolve().parent))
from intraday_weather_model_collector import (  # noqa: E402
    CORE_CITIES,
    HOURLY_VARS,
    MODELS,
    SNAPSHOT_COLUMNS,
    SUMMARY_COLUMNS,
    append_csv,
    daily_temp_lookup,
    parse_csv_arg,
    values_for_hour,
)


ROOT = Path(__file__).resolve().parent.parent.parent
OUT_DIR = ROOT / "data" / "intraday_weather_model_backfill"
OUT_DIR.mkdir(parents=True, exist_ok=True)

SINGLE_RUNS_ENDPOINT = "https://single-runs-api.open-meteo.com/v1/forecast"
HISTORICAL_FORECAST_ENDPOINT = "https://historical-forecast-api.open-meteo.com/v1/forecast"
SINGLE_RUNS_MIN_RUN = datetime(2026, 4, 2, tzinfo=timezone.utc)

# Conservative availability estimates. Open-Meteo exposes current run metadata,
# but not historical per-run availability timestamps.
AVAILABILITY_LAG_MINUTES = {
    "hrrr_conus": 105,
    "nbm_conus": 75,
    "gfs_013": 360,
    "gfs_025": 360,
}

SINGLE_RUN_STEP_HOURS = {
    "hrrr_conus": 3,
    "nbm_conus": 3,
    "gfs_013": 6,
    "gfs_025": 6,
}

BACKFILL_EXTRA_COLUMNS = [
    "backfill_collected_at_utc",
    "source_kind",
    "run_time_utc",
    "synthetic_snapshot_time_utc",
    "availability_lag_minutes",
    "availability_estimate_method",
    "api_location_index",
]

BACKFILL_COLUMNS = SNAPSHOT_COLUMNS + BACKFILL_EXTRA_COLUMNS
BACKFILL_SUMMARY_COLUMNS = SUMMARY_COLUMNS + [
    "source_kind",
    "run_time_utc",
    "synthetic_snapshot_time_utc",
    "availability_lag_minutes",
    "availability_estimate_method",
]

COMPARE_COLUMNS = [
    "comparison_id",
    "station",
    "model_key",
    "run_time_utc",
    "forecast_valid_time_utc",
    "single_run_temperature_2m_f",
    "historical_forecast_temperature_2m_f",
    "temperature_diff_f",
    "single_run_source_hash",
    "historical_forecast_source_hash",
    "status",
]


def iso_utc(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def parse_utc(value: str) -> datetime:
    text = value.strip()
    if len(text) == 10:
        text = f"{text}T00:00:00Z"
    text = text.replace("Z", "+00:00")
    dt = datetime.fromisoformat(text)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc).replace(minute=0, second=0, microsecond=0)


def csv_sha(url: str, params: dict[str, Any]) -> tuple[str, str]:
    prepared = requests.Request("GET", url, params=params).prepare()
    final_url = prepared.url or url
    return final_url, hashlib.sha256(final_url.encode("utf-8")).hexdigest()


def fetch_json(url: str, params: dict[str, Any], timeout: int = 60) -> tuple[Any, str, str, str]:
    final_url, url_hash = csv_sha(url, params)
    last_error = ""
    last_sha = ""
    for attempt in range(1, 4):
        try:
            r = requests.get(url, params=params, timeout=timeout)
            last_sha = hashlib.sha256(r.content).hexdigest()
            if r.status_code == 200:
                return r.json(), last_sha, url_hash, ""
            last_error = r.text[:500]
        except Exception as exc:
            last_error = repr(exc)
        if attempt < 3:
            time.sleep(2.0 * attempt)
    return None, last_sha, url_hash, last_error


def market_candle_window() -> tuple[datetime | None, datetime | None]:
    dates: list[datetime] = []
    for path in (ROOT / "data" / "raw").glob("*_prices.csv"):
        with path.open(newline="", encoding="utf-8") as f:
            reader = csv.DictReader(f)
            if "candle_ts_utc" not in (reader.fieldnames or []):
                continue
            for row in reader:
                raw = (row.get("candle_ts_utc") or "").strip()
                if not raw:
                    continue
                for text in (raw.replace("Z", "+00:00"), raw):
                    try:
                        dt = datetime.fromisoformat(text)
                        if dt.tzinfo is None:
                            dt = dt.replace(tzinfo=timezone.utc)
                        dates.append(dt.astimezone(timezone.utc))
                        break
                    except ValueError:
                        continue
    if not dates:
        return None, None
    return min(dates), max(dates)


SERIES_TO_STATION = {
    "KXHIGHNY": "KNYC",
    "KXHIGHTSFO": "KSFO",
    "KXLOWTSFO": "KSFO",
    "KXLOWTCHI": "KORD",
    "KXLOWTLAX": "KLAX",
}


def observed_market_runs(
    city_codes: list[str], model_keys: list[str], start: datetime, end: datetime
) -> dict[str, set[datetime]]:
    """Select only the newest conservative run observable at a candle time.

    This avoids collecting model runs that cannot be joined to any local
    high-frequency market observation.  Timestamp strings in the raw Kalshi
    files are named ``*_utc``; the separate leakage audit still requires their
    provenance to be certified before strict research use.
    """
    selected: dict[str, set[datetime]] = {model_key: set() for model_key in model_keys}
    eligible_cities = set(city_codes)
    for path in (ROOT / "data" / "raw").glob("*_prices.csv"):
        with path.open(newline="", encoding="utf-8") as f:
            for row in csv.DictReader(f):
                station = SERIES_TO_STATION.get((row.get("series_ticker") or "").strip())
                if station not in eligible_cities:
                    continue
                raw = (row.get("candle_ts_utc") or "").strip()
                if not raw:
                    continue
                try:
                    candle_time = datetime.fromisoformat(raw.replace("Z", "+00:00"))
                    if candle_time.tzinfo is None:
                        candle_time = candle_time.replace(tzinfo=timezone.utc)
                    candle_time = candle_time.astimezone(timezone.utc)
                except ValueError:
                    continue
                for model_key in model_keys:
                    lag = AVAILABILITY_LAG_MINUTES.get(model_key, 360)
                    candidate = (candle_time - timedelta(minutes=lag)).replace(minute=0, second=0, microsecond=0)
                    step = run_step_hours(model_key)
                    candidate -= timedelta(hours=candidate.hour % step)
                    if start <= candidate <= end:
                        selected[model_key].add(candidate)
    return selected


def model_by_key(model_key: str):
    for model in MODELS:
        if model.model_key == model_key:
            return model
    raise KeyError(model_key)


def run_step_hours(model_key: str) -> int:
    return SINGLE_RUN_STEP_HOURS.get(model_key, 1 if model_by_key(model_key).cadence == "hourly" else 6)


def iter_runs(start: datetime, end: datetime, model_key: str) -> list[datetime]:
    step = run_step_hours(model_key)
    cur = start.replace(minute=0, second=0, microsecond=0)
    if step == 6:
        cur -= timedelta(hours=cur.hour % 6)
        if cur < start:
            cur += timedelta(hours=6)
    runs: list[datetime] = []
    while cur <= end:
        runs.append(cur)
        cur += timedelta(hours=step)
    return runs


def estimated_availability(run_time: datetime, model_key: str) -> tuple[datetime, int, str]:
    lag = AVAILABILITY_LAG_MINUTES.get(model_key, 360)
    return (
        run_time + timedelta(minutes=lag),
        lag,
        "static_lag_by_model_from_current_open_meteo_metadata",
    )


def completed_run_keys(summary_path: Path, expected_cities: set[str]) -> set[tuple[str, str]]:
    """Return runs with one successful summary row for every requested city.

    The historical API backfill can take a while.  Skipping only fully-complete
    runs makes retries idempotent without treating partial/error runs as done.
    """
    if not summary_path.exists():
        return set()

    cities_by_run: dict[tuple[str, str], set[str]] = {}
    with summary_path.open(newline="", encoding="utf-8") as f:
        for row in csv.DictReader(f):
            if row.get("status") != "ok":
                continue
            model_key = (row.get("model_key") or "").strip()
            run_time = (row.get("run_time_utc") or row.get("model_init_time_utc") or "").strip()
            city = (row.get("station") or "").strip()
            if model_key and run_time and city:
                cities_by_run.setdefault((model_key, run_time), set()).add(city)

    return {
        run_key
        for run_key, cities in cities_by_run.items()
        if expected_cities.issubset(cities)
    }


def single_run_params(city_codes: list[str], model_key: str, run_time: datetime, forecast_hours: int) -> dict[str, Any]:
    model = model_by_key(model_key)
    cities = [CORE_CITIES[c] for c in city_codes]
    return {
        "latitude": ",".join(str(c["lat"]) for c in cities),
        "longitude": ",".join(str(c["lon"]) for c in cities),
        "hourly": ",".join(HOURLY_VARS),
        "temperature_unit": "fahrenheit",
        "wind_speed_unit": "mph",
        "timezone": "GMT",
        "forecast_hours": forecast_hours,
        "models": model.model_param,
        "run": run_time.strftime("%Y-%m-%dT%H:%M"),
    }


def normalize_location_payload(payload: Any) -> list[dict]:
    if isinstance(payload, list):
        return [p for p in payload if isinstance(p, dict)]
    if isinstance(payload, dict):
        return [payload]
    return []


def build_rows(
    city_code: str,
    city: dict,
    model_key: str,
    run_time: datetime,
    availability_time: datetime,
    lag_minutes: int,
    lag_method: str,
    payload: dict,
    raw_sha: str,
    url_hash: str,
    collected_at: str,
    location_index: int,
) -> tuple[list[dict], dict]:
    model = model_by_key(model_key)
    hourly = payload.get("hourly", {})
    times = hourly.get("time", [])
    temps = hourly.get("temperature_2m", [])
    daily = daily_temp_lookup(times, temps)
    run_iso = iso_utc(run_time)
    availability_iso = iso_utc(availability_time)
    snapshot_id = f"wxmodel_backfill_{model_key}_{run_time.strftime('%Y%m%d_%H%M')}"
    rows: list[dict] = []

    for i, valid_time in enumerate(times):
        target_date = valid_time[:10]
        valid_iso = f"{valid_time}:00Z" if len(valid_time) == 16 else valid_time
        rows.append(
            {
                "snapshot_id": snapshot_id,
                "queried_at_utc": availability_iso,
                "station": city_code,
                "city_name": city["name"],
                "latitude": city["lat"],
                "longitude": city["lon"],
                "model_key": model.model_key,
                "provider": model.provider,
                "model_param": model.model_param,
                "metadata_id": model.metadata_id,
                "model_init_time_utc": run_iso,
                "model_availability_time_utc": availability_iso,
                "model_modification_time_utc": "",
                "model_data_end_time_utc": "",
                "model_temporal_resolution_seconds": 3600,
                "model_update_interval_seconds": 3600 * run_step_hours(model_key),
                "forecast_valid_time_utc": valid_iso,
                "forecast_horizon_hour": i,
                "target_date_utc": target_date,
                "temperature_2m_f": values_for_hour(hourly, "temperature_2m", i),
                "relative_humidity_2m": values_for_hour(hourly, "relative_humidity_2m", i),
                "dewpoint_2m_f": values_for_hour(hourly, "dewpoint_2m", i),
                "cloud_cover_pct": values_for_hour(hourly, "cloud_cover", i),
                "wind_speed_10m_mph": values_for_hour(hourly, "wind_speed_10m", i),
                "wind_direction_10m_deg": values_for_hour(hourly, "wind_direction_10m", i),
                "pressure_msl_hpa": values_for_hour(hourly, "pressure_msl", i),
                "daily_max_temp_f_for_target_date": daily.get(target_date, {}).get("max"),
                "daily_min_temp_f_for_target_date": daily.get(target_date, {}).get("min"),
                "source_endpoint": SINGLE_RUNS_ENDPOINT,
                "forecast_url_hash": url_hash,
                "raw_response_sha256": raw_sha,
                "status": "ok",
                "error": "",
                "backfill_collected_at_utc": collected_at,
                "source_kind": "open_meteo_single_runs",
                "run_time_utc": run_iso,
                "synthetic_snapshot_time_utc": availability_iso,
                "availability_lag_minutes": lag_minutes,
                "availability_estimate_method": lag_method,
                "api_location_index": location_index,
            }
        )

    summary = {
        "snapshot_id": snapshot_id,
        "queried_at_utc": availability_iso,
        "station": city_code,
        "model_key": model_key,
        "model_init_time_utc": run_iso,
        "model_availability_time_utc": availability_iso,
        "forecast_rows": len(rows),
        "forecast_start_utc": rows[0]["forecast_valid_time_utc"] if rows else "",
        "forecast_end_utc": rows[-1]["forecast_valid_time_utc"] if rows else "",
        "today_max_f": daily.get(availability_iso[:10], {}).get("max"),
        "tomorrow_max_f": daily.get((availability_time + timedelta(days=1)).strftime("%Y-%m-%d"), {}).get("max"),
        "day2_max_f": daily.get((availability_time + timedelta(days=2)).strftime("%Y-%m-%d"), {}).get("max"),
        "status": "ok",
        "error": "",
        "source_kind": "open_meteo_single_runs",
        "run_time_utc": run_iso,
        "synthetic_snapshot_time_utc": availability_iso,
        "availability_lag_minutes": lag_minutes,
        "availability_estimate_method": lag_method,
    }
    return rows, summary


def collect_backfill(
    start: datetime,
    end: datetime,
    city_codes: list[str],
    model_keys: list[str],
    forecast_hours: int,
    delay: float,
    max_runs: int | None,
    resume: bool,
    workers: int,
    explicit_runs: dict[str, set[datetime]] | None = None,
) -> dict:
    collected_at = datetime.now(timezone.utc)
    collected_iso = iso_utc(collected_at)
    day = collected_at.strftime("%Y%m%d")
    snapshot_path = OUT_DIR / f"single_runs_snapshots_{day}.csv"
    summary_path = OUT_DIR / f"single_runs_summary_{day}.csv"
    state_path = OUT_DIR / "backfill_state.json"
    errors: list[dict] = []
    total_rows = 0
    total_summaries = 0
    attempted_runs = 0
    skipped_completed_runs = 0

    if start < SINGLE_RUNS_MIN_RUN:
        start = SINGLE_RUNS_MIN_RUN

    completed_runs = completed_run_keys(summary_path, set(city_codes)) if resume else set()

    run_jobs: list[tuple[str, datetime]] = []
    for model_key in model_keys:
        candidate_runs = explicit_runs.get(model_key, set()) if explicit_runs is not None else iter_runs(start, end, model_key)
        for run_time in sorted(candidate_runs):
            if (model_key, iso_utc(run_time)) in completed_runs:
                skipped_completed_runs += 1
                continue
            if max_runs is not None and len(run_jobs) >= max_runs:
                break
            run_jobs.append((model_key, run_time))

    def fetch_run(job: tuple[str, datetime]):
        model_key, run_time = job
        params = single_run_params(city_codes, model_key, run_time, forecast_hours)
        return (model_key, run_time, *fetch_json(SINGLE_RUNS_ENDPOINT, params))

    with ThreadPoolExecutor(max_workers=max(1, workers)) as executor:
        for model_key, run_time, payload, raw_sha, url_hash, error in executor.map(fetch_run, run_jobs):
            attempted_runs += 1
            availability_time, lag_minutes, lag_method = estimated_availability(run_time, model_key)
            if error:
                for city_code in city_codes:
                    err = {
                        "snapshot_id": f"wxmodel_backfill_{model_key}_{run_time.strftime('%Y%m%d_%H%M')}",
                        "queried_at_utc": iso_utc(availability_time),
                        "station": city_code,
                        "model_key": model_key,
                        "model_init_time_utc": iso_utc(run_time),
                        "model_availability_time_utc": iso_utc(availability_time),
                        "forecast_rows": 0,
                        "forecast_start_utc": "",
                        "forecast_end_utc": "",
                        "today_max_f": "",
                        "tomorrow_max_f": "",
                        "day2_max_f": "",
                        "status": "error",
                        "error": error,
                        "source_kind": "open_meteo_single_runs",
                        "run_time_utc": iso_utc(run_time),
                        "synthetic_snapshot_time_utc": iso_utc(availability_time),
                        "availability_lag_minutes": lag_minutes,
                        "availability_estimate_method": lag_method,
                    }
                    errors.append(err)
                append_csv(summary_path, BACKFILL_SUMMARY_COLUMNS, errors[-len(city_codes) :])
                if delay:
                    time.sleep(delay)
                continue

            locations = normalize_location_payload(payload)
            run_rows: list[dict] = []
            run_summaries: list[dict] = []
            for idx, city_code in enumerate(city_codes):
                if idx >= len(locations):
                    continue
                rows, summary = build_rows(
                    city_code,
                    CORE_CITIES[city_code],
                    model_key,
                    run_time,
                    availability_time,
                    lag_minutes,
                    lag_method,
                    locations[idx],
                    raw_sha,
                    url_hash,
                    collected_iso,
                    idx,
                )
                run_rows.extend(rows)
                run_summaries.append(summary)
            append_csv(snapshot_path, BACKFILL_COLUMNS, run_rows)
            append_csv(summary_path, BACKFILL_SUMMARY_COLUMNS, run_summaries)
            total_rows += len(run_rows)
            total_summaries += len(run_summaries)
            if delay:
                time.sleep(delay)

    state = {
        "backfill_collected_at_utc": collected_iso,
        "requested_start_utc": iso_utc(start),
        "requested_end_utc": iso_utc(end),
        "single_runs_min_run_utc": iso_utc(SINGLE_RUNS_MIN_RUN),
        "cities": city_codes,
        "models": model_keys,
        "selection": "market_observed_runs" if explicit_runs is not None else "continuous_runs",
        "forecast_hours": forecast_hours,
        "attempted_model_runs": attempted_runs,
        "skipped_completed_model_runs": skipped_completed_runs,
        "snapshot_rows": total_rows,
        "summary_rows": total_summaries,
        "error_rows": len(errors),
        "outputs": {
            "snapshot_csv": str(snapshot_path.relative_to(ROOT)),
            "summary_csv": str(summary_path.relative_to(ROOT)),
        },
        "sources": {
            "single_runs_api": "https://open-meteo.com/en/docs/single-runs-api",
            "historical_forecast_api": "https://open-meteo.com/en/docs/historical-forecast-api",
            "noaa_hrrr_archive": "https://registry.opendata.aws/noaa-hrrr-pds/",
            "noaa_gfs_archive": "https://registry.opendata.aws/noaa-gfs-bdp-pds/",
        },
    }
    state_path.write_text(json.dumps(state, indent=2, sort_keys=True), encoding="utf-8")
    return state


def compare_sources(city_code: str, model_key: str, run_time: datetime, forecast_hours: int) -> dict:
    city = CORE_CITIES[city_code]
    model = model_by_key(model_key)
    comparison_id = f"compare_{model_key}_{city_code}_{run_time.strftime('%Y%m%d_%H%M')}"
    single_params = single_run_params([city_code], model_key, run_time, forecast_hours)
    single_payload, single_sha, _, single_error = fetch_json(SINGLE_RUNS_ENDPOINT, single_params)
    start_date = run_time.strftime("%Y-%m-%d")
    end_date = (run_time + timedelta(hours=forecast_hours - 1)).strftime("%Y-%m-%d")
    hist_params = {
        "latitude": city["lat"],
        "longitude": city["lon"],
        "start_date": start_date,
        "end_date": end_date,
        "hourly": "temperature_2m",
        "temperature_unit": "fahrenheit",
        "timezone": "GMT",
        "models": model.model_param,
    }
    hist_payload, hist_sha, _, hist_error = fetch_json(HISTORICAL_FORECAST_ENDPOINT, hist_params)
    rows: list[dict] = []
    if single_error or hist_error:
        rows.append(
            {
                "comparison_id": comparison_id,
                "station": city_code,
                "model_key": model_key,
                "run_time_utc": iso_utc(run_time),
                "forecast_valid_time_utc": "",
                "status": f"single_error={single_error}; historical_error={hist_error}",
            }
        )
    else:
        single_hourly = normalize_location_payload(single_payload)[0].get("hourly", {})
        hist_hourly = hist_payload.get("hourly", {}) if isinstance(hist_payload, dict) else {}
        hist_lookup = dict(zip(hist_hourly.get("time", []), hist_hourly.get("temperature_2m", [])))
        for valid_time, single_temp in zip(
            single_hourly.get("time", []),
            single_hourly.get("temperature_2m", []),
        ):
            hist_temp = hist_lookup.get(valid_time)
            diff = ""
            if single_temp is not None and hist_temp is not None:
                diff = round(float(single_temp) - float(hist_temp), 4)
            rows.append(
                {
                    "comparison_id": comparison_id,
                    "station": city_code,
                    "model_key": model_key,
                    "run_time_utc": iso_utc(run_time),
                    "forecast_valid_time_utc": f"{valid_time}:00Z",
                    "single_run_temperature_2m_f": single_temp,
                    "historical_forecast_temperature_2m_f": hist_temp,
                    "temperature_diff_f": diff,
                    "single_run_source_hash": single_sha,
                    "historical_forecast_source_hash": hist_sha,
                    "status": "ok",
                }
            )
    out = OUT_DIR / f"source_comparison_{comparison_id}.csv"
    append_csv(out, COMPARE_COLUMNS, rows)
    diffs = [float(r["temperature_diff_f"]) for r in rows if r.get("temperature_diff_f") not in ("", None)]
    return {
        "comparison_id": comparison_id,
        "rows": len(rows),
        "non_null_diffs": len(diffs),
        "mean_abs_diff_f": round(sum(abs(x) for x in diffs) / len(diffs), 4) if diffs else None,
        "max_abs_diff_f": round(max(abs(x) for x in diffs), 4) if diffs else None,
        "output": str(out.relative_to(ROOT)),
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--start", default="")
    parser.add_argument("--end", default="")
    parser.add_argument("--from-market-candles", action="store_true")
    parser.add_argument("--only-market-observed-runs", action="store_true", help="Collect only newest runs usable at local candle timestamps")
    parser.add_argument("--cities", default=",".join(CORE_CITIES.keys()))
    parser.add_argument("--models", default="hrrr_conus,nbm_conus,gfs_013")
    parser.add_argument("--forecast-hours", type=int, default=48)
    parser.add_argument("--delay", type=float, default=0.2)
    parser.add_argument("--max-runs", type=int, default=0, help="Limit model runs for pilot jobs; 0 means no limit")
    parser.add_argument("--no-resume", action="store_true", help="Re-fetch runs already completed in today's output files")
    parser.add_argument("--workers", type=int, default=1, help="Concurrent API requests; use a small value to respect the public endpoint")
    parser.add_argument("--compare-sources", action="store_true")
    parser.add_argument("--compare-city", default="KORD")
    parser.add_argument("--compare-model", default="gfs_013")
    parser.add_argument("--compare-run", default="2026-04-23T00:00")
    args = parser.parse_args()

    cities = parse_csv_arg(args.cities, set(CORE_CITIES.keys()), "cities")
    models = parse_csv_arg(args.models, {m.model_key for m in MODELS}, "models")

    if args.compare_sources:
        result = compare_sources(
            args.compare_city.upper(),
            args.compare_model,
            parse_utc(args.compare_run),
            args.forecast_hours,
        )
        print(json.dumps(result, indent=2, sort_keys=True))
        return 0

    if args.from_market_candles:
        start, end = market_candle_window()
        if start is None or end is None:
            print("No candle_ts_utc rows found in data/raw/*_prices.csv", file=sys.stderr)
            return 1
    else:
        if not args.start or not args.end:
            print("Provide --start/--end or use --from-market-candles", file=sys.stderr)
            return 1
        start = parse_utc(args.start)
        end = parse_utc(args.end)

    explicit_runs = None
    if args.only_market_observed_runs:
        explicit_runs = observed_market_runs(cities, models, start, end)

    max_runs = args.max_runs if args.max_runs > 0 else None
    state = collect_backfill(
        start,
        end,
        cities,
        models,
        args.forecast_hours,
        args.delay,
        max_runs,
        resume=not args.no_resume,
        workers=args.workers,
        explicit_runs=explicit_runs,
    )
    print(json.dumps(state, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
