"""Executable, event-level test of the pre-event KXHIGH drift signal.

This replaces the legacy midpoint/maker simulations.  It selects a bracket
using only quotes before T-8, enters by lifting the next recorded YES ask, and
exits by hitting the next recorded YES bid at T-1.  The result is compared with
random eligible brackets inside each event, so generic intraday price drift
does not masquerade as a signal.
"""

from __future__ import annotations

import argparse
import csv
import json
from pathlib import Path

import numpy as np
import pandas as pd


ROOT = Path(__file__).resolve().parent.parent.parent
DATA_DIR = ROOT / "data" / "processed" / "merged_1min"
OUT_DIR = ROOT / "reports" / "research" / "intraday_drift_executable"

SERIES = [
    "KXHIGHLAX", "KXHIGHNY", "KXHIGHTATL", "KXHIGHMIA", "KXHIGHTPHX",
    "KXHIGHTSFO", "KXHIGHTHOU", "KXHIGHTSEA", "KXHIGHTDC", "KXHIGHTBOS",
]
COLS = [
    "event_date", "event_ticker", "bracket_ticker", "candle_ts_utc",
    "yes_bid_open", "yes_ask_open", "midpoint",
]


def taker_fee(price: float, rate: float) -> float:
    """Conservative per-leg fee approximation; configurable by account tier."""
    return rate * price * (1.0 - price)


def entry_state(rows: pd.DataFrame, cutoff: pd.Timestamp) -> tuple[float, float] | None:
    """Return signal midpoint and executable entry ask with no within-minute lookahead."""
    before = rows[rows["ts"] < cutoff]
    after = rows[rows["ts"] >= cutoff]
    if len(before) < 2 or after.empty:
        return None
    signal_mid = float(before.iloc[-1]["midpoint"])
    execution = float(after.iloc[0]["yes_ask_open"])
    if not (0 < signal_mid < 1 and 0 < execution < 1):
        return None
    return signal_mid, execution


def exit_bid_or_zero(rows: pd.DataFrame, cutoff: pd.Timestamp) -> float:
    """Use the first executable bid at T-1; an absent bid is an unsellable zero."""
    after = rows[rows["ts"] >= cutoff]
    if after.empty:
        return 0.0
    bid = float(after.iloc[0]["yes_bid_open"])
    return bid if 0 < bid < 1 else 0.0


def event_trade(event: pd.DataFrame, fee_rate: float) -> tuple[dict[str, object] | None, list[tuple[str, float]]]:
    """Create the signal trade and the eligible random-bracket comparator set."""
    close = event["ts"].max().floor("min")
    entry_cutoff = close - pd.Timedelta(hours=8)
    exit_cutoff = close - pd.Timedelta(hours=1)
    candidates: list[dict[str, object]] = []
    for ticker, rows in event.groupby("bracket_ticker", sort=False):
        rows = rows.sort_values("ts")
        early = rows[rows["ts"] < entry_cutoff]
        if len(early) < 2:
            continue
        first_mid = float(early.iloc[0]["midpoint"])
        state_in = entry_state(rows, entry_cutoff)
        if state_in is None or not (0 < first_mid < 1):
            continue
        signal_mid, entry_ask = state_in
        exit_bid = exit_bid_or_zero(rows, exit_cutoff)
        pnl = exit_bid - entry_ask - taker_fee(entry_ask, fee_rate) - taker_fee(exit_bid, fee_rate)
        candidates.append({
            "bracket_ticker": ticker,
            "drift": signal_mid - first_mid,
            "entry_ask": entry_ask,
            "exit_bid": exit_bid,
            "pnl": pnl,
        })
    if not candidates:
        return None, []
    selected = max(candidates, key=lambda row: float(row["drift"]))
    selected["eligible_bracket_count"] = len(candidates)
    return selected, [(str(row["bracket_ticker"]), float(row["pnl"])) for row in candidates]


def load_series(series: str, fee_rate: float) -> tuple[list[dict[str, object]], list[list[float]]]:
    path = DATA_DIR / f"{series}_merged.csv"
    if not path.exists():
        return [], []
    frame = pd.read_csv(path, usecols=COLS, low_memory=False)
    frame["ts"] = pd.to_datetime(frame["candle_ts_utc"], utc=True)
    frame = frame.dropna(subset=["midpoint", "yes_bid_open", "yes_ask_open"])
    trades: list[dict[str, object]] = []
    alternatives: list[list[float]] = []
    for event_ticker, event in frame.groupby("event_ticker", sort=False):
        selected, eligible = event_trade(event, fee_rate)
        if selected is None:
            continue
        trade = dict(selected)
        trade["series_ticker"] = series
        trade["event_ticker"] = event_ticker
        trade["event_date"] = str(event["event_date"].iloc[0])
        trades.append(trade)
        alternatives.append([pnl for _, pnl in eligible])
    return trades, alternatives


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--series", default=",".join(SERIES))
    parser.add_argument("--taker-fee-rate", type=float, default=0.007)
    parser.add_argument("--permutations", type=int, default=10_000)
    parser.add_argument("--seed", type=int, default=20260711)
    args = parser.parse_args()
    if args.taker_fee_rate < 0:
        raise ValueError("taker fee rate must be non-negative")

    selected_series = [value.strip() for value in args.series.split(",") if value.strip()]
    all_trades: list[dict[str, object]] = []
    all_alternatives: list[list[float]] = []
    for series in selected_series:
        print(f"loading {series}", flush=True)
        trades, alternatives = load_series(series, args.taker_fee_rate)
        all_trades.extend(trades)
        all_alternatives.extend(alternatives)
        print(f"  {len(trades)} executable event trades", flush=True)
    if not all_trades:
        raise RuntimeError("no executable trades found")

    observed = float(sum(float(row["pnl"]) for row in all_trades))
    rng = np.random.default_rng(args.seed)
    null = np.empty(args.permutations)
    for idx in range(args.permutations):
        null[idx] = sum(pool[rng.integers(len(pool))] for pool in all_alternatives)
    p_value = float((np.count_nonzero(null >= observed) + 1) / (len(null) + 1))
    competitive = [index for index, pool in enumerate(all_alternatives) if len(pool) >= 2]
    observed_competitive = float(sum(float(all_trades[index]["pnl"]) for index in competitive))
    null_competitive = np.empty(args.permutations)
    for idx in range(args.permutations):
        null_competitive[idx] = sum(
            all_alternatives[index][rng.integers(len(all_alternatives[index]))]
            for index in competitive
        )
    competitive_p = float(
        (np.count_nonzero(null_competitive >= observed_competitive) + 1) / (len(null_competitive) + 1)
    )

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    trades_path = OUT_DIR / "executable_drift_trades.csv"
    with trades_path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(all_trades[0]))
        writer.writeheader()
        writer.writerows(all_trades)
    frame = pd.DataFrame(all_trades)
    city = frame.groupby("series_ticker").agg(
        trades=("pnl", "size"),
        pnl=("pnl", "sum"),
        mean_pnl=("pnl", "mean"),
        positive_rate=("pnl", lambda values: float((values > 0).mean())),
    ).reset_index()
    city.to_csv(OUT_DIR / "executable_drift_by_series.csv", index=False)
    summary = {
        "execution": "buy YES at first recorded ask at/after T-8; sell YES at first recorded bid at/after T-1",
        "signal": "select maximum early-to-T-8 midpoint drift using only observations before T-8",
        "fees": {"formula": "rate * price * (1-price) per leg", "rate": args.taker_fee_rate},
        "trades": len(all_trades),
        "series": selected_series,
        "total_pnl": round(observed, 6),
        "mean_pnl": round(float(frame["pnl"].mean()), 6),
        "positive_rate": round(float((frame["pnl"] > 0).mean()), 6),
        "random_bracket_null_mean": round(float(null.mean()), 6),
        "random_bracket_null_95th": round(float(np.quantile(null, 0.95)), 6),
        "one_sided_random_bracket_p_value": p_value,
        "competitive_events": len(competitive),
        "competitive_total_pnl": round(observed_competitive, 6),
        "competitive_random_bracket_null_mean": round(float(null_competitive.mean()), 6),
        "competitive_one_sided_random_bracket_p_value": competitive_p,
        "passes_executable_gate": bool(observed > 0 and p_value < 0.05),
        "limitations": "This is executable for a taker using recorded best quotes, but cannot establish passive-order fill probability or queue position.",
    }
    (OUT_DIR / "executable_drift_summary.json").write_text(json.dumps(summary, indent=2, sort_keys=True), encoding="utf-8")
    print(json.dumps(summary, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
