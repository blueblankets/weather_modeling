"""Collect leakage-safe KORD HRRR/GFS forecast trajectories from NOAA GRIB.

Each forecast hour is read from the native NOAA archive and receives the
``Last-Modified`` header of its source GRIB object as its availability time.
Daily extrema are emitted only when every forecast hour in the calendar day is
present; their separate availability time is the latest source-object time.

Examples:
  # Small provenance smoke test (one HRRR run, six forecast hours)
  .venv/Scripts/python.exe scripts/research/collect_noaa_native_kord_intraday.py \
    --start 2026-04-23T00:00 --end 2026-04-23T00:00 --models hrrr_conus --forecast-hours 6

  # Causal market-relevant KORD collection
  .venv/Scripts/python.exe scripts/research/collect_noaa_native_kord_intraday.py \
    --from-kalshi-candles --models hrrr_conus,gfs_025 --forecast-hours 24
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import sys
import tempfile
import time
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import numpy as np
import requests
import xarray as xr

sys.path.insert(0, str(Path(__file__).resolve().parent))
from intraday_weather_model_collector import CORE_CITIES, SNAPSHOT_COLUMNS, append_csv  # noqa: E402


ROOT = Path(__file__).resolve().parent.parent.parent
OUT_DIR = ROOT / "data" / "intraday_weather_model_backfill"
OUT_DIR.mkdir(parents=True, exist_ok=True)

KORD = CORE_CITIES["KORD"]
KORD_TIMEZONE = ZoneInfo("America/Chicago")
HRRR_BASE = "https://noaa-hrrr-bdp-pds.s3.amazonaws.com"
GFS_BASE = "https://noaa-gfs-bdp-pds.s3.amazonaws.com"

MODEL_SPECS = {
    "hrrr_conus": {
        "provider": "NOAA",
        "model_param": "native_hrrr_conus",
        "run_step_hours": 1,
        "availability_selection_lag_hours": 3,
        "key": lambda run, lead: (
            f"hrrr.{run:%Y%m%d}/conus/hrrr.t{run:%H}z.wrfnatf{lead:02d}.grib2"
        ),
        "base": HRRR_BASE,
    },
    "gfs_025": {
        "provider": "NOAA",
        "model_param": "native_gfs_025",
        "run_step_hours": 6,
        "availability_selection_lag_hours": 6,
        "key": lambda run, lead: (
            f"gfs.{run:%Y%m%d}/{run:%H}/atmos/gfs.t{run:%H}z.pgrb2.0p25.f{lead:03d}"
        ),
        "base": GFS_BASE,
    },
}

EXTRA_COLUMNS = [
    "source_kind",
    "run_time_utc",
    "noaa_grib_url",
    "noaa_idx_url",
    "noaa_byte_range",
    "noaa_object_last_modified_utc",
    "daily_extrema_availability_time_utc",
    "daily_target_date_local",
    "availability_estimate_method",
]
OUTPUT_COLUMNS = SNAPSHOT_COLUMNS + EXTRA_COLUMNS
SUMMARY_COLUMNS = [
    "station",
    "model_key",
    "run_time_utc",
    "expected_forecast_hours",
    "collected_forecast_hours",
    "status",
    "error",
]


def write_json_atomic(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(f"{path.suffix}.tmp")
    serialized = json.dumps(payload, indent=2, sort_keys=True)
    # Windows readers (including Explorer/AV) can transiently hold the target
    # open.  A checkpoint contention must not discard an otherwise-complete
    # NOAA run or terminate the resumable collector.
    last_error: OSError | None = None
    for attempt in range(60):
        temporary.write_text(serialized, encoding="utf-8")
        try:
            temporary.replace(path)
            return
        except PermissionError as exc:
            last_error = exc
            time.sleep(min(0.05 * (attempt + 1), 0.5))
    raise last_error or RuntimeError(f"unable to update checkpoint {path}")


def iso_utc(value: datetime) -> str:
    return value.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def parse_utc(value: str) -> datetime:
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc).replace(minute=0, second=0, microsecond=0)


def parse_object_time(value: str | None) -> datetime:
    if not value:
        raise ValueError("NOAA GRIB response lacks Last-Modified")
    return parsedate_to_datetime(value).astimezone(timezone.utc)


def find_tmp2m_range(index_text: str) -> tuple[int, int]:
    lines = [line.strip() for line in index_text.splitlines() if line.strip()]
    for position, line in enumerate(lines):
        fields = line.split(":")
        if len(fields) >= 5 and fields[3] == "TMP" and fields[4] == "2 m above ground":
            start = int(fields[1])
            end = int(lines[position + 1].split(":")[1]) - 1 if position + 1 < len(lines) else -1
            return start, end
    raise ValueError("TMP at 2 m above ground not found in GRIB index")


def decode_kord_temp_f(payload: bytes) -> tuple[float, float, float]:
    with tempfile.TemporaryDirectory(prefix="noaa_kord_") as temp_dir:
        path = Path(temp_dir) / "tmp2m.grib2"
        path.write_bytes(payload)
        ds = xr.open_dataset(path, engine="cfgrib", backend_kwargs={"indexpath": ""})
        try:
            variable = next(iter(ds.data_vars))
            values = ds[variable].values
            lat = ds["latitude"].values
            lon = ds["longitude"].values
            if lat.ndim == 1 and lon.ndim == 1:
                y_idx = int(np.nanargmin(np.abs(lat - KORD["lat"])))
                lon_cmp = np.where(lon > 180, lon - 360, lon)
                x_idx = int(np.nanargmin(np.abs(lon_cmp - KORD["lon"])))
                kelvin = float(values[y_idx, x_idx])
                return (kelvin - 273.15) * 9 / 5 + 32, float(lat[y_idx]), float(lon_cmp[x_idx])
            lon_cmp = np.where(lon > 180, lon - 360, lon)
            distance2 = (lat - KORD["lat"]) ** 2 + (lon_cmp - KORD["lon"]) ** 2
            y_idx, x_idx = np.unravel_index(np.nanargmin(distance2), distance2.shape)
            kelvin = float(values[y_idx, x_idx])
            return (kelvin - 273.15) * 9 / 5 + 32, float(lat[y_idx, x_idx]), float(lon_cmp[y_idx, x_idx])
        finally:
            ds.close()


def download_forecast_hour(model_key: str, run_time: datetime, lead: int) -> dict[str, Any]:
    spec = MODEL_SPECS[model_key]
    key = spec["key"](run_time, lead)
    grib_url = f"{spec['base']}/{key}"
    idx_url = f"{grib_url}.idx"
    index_response = requests.get(idx_url, timeout=60)
    index_response.raise_for_status()
    start, end = find_tmp2m_range(index_response.content.decode("utf-8"))
    headers = {"Range": f"bytes={start}-" if end < 0 else f"bytes={start}-{end}"}
    grib_response = requests.get(grib_url, headers=headers, timeout=90)
    grib_response.raise_for_status()
    return {
        "lead": lead,
        "grib_url": grib_url,
        "idx_url": idx_url,
        "byte_range": f"{start}-{end if end >= 0 else ''}",
        "last_modified": parse_object_time(grib_response.headers.get("Last-Modified")),
        "raw_sha256": hashlib.sha256(grib_response.content).hexdigest(),
        "payload": grib_response.content,
    }


def decode_download(download: dict[str, Any]) -> dict[str, Any]:
    temp_f, grid_lat, grid_lon = decode_kord_temp_f(download.pop("payload"))
    download.update(
        {
            "temperature_2m_f": round(temp_f, 4),
            "grid_lat": round(grid_lat, 6),
            "grid_lon": round(grid_lon, 6),
        }
    )
    return download


def fetch_forecast_hour(model_key: str, run_time: datetime, lead: int) -> dict[str, Any]:
    return decode_download(download_forecast_hour(model_key, run_time, lead))


def complete_runs(path: Path, forecast_hours: int) -> set[tuple[str, str]]:
    if not path.exists():
        return set()
    leads: dict[tuple[str, str], set[int]] = defaultdict(set)
    with path.open(newline="", encoding="utf-8") as handle:
        for row in csv.DictReader(handle):
            if row.get("status") == "ok":
                leads[(row.get("model_key", ""), row.get("run_time_utc", ""))].add(int(row.get("forecast_horizon_hour", -1)))
    complete: set[tuple[str, str]] = set()
    for key, values in leads.items():
        model_key, run_text = key
        try:
            required = available_forecast_hours(model_key, parse_utc(run_text), forecast_hours)
        except Exception:
            continue
        if len(values) >= required:
            complete.add(key)
    return complete


def candle_selected_runs(model_key: str, start: datetime, end: datetime) -> list[datetime]:
    spec = MODEL_SPECS[model_key]
    selected: set[datetime] = set()
    path = ROOT / "data" / "market_candles" / "kalshi_strict_candles.csv"
    with path.open(newline="", encoding="utf-8") as handle:
        for row in csv.DictReader(handle):
            if row.get("series_ticker") != "KXLOWTCHI":
                continue
            if not (row.get("target_hours_before") or "").strip():
                continue
            raw = (row.get("candle_ts_utc") or "").strip()
            if not raw:
                continue
            candle = datetime.fromisoformat(raw.replace("Z", "+00:00"))
            if candle.tzinfo is None:
                candle = candle.replace(tzinfo=timezone.utc)
            candidate = (candle - timedelta(hours=spec["availability_selection_lag_hours"])).replace(
                minute=0, second=0, microsecond=0
            )
            candidate -= timedelta(hours=candidate.hour % spec["run_step_hours"])
            if start <= candidate <= end:
                selected.add(candidate)
    return sorted(selected)


def continuous_runs(model_key: str, start: datetime, end: datetime) -> list[datetime]:
    step = MODEL_SPECS[model_key]["run_step_hours"]
    current = start.replace(minute=0, second=0, microsecond=0)
    current -= timedelta(hours=current.hour % step)
    result = []
    while current <= end:
        result.append(current)
        current += timedelta(hours=step)
    return result


def available_forecast_hours(model_key: str, run_time: datetime, requested_hours: int) -> int:
    """Return NOAA's archived trajectory length for this model cycle."""
    if model_key == "hrrr_conus" and run_time.hour % 6 != 0:
        return min(requested_hours, 19)
    return requested_hours


def build_run_rows(
    model_key: str, run_time: datetime, requested_hours: int, workers: int
) -> tuple[list[dict[str, Any]], str]:
    forecast_hours = available_forecast_hours(model_key, run_time, requested_hours)
    spec = MODEL_SPECS[model_key]
    fetched: list[dict[str, Any]] = []
    errors: list[str] = []
    def download_lead(lead: int) -> tuple[int, dict[str, Any] | None, str]:
        try:
            return lead, download_forecast_hour(model_key, run_time, lead), ""
        except Exception as exc:
            return lead, None, repr(exc)

    with ThreadPoolExecutor(max_workers=max(1, workers)) as executor:
        for lead, item, error in executor.map(download_lead, range(forecast_hours)):
            if item is not None:
                try:
                    fetched.append(decode_download(item))
                except Exception as exc:
                    errors.append(f"f{lead:02d}: {exc!r}")
            else:
                errors.append(f"f{lead:02d}: {error}")

    by_day: dict[str, list[tuple[dict[str, Any], datetime]]] = defaultdict(list)
    for item in fetched:
        valid = run_time + timedelta(hours=item["lead"])
        by_day[valid.astimezone(KORD_TIMEZONE).strftime("%Y-%m-%d")].append((item, valid))
    extrema: dict[str, tuple[float, float, datetime]] = {}
    for day, entries in by_day.items():
        local_hours = {
            valid.astimezone(KORD_TIMEZONE).strftime("%Y-%m-%dT%H")
            for _, valid in entries
        }
        if len(entries) == 24 and len(local_hours) == 24:
            extrema[day] = (
                max(float(item["temperature_2m_f"]) for item, _ in entries),
                min(float(item["temperature_2m_f"]) for item, _ in entries),
                max(item["last_modified"] for item, _ in entries),
            )

    rows: list[dict[str, Any]] = []
    for item in fetched:
        valid = run_time + timedelta(hours=item["lead"])
        local_day = valid.astimezone(KORD_TIMEZONE).strftime("%Y-%m-%d")
        aggregate = extrema.get(local_day)
        available = item["last_modified"]
        rows.append(
            {
                "snapshot_id": f"noaa_native_{model_key}_{run_time:%Y%m%d_%H%M}",
                "queried_at_utc": iso_utc(available),
                "station": "KORD",
                "city_name": KORD["name"],
                "latitude": KORD["lat"],
                "longitude": KORD["lon"],
                "model_key": model_key,
                "provider": spec["provider"],
                "model_param": spec["model_param"],
                "metadata_id": spec["model_param"],
                "model_init_time_utc": iso_utc(run_time),
                "model_availability_time_utc": iso_utc(available),
                "model_modification_time_utc": iso_utc(available),
                "model_data_end_time_utc": "",
                "model_temporal_resolution_seconds": 3600,
                "model_update_interval_seconds": spec["run_step_hours"] * 3600,
                "forecast_valid_time_utc": iso_utc(valid),
                "forecast_horizon_hour": item["lead"],
                "target_date_utc": day,
                "temperature_2m_f": item["temperature_2m_f"],
                "relative_humidity_2m": "",
                "dewpoint_2m_f": "",
                "cloud_cover_pct": "",
                "wind_speed_10m_mph": "",
                "wind_direction_10m_deg": "",
                "pressure_msl_hpa": "",
                "daily_max_temp_f_for_target_date": round(aggregate[0], 4) if aggregate else "",
                "daily_min_temp_f_for_target_date": round(aggregate[1], 4) if aggregate else "",
                "source_endpoint": item["grib_url"],
                "forecast_url_hash": hashlib.sha256(item["grib_url"].encode("utf-8")).hexdigest(),
                "raw_response_sha256": item["raw_sha256"],
                "status": "ok",
                "error": "",
                "source_kind": "noaa_native_grib",
                "run_time_utc": iso_utc(run_time),
                "noaa_grib_url": item["grib_url"],
                "noaa_idx_url": item["idx_url"],
                "noaa_byte_range": item["byte_range"],
                "noaa_object_last_modified_utc": iso_utc(available),
                "daily_extrema_availability_time_utc": iso_utc(aggregate[2]) if aggregate else "",
                "daily_target_date_local": local_day,
                "availability_estimate_method": "noaa_s3_last_modified_per_forecast_hour",
            }
        )
    return rows, "; ".join(errors)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--start", default="2026-04-23T00:00")
    parser.add_argument("--end", default="2026-06-29T11:00")
    parser.add_argument("--models", default="hrrr_conus,gfs_025")
    parser.add_argument("--forecast-hours", type=int, default=24)
    parser.add_argument("--from-kalshi-candles", action="store_true")
    parser.add_argument("--max-runs", type=int, default=0)
    parser.add_argument("--delay", type=float, default=0.05)
    parser.add_argument("--workers", type=int, default=1, help="Concurrent independent GRIB slices per model run")
    parser.add_argument("--progress-file", default="", help="Durable JSON progress path for long-running collection")
    args = parser.parse_args()

    start, end = parse_utc(args.start), parse_utc(args.end)
    model_keys = [value.strip() for value in args.models.split(",") if value.strip()]
    if any(model not in MODEL_SPECS for model in model_keys):
        raise ValueError(f"models must be one of: {', '.join(MODEL_SPECS)}")
    if not 1 <= args.forecast_hours <= 49:
        raise ValueError("forecast-hours must be between 1 and 49")

    snapshot_path = OUT_DIR / "noaa_native_snapshots_kord_v2.csv"
    summary_path = OUT_DIR / "noaa_native_summary_kord_v2.csv"
    completed = complete_runs(snapshot_path, args.forecast_hours)
    jobs: list[tuple[str, datetime]] = []
    for model_key in model_keys:
        runs = candle_selected_runs(model_key, start, end) if args.from_kalshi_candles else continuous_runs(model_key, start, end)
        jobs.extend((model_key, run) for run in runs if (model_key, iso_utc(run)) not in completed)
    jobs.sort(key=lambda job: (job[0], job[1]))
    if args.max_runs:
        jobs = jobs[: args.max_runs]

    progress_path = Path(args.progress_file) if args.progress_file else OUT_DIR / "noaa_native_kord_progress.json"
    progress = {
        "started_at_utc": iso_utc(datetime.now(timezone.utc)),
        "updated_at_utc": iso_utc(datetime.now(timezone.utc)),
        "station": "KORD",
        "models": model_keys,
        "forecast_hours_requested": args.forecast_hours,
        "workers": args.workers,
        "run_selection": "kalshi_observed_candles" if args.from_kalshi_candles else "continuous",
        "total_jobs": len(jobs),
        "completed_jobs": 0,
        "successful_jobs": 0,
        "failed_jobs": 0,
        "last_run_time_utc": "",
        "last_model_key": "",
        "snapshot_csv": str(snapshot_path.relative_to(ROOT)),
        "summary_csv": str(summary_path.relative_to(ROOT)),
    }
    write_json_atomic(progress_path, progress)

    summaries: list[dict[str, Any]] = []
    for job_number, (model_key, run_time) in enumerate(jobs, start=1):
        expected_hours = available_forecast_hours(model_key, run_time, args.forecast_hours)
        rows, errors = build_run_rows(model_key, run_time, args.forecast_hours, args.workers)
        append_csv(snapshot_path, OUTPUT_COLUMNS, rows)
        status = "ok" if len(rows) == expected_hours else "error"
        summaries.append(
            {
                "station": "KORD",
                "model_key": model_key,
                "run_time_utc": iso_utc(run_time),
                "expected_forecast_hours": expected_hours,
                "collected_forecast_hours": len(rows),
                "status": status,
                "error": errors,
            }
        )
        append_csv(summary_path, SUMMARY_COLUMNS, [summaries[-1]])
        progress.update(
            {
                "updated_at_utc": iso_utc(datetime.now(timezone.utc)),
                "completed_jobs": job_number,
                "successful_jobs": progress["successful_jobs"] + (status == "ok"),
                "failed_jobs": progress["failed_jobs"] + (status != "ok"),
                "last_run_time_utc": iso_utc(run_time),
                "last_model_key": model_key,
            }
        )
        write_json_atomic(progress_path, progress)
        time.sleep(args.delay)

    manifest = {
        "generated_at_utc": iso_utc(datetime.now(timezone.utc)),
        "station": "KORD",
        "models": model_keys,
        "run_selection": "kalshi_observed_candles" if args.from_kalshi_candles else "continuous",
        "jobs_attempted": len(jobs),
        "successful_runs": sum(row["status"] == "ok" for row in summaries),
        "snapshot_csv": str(snapshot_path.relative_to(ROOT)),
        "summary_csv": str(summary_path.relative_to(ROOT)),
        "asof_rule": "temperature_2m_f requires model_availability_time_utc <= candle timestamp; daily extrema require daily_extrema_availability_time_utc <= candle timestamp.",
    }
    progress.update({"updated_at_utc": iso_utc(datetime.now(timezone.utc)), "finished_at_utc": iso_utc(datetime.now(timezone.utc))})
    write_json_atomic(progress_path, progress)
    (OUT_DIR / "noaa_native_manifest_kord_v2.json").write_text(json.dumps(manifest, indent=2, sort_keys=True), encoding="utf-8")
    print(json.dumps(manifest, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
