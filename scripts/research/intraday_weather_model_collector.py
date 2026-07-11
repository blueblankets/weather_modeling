"""
intraday_weather_model_collector.py
====================================
Collect live intraday weather-model forecast snapshots for Kalshi temperature
market assimilation research.

Why this exists:
  The repo has 1-minute Kalshi market data, but model data is mostly daily
  summaries. This collector records the weather side at collection time:
  model run metadata + hourly forecast trajectories, suitable for later joins
  against market snapshots by timestamp.

Outputs:
  data/intraday_weather_model/snapshots_YYYYMMDD.csv
  data/intraday_weather_model/snapshot_summary_YYYYMMDD.csv
  data/intraday_weather_model/model_metadata_YYYYMMDD.jsonl
  data/intraday_weather_model/collector_state.json

Example:
  .venv/Scripts/python.exe scripts/research/intraday_weather_model_collector.py --once
  .venv/Scripts/python.exe scripts/research/intraday_weather_model_collector.py --poll-interval 60

Notes:
  - This is a live collector, not a historical backfill.
  - Open-Meteo metadata timestamps are recorded from static meta.json endpoints.
  - Forecast values are fetched from Open-Meteo model endpoints using explicit
    model identifiers when supported.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import sys
import time
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import requests


ROOT = Path(__file__).resolve().parent.parent.parent
OUT_DIR = ROOT / "data" / "intraday_weather_model"
OUT_DIR.mkdir(parents=True, exist_ok=True)

FORECAST_ENDPOINTS = {
    "gfs": "https://api.open-meteo.com/v1/gfs",
    "forecast": "https://api.open-meteo.com/v1/forecast",
}

META_BASE = "https://api.open-meteo.com/data/{model_id}/static/meta.json"

# Core KXHIGH stations. Coordinates are airport/station approximations already
# used elsewhere in the repo.
CORE_CITIES = {
    "KLAX": {"lat": 33.9425, "lon": -118.4081, "name": "Los Angeles"},
    "KBOS": {"lat": 42.3656, "lon": -71.0096, "name": "Boston"},
    "KDCA": {"lat": 38.8521, "lon": -77.0377, "name": "Washington DC"},
    "KATL": {"lat": 33.6407, "lon": -84.4277, "name": "Atlanta"},
    "KSFO": {"lat": 37.6213, "lon": -122.3790, "name": "San Francisco"},
    "KNYC": {"lat": 40.7789, "lon": -73.9692, "name": "New York City"},
    "KPHL": {"lat": 39.8719, "lon": -75.2411, "name": "Philadelphia"},
    "KHOU": {"lat": 29.6453, "lon": -95.2789, "name": "Houston"},
    "KPHX": {"lat": 33.4342, "lon": -112.0116, "name": "Phoenix"},
    "KMIA": {"lat": 25.7932, "lon": -80.2906, "name": "Miami"},
    "KDEN": {"lat": 39.8561, "lon": -104.6737, "name": "Denver"},
    "KSEA": {"lat": 47.4502, "lon": -122.3088, "name": "Seattle"},
    "KORD": {"lat": 41.9786, "lon": -87.9048, "name": "Chicago O'Hare"},
}


@dataclass(frozen=True)
class ModelConfig:
    model_key: str
    provider: str
    endpoint_key: str
    model_param: str
    metadata_id: str
    cadence: str
    notes: str


MODELS = [
    ModelConfig(
        model_key="hrrr_conus",
        provider="NOAA",
        endpoint_key="gfs",
        model_param="ncep_hrrr_conus",
        metadata_id="ncep_hrrr_conus",
        cadence="hourly",
        notes="NOAA HRRR CONUS high-resolution feed via Open-Meteo GFS & HRRR API",
    ),
    ModelConfig(
        model_key="nbm_conus",
        provider="NOAA",
        endpoint_key="gfs",
        model_param="ncep_nbm_conus",
        metadata_id="ncep_nbm_conus",
        cadence="hourly",
        notes="NOAA National Blend of Models CONUS feed",
    ),
    ModelConfig(
        model_key="gfs_013",
        provider="NOAA",
        endpoint_key="gfs",
        model_param="ncep_gfs013",
        metadata_id="ncep_gfs013",
        cadence="6-hourly",
        notes="NOAA GFS 0.11 degree feed",
    ),
    ModelConfig(
        model_key="gfs_025",
        provider="NOAA",
        endpoint_key="gfs",
        model_param="ncep_gfs025",
        metadata_id="ncep_gfs025",
        cadence="6-hourly",
        notes="NOAA GFS 0.25 degree feed",
    ),
    ModelConfig(
        model_key="icon_global",
        provider="DWD",
        endpoint_key="forecast",
        model_param="dwd_icon",
        metadata_id="dwd_icon",
        cadence="6-hourly",
        notes="DWD ICON global feed",
    ),
    ModelConfig(
        model_key="gem_global",
        provider="CMC",
        endpoint_key="forecast",
        model_param="cmc_gem_gdps_15km",
        metadata_id="cmc_gem_gdps_15km",
        cadence="12-hourly",
        notes="Canadian GDPS/GEM global feed",
    ),
    ModelConfig(
        model_key="ecmwf_ifs025",
        provider="ECMWF",
        endpoint_key="forecast",
        model_param="ecmwf_ifs025",
        metadata_id="ecmwf_ifs025",
        cadence="6-hourly",
        notes="ECMWF IFS 0.25 degree feed",
    ),
]

HOURLY_VARS = [
    "temperature_2m",
    "relative_humidity_2m",
    "dewpoint_2m",
    "cloud_cover",
    "wind_speed_10m",
    "wind_direction_10m",
    "pressure_msl",
]

SNAPSHOT_COLUMNS = [
    "snapshot_id",
    "queried_at_utc",
    "station",
    "city_name",
    "latitude",
    "longitude",
    "model_key",
    "provider",
    "model_param",
    "metadata_id",
    "model_init_time_utc",
    "model_availability_time_utc",
    "model_modification_time_utc",
    "model_data_end_time_utc",
    "model_temporal_resolution_seconds",
    "model_update_interval_seconds",
    "forecast_valid_time_utc",
    "forecast_horizon_hour",
    "target_date_utc",
    "temperature_2m_f",
    "relative_humidity_2m",
    "dewpoint_2m_f",
    "cloud_cover_pct",
    "wind_speed_10m_mph",
    "wind_direction_10m_deg",
    "pressure_msl_hpa",
    "daily_max_temp_f_for_target_date",
    "daily_min_temp_f_for_target_date",
    "source_endpoint",
    "forecast_url_hash",
    "raw_response_sha256",
    "status",
    "error",
]

SUMMARY_COLUMNS = [
    "snapshot_id",
    "queried_at_utc",
    "station",
    "model_key",
    "model_init_time_utc",
    "model_availability_time_utc",
    "forecast_rows",
    "forecast_start_utc",
    "forecast_end_utc",
    "today_max_f",
    "tomorrow_max_f",
    "day2_max_f",
    "status",
    "error",
]


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def iso_utc(dt: datetime | None = None) -> str:
    return (dt or utc_now()).strftime("%Y-%m-%dT%H:%M:%SZ")


def epoch_to_iso(value: Any) -> str:
    if value is None:
        return ""
    try:
        return datetime.fromtimestamp(float(value), tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    except (TypeError, ValueError, OSError):
        return ""


def append_csv(path: Path, fieldnames: list[str], rows: list[dict]) -> None:
    if not rows:
        return
    file_exists = path.exists()
    with path.open("a", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames, extrasaction="ignore")
        if not file_exists:
            writer.writeheader()
        writer.writerows(rows)


def append_jsonl(path: Path, rows: list[dict]) -> None:
    if not rows:
        return
    with path.open("a", encoding="utf-8") as f:
        for row in rows:
            f.write(json.dumps(row, sort_keys=True) + "\n")


def fetch_json(
    url: str,
    params: dict | None = None,
    timeout: int = 45,
    attempts: int = 3,
    backoff_seconds: float = 2.0,
) -> tuple[dict | list | None, str, str, int, str]:
    prepared = requests.Request("GET", url, params=params).prepare()
    final_url = prepared.url or url
    url_hash = hashlib.sha256(final_url.encode("utf-8")).hexdigest()
    last_sha = ""
    last_status = 0
    last_error = ""

    for attempt in range(1, attempts + 1):
        try:
            r = requests.get(url, params=params, timeout=timeout)
            body = r.content
            last_sha = hashlib.sha256(body).hexdigest()
            last_status = r.status_code
            if r.status_code == 200:
                return r.json(), last_sha, url_hash, r.status_code, ""
            last_error = r.text[:500]
        except Exception as exc:
            last_error = repr(exc)

        if attempt < attempts:
            time.sleep(backoff_seconds * attempt)

    return None, last_sha, url_hash, last_status, last_error


def fetch_metadata(model: ModelConfig) -> tuple[dict, dict]:
    url = META_BASE.format(model_id=model.metadata_id)
    data, sha, url_hash, status_code, error = fetch_json(url, timeout=30)
    meta = data if isinstance(data, dict) else {}
    normalized = {
        "model_key": model.model_key,
        "metadata_id": model.metadata_id,
        "metadata_url": url,
        "metadata_url_hash": url_hash,
        "metadata_sha256": sha,
        "metadata_status_code": status_code,
        "metadata_error": error,
        "model_init_time_utc": epoch_to_iso(meta.get("last_run_initialisation_time")),
        "model_availability_time_utc": epoch_to_iso(meta.get("last_run_availability_time")),
        "model_modification_time_utc": epoch_to_iso(meta.get("last_run_modification_time")),
        "model_data_end_time_utc": epoch_to_iso(meta.get("data_end_time")),
        "model_temporal_resolution_seconds": meta.get("temporal_resolution_seconds", ""),
        "model_update_interval_seconds": meta.get("update_interval_seconds", ""),
    }
    return normalized, meta


def fetch_forecast(city_code: str, city: dict, model: ModelConfig, forecast_hours: int) -> tuple[dict | None, str, str, str]:
    url = FORECAST_ENDPOINTS[model.endpoint_key]
    params = {
        "latitude": city["lat"],
        "longitude": city["lon"],
        "hourly": ",".join(HOURLY_VARS),
        "temperature_unit": "fahrenheit",
        "wind_speed_unit": "mph",
        "timezone": "GMT",
        "forecast_hours": forecast_hours,
        "models": model.model_param,
    }
    data, sha, url_hash, _status_code, error = fetch_json(url, params=params, timeout=45)
    if error:
        return None, sha, url_hash, error
    if not isinstance(data, dict):
        return None, sha, url_hash, "non-dict forecast response"
    return data, sha, url_hash, ""


def values_for_hour(hourly: dict, var_name: str, index: int) -> Any:
    vals = hourly.get(var_name, [])
    if index < len(vals):
        return vals[index]
    return None


def daily_temp_lookup(times: list[str], temps: list[Any]) -> dict[str, dict[str, Any]]:
    by_date: dict[str, list[float]] = {}
    for t, temp in zip(times, temps):
        if temp is None:
            continue
        try:
            val = float(temp)
        except (TypeError, ValueError):
            continue
        by_date.setdefault(t[:10], []).append(val)
    return {
        d: {"max": max(vals), "min": min(vals)}
        for d, vals in by_date.items()
        if vals
    }


def build_rows_for_forecast(
    snapshot_id: str,
    queried_at: str,
    city_code: str,
    city: dict,
    model: ModelConfig,
    metadata: dict,
    forecast: dict,
    raw_sha: str,
    url_hash: str,
) -> tuple[list[dict], dict]:
    hourly = forecast.get("hourly", {})
    times = hourly.get("time", [])
    temps = hourly.get("temperature_2m", [])
    daily = daily_temp_lookup(times, temps)
    rows: list[dict] = []

    for i, valid_time in enumerate(times):
        target_date = valid_time[:10]
        rows.append(
            {
                "snapshot_id": snapshot_id,
                "queried_at_utc": queried_at,
                "station": city_code,
                "city_name": city["name"],
                "latitude": city["lat"],
                "longitude": city["lon"],
                "model_key": model.model_key,
                "provider": model.provider,
                "model_param": model.model_param,
                "metadata_id": model.metadata_id,
                **metadata,
                "forecast_valid_time_utc": f"{valid_time}:00Z" if len(valid_time) == 16 else valid_time,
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
                "source_endpoint": FORECAST_ENDPOINTS[model.endpoint_key],
                "forecast_url_hash": url_hash,
                "raw_response_sha256": raw_sha,
                "status": "ok",
                "error": "",
            }
        )

    summary = {
        "snapshot_id": snapshot_id,
        "queried_at_utc": queried_at,
        "station": city_code,
        "model_key": model.model_key,
        "model_init_time_utc": metadata.get("model_init_time_utc", ""),
        "model_availability_time_utc": metadata.get("model_availability_time_utc", ""),
        "forecast_rows": len(rows),
        "forecast_start_utc": rows[0]["forecast_valid_time_utc"] if rows else "",
        "forecast_end_utc": rows[-1]["forecast_valid_time_utc"] if rows else "",
        "today_max_f": daily.get(queried_at[:10], {}).get("max"),
        "tomorrow_max_f": daily.get(next_date_str(queried_at[:10], 1), {}).get("max"),
        "day2_max_f": daily.get(next_date_str(queried_at[:10], 2), {}).get("max"),
        "status": "ok",
        "error": "",
    }
    return rows, summary


def next_date_str(date_str: str, offset_days: int) -> str:
    dt = datetime.strptime(date_str, "%Y-%m-%d")
    return (dt + timedelta(days=offset_days)).strftime("%Y-%m-%d")


def write_state(state_path: Path, state: dict) -> None:
    tmp = state_path.with_suffix(".tmp")
    tmp.write_text(json.dumps(state, indent=2, sort_keys=True), encoding="utf-8")
    tmp.replace(state_path)


def collect_once(city_codes: list[str], model_keys: list[str], forecast_hours: int, delay: float) -> dict:
    queried_at = iso_utc()
    snapshot_id = f"wxmodel_{queried_at.replace(':', '').replace('-', '').replace('T', '_').replace('Z', '')}"
    day = queried_at[:10].replace("-", "")
    snapshot_path = OUT_DIR / f"snapshots_{day}.csv"
    summary_path = OUT_DIR / f"snapshot_summary_{day}.csv"
    metadata_path = OUT_DIR / f"model_metadata_{day}.jsonl"

    selected_models = [m for m in MODELS if m.model_key in model_keys]
    metadata_by_key: dict[str, dict] = {}
    raw_meta_rows: list[dict] = []
    for model in selected_models:
        normalized, raw = fetch_metadata(model)
        metadata_by_key[model.model_key] = normalized
        raw_meta_rows.append(
            {
                "snapshot_id": snapshot_id,
                "queried_at_utc": queried_at,
                "model_key": model.model_key,
                "metadata_id": model.metadata_id,
                "normalized": normalized,
                "raw": raw,
            }
        )
        time.sleep(delay)

    append_jsonl(metadata_path, raw_meta_rows)

    all_rows: list[dict] = []
    summary_rows: list[dict] = []
    errors: list[dict] = []

    for city_code in city_codes:
        city = CORE_CITIES[city_code]
        for model in selected_models:
            metadata = metadata_by_key.get(model.model_key, {})
            forecast, raw_sha, url_hash, error = fetch_forecast(city_code, city, model, forecast_hours)
            if error or forecast is None:
                err_row = {
                    "snapshot_id": snapshot_id,
                    "queried_at_utc": queried_at,
                    "station": city_code,
                    "model_key": model.model_key,
                    "model_init_time_utc": metadata.get("model_init_time_utc", ""),
                    "model_availability_time_utc": metadata.get("model_availability_time_utc", ""),
                    "forecast_rows": 0,
                    "forecast_start_utc": "",
                    "forecast_end_utc": "",
                    "today_max_f": "",
                    "tomorrow_max_f": "",
                    "day2_max_f": "",
                    "status": "error",
                    "error": error,
                }
                summary_rows.append(err_row)
                errors.append(err_row)
            else:
                rows, summary = build_rows_for_forecast(
                    snapshot_id,
                    queried_at,
                    city_code,
                    city,
                    model,
                    metadata,
                    forecast,
                    raw_sha,
                    url_hash,
                )
                all_rows.extend(rows)
                summary_rows.append(summary)
            time.sleep(delay)

    append_csv(snapshot_path, SNAPSHOT_COLUMNS, all_rows)
    append_csv(summary_path, SUMMARY_COLUMNS, summary_rows)

    state = {
        "last_snapshot_id": snapshot_id,
        "last_queried_at_utc": queried_at,
        "last_snapshot_rows": len(all_rows),
        "last_summary_rows": len(summary_rows),
        "last_error_count": len(errors),
        "cities": city_codes,
        "models": model_keys,
        "forecast_hours": forecast_hours,
        "outputs": {
            "snapshot_csv": str(snapshot_path.relative_to(ROOT)),
            "summary_csv": str(summary_path.relative_to(ROOT)),
            "metadata_jsonl": str(metadata_path.relative_to(ROOT)),
        },
        "sources": {
            "open_meteo_docs": "https://open-meteo.com/en/docs",
            "open_meteo_gfs_hrrr_docs": "https://open-meteo.com/en/docs/gfs-api",
            "open_meteo_model_updates": "https://open-meteo.com/en/docs/model-updates",
        },
    }
    write_state(OUT_DIR / "collector_state.json", state)
    return state


def parse_csv_arg(value: str, allowed: set[str], label: str) -> list[str]:
    items = [x.strip().upper() if label == "cities" else x.strip() for x in value.split(",") if x.strip()]
    unknown = [x for x in items if x not in allowed]
    if unknown:
        raise ValueError(f"Unknown {label}: {unknown}. Allowed: {sorted(allowed)}")
    return items


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--once", action="store_true", help="Collect one snapshot and exit")
    parser.add_argument("--poll-interval", type=float, default=60.0, help="Minutes between snapshots")
    parser.add_argument("--forecast-hours", type=int, default=72)
    parser.add_argument("--cities", default=",".join(CORE_CITIES.keys()))
    parser.add_argument(
        "--models",
        default="hrrr_conus,nbm_conus,gfs_013",
        help="Comma-separated model keys. Add gfs_025,icon_global,gem_global,ecmwf_ifs025 if desired.",
    )
    parser.add_argument("--delay", type=float, default=0.1, help="Delay between API calls in seconds")
    args = parser.parse_args()

    cities = parse_csv_arg(args.cities, set(CORE_CITIES.keys()), "cities")
    models = parse_csv_arg(args.models, {m.model_key for m in MODELS}, "models")

    print(
        f"Collecting intraday weather model snapshots: cities={len(cities)}, "
        f"models={models}, forecast_hours={args.forecast_hours}",
        flush=True,
    )

    while True:
        try:
            state = collect_once(cities, models, args.forecast_hours, args.delay)
            print(
                f"[{state['last_queried_at_utc']}] wrote {state['last_snapshot_rows']} rows "
                f"({state['last_error_count']} errors)",
                flush=True,
            )
        except Exception as exc:
            print(f"ERROR: {exc}", file=sys.stderr, flush=True)
            if args.once:
                return 1

        if args.once:
            return 0
        time.sleep(max(1.0, args.poll_interval * 60.0))


if __name__ == "__main__":
    raise SystemExit(main())
