"""Canonicalize append-only NOAA native KORD collection attempts.

The collector deliberately appends each attempt so a transient archive failure is
auditable.  This materializer chooses the last successful observation for each
native (model run, forecast hour) identity and refuses incomplete runs.  All
research joins consume this file, never the append-only attempt log.
"""

from __future__ import annotations

import csv
import json
from collections import defaultdict
from datetime import datetime
from pathlib import Path


ROOT = Path(__file__).resolve().parent.parent.parent
DATA_DIR = ROOT / "data" / "intraday_weather_model_backfill"
INPUT = DATA_DIR / "noaa_native_snapshots_kord_v2.csv"
OUTPUT = DATA_DIR / "noaa_native_snapshots_kord_canonical.csv"
MANIFEST = DATA_DIR / "noaa_native_snapshots_kord_canonical_manifest.json"


def parse_run(value: str) -> datetime:
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


def required_hours(model_key: str, run_time: datetime) -> set[int]:
    # The configured collector requests f00 through f48.  NOAA's hourly HRRR
    # cycles stop at f18; synoptic cycles have the full requested horizon.
    expected_count = 19 if model_key == "hrrr_conus" and run_time.hour % 6 else 48
    return set(range(expected_count))


def main() -> int:
    if not INPUT.exists():
        raise FileNotFoundError(f"missing append-only NOAA input: {INPUT}")

    with INPUT.open(newline="", encoding="utf-8") as handle:
        reader = csv.DictReader(handle)
        fields = reader.fieldnames or []
        latest: dict[tuple[str, str, str], dict[str, str]] = {}
        input_rows = 0
        for row in reader:
            input_rows += 1
            if row.get("status") != "ok":
                continue
            key = (row.get("model_key", ""), row.get("run_time_utc", ""), row.get("forecast_horizon_hour", ""))
            latest[key] = row

    grouped: dict[tuple[str, str], list[dict[str, str]]] = defaultdict(list)
    for (model_key, run_time, _), row in latest.items():
        grouped[(model_key, run_time)].append(row)

    canonical: list[dict[str, str]] = []
    incomplete: list[dict[str, object]] = []
    for (model_key, run_time), rows in sorted(grouped.items()):
        leads = {int(row["forecast_horizon_hour"]) for row in rows}
        required = required_hours(model_key, parse_run(run_time))
        if not required.issubset(leads):
            incomplete.append({
                "model_key": model_key,
                "run_time_utc": run_time,
                "expected_forecast_hours": len(required),
                "collected_forecast_hours": len(leads),
                "missing_forecast_hours": sorted(required - leads),
            })
            continue
        canonical.extend(rows)

    canonical.sort(key=lambda row: (row["model_key"], row["run_time_utc"], int(row["forecast_horizon_hour"])))
    with OUTPUT.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        writer.writerows(canonical)

    manifest = {
        "input_append_only_csv": str(INPUT.relative_to(ROOT)),
        "canonical_csv": str(OUTPUT.relative_to(ROOT)),
        "input_rows": input_rows,
        "canonical_rows": len(canonical),
        "complete_runs": len(canonical and {(row["model_key"], row["run_time_utc"]) for row in canonical}),
        "incomplete_runs_excluded": incomplete,
        "deduplication_policy": "last successful append wins for each (model_key, run_time_utc, forecast_horizon_hour); incomplete runs excluded",
    }
    MANIFEST.write_text(json.dumps(manifest, indent=2, sort_keys=True), encoding="utf-8")
    print(json.dumps(manifest, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
