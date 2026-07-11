"""Write a deduplicated, retry-safe view of historical weather snapshots.

Only successful station/model/run summaries are eligible.  If a later retry
fails after an earlier successful response, the successful snapshot remains
eligible.  Consumers should read this file rather than globbing the raw
collection batches.
"""

from __future__ import annotations

import csv
import json
from datetime import datetime, timezone
from pathlib import Path


ROOT = Path(__file__).resolve().parent.parent.parent
BACKFILL_DIR = ROOT / "data" / "intraday_weather_model_backfill"
OUT_PATH = BACKFILL_DIR / "canonical_snapshots.csv"
MANIFEST_PATH = BACKFILL_DIR / "canonical_manifest.json"


def summary_key(row: dict[str, str]) -> tuple[str, str, str]:
    return (
        row.get("station", ""),
        row.get("model_key", ""),
        row.get("run_time_utc") or row.get("model_init_time_utc", ""),
    )


def main() -> int:
    success_keys: set[tuple[str, str, str]] = set()
    summary_rows = 0
    for path in sorted(BACKFILL_DIR.glob("single_runs_summary_*.csv")):
        with path.open(newline="", encoding="utf-8") as handle:
            for row in csv.DictReader(handle):
                summary_rows += 1
                if row.get("status") == "ok":
                    success_keys.add(summary_key(row))

    seen: set[tuple[str, str, str, str]] = set()
    rows_written = 0
    rows_skipped = 0
    availability_methods: dict[str, int] = {}
    header: list[str] | None = None
    with OUT_PATH.open("w", newline="", encoding="utf-8") as output:
        writer: csv.DictWriter | None = None
        for path in sorted(BACKFILL_DIR.glob("single_runs_snapshots_*.csv")):
            with path.open(newline="", encoding="utf-8") as handle:
                reader = csv.DictReader(handle)
                if header is None:
                    header = reader.fieldnames or []
                    writer = csv.DictWriter(output, fieldnames=header)
                    writer.writeheader()
                for row in reader:
                    if row.get("status") != "ok" or summary_key(row) not in success_keys:
                        rows_skipped += 1
                        continue
                    key = (
                        row.get("station", ""),
                        row.get("model_key", ""),
                        row.get("model_init_time_utc", ""),
                        row.get("forecast_valid_time_utc", ""),
                    )
                    if key in seen:
                        rows_skipped += 1
                        continue
                    seen.add(key)
                    if writer is None:
                        raise RuntimeError("Snapshot CSV has no header")
                    writer.writerow(row)
                    method = row.get("availability_estimate_method", "") or "unspecified"
                    availability_methods[method] = availability_methods.get(method, 0) + 1
                    rows_written += 1

    manifest = {
        "generated_at_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "canonical_snapshot_csv": str(OUT_PATH.relative_to(ROOT)),
        "source_summary_rows": summary_rows,
        "successful_station_model_runs": len(success_keys),
        "canonical_snapshot_rows": rows_written,
        "rows_skipped_for_failure_or_duplicate": rows_skipped,
        "availability_methods": availability_methods,
        "asof_join_rule": "Use only when model_availability_time_utc <= market_timestamp_utc.",
        "strict_certification": "Not certified until availability provenance is NOAA S3 Last-Modified and market candle timestamps/close times are certified.",
    }
    MANIFEST_PATH.write_text(json.dumps(manifest, indent=2, sort_keys=True), encoding="utf-8")
    print(json.dumps(manifest, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
