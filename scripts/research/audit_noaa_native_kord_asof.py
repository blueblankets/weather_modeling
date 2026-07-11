"""Strict integrity audit for the native KORD NOAA/Kalshi feature path."""

from __future__ import annotations

import csv
import json
from datetime import datetime, timezone
from pathlib import Path


ROOT = Path(__file__).resolve().parent.parent.parent
DATA_DIR = ROOT / "data" / "intraday_weather_model_backfill"
SNAPSHOTS = DATA_DIR / "noaa_native_snapshots_kord_canonical.csv"
ASOF_FEATURES = DATA_DIR / "kord_noaa_asof_daily_features_v2.csv"
OUT = ROOT / "reports" / "research" / "intraday_weather_model_data_quality" / "kord_noaa_native_asof_audit.json"


def parse_time(value: str) -> datetime:
    return datetime.fromisoformat(value.replace("Z", "+00:00")).astimezone(timezone.utc)


def main() -> int:
    counts = {
        "native_snapshot_rows": 0,
        "invalid_native_rows": 0,
        "daily_aggregate_rows": 0,
        "asof_feature_rows": 0,
        "future_daily_feature_violations": 0,
    }
    examples: list[dict[str, str]] = []
    with SNAPSHOTS.open(newline="", encoding="utf-8") as handle:
        for row in csv.DictReader(handle):
            counts["native_snapshot_rows"] += 1
            try:
                init = parse_time(row["model_init_time_utc"])
                available = parse_time(row["model_availability_time_utc"])
                object_time = parse_time(row["noaa_object_last_modified_utc"])
                valid = parse_time(row["forecast_valid_time_utc"])
                valid_row = (
                    row["source_kind"] == "noaa_native_grib"
                    and row["availability_estimate_method"] == "noaa_s3_last_modified_per_forecast_hour"
                    and available == object_time
                    and init <= available
                    and init <= valid
                )
                daily_time = row.get("daily_extrema_availability_time_utc", "")
                if daily_time:
                    counts["daily_aggregate_rows"] += 1
                    valid_row = valid_row and bool(row.get("daily_target_date_local")) and parse_time(daily_time) >= available
                if not valid_row:
                    raise ValueError("row violates native source/timing contract")
            except Exception as exc:
                counts["invalid_native_rows"] += 1
                if len(examples) < 20:
                    examples.append({"kind": "invalid_native_row", "snapshot_id": row.get("snapshot_id", ""), "error": repr(exc)})

    with ASOF_FEATURES.open(newline="", encoding="utf-8") as handle:
        for row in csv.DictReader(handle):
            counts["asof_feature_rows"] += 1
            candle = parse_time(row["candle_ts_utc"])
            available = parse_time(row["daily_extrema_availability_time_utc"])
            if available > candle:
                counts["future_daily_feature_violations"] += 1
                if len(examples) < 20:
                    examples.append({"kind": "future_daily_feature", "candle": row["candle_ts_utc"], "available": row["daily_extrema_availability_time_utc"]})

    certified = (
        counts["native_snapshot_rows"] > 0
        and counts["invalid_native_rows"] == 0
        and counts["asof_feature_rows"] > 0
        and counts["future_daily_feature_violations"] == 0
    )
    report = {
        "certified_native_kord_asof_path": certified,
        "policy": {
            "hourly": "model_availability_time_utc <= candle_ts_utc",
            "daily_extrema": "daily_extrema_availability_time_utc <= candle_ts_utc",
            "source": "availability must equal NOAA S3 object's Last-Modified header",
        },
        "counts": counts,
        "examples": examples,
    }
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(report, indent=2, sort_keys=True), encoding="utf-8")
    print(json.dumps({"certified_native_kord_asof_path": certified, "output": str(OUT.relative_to(ROOT))}, indent=2))
    return 0 if certified else 2


if __name__ == "__main__":
    raise SystemExit(main())
