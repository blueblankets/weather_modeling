"""Bounded read-only probes for historical Kalshi weather data.

This helper is intentionally small: it resolves one event through the public
historical market endpoint and then requests one market's official candlesticks.
It never sends authentication material and never places or modifies orders.
"""

from __future__ import annotations

import argparse
from datetime import datetime, timedelta, timezone
import json
import time

import requests


BASE_URL = "https://external-api.kalshi.com/trade-api/v2"


def parse_iso(value: str) -> datetime:
    return datetime.fromisoformat(value.replace("Z", "+00:00")).astimezone(timezone.utc)


def get_json(path: str, params: dict | None = None) -> tuple[int, dict, int]:
    response = requests.get(f"{BASE_URL}{path}", params=params, timeout=30)
    size = len(response.content)
    try:
        payload = response.json()
    except ValueError:
        payload = {"_non_json_prefix": response.text[:200]}
    return response.status_code, payload, size


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("event_ticker")
    parser.add_argument("--period", type=int, default=1, choices=(1, 60, 1440))
    parser.add_argument("--lookback-hours", type=int, default=48)
    args = parser.parse_args()

    status, market_payload, market_bytes = get_json(
        "/historical/markets", {"event_ticker": args.event_ticker, "limit": 100}
    )
    markets = market_payload.get("markets", []) if isinstance(market_payload, dict) else []
    print(json.dumps({
        "event_ticker": args.event_ticker,
        "market_http_status": status,
        "market_response_bytes": market_bytes,
        "market_count": len(markets),
        "market_cursor_present": bool(market_payload.get("cursor")) if isinstance(market_payload, dict) else False,
        "market_tickers": [m.get("ticker") for m in markets],
    }, sort_keys=True))
    if status != 200 or not markets:
        return 2

    market = markets[0]
    close_time = parse_iso(market["close_time"])
    end_ts = int(close_time.timestamp())
    start_ts = int((close_time - timedelta(hours=args.lookback_hours)).timestamp())
    time.sleep(0.25)
    candle_status, candle_payload, candle_bytes = get_json(
        f"/historical/markets/{market['ticker']}/candlesticks",
        {"start_ts": start_ts, "end_ts": end_ts, "period_interval": args.period},
    )
    candles = candle_payload.get("candlesticks", []) if isinstance(candle_payload, dict) else []
    print(json.dumps({
        "market_ticker": market.get("ticker"),
        "close_time": market.get("close_time"),
        "settlement_ts": market.get("settlement_ts"),
        "result": market.get("result"),
        "candle_http_status": candle_status,
        "candle_response_bytes": candle_bytes,
        "candle_count": len(candles),
        "first_candle_end_period_ts": candles[0].get("end_period_ts") if candles else None,
        "last_candle_end_period_ts": candles[-1].get("end_period_ts") if candles else None,
        "candle_keys": sorted(candles[0].keys()) if candles else [],
    }, sort_keys=True))
    return 0 if candle_status == 200 and candles else 3


if __name__ == "__main__":
    raise SystemExit(main())
