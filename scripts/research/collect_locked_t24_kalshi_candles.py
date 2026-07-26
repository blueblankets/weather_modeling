"""Resumably collect exact T-24 Kalshi candles for the locked native rerun.

The legacy T-24 table supplies event identities and outcomes only.  This
collector independently obtains each event's close timestamp and the closest
one-hour candle to ``close - 24h`` from Kalshi's historical API.  It writes an
append-only evidence file and never silently substitutes a nearby legacy row.
"""

from __future__ import annotations

import argparse
import csv
import json
import re
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import requests


ROOT = Path(__file__).resolve().parent.parent.parent
POLICY_PATH = ROOT / "configs" / "locked_t24_native_policy.json"
SOURCE_PATH = ROOT / "data" / "processed" / "kalshi_allcities_t24h_2026_with_ground_truth.csv"
OUT_DIR = ROOT / "data" / "market_candles" / "locked_t24_native"
OUT_PATH = OUT_DIR / "kalshi_exact_t24_candles.csv"
STATE_PATH = OUT_DIR / "kalshi_exact_t24_state.json"
BASE_URL = "https://external-api.kalshi.com/trade-api/v2"

CITY_TO_STATION = {
    "Atlanta": "KATL", "Boston": "KBOS", "Washington DC": "KDCA", "Denver": "KDEN",
    "Houston": "KHOU", "Los Angeles": "KLAX", "Miami": "KMIA", "New York City": "KNYC",
    "Philadelphia": "KPHL", "Phoenix": "KPHX", "Seattle": "KSEA", "San Francisco": "KSFO",
}
SERIES_TO_STATION = {
    "KXHIGHTATL": "KATL", "KXHIGHTBOS": "KBOS", "KXHIGHTDC": "KDCA",
    "KXHIGHDEN": "KDEN", "KXHIGHTHOU": "KHOU", "KXHIGHLAX": "KLAX",
    "KXHIGHMIA": "KMIA", "KXHIGHNY": "KNYC", "KXHIGHPHIL": "KPHL",
    "KXHIGHTPHX": "KPHX", "KXHIGHTSEA": "KSEA", "KXHIGHTSFO": "KSFO",
}
FIELDS = [
    "station", "event_date", "series_ticker", "event_ticker", "bracket_ticker", "strike_type",
    "floor_strike", "cap_strike", "yes_bid", "yes_ask", "yes_mid", "actual_temp", "result",
    "market_close_time_utc", "decision_time_utc", "candle_ts_utc", "candle_distance_seconds",
    "source_endpoint", "retrieved_at_utc", "status", "error",
]


def utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def parse_time(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    return (parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)).astimezone(timezone.utc)


def get_json(path: str, params: dict[str, Any] | None = None) -> tuple[dict[str, Any] | None, str]:
    error = ""
    for attempt in range(6):
        try:
            response = requests.get(f"{BASE_URL}{path}", params=params, timeout=60)
            if response.status_code == 200:
                return response.json(), ""
            error = f"HTTP {response.status_code}: {response.text[:240]}"
            if response.status_code not in {429, 500, 502, 503, 504}:
                break
        except requests.RequestException as exc:
            error = repr(exc)
        time.sleep(min(60, 2 ** attempt))
    return None, error


def candidates_for_event(event_ticker: str) -> tuple[list[dict[str, Any]], str, str]:
    error = ""
    for prefix in ("/historical", ""):
        payload, error = get_json(f"{prefix}/markets", {"event_ticker": event_ticker, "limit": 100})
        markets = (payload or {}).get("markets", [])
        if markets:
            return markets, prefix, ""
    return [], "", error


def quote_close(candle: dict[str, Any], side: str) -> Any:
    quote = candle.get(side) or {}
    return quote.get("close", quote.get("close_dollars"))


def fetch_candle(series: str, market: str, target_unix: int) -> tuple[dict[str, Any] | None, str, str]:
    params = {"period_interval": 60, "start_ts": target_unix - 7200, "end_ts": target_unix + 7200}
    error = ""
    for path in (
        f"/historical/markets/{market}/candlesticks",
        f"/series/{series}/markets/{market}/candlesticks",
        f"/markets/{market}/candlesticks",
    ):
        payload, error = get_json(path, params)
        rows = (payload or {}).get("candlesticks", [])
        valid = [
            row for row in rows
            if row.get("end_period_ts")
            and int(row["end_period_ts"]) <= target_unix
            and quote_close(row, "yes_bid") is not None
            and quote_close(row, "yes_ask") is not None
        ]
        if valid:
            return max(valid, key=lambda row: int(row["end_period_ts"])), f"{BASE_URL}{path}", ""
    return None, "", error


def event_date_from_ticker(event_ticker: str) -> str:
    match = re.search(r"-(\d{2}[A-Z]{3}\d{2})$", event_ticker.upper())
    if not match:
        return ""
    try:
        return datetime.strptime(match.group(1), "%y%b%d").strftime("%Y-%m-%d")
    except ValueError:
        return ""


def paginated_markets(path: str, series: str) -> list[dict[str, Any]]:
    markets: list[dict[str, Any]] = []
    cursor = ""
    while True:
        params: dict[str, Any] = {"series_ticker": series, "limit": 1000}
        if cursor:
            params["cursor"] = cursor
        payload, error = get_json(path, params)
        if payload is None:
            raise RuntimeError(f"{path} failed for {series}: {error}")
        markets.extend(payload.get("markets", []))
        cursor = str(payload.get("cursor") or "")
        if not cursor:
            return markets


def direct_api_targets(start: str, end: str, stations: set[str]) -> list[dict[str, Any]]:
    by_event: dict[tuple[str, str], dict[str, Any]] = {}
    for series, station in SERIES_TO_STATION.items():
        if station not in stations:
            continue
        combined: dict[str, dict[str, Any]] = {}
        for path in ("/historical/markets", "/markets"):
            for market in paginated_markets(path, series):
                ticker = str(market.get("ticker") or "")
                if ticker:
                    combined[ticker] = market
        for market in combined.values():
            event = str(market.get("event_ticker") or "")
            date = event_date_from_ticker(event)
            if not event or not (start <= date <= end):
                continue
            key = (station, event)
            target = by_event.setdefault(
                key,
                {
                    "station": station,
                    "event_date": date,
                    "series_ticker": series,
                    "event_ticker": event,
                    "markets": [],
                },
            )
            target["markets"].append(market)
    return sorted(by_event.values(), key=lambda row: (row["event_date"], row["station"], row["event_ticker"]))


def targets(start: str, end: str, stations: set[str]) -> list[dict[str, str]]:
    by_event: dict[tuple[str, str], dict[str, str]] = {}
    with SOURCE_PATH.open(newline="", encoding="utf-8") as handle:
        for row in csv.DictReader(handle):
            station = CITY_TO_STATION.get((row.get("city") or "").strip())
            date = (row.get("event_date") or "").strip()
            if station not in stations or not (start <= date <= end):
                continue
            key = (station, row.get("event_ticker", ""))
            if key[1]:
                by_event[key] = {"station": station, "event_date": date, "series_ticker": row.get("series_ticker", ""), "event_ticker": key[1]}
    return sorted(by_event.values(), key=lambda row: (row["event_date"], row["station"], row["event_ticker"]))


def completed_events() -> set[str]:
    if not OUT_PATH.exists():
        return set()
    observed: dict[str, bool] = {}
    with OUT_PATH.open(newline="", encoding="utf-8") as handle:
        for row in csv.DictReader(handle):
            event = row.get("event_ticker", "")
            if event:
                observed[event] = observed.get(event, True) and row.get("status") == "ok"
    return {event for event, ok in observed.items() if ok}


def append(rows: list[dict[str, str]]) -> None:
    if not rows:
        return
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    exists = OUT_PATH.exists()
    with OUT_PATH.open("a", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=FIELDS)
        if not exists:
            writer.writeheader()
        writer.writerows(rows)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--start", default="2025-09-01")
    parser.add_argument("--end", default="2026-06-30")
    parser.add_argument("--delay", type=float, default=0.12)
    parser.add_argument("--max-events", type=int, default=0)
    parser.add_argument("--enumerate-api", action="store_true")
    args = parser.parse_args()
    policy = json.loads(POLICY_PATH.read_text(encoding="utf-8"))
    source_targets = (
        direct_api_targets(args.start, args.end, set(policy["stations"]))
        if args.enumerate_api
        else targets(args.start, args.end, set(policy["stations"]))
    )
    todo = [row for row in source_targets if row["event_ticker"] not in completed_events()]
    if args.max_events:
        todo = todo[:args.max_events]
    completed = 0
    good_rows = 0
    errors = 0
    for target in todo:
        markets = target.get("markets") or []
        target_fields = {
            field: str(target.get(field) or "")
            for field in ("station", "event_date", "series_ticker", "event_ticker")
        }
        error = ""
        if not markets:
            markets, _, error = candidates_for_event(target["event_ticker"])
        rows: list[dict[str, str]] = []
        if not markets:
            rows.append({**target_fields, "retrieved_at_utc": utc_now(), "status": "error", "error": error})
        else:
            close = parse_time(next((str(market.get("close_time") or "") for market in markets if market.get("close_time")), ""))
            if close is None:
                rows.append({**target_fields, "retrieved_at_utc": utc_now(), "status": "error", "error": "missing close_time"})
            else:
                decision = close.timestamp() - policy["decision_offset_hours"] * 3600
                for market in markets:
                    ticker = str(market.get("ticker") or "")
                    if not ticker:
                        continue
                    candle, endpoint, candle_error = fetch_candle(target["series_ticker"], ticker, int(decision))
                    base = {
                        **target_fields,
                        "bracket_ticker": ticker,
                        "strike_type": str(market.get("strike_type") or ""),
                        "floor_strike": str(market.get("floor_strike") or ""),
                        "cap_strike": str(market.get("cap_strike") or ""),
                        "actual_temp": str(market.get("expiration_value") or ""),
                        "result": str(market.get("result") or ""),
                        "market_close_time_utc": close.strftime("%Y-%m-%dT%H:%M:%SZ"),
                        "decision_time_utc": datetime.fromtimestamp(decision, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
                        "source_endpoint": endpoint,
                        "retrieved_at_utc": utc_now(),
                        "status": "ok" if candle else "error",
                        "error": candle_error,
                    }
                    if candle:
                        bid = quote_close(candle, "yes_bid")
                        ask = quote_close(candle, "yes_ask")
                        candle_time = datetime.fromtimestamp(int(candle["end_period_ts"]), timezone.utc)
                        base.update({"yes_bid": str(bid), "yes_ask": str(ask), "yes_mid": f"{(float(bid) + float(ask)) / 2:.4f}", "candle_ts_utc": candle_time.strftime("%Y-%m-%dT%H:%M:%SZ"), "candle_distance_seconds": str(abs(int(candle["end_period_ts"]) - int(decision)))})
                    rows.append(base)
                    time.sleep(args.delay)
        append(rows)
        completed += 1
        good_rows += sum(row.get("status") == "ok" for row in rows)
        errors += sum(row.get("status") != "ok" for row in rows)
        STATE_PATH.write_text(json.dumps({"updated_at_utc": utc_now(), "pending_events": len(todo) - completed, "completed_events_this_run": completed, "ok_rows_this_run": good_rows, "error_rows_this_run": errors}, indent=2), encoding="utf-8")
    print(json.dumps({"events_considered": len(todo), "completed_events": completed, "ok_rows": good_rows, "errors": errors, "output": str(OUT_PATH.relative_to(ROOT))}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
