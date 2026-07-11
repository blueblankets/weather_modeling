"""Create the single approved Kalshi candle table from raw and repaired rows."""

from __future__ import annotations

import csv
import json
from datetime import datetime, timezone
from pathlib import Path


ROOT = Path(__file__).resolve().parent.parent.parent
RAW_DIR = ROOT / "data" / "raw"
DATA_DIR = ROOT / "data" / "market_candles"
REPAIRS = DATA_DIR / "kalshi_api_candle_repairs.csv"
OUT = DATA_DIR / "kalshi_strict_candles.csv"
MANIFEST = DATA_DIR / "kalshi_strict_candles_manifest.json"

FIELDS = [
    "event_date",
    "series_ticker",
    "event_ticker",
    "bracket_ticker",
    "strike_type",
    "floor_strike",
    "cap_strike",
    "yes_bid",
    "yes_ask",
    "yes_mid",
    "actual_temp",
    "result",
    "candle_ts_utc",
    "market_close_time_utc",
    "target_hours_before",
    "source_kind",
    "source_endpoint",
]


def timestamp(value: str) -> datetime | None:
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


def target_offset(value: str) -> str | None:
    try:
        parsed = float((value or "").strip())
    except ValueError:
        return None
    return str(int(parsed)) if parsed > 0 and parsed.is_integer() else None


def key(row: dict[str, str]) -> tuple[str, str, str]:
    return (row.get("event_ticker", ""), row.get("bracket_ticker", ""), row.get("target_hours_before", ""))


def normalized_raw_rows() -> list[dict[str, str]]:
    rows: list[dict[str, str]] = []
    for path in sorted(RAW_DIR.glob("*_prices.csv")):
        with path.open(newline="", encoding="utf-8") as handle:
            for raw in csv.DictReader(handle):
                target = target_offset(raw.get("target_hours_before", ""))
                candle = timestamp(raw.get("candle_ts_utc", ""))
                if target is None or candle is None:
                    continue
                row = {field: "" for field in FIELDS}
                for field in ("event_date", "series_ticker", "event_ticker", "bracket_ticker", "strike_type", "floor_strike", "cap_strike", "yes_bid", "yes_ask", "yes_mid", "actual_temp", "result"):
                    row[field] = raw.get(field, "")
                row.update(
                    {
                        "candle_ts_utc": candle.strftime("%Y-%m-%dT%H:%M:%SZ"),
                        "target_hours_before": target,
                        "source_kind": "kalshi_api_candle_collector_legacy_verified",
                        "source_endpoint": "Kalshi candlesticks API; collector converts end_period_ts with timezone.utc",
                    }
                )
                rows.append(row)
    return rows


def repaired_rows() -> list[dict[str, str]]:
    if not REPAIRS.exists():
        return []
    latest: dict[tuple[str, str, str], dict[str, str]] = {}
    with REPAIRS.open(newline="", encoding="utf-8") as handle:
        for raw in csv.DictReader(handle):
            if raw.get("status") != "ok" or timestamp(raw.get("candle_ts_utc", "")) is None:
                continue
            row = {field: raw.get(field, "") for field in FIELDS}
            row_key = key(row)
            previous = latest.get(row_key)
            if previous and any(
                previous[field] != row[field]
                for field in ("candle_ts_utc", "yes_bid", "yes_ask", "market_close_time_utc")
            ):
                raise ValueError(f"conflicting successful Kalshi repairs for {row_key}")
            latest[row_key] = row
    return list(latest.values())


def main() -> int:
    raw_rows = normalized_raw_rows()
    repairs = repaired_rows()
    merged = {key(row): row for row in raw_rows}
    merged.update({key(row): row for row in repairs})
    rows = sorted(merged.values(), key=lambda row: (row["event_ticker"], row["candle_ts_utc"], row["bracket_ticker"]))
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    with OUT.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=FIELDS)
        writer.writeheader()
        writer.writerows(rows)
    manifest = {
        "generated_at_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "output": str(OUT.relative_to(ROOT)),
        "legacy_verified_rows": len(raw_rows),
        "api_repair_rows": len(repairs),
        "strict_rows": len(rows),
        "policy": "Only rows with a parseable Kalshi candle end timestamp and numeric target offset are included; repaired API rows override legacy rows.",
    }
    MANIFEST.write_text(json.dumps(manifest, indent=2, sort_keys=True), encoding="utf-8")
    print(json.dumps(manifest, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
