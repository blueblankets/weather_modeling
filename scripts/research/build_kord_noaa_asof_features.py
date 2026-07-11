"""Materialize a fail-closed KORD Kalshi/NOAA as-of feature panel.

Only documented Kalshi API candle rows are considered.  A NOAA daily high/low
feature is admitted only when its *daily* availability timestamp is no later
than the candle, preventing a daily aggregate from leaking a GRIB hour that
was published later.
"""

from __future__ import annotations

import csv
import json
from datetime import datetime, timezone
from pathlib import Path


ROOT = Path(__file__).resolve().parent.parent.parent
RAW_PATH = ROOT / "data" / "market_candles" / "kalshi_strict_candles.csv"
NATIVE_PATH = ROOT / "data" / "intraday_weather_model_backfill" / "noaa_native_snapshots_kord_canonical.csv"
OUT_DIR = ROOT / "data" / "intraday_weather_model_backfill"
OUT_PATH = OUT_DIR / "kord_noaa_asof_daily_features_v2.csv"
MANIFEST_PATH = OUT_DIR / "kord_noaa_asof_daily_features_manifest_v2.json"

FIELDS = [
    "event_date_local",
    "candle_ts_utc",
    "event_ticker",
    "model_key",
    "model_init_time_utc",
    "daily_extrema_availability_time_utc",
    "daily_max_temp_f",
    "daily_min_temp_f",
    "source_kind",
    "noaa_grib_url",
]


def parse_candle(value: str) -> datetime:
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if parsed.tzinfo is None:
        # The multi-city collector formats Kalshi end_period_ts in UTC without Z.
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def parse_utc(value: str) -> datetime:
    return datetime.fromisoformat(value.replace("Z", "+00:00")).astimezone(timezone.utc)


def admitted_candles() -> list[dict[str, str]]:
    unique: dict[tuple[str, str], dict[str, str]] = {}
    with RAW_PATH.open(newline="", encoding="utf-8") as handle:
        for row in csv.DictReader(handle):
            if row.get("series_ticker") != "KXLOWTCHI":
                continue
            if not (row.get("target_hours_before") or "").strip():
                continue
            timestamp = (row.get("candle_ts_utc") or "").strip()
            event_date = (row.get("event_date") or "").strip()
            if not timestamp or not event_date:
                continue
            parse_candle(timestamp)
            unique[(event_date, timestamp)] = row
    return sorted(unique.values(), key=lambda row: (row["event_date"], row["candle_ts_utc"]))


def main() -> int:
    snapshots: list[dict[str, str]] = []
    with NATIVE_PATH.open(newline="", encoding="utf-8") as handle:
        for row in csv.DictReader(handle):
            if row.get("status") != "ok" or not row.get("daily_extrema_availability_time_utc"):
                continue
            if not row.get("daily_target_date_local"):
                continue
            snapshots.append(row)

    rows: list[dict[str, str]] = []
    rejected_future_availability = 0
    missing_feature = 0
    for candle in admitted_candles():
        candle_time = parse_candle(candle["candle_ts_utc"])
        candidates = [
            row
            for row in snapshots
            if row["daily_target_date_local"] == candle["event_date"]
        ]
        admissible = [
            row
            for row in candidates
            if parse_utc(row["daily_extrema_availability_time_utc"]) <= candle_time
        ]
        rejected_future_availability += len(candidates) - len(admissible)
        if not admissible:
            missing_feature += 1
            continue
        newest_by_model: dict[str, dict[str, str]] = {}
        for row in admissible:
            key = row["model_key"]
            if key not in newest_by_model or row["model_init_time_utc"] > newest_by_model[key]["model_init_time_utc"]:
                newest_by_model[key] = row
        for model_key, row in newest_by_model.items():
            rows.append(
                {
                    "event_date_local": candle["event_date"],
                    "candle_ts_utc": candle_time.strftime("%Y-%m-%dT%H:%M:%SZ"),
                    "event_ticker": candle.get("event_ticker", ""),
                    "model_key": model_key,
                    "model_init_time_utc": row["model_init_time_utc"],
                    "daily_extrema_availability_time_utc": row["daily_extrema_availability_time_utc"],
                    "daily_max_temp_f": row["daily_max_temp_f_for_target_date"],
                    "daily_min_temp_f": row["daily_min_temp_f_for_target_date"],
                    "source_kind": row["source_kind"],
                    "noaa_grib_url": row["noaa_grib_url"],
                }
            )

    with OUT_PATH.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=FIELDS)
        writer.writeheader()
        writer.writerows(rows)
    manifest = {
        "candles_considered": len(admitted_candles()),
        "features_emitted": len(rows),
        "candle_rows_without_admissible_daily_feature": missing_feature,
        "candidate_rows_rejected_for_future_daily_availability": rejected_future_availability,
        "asof_rule": "daily_extrema_availability_time_utc <= candle_ts_utc",
        "output": str(OUT_PATH.relative_to(ROOT)),
    }
    MANIFEST_PATH.write_text(json.dumps(manifest, indent=2, sort_keys=True), encoding="utf-8")
    print(json.dumps(manifest, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
