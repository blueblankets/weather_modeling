"""Resumable NOAA-native HRRR/GFS collection for all core T-24 model inputs.

The collector selects one conservative, availability-lagged NOAA run per UTC
day and station, reads only the TMP:2m GRIB byte range, and preserves the
source object's S3 Last-Modified timestamp.  It intentionally uses the
already-proven single-station GRIB decoder, while writing one append-only file
per station so resume state cannot mix cities.
"""

from __future__ import annotations

import argparse
import csv
import json
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import sys

ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(Path(__file__).resolve().parent))
import collect_noaa_native_kord_intraday as native  # noqa: E402
from intraday_weather_model_collector import CORE_CITIES, append_csv  # noqa: E402


OUT_DIR = ROOT / "data" / "intraday_weather_model_backfill" / "noaa_native_core_t24"
TIMEZONES = {
    "KLAX": "America/Los_Angeles", "KBOS": "America/New_York", "KDCA": "America/New_York",
    "KATL": "America/New_York", "KSFO": "America/Los_Angeles", "KNYC": "America/New_York",
    "KPHL": "America/New_York", "KHOU": "America/Chicago", "KPHX": "America/Phoenix",
    "KMIA": "America/New_York", "KDEN": "America/Denver", "KSEA": "America/Los_Angeles",
    "KORD": "America/Chicago",
}


def iso(value: datetime) -> str:
    return value.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def parse(value: str) -> datetime:
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def write_progress(path: Path, payload: dict[str, Any]) -> None:
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps(payload, indent=2, sort_keys=True), encoding="utf-8")
    temporary.replace(path)


def daily_runs(model_key: str, start: datetime, end: datetime, decision_hour: int) -> list[datetime]:
    spec = native.MODEL_SPECS[model_key]
    current_day = start.date()
    end_day = end.date()
    runs: list[datetime] = []
    while current_day <= end_day:
        decision = datetime(current_day.year, current_day.month, current_day.day, decision_hour, tzinfo=timezone.utc)
        candidate = decision - timedelta(hours=spec["availability_selection_lag_hours"])
        candidate = candidate.replace(minute=0, second=0, microsecond=0)
        candidate -= timedelta(hours=candidate.hour % spec["run_step_hours"])
        runs.append(candidate)
        current_day += timedelta(days=1)
    return runs


def station_catalog(path: Path | None) -> dict[str, dict[str, Any]]:
    if path is None:
        return {
            station: {**details, "timezone": TIMEZONES[station]}
            for station, details in CORE_CITIES.items()
        }
    payload = json.loads(path.read_text(encoding="utf-8"))
    raw = payload.get("stations", payload)
    required = {"lat", "lon", "name", "timezone"}
    catalog: dict[str, dict[str, Any]] = {}
    for station, details in raw.items():
        missing = required - set(details)
        if missing:
            raise ValueError(
                f"station {station} missing configuration keys {sorted(missing)}"
            )
        catalog[station] = {
            "lat": float(details["lat"]),
            "lon": float(details["lon"]),
            "name": str(details["name"]),
            "timezone": str(details["timezone"]),
        }
    if not catalog:
        raise ValueError("station configuration is empty")
    return catalog


def paths_for(station: str, out_dir: Path) -> tuple[Path, Path]:
    token = station.lower()
    return (
        out_dir / f"snapshots_{token}.csv",
        out_dir / f"summary_{token}.csv",
    )


def rewrite_city_rows(
    rows: list[dict[str, Any]],
    station: str,
    catalog: dict[str, dict[str, Any]],
) -> None:
    city = catalog[station]
    for row in rows:
        row["snapshot_id"] = f"noaa_native_{station}_{row['model_key']}_{row['run_time_utc'].replace(':', '').replace('-', '')}"
        row["station"] = station
        row["city_name"] = city["name"]
        row["latitude"] = city["lat"]
        row["longitude"] = city["lon"]


def collect_job(
    station: str,
    model_key: str,
    run_time: datetime,
    forecast_hours: int,
    workers: int,
    catalog: dict[str, dict[str, Any]],
) -> tuple[list[dict[str, Any]], str]:
    # The established native collector's decoder uses these module globals for
    # grid-point selection and local-day extrema.  Set them once per job.
    native.KORD = catalog[station]
    native.KORD_TIMEZONE = ZoneInfo(catalog[station]["timezone"])
    rows, errors = native.build_run_rows(model_key, run_time, forecast_hours, workers)
    rewrite_city_rows(rows, station, catalog)
    return rows, errors


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--start", default="2025-06-01T00:00")
    parser.add_argument("--end", default="2026-06-30T00:00")
    parser.add_argument("--stations", default="")
    parser.add_argument("--station-config", type=Path)
    parser.add_argument("--models", default="hrrr_conus,gfs_025")
    parser.add_argument("--decision-hour-utc", type=int, default=8)
    parser.add_argument("--forecast-hours", type=int, default=48)
    parser.add_argument("--workers", type=int, default=24)
    parser.add_argument("--delay", type=float, default=0.02)
    parser.add_argument("--output-dir", type=Path, default=OUT_DIR)
    parser.add_argument("--progress-file", type=Path)
    args = parser.parse_args()

    if not 0 <= args.decision_hour_utc <= 23:
        raise ValueError("decision hour must be between 0 and 23")
    if not 1 <= args.forecast_hours <= 49:
        raise ValueError("forecast hours must be between 1 and 49")
    catalog = station_catalog(args.station_config)
    stations = [
        value.strip() for value in args.stations.split(",") if value.strip()
    ] or list(catalog)
    models = [value.strip() for value in args.models.split(",") if value.strip()]
    unknown_stations = sorted(set(stations) - set(catalog))
    unknown_models = sorted(set(models) - set(native.MODEL_SPECS))
    if unknown_stations or unknown_models:
        raise ValueError(f"unknown stations={unknown_stations}, models={unknown_models}")

    start, end = parse(args.start), parse(args.end)
    out_dir = args.output_dir
    out_dir.mkdir(parents=True, exist_ok=True)
    progress_path = args.progress_file or out_dir / "progress.json"
    all_jobs: list[tuple[str, str, datetime]] = []
    skipped_complete = 0
    for station in stations:
        snapshot_path, _ = paths_for(station, out_dir)
        completed = native.complete_runs(snapshot_path, args.forecast_hours)
        for model_key in models:
            for run_time in daily_runs(model_key, start, end, args.decision_hour_utc):
                key = (model_key, iso(run_time))
                if key in completed:
                    skipped_complete += 1
                else:
                    all_jobs.append((station, model_key, run_time))
    all_jobs.sort(key=lambda job: (job[0], job[1], job[2]))

    total_requested = len(all_jobs) + skipped_complete
    progress: dict[str, Any] = {
        "started_at_utc": iso(datetime.now(timezone.utc)),
        "updated_at_utc": iso(datetime.now(timezone.utc)),
        "status": "running",
        "stations": stations,
        "models": models,
        "start": iso(start),
        "end": iso(end),
        "decision_hour_utc": args.decision_hour_utc,
        "forecast_hours_requested": args.forecast_hours,
        "workers": args.workers,
        "jobs_total": total_requested,
        "jobs_already_complete": skipped_complete,
        "jobs_remaining_at_start": len(all_jobs),
        "jobs_completed_this_run": 0,
        "jobs_succeeded_this_run": 0,
        "jobs_failed_this_run": 0,
        "last_station": "",
        "last_model_key": "",
        "last_run_time_utc": "",
        "estimated_remaining_seconds": None,
        "output_directory": (
            str(out_dir.relative_to(ROOT))
            if out_dir.is_relative_to(ROOT)
            else str(out_dir)
        ),
    }
    write_progress(progress_path, progress)
    started = time.monotonic()

    for position, (station, model_key, run_time) in enumerate(all_jobs, start=1):
        snapshot_path, summary_path = paths_for(station, out_dir)
        expected = native.available_forecast_hours(model_key, run_time, args.forecast_hours)
        rows, errors = collect_job(
            station,
            model_key,
            run_time,
            args.forecast_hours,
            args.workers,
            catalog,
        )
        append_csv(snapshot_path, native.OUTPUT_COLUMNS, rows)
        status = "ok" if len(rows) == expected else "error"
        append_csv(summary_path, native.SUMMARY_COLUMNS, [{
            "station": station,
            "model_key": model_key,
            "run_time_utc": iso(run_time),
            "expected_forecast_hours": expected,
            "collected_forecast_hours": len(rows),
            "status": status,
            "error": errors,
        }])
        elapsed = max(time.monotonic() - started, 0.001)
        avg_seconds = elapsed / position
        progress.update({
            "updated_at_utc": iso(datetime.now(timezone.utc)),
            "jobs_completed_this_run": position,
            "jobs_succeeded_this_run": progress["jobs_succeeded_this_run"] + (status == "ok"),
            "jobs_failed_this_run": progress["jobs_failed_this_run"] + (status != "ok"),
            "last_station": station,
            "last_model_key": model_key,
            "last_run_time_utc": iso(run_time),
            "estimated_remaining_seconds": round(avg_seconds * (len(all_jobs) - position)),
        })
        write_progress(progress_path, progress)
        time.sleep(args.delay)

    progress.update({
        "status": "complete",
        "updated_at_utc": iso(datetime.now(timezone.utc)),
        "finished_at_utc": iso(datetime.now(timezone.utc)),
        "estimated_remaining_seconds": 0,
    })
    write_progress(progress_path, progress)
    print(json.dumps(progress, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
