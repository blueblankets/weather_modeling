"""Audit intraday weather snapshots before an as-of market-data join.

This is intentionally a gate, not a descriptive report.  A downstream
backtest may use a weather row only when the row's availability timestamp is
known to precede the market timestamp.  Open-Meteo historical rows currently
have conservative *estimated* availability times, so they are reported as
provisional and fail ``--strict``.  Rows sourced from the NOAA archive should
use ``noaa_s3_last_modified`` and can pass that portion of the gate.

The audit also verifies local Kalshi candle lineage.  Rows written by the
documented API-candle collector are admitted; legacy rows whose market close
time was relabelled as a candle timestamp are quarantined.
"""

from __future__ import annotations

import argparse
import csv
import json
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parent.parent.parent
BACKFILL_DIR = ROOT / "data" / "intraday_weather_model_backfill"
RAW_DIR = ROOT / "data" / "raw"
REPORT_DIR = ROOT / "reports" / "research" / "intraday_weather_model_data_quality"

REQUIRED_SNAPSHOT_TIMES = (
    "model_init_time_utc",
    "model_availability_time_utc",
    "forecast_valid_time_utc",
)


def parse_time(value: str) -> datetime | None:
    value = (value or "").strip()
    if not value:
        return None
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None:
        return None
    return parsed.astimezone(timezone.utc)


def parse_api_candle_time(value: str) -> datetime | None:
    """Parse collector-formatted API candle time, which omits the ``Z`` suffix."""
    value = (value or "").strip()
    if not value:
        return None
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def audit_snapshots(paths: list[Path]) -> tuple[dict[str, Any], list[dict[str, str]]]:
    counts: Counter[str] = Counter()
    methods: Counter[str] = Counter()
    sources: Counter[str] = Counter()
    seen_keys: set[tuple[str, str, str, str]] = set()
    examples: list[dict[str, str]] = []

    for path in paths:
        with path.open(newline="", encoding="utf-8") as handle:
            for row in csv.DictReader(handle):
                counts["rows"] += 1
                if row.get("status") != "ok":
                    counts["non_ok_rows"] += 1
                    if len(examples) < 20:
                        examples.append({"kind": "non_ok_snapshot", "file": path.name, "snapshot_id": row.get("snapshot_id", "")})
                    continue

                source = row.get("source_kind", "") or "unspecified"
                method = row.get("availability_estimate_method", "") or "unspecified"
                sources[source] += 1
                methods[method] += 1
                if method.startswith("noaa_s3_last_modified"):
                    counts["verified_availability_rows"] += 1
                else:
                    counts["provisional_availability_rows"] += 1

                parsed = {field: parse_time(row.get(field, "")) for field in REQUIRED_SNAPSHOT_TIMES}
                if any(value is None for value in parsed.values()):
                    counts["invalid_timestamp_rows"] += 1
                    if len(examples) < 20:
                        examples.append({"kind": "invalid_snapshot_timestamp", "file": path.name, "snapshot_id": row.get("snapshot_id", "")})
                    continue

                init = parsed["model_init_time_utc"]
                available = parsed["model_availability_time_utc"]
                valid = parsed["forecast_valid_time_utc"]
                if available < init:
                    counts["availability_before_init_rows"] += 1
                    if len(examples) < 20:
                        examples.append({"kind": "availability_before_init", "file": path.name, "snapshot_id": row.get("snapshot_id", "")})
                if valid < init:
                    counts["forecast_before_init_rows"] += 1
                    if len(examples) < 20:
                        examples.append({"kind": "forecast_before_init", "file": path.name, "snapshot_id": row.get("snapshot_id", "")})

                key = (
                    row.get("station", ""),
                    row.get("model_key", ""),
                    row.get("model_init_time_utc", ""),
                    row.get("forecast_valid_time_utc", ""),
                )
                if key in seen_keys:
                    counts["duplicate_snapshot_rows"] += 1
                    if len(examples) < 20:
                        examples.append({"kind": "duplicate_snapshot", "file": path.name, "snapshot_id": row.get("snapshot_id", "")})
                else:
                    seen_keys.add(key)

    return {
        "files": [str(path.relative_to(ROOT)) for path in paths],
        "counts": dict(sorted(counts.items())),
        "availability_methods": dict(sorted(methods.items())),
        "source_kinds": dict(sorted(sources.items())),
    }, examples


def audit_market_candles() -> tuple[dict[str, Any], list[dict[str, str]]]:
    counts: Counter[str] = Counter()
    examples: list[dict[str, str]] = []
    files: list[str] = []

    for path in sorted(RAW_DIR.glob("*_prices.csv")):
        with path.open(newline="", encoding="utf-8") as handle:
            reader = csv.DictReader(handle)
            if "candle_ts_utc" not in (reader.fieldnames or []):
                continue
            files.append(str(path.relative_to(ROOT)))
            for row in reader:
                timestamp = (row.get("candle_ts_utc") or "").strip()
                if not timestamp:
                    continue
                counts["candle_rows"] += 1
                series = (row.get("series_ticker") or "").strip()
                has_api_candle_lineage = bool((row.get("target_hours_before") or "").strip())
                if series == "KXLOWTLAX" and not has_api_candle_lineage:
                    counts["quarantined_legacy_close_time_rows"] += 1
                    if len(examples) < 20:
                        examples.append({"kind": "legacy_close_time_relabelled_as_candle", "file": path.name, "event_ticker": row.get("event_ticker", ""), "timestamp": timestamp})
                    continue
                if not has_api_candle_lineage:
                    counts["unproven_candle_lineage_rows"] += 1
                    if len(examples) < 20:
                        examples.append({"kind": "unproven_candle_lineage", "file": path.name, "event_ticker": row.get("event_ticker", ""), "timestamp": timestamp})
                    continue
                if parse_api_candle_time(timestamp) is None:
                    counts["invalid_api_candle_timestamp_rows"] += 1
                    if len(examples) < 20:
                        examples.append({"kind": "invalid_api_candle_timestamp", "file": path.name, "event_ticker": row.get("event_ticker", ""), "timestamp": timestamp})
                    continue
                counts["accepted_api_candle_rows"] += 1

    return {"files": files, "counts": dict(sorted(counts.items()))}, examples


def audit_snapshot_summaries(paths: list[Path]) -> tuple[dict[str, Any], list[dict[str, str]]]:
    """Use the final record per station/model/run to identify unresolved gaps."""
    latest: dict[tuple[str, str, str], dict[str, str]] = {}
    successful: dict[tuple[str, str, str], dict[str, str]] = {}
    examples: list[dict[str, str]] = []
    total_rows = 0
    for path in paths:
        with path.open(newline="", encoding="utf-8") as handle:
            for row in csv.DictReader(handle):
                total_rows += 1
                key = (
                    row.get("station", ""),
                    row.get("model_key", ""),
                    row.get("run_time_utc") or row.get("model_init_time_utc", ""),
                )
                latest[key] = row

                # A later retry failure must not invalidate an earlier
                # successfully archived response for the identical run.
                if row.get("status") == "ok":
                    successful[key] = row

    active_errors = [row for key, row in latest.items() if key not in successful]
    for row in active_errors[:20]:
        examples.append(
            {
                "kind": "unresolved_model_run",
                "station": row.get("station", ""),
                "model_key": row.get("model_key", ""),
                "run_time_utc": row.get("run_time_utc") or row.get("model_init_time_utc", ""),
                "error": row.get("error", "")[:240],
            }
        )
    return (
        {
            "files": [str(path.relative_to(ROOT)) for path in paths],
            "total_summary_rows": total_rows,
            "unique_station_model_runs": len(latest),
            "completed_station_model_runs": len(successful),
            "unresolved_station_model_runs": len(active_errors),
        },
        examples,
    )


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--strict", action="store_true", help="Fail unless weather availability and admitted candle lineage are certified")
    args = parser.parse_args()

    REPORT_DIR.mkdir(parents=True, exist_ok=True)
    snapshot_paths = sorted(BACKFILL_DIR.glob("single_runs_snapshots_*.csv"))
    summary_paths = sorted(BACKFILL_DIR.glob("single_runs_summary_*.csv"))
    snapshot_report, snapshot_examples = audit_snapshots(snapshot_paths)
    summary_report, summary_examples = audit_snapshot_summaries(summary_paths)
    market_report, market_examples = audit_market_candles()
    snapshot_counts = snapshot_report["counts"]
    market_counts = market_report["counts"]

    certified = (
        bool(snapshot_counts.get("rows"))
        and snapshot_counts.get("provisional_availability_rows", 0) == 0
        and snapshot_counts.get("invalid_timestamp_rows", 0) == 0
        and snapshot_counts.get("availability_before_init_rows", 0) == 0
        and snapshot_counts.get("forecast_before_init_rows", 0) == 0
        and snapshot_counts.get("duplicate_snapshot_rows", 0) == 0
        and summary_report["unresolved_station_model_runs"] == 0
        and market_counts.get("invalid_api_candle_timestamp_rows", 0) == 0
        and market_counts.get("unproven_candle_lineage_rows", 0) == 0
    )
    report = {
        "generated_at_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "policy": {
            "weather_join": "Require model_availability_time_utc <= market_timestamp_utc.",
            "source_availability": "Strict mode accepts only NOAA archive Last-Modified provenance.",
            "market_join": "Accept documented Kalshi API candle lineage; quarantine legacy close-time rows.",
        },
        "certified_for_strict_asof_backtest": certified,
        "weather_snapshots": snapshot_report,
        "weather_snapshot_summaries": summary_report,
        "market_candles": market_report,
        "examples": snapshot_examples + summary_examples + market_examples,
    }
    output = REPORT_DIR / "asof_leakage_audit.json"
    output.write_text(json.dumps(report, indent=2, sort_keys=True), encoding="utf-8")
    print(json.dumps({"certified_for_strict_asof_backtest": certified, "output": str(output.relative_to(ROOT))}, indent=2))
    return 0 if certified or not args.strict else 2


if __name__ == "__main__":
    raise SystemExit(main())
