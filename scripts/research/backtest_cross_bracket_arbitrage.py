"""Scan KXHIGH one-minute quotes for executable mutually-exclusive basket arbitrage.

For a complete, non-overlapping event partition, one YES contract from every
bracket settles to exactly $1.  We therefore only admit a trade when every leg
has a contemporaneous executable quote and the full basket clears a configured
buffer after conservative per-leg taker fees.  This detects an actual pricing
inconsistency, not a weather forecast signal.
"""

from __future__ import annotations

import argparse
import csv
import json
from pathlib import Path

import pandas as pd


ROOT = Path(__file__).resolve().parent.parent.parent
DATA_DIR = ROOT / "data" / "processed" / "merged_1min"
OUT_DIR = ROOT / "reports" / "research" / "cross_bracket_arbitrage"
SERIES = [
    "KXHIGHLAX", "KXHIGHNY", "KXHIGHTATL", "KXHIGHMIA", "KXHIGHTPHX",
    "KXHIGHTSFO", "KXHIGHTHOU", "KXHIGHTSEA", "KXHIGHTDC", "KXHIGHTBOS",
]
COLS = [
    "series_ticker", "event_ticker", "bracket_ticker", "candle_ts_utc",
    "strike_type", "floor_strike", "cap_strike", "yes_bid_open", "yes_ask_open",
]


def fee(price: float, rate: float) -> float:
    return rate * price * (1.0 - price)


def complete_partition(event: pd.DataFrame) -> bool:
    """Verify a standard <cap, [floor,cap), >=floor temperature partition."""
    specs = event[["bracket_ticker", "strike_type", "floor_strike", "cap_strike"]].drop_duplicates()
    less = specs[specs["strike_type"] == "less"]
    greater = specs[specs["strike_type"] == "greater"]
    middle = specs[specs["strike_type"] == "between"].sort_values("floor_strike")
    if len(less) != 1 or len(greater) != 1 or middle.empty:
        return False
    try:
        start = float(less.iloc[0]["cap_strike"])
        end = float(greater.iloc[0]["floor_strike"])
        if start >= end or float(middle.iloc[0]["floor_strike"]) != start:
            return False
        current = start
        for row in middle.itertuples():
            if float(row.floor_strike) != current or float(row.cap_strike) <= current:
                return False
            current = float(row.cap_strike)
        return current == end
    except (TypeError, ValueError):
        return False


def scan_series(series: str, fee_rate: float, edge_buffer: float) -> tuple[list[dict[str, object]], int, int]:
    path = DATA_DIR / f"{series}_merged.csv"
    if not path.exists():
        return [], 0, 0
    frame = pd.read_csv(path, usecols=COLS, low_memory=False)
    frame["ts"] = pd.to_datetime(frame["candle_ts_utc"], utc=True)
    opportunities: list[dict[str, object]] = []
    verified_events = 0
    evaluated_minutes = 0
    for event_ticker, event in frame.groupby("event_ticker", sort=False):
        if not complete_partition(event):
            continue
        verified_events += 1
        expected_legs = event["bracket_ticker"].nunique()
        for ts, minute in event.groupby("ts", sort=False):
            if minute["bracket_ticker"].nunique() != expected_legs:
                continue
            if not ((minute["yes_bid_open"] > 0) & (minute["yes_ask_open"] > 0)).all():
                continue
            evaluated_minutes += 1
            buy_cost = float((minute["yes_ask_open"] + minute["yes_ask_open"].map(lambda p: fee(float(p), fee_rate))).sum())
            sell_proceeds = float((minute["yes_bid_open"] - minute["yes_bid_open"].map(lambda p: fee(float(p), fee_rate))).sum())
            if buy_cost <= 1.0 - edge_buffer:
                opportunities.append({
                    "series_ticker": series,
                    "event_ticker": event_ticker,
                    "candle_ts_utc": ts.isoformat(),
                    "direction": "buy_all_yes",
                    "legs": expected_legs,
                    "basket_net_edge": round(1.0 - buy_cost, 6),
                    "buy_cost_after_fees": round(buy_cost, 6),
                    "sell_proceeds_after_fees": round(sell_proceeds, 6),
                })
            if sell_proceeds >= 1.0 + edge_buffer:
                opportunities.append({
                    "series_ticker": series,
                    "event_ticker": event_ticker,
                    "candle_ts_utc": ts.isoformat(),
                    "direction": "sell_all_yes",
                    "legs": expected_legs,
                    "basket_net_edge": round(sell_proceeds - 1.0, 6),
                    "buy_cost_after_fees": round(buy_cost, 6),
                    "sell_proceeds_after_fees": round(sell_proceeds, 6),
                })
    return opportunities, verified_events, evaluated_minutes


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--series", default=",".join(SERIES))
    parser.add_argument("--taker-fee-rate", type=float, default=0.007)
    parser.add_argument("--edge-buffer", type=float, default=0.02, help="Minimum net basket edge after fees")
    args = parser.parse_args()
    if args.taker_fee_rate < 0 or args.edge_buffer < 0:
        raise ValueError("fee rate and edge buffer must be non-negative")

    selected = [item.strip() for item in args.series.split(",") if item.strip()]
    opportunities: list[dict[str, object]] = []
    partitions = minutes = 0
    for series in selected:
        print(f"scanning {series}", flush=True)
        found, event_count, minute_count = scan_series(series, args.taker_fee_rate, args.edge_buffer)
        opportunities.extend(found)
        partitions += event_count
        minutes += minute_count
        print(f"  verified events={event_count}, complete-book minutes={minute_count}, opportunities={len(found)}", flush=True)

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    out = OUT_DIR / "executable_cross_bracket_opportunities.csv"
    fields = [
        "series_ticker", "event_ticker", "candle_ts_utc", "direction", "legs",
        "basket_net_edge", "buy_cost_after_fees", "sell_proceeds_after_fees",
    ]
    with out.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        writer.writerows(opportunities)
    summary = {
        "series": selected,
        "verified_mutually_exclusive_partitions": partitions,
        "complete_book_minutes": minutes,
        "opportunities_after_fee_and_buffer": len(opportunities),
        "edge_buffer": args.edge_buffer,
        "fee_rate": args.taker_fee_rate,
        "result": "candidate" if opportunities else "no_historical_executable_basket_arbitrage_found",
        "limitation": "One-minute top-of-book data cannot prove simultaneous multi-leg fill capacity; any live opportunity requires depth checks and atomic/batched execution controls.",
    }
    (OUT_DIR / "executable_cross_bracket_summary.json").write_text(json.dumps(summary, indent=2, sort_keys=True), encoding="utf-8")
    print(json.dumps(summary, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
