"""Re-collect only Kalshi candle rows with broken or missing local lineage.

The raw CSVs remain immutable evidence.  This script writes API-certified
repairs to a separate file and can be safely resumed after interruptions.
"""

from __future__ import annotations

import argparse
import csv
import json
import time
from datetime import datetime, timezone
from pathlib import Path

import requests


ROOT = Path(__file__).resolve().parent.parent.parent
RAW_DIR = ROOT / "data" / "raw"
OUT_DIR = ROOT / "data" / "market_candles"
OUT_DIR.mkdir(parents=True, exist_ok=True)
OUT_PATH = OUT_DIR / "kalshi_api_candle_repairs.csv"
STATE_PATH = OUT_DIR / "kalshi_api_candle_repair_state.json"
BASE_URL = "https://api.elections.kalshi.com/trade-api/v2"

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
    "retrieved_at_utc",
    "status",
    "error",
]


def iso_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def parse_timestamp(value: str) -> datetime | None:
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


def numeric_offset(value: str) -> int | None:
    try:
        number = float((value or "").strip())
    except ValueError:
        return None
    return int(number) if number > 0 and number.is_integer() else None


def valid_existing_candle(row: dict[str, str]) -> bool:
    return numeric_offset(row.get("target_hours_before", "")) is not None and parse_timestamp(row.get("candle_ts_utc", "")) is not None


def repair_targets() -> list[dict[str, object]]:
    targets: dict[tuple[str, str], dict[str, object]] = {}
    for path in sorted(RAW_DIR.glob("*_prices.csv")):
        with path.open(newline="", encoding="utf-8") as handle:
            for row in csv.DictReader(handle):
                if not (row.get("candle_ts_utc") or "").strip() or valid_existing_candle(row):
                    continue
                event = (row.get("event_ticker") or "").strip()
                series = (row.get("series_ticker") or "").strip()
                if not event or not series:
                    continue
                key = (series, event)
                target = targets.setdefault(
                    key,
                    {
                        "series_ticker": series,
                        "event_ticker": event,
                        "event_date": (row.get("event_date") or "").strip(),
                        "target_hours_before": "24",
                        "bracket_tickers": set(),
                    },
                )
                bracket = (row.get("bracket_ticker") or "").strip()
                if bracket:
                    target["bracket_tickers"].add(bracket)
    return sorted(targets.values(), key=lambda row: (row["series_ticker"], row["event_ticker"]))


def api_get(path: str, params: dict[str, object] | None = None) -> tuple[dict | None, str]:
    error = ""
    for attempt in range(5):
        try:
            response = requests.get(f"{BASE_URL}{path}", params=params, timeout=60)
            if response.status_code == 200:
                return response.json(), ""
            error = f"HTTP {response.status_code}: {response.text[:200]}"
            if response.status_code not in (429, 500, 502, 503, 504):
                break
        except Exception as exc:
            error = repr(exc)
        time.sleep(min(30, 2 ** attempt))
    return None, error


def event_markets(event_ticker: str) -> tuple[list[dict], str, str]:
    for prefix in ("/historical", ""):
        payload, error = api_get(f"{prefix}/markets", {"event_ticker": event_ticker, "limit": 100})
        markets = (payload or {}).get("markets", [])
        if markets:
            return markets, prefix, ""
    return [], "", error


def candle_for_target(series: str, ticker: str, target: int) -> tuple[dict | None, str, str]:
    params = {"period_interval": 60, "start_ts": target - 6 * 3600, "end_ts": target + 6 * 3600}
    paths = (f"/historical/markets/{ticker}/candlesticks", f"/series/{series}/markets/{ticker}/candlesticks", f"/markets/{ticker}/candlesticks")
    error = ""
    for path in paths:
        payload, error = api_get(path, params)
        candles = (payload or {}).get("candlesticks", [])
        candidates = []
        for candle in candles:
            bid = (candle.get("yes_bid") or {}).get("close", (candle.get("yes_bid") or {}).get("close_dollars"))
            ask = (candle.get("yes_ask") or {}).get("close", (candle.get("yes_ask") or {}).get("close_dollars"))
            if bid is not None and ask is not None and candle.get("end_period_ts"):
                candidates.append(candle)
        if candidates:
            return min(candidates, key=lambda candle: abs(int(candle["end_period_ts"]) - target)), f"{BASE_URL}{path}", ""
    return None, "", error


def existing_repairs() -> set[tuple[str, str, str]]:
    if not OUT_PATH.exists():
        return set()
    with OUT_PATH.open(newline="", encoding="utf-8") as handle:
        return {
            (row.get("event_ticker", ""), row.get("bracket_ticker", ""), row.get("target_hours_before", ""))
            for row in csv.DictReader(handle)
            if row.get("status") == "ok"
        }


def append_rows(rows: list[dict[str, str]]) -> None:
    if not rows:
        return
    exists = OUT_PATH.exists()
    with OUT_PATH.open("a", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=FIELDS)
        if not exists:
            writer.writeheader()
        writer.writerows(rows)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--max-events", type=int, default=0)
    parser.add_argument("--delay", type=float, default=0.2)
    args = parser.parse_args()

    known = existing_repairs()
    targets = repair_targets()
    if args.max_events:
        targets = targets[: args.max_events]
    completed_events = 0
    repaired_rows = 0
    errors = 0
    for target_row in targets:
        event_ticker = target_row["event_ticker"]
        series = target_row["series_ticker"]
        target_hours = int(target_row["target_hours_before"])
        expected_brackets = target_row["bracket_tickers"]
        if expected_brackets and all((event_ticker, ticker, str(target_hours)) in known for ticker in expected_brackets):
            completed_events += 1
            continue
        markets, _, error = event_markets(event_ticker)
        if not markets:
            errors += 1
            append_rows([{"event_ticker": event_ticker, "series_ticker": series, "event_date": target_row["event_date"], "source_kind": "kalshi_api_candle_repair", "retrieved_at_utc": iso_now(), "status": "error", "error": error}])
            continue
        close_time = next((market.get("close_time") for market in markets if market.get("close_time")), "")
        close_dt = parse_timestamp(close_time)
        if close_dt is None:
            errors += 1
            append_rows([{"event_ticker": event_ticker, "series_ticker": series, "event_date": target_row["event_date"], "source_kind": "kalshi_api_candle_repair", "retrieved_at_utc": iso_now(), "status": "error", "error": "missing market close_time"}])
            continue
        target_ts = int(close_dt.timestamp()) - target_hours * 3600
        rows: list[dict[str, str]] = []
        for market in markets:
            ticker = market.get("ticker", "")
            if not ticker or (event_ticker, ticker, str(target_hours)) in known:
                continue
            candle, endpoint, candle_error = candle_for_target(series, ticker, target_ts)
            base = {
                "event_date": target_row["event_date"],
                "series_ticker": series,
                "event_ticker": event_ticker,
                "bracket_ticker": ticker,
                "strike_type": market.get("strike_type", ""),
                "floor_strike": str(market.get("floor_strike", "") or ""),
                "cap_strike": str(market.get("cap_strike", "") or ""),
                "actual_temp": str(market.get("expiration_value", "") or ""),
                "result": market.get("result", ""),
                "market_close_time_utc": close_time,
                "target_hours_before": str(target_hours),
                "source_kind": "kalshi_api_candle_repair",
                "source_endpoint": endpoint,
                "retrieved_at_utc": iso_now(),
                "status": "ok" if candle else "error",
                "error": candle_error,
            }
            if candle:
                bid = (candle.get("yes_bid") or {}).get("close", (candle.get("yes_bid") or {}).get("close_dollars"))
                ask = (candle.get("yes_ask") or {}).get("close", (candle.get("yes_ask") or {}).get("close_dollars"))
                base.update(
                    {
                        "yes_bid": str(bid),
                        "yes_ask": str(ask),
                        "yes_mid": f"{(float(bid) + float(ask)) / 2:.4f}",
                        "candle_ts_utc": datetime.fromtimestamp(int(candle["end_period_ts"]), tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
                    }
                )
            rows.append(base)
            time.sleep(args.delay)
        append_rows(rows)
        completed_events += 1
        repaired_rows += sum(row["status"] == "ok" for row in rows)
        errors += sum(row["status"] != "ok" for row in rows)
        STATE_PATH.write_text(json.dumps({"updated_at_utc": iso_now(), "completed_events_this_run": completed_events, "repaired_rows_this_run": repaired_rows, "errors_this_run": errors, "targets_considered": len(targets)}, indent=2), encoding="utf-8")
    print(json.dumps({"targets": len(targets), "completed_events": completed_events, "repaired_rows": repaired_rows, "errors": errors, "output": str(OUT_PATH.relative_to(ROOT))}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
