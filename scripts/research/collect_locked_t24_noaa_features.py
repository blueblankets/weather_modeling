"""Collect only NOAA runs needed by the locked T-24 native policy.

Each event receives the latest conservative candidate run plus two older
fallback cycles.  The evaluator, not this collector, makes the final choice:
it requires a complete local-day extrema and uses the newest run whose actual
NOAA object timestamps are no later than the exact Kalshi decision candle.
"""

from __future__ import annotations

import argparse
import csv
import json
import sys
import time
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(Path(__file__).resolve().parent))
import collect_noaa_native_core_t24 as core  # noqa: E402
import collect_noaa_native_kord_intraday as native  # noqa: E402
from intraday_weather_model_collector import append_csv  # noqa: E402


POLICY_PATH = ROOT / "configs" / "locked_t24_native_policy.json"
CANDLE_PATH = ROOT / "data" / "market_candles" / "locked_t24_native" / "kalshi_exact_t24_candles.csv"
OUT_DIR = ROOT / "data" / "intraday_weather_model_backfill" / "locked_t24_native"
EXISTING_NATIVE_DIR = ROOT / "data" / "intraday_weather_model_backfill" / "noaa_native_core_t24"


def parse_time(value: str) -> datetime:
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    return (parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)).astimezone(timezone.utc)


def iso(value: datetime) -> str:
    return value.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def run_candidates(model: str, decision: datetime, fallback_cycles: int) -> list[datetime]:
    spec = native.MODEL_SPECS[model]
    latest = decision - timedelta(hours=spec["availability_selection_lag_hours"])
    latest = latest.replace(minute=0, second=0, microsecond=0)
    # Hourly HRRR cycles expose only a short trajectory in the archive.  A
    # daily high needs the entire local calendar day, so use its 6-hour cycles
    # (which expose 48 hours) rather than pretending a 19-hour cycle is a
    # complete daily forecast.
    cycle_hours = 6 if model == "hrrr_conus" else spec["run_step_hours"]
    latest -= timedelta(hours=latest.hour % cycle_hours)
    return [latest - timedelta(hours=cycle_hours * offset) for offset in range(fallback_cycles + 1)]


def planned_jobs(models: list[str], stations: set[str], fallback_cycles: int) -> list[tuple[str, str, datetime]]:
    jobs: set[tuple[str, str, datetime]] = set()
    with CANDLE_PATH.open(newline="", encoding="utf-8") as handle:
        for row in csv.DictReader(handle):
            if row.get("status") != "ok" or row.get("station") not in stations:
                continue
            decision = parse_time(row["decision_time_utc"])
            for model in models:
                for run in run_candidates(model, decision, fallback_cycles):
                    jobs.add((row["station"], model, run))
    return sorted(jobs, key=lambda row: (row[0], row[1], row[2]))


def daily_training_jobs(
    models: list[str], stations: set[str], start: date, end: date, fallback_cycles: int
) -> list[tuple[str, str, datetime]]:
    jobs: set[tuple[str, str, datetime]] = set()
    current = start
    while current <= end:
        for station in stations:
            local_midnight = datetime.combine(
                current, datetime.min.time(), tzinfo=core.ZoneInfo(core.TIMEZONES[station])
            )
            decision = local_midnight.astimezone(timezone.utc) - timedelta(minutes=1)
            for model in models:
                for run in run_candidates(model, decision, fallback_cycles):
                    jobs.add((station, model, run))
        current += timedelta(days=1)
    return sorted(jobs, key=lambda row: (row[0], row[1], row[2]))


def city_paths(station: str) -> tuple[Path, Path]:
    token = station.lower()
    return OUT_DIR / f"snapshots_{token}.csv", OUT_DIR / f"summary_{token}.csv"


def write_json(path: Path, body: dict[str, Any]) -> None:
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps(body, indent=2, sort_keys=True), encoding="utf-8")
    temporary.replace(path)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--fallback-cycles", type=int, default=2)
    parser.add_argument("--forecast-hours", type=int, default=48)
    parser.add_argument("--workers", type=int, default=24)
    parser.add_argument("--delay", type=float, default=0.02)
    parser.add_argument("--max-jobs", type=int, default=0)
    parser.add_argument("--include-daily-training", action="store_true")
    parser.add_argument("--training-start", default="2025-09-01")
    parser.add_argument("--training-end", default="2026-06-30")
    args = parser.parse_args()
    if not CANDLE_PATH.exists():
        raise FileNotFoundError(f"collect exact candles first: {CANDLE_PATH}")
    policy = json.loads(POLICY_PATH.read_text(encoding="utf-8"))
    stations = set(policy["stations"])
    models = list(policy["models"])
    jobs = planned_jobs(models, stations, args.fallback_cycles)
    if args.include_daily_training:
        training_jobs = daily_training_jobs(
            models,
            stations,
            date.fromisoformat(args.training_start),
            date.fromisoformat(args.training_end),
            args.fallback_cycles,
        )
        jobs = sorted(set(jobs) | set(training_jobs), key=lambda row: (row[0], row[1], row[2]))
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    complete: dict[str, set[tuple[str, str]]] = {}
    pending: list[tuple[str, str, datetime]] = []
    for station, model, run in jobs:
        if station not in complete:
            locked_complete = native.complete_runs(city_paths(station)[0], args.forecast_hours)
            # Existing rows are NOAA-native evidence too. The evaluator still
            # applies its own event-specific availability gate before use.
            existing_complete = native.complete_runs(
                EXISTING_NATIVE_DIR / f"snapshots_{station.lower()}.csv", args.forecast_hours
            )
            complete[station] = locked_complete | existing_complete
        if (model, iso(run)) not in complete[station]:
            pending.append((station, model, run))
    if args.max_jobs:
        pending = pending[:args.max_jobs]
    progress_path = OUT_DIR / "progress.json"
    progress: dict[str, Any] = {
        "status": "running", "started_at_utc": iso(datetime.now(timezone.utc)), "updated_at_utc": iso(datetime.now(timezone.utc)),
        "planned_jobs": len(jobs), "already_complete": len(jobs) - len(pending), "jobs_this_run": len(pending),
        "completed_this_run": 0, "successful_this_run": 0, "failed_this_run": 0,
    }
    write_json(progress_path, progress)
    started = time.monotonic()
    for index, (station, model, run) in enumerate(pending, start=1):
        rows, errors = core.collect_job(station, model, run, args.forecast_hours, args.workers)
        expected = native.available_forecast_hours(model, run, args.forecast_hours)
        status = "ok" if len(rows) == expected else "error"
        snapshot_path, summary_path = city_paths(station)
        append_csv(snapshot_path, native.OUTPUT_COLUMNS, rows)
        append_csv(summary_path, native.SUMMARY_COLUMNS, [{
            "station": station, "model_key": model, "run_time_utc": iso(run),
            "expected_forecast_hours": expected, "collected_forecast_hours": len(rows), "status": status, "error": errors,
        }])
        elapsed = max(time.monotonic() - started, 0.001)
        progress.update({
            "updated_at_utc": iso(datetime.now(timezone.utc)), "completed_this_run": index,
            "successful_this_run": progress["successful_this_run"] + int(status == "ok"),
            "failed_this_run": progress["failed_this_run"] + int(status != "ok"),
            "last_station": station, "last_model": model, "last_run_time_utc": iso(run),
            "estimated_remaining_seconds": round((elapsed / index) * (len(pending) - index)),
        })
        write_json(progress_path, progress)
        time.sleep(args.delay)
    progress.update({"status": "complete", "updated_at_utc": iso(datetime.now(timezone.utc)), "finished_at_utc": iso(datetime.now(timezone.utc)), "estimated_remaining_seconds": 0})
    write_json(progress_path, progress)
    print(json.dumps(progress, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
