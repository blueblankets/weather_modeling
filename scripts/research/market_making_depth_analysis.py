"""
market_making_depth_analysis.py
================================
Deep order book analysis for Kalshi weather market making.

Uses live Kalshi public API order book data to analyze:
1. Full depth distribution per bracket (size across price levels)
2. Market making capacity: how much volume can you capture at each price level
3. Adverse selection risk: who is posting liquidity, who is taking
4. Time-series depth snapshots to track liquidity migration
5. Dynamic spread modeling based on time-to-close and volatility

Usage:
  python scripts/research/market_making_depth_analysis.py
  python scripts/research/market_making_depth_analysis.py --bracket KXHIGHLAX-26JUL06-B72.5
"""

import sys
import json
import time
from pathlib import Path
from datetime import datetime, timezone
from collections import defaultdict

try:
    import requests
except ImportError:
    print("ERROR: 'requests' required", file=sys.stderr)
    sys.exit(1)

try:
    import pandas as pd
    import numpy as np
except ImportError:
    pd = np = None

ROOT = Path(__file__).resolve().parent.parent.parent
API_BASE = "https://api.elections.kalshi.com/trade-api/v2"
API_DELAY = 0.35
API_TIMEOUT = 30

OUTPUT_DIR = ROOT / "data" / "market_making"
OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
RESULTS_DIR = ROOT / "reports" / "research" / "market_making"
RESULTS_DIR.mkdir(parents=True, exist_ok=True)


def api_get(path, params=None):
    for attempt in range(3):
        try:
            r = requests.get(f"{API_BASE}{path}", params=params, timeout=API_TIMEOUT)
            if r.status_code == 200:
                return r.json()
            if r.status_code == 429:
                time.sleep(2 * (attempt + 1))
            if r.status_code in (400, 404):
                return None
        except requests.RequestException:
            time.sleep(2)
    return None


def fetch_events_for_series(series_ticker, status="open"):
    all_events = []
    cursor = None
    while True:
        params = {
            "series_ticker": series_ticker,
            "status": status,
            "limit": 200,
            "with_nested_markets": "true",
        }
        if cursor:
            params["cursor"] = cursor
        data = api_get("/events", params)
        if not data:
            break
        events = data.get("events", [])
        all_events.extend(events)
        cursor = data.get("cursor", "")
        if not cursor:
            break
    return all_events


def fetch_orderbook(ticker):
    data = api_get(f"/markets/{ticker}/orderbook")
    if not data:
        return {"yes_dollars": [], "no_dollars": []}
    return data.get("orderbook_fp", {"yes_dollars": [], "no_dollars": []})


def pf(val, default=0.0):
    """Parse fp string to float."""
    if val is None:
        return default
    try:
        return float(val)
    except (ValueError, TypeError):
        return default


def maker_fee(price):
    return 0.25 * 0.07 * price * (1 - price)


def taker_fee(price):
    return 0.70 * 0.07 * price * (1 - price)


# ---------------------------------------------------------------------------
# Deep order book analysis
# ---------------------------------------------------------------------------

def analyze_full_order_book(ticker):
    """Deep analysis of full order book for one market."""
    ob = fetch_orderbook(ticker)
    yes_dollars = ob.get("yes_dollars", [])
    no_dollars = ob.get("no_dollars", [])
    
    if not yes_dollars and not no_dollars:
        return None
    
    yes_levels = [(pf(p), pf(c)) for p, c in yes_dollars]
    no_levels = [(pf(p), pf(c)) for p, c in no_dollars]
    
    # Best levels
    best_yes_bid = yes_levels[-1][0] if yes_levels else 0
    best_yes_bid_size = yes_levels[-1][1] if yes_levels else 0
    best_no_bid = no_levels[-1][0] if no_levels else 0
    best_yes_ask = 1.0 - best_no_bid
    
    spread = best_yes_ask - best_yes_bid
    spread_bps = round(spread * 10000)
    midpoint = (best_yes_bid + best_yes_ask) / 2
    
    # YES side depth analysis
    yes_total_size = sum(c for _, c in yes_levels)
    yes_level_count = len(yes_levels)
    
    # Depth at various price deltas from best bid
    depth_steps = [0.01, 0.02, 0.03, 0.05, 0.10, 0.20, 0.50]
    yes_depth_by_delta = {}
    for step in depth_steps:
        cumulative = sum(c for p, c in yes_levels if p >= best_yes_bid - step)
        yes_depth_by_delta[f"{step:.2f}"] = round(cumulative, 2)
    
    # NO side depth analysis
    no_total_size = sum(c for _, c in no_levels)
    no_level_count = len(no_levels)
    
    no_depth_by_delta = {}
    for step in depth_steps:
        cumulative = sum(c for p, c in no_levels if p >= best_no_bid - step)
        no_depth_by_delta[f"{step:.2f}"] = round(cumulative, 2)
    
    # Concentration: what % of YES volume is in top 1, 3, 5 levels
    yes_sorted = sorted(yes_levels, key=lambda x: x[0], reverse=True)
    yes_top_n = {}
    for n in [1, 3, 5, 10]:
        vol = sum(c for _, c in yes_sorted[:n])
        pct = vol / yes_total_size * 100 if yes_total_size > 0 else 0
        yes_top_n[n] = {"volume": round(vol, 2), "pct": round(pct, 1)}
    
    # NO concentration
    no_sorted = sorted(no_levels, key=lambda x: x[0], reverse=True)
    no_top_n = {}
    for n in [1, 3, 5, 10]:
        vol = sum(c for _, c in no_sorted[:n])
        pct = vol / no_total_size * 100 if no_total_size > 0 else 0
        no_top_n[n] = {"volume": round(vol, 2), "pct": round(pct, 1)}
    
    # Weighted average price for first 1000 contracts on YES side
    # (how far through the book you go to get 1000 contracts)
    yes_cumulative = 0
    yes_price_1000 = None
    yes_slippage_1000 = None
    for p, c in reversed(yes_levels):
        yes_cumulative += c
        if yes_cumulative >= 1000 and yes_price_1000 is None:
            yes_price_1000 = p
            yes_slippage_1000 = best_yes_bid - p
    
    # Market making capacity
    # If you post at best bid, how many contracts could you capture?
    # This is limited by the ask side — how many contracts at best_yes_ask
    # (implied from NO bids)
    ask_side_volume_at_top = 0
    for p, c in reversed(no_levels):
        implied_ask = 1.0 - p
        if implied_ask <= best_yes_ask + 0.01:
            ask_side_volume_at_top += c
    
    # Maker strategy viability
    maker_gross = spread
    maker_rebate = maker_fee(best_yes_bid)
    maker_exit_fee = taker_fee(best_yes_ask)
    maker_net = maker_gross + maker_rebate - maker_exit_fee
    maker_net_per_contract = round(maker_net * 100, 4)  # cents
    
    # Maximum maker position: limited by top-level bid size and top-level NO bid size
    max_maker_yes = min(best_yes_bid_size, ask_side_volume_at_top)
    max_maker_no = min(best_no_bid, sum(c for _, c in yes_levels[-1:]))  # approximate
    
    return {
        "ticker": ticker,
        "best_yes_bid": best_yes_bid,
        "best_yes_ask": best_yes_ask,
        "midpoint": round(midpoint, 4),
        "spread": round(spread, 4),
        "spread_bps": spread_bps,
        "yes_depth": {
            "levels": yes_level_count,
            "total_size": round(yes_total_size, 2),
            "best_size": round(best_yes_bid_size, 2),
            "depth_by_delta": yes_depth_by_delta,
            "concentration": yes_top_n,
            "price_for_1000_contracts": round(yes_price_1000, 4) if yes_price_1000 else None,
            "slippage_to_1000": round(yes_slippage_1000, 4) if yes_slippage_1000 else None,
        },
        "no_depth": {
            "levels": no_level_count,
            "total_size": round(no_total_size, 2),
            "depth_by_delta": no_depth_by_delta,
            "concentration": no_top_n,
        },
        "maker_strategy": {
            "gross_per_contract_cents": round(maker_gross * 100, 4),
            "rebate_per_contract_cents": round(maker_rebate * 100, 4),
            "exit_fee_cents": round(maker_exit_fee * 100, 4),
            "net_per_contract_cents": maker_net_per_contract,
            "max_yes_position_at_best": round(max_maker_yes, 2),
            "max_net_profit_at_best": round(max_maker_yes * maker_net * 100, 2) if max_maker_yes > 0 else 0,
        },
    }


def format_order_book_visual(yes_levels, no_levels, max_rows=15):
    """Format a visual representation of the order book."""
    lines = []
    
    # Show implied YES ask side (derived from NO bids)
    lines.append("─── ASK (Implied from NO Bids) ───")
    if no_levels:
        for p, c in reversed(no_levels[-max_rows:]):
            implied_ask = 1.0 - float(p)
            lines.append(f"    ${implied_ask:.4f}  x  {c:>10s}  (NO bid at ${p})")
    
    lines.append("")
    lines.append(f"  Spread: {best_yes_ask - best_yes_bid:.4f}")
    lines.append("")
    
    # Show YES bid side
    lines.append("─── BID (YES Bids) ───")
    if yes_levels:
        for p, c in reversed(yes_levels[-max_rows:]):
            lines.append(f"    ${float(p):.4f}  x  {c:>10s}")
    
    return "\n".join(lines)


def deep_analyze_event(event):
    """Run deep analysis on all brackets of one event."""
    event_ticker = event.get("event_ticker", "")
    series_ticker = event.get("series_ticker", "")
    title = event.get("title", "")
    markets = event.get("markets", [])
    close_time = event.get("close_time", "")
    
    results = []
    for m in markets:
        ticker = m.get("ticker", "")
        analysis = analyze_full_order_book(ticker)
        if analysis is None:
            continue
        
        # Merge market metadata
        analysis["event_ticker"] = event_ticker
        analysis["series_ticker"] = series_ticker
        analysis["event_title"] = title
        analysis["close_time"] = close_time
        analysis["strike_type"] = m.get("strike_type", "")
        analysis["cap_strike"] = m.get("cap_strike")
        analysis["yes_sub_title"] = m.get("yes_sub_title", "")
        analysis["volume"] = pf(m.get("volume_fp"))
        analysis["volume_24h"] = pf(m.get("volume_24h_fp"))
        analysis["open_interest"] = pf(m.get("open_interest_fp"))
        
        results.append(analysis)
        time.sleep(API_DELAY)
    
    return results


def run_deep_scan(series_list):
    """Run deep order book scan on multiple series."""
    timestamp = datetime.now(timezone.utc).isoformat()
    all_results = []
    
    print(f"Deep order book scan of {len(series_list)} series...")
    for idx, series in enumerate(series_list):
        print(f"  [{idx+1}/{len(series_list)}] {series}...", end=" ")
        events = fetch_events_for_series(series, status="open")
        if not events:
            print("no open events")
            continue
        
        events = events[:2]  # max 2 events per series
        print(f"{len(events)} event(s)")
        
        for ev in events:
            et = ev.get("event_ticker", "")
            print(f"    {et}")
            bracket_results = deep_analyze_event(ev)
            
            for br in bracket_results:
                br["scan_timestamp"] = timestamp
                all_results.append(br)
            
            # Per-event summary
            if bracket_results:
                profits = [b["maker_strategy"]["net_per_contract_cents"] for b in bracket_results]
                capacities = [b["maker_strategy"]["max_yes_position_at_best"] for b in bracket_results]
                if profits:
                    print(f"      Maker net: {min(profits):.3f}c to {max(profits):.3f}c per contract")
                    print(f"      Max position at best: {min(capacities):.0f} to {max(capacities):.0f} contracts")
        
        time.sleep(API_DELAY)
    
    return all_results, timestamp


def print_deep_summary(results):
    if not results:
        print("No results.")
        return
    
    print(f"\n{'='*120}")
    print(f"DEEP ORDER BOOK ANALYSIS — {len(results)} brackets")
    print(f"{'='*120}")
    
    by_series = defaultdict(list)
    for r in results:
        by_series[r["series_ticker"]].append(r)
    
    for series in sorted(by_series.keys()):
        brackets = by_series[series]
        brackets.sort(key=lambda x: x.get("midpoint", 0) or 0)
        
        print(f"\n{'─'*120}")
        print(f"  {series}")
        print(f"{'─'*120}")
        print(f"  {'Bracket':35s} {'Mid':>5s} {'SprdBps':>7s} {'BidSz':>7s} {'YLvls':>6s} {'NLvls':>6s} {'YESDp1c':>8s} {'MkrNt¢':>7s} {'MaxPos':>6s} {'Max$':>6s}")
        print(f"  {'─'*105}")
        
        for b in brackets:
            ticker_short = b["ticker"].replace(f"{series}-", "") if series in b["ticker"] else b["ticker"]
            mid = f"{b['midpoint']:.3f}" if b.get("midpoint") else "N/A"
            spd = b.get("spread_bps", "N/A")
            bid_sz = f"{b['yes_depth']['best_size']:.0f}"
            yl = b["yes_depth"]["levels"]
            nl = b["no_depth"]["levels"]
            yd1c = b["yes_depth"]["depth_by_delta"].get("0.01", 0)
            mkr = b["maker_strategy"]["net_per_contract_cents"]
            mx = b["maker_strategy"]["max_yes_position_at_best"]
            mxc = b["maker_strategy"]["max_net_profit_at_best"]
            
            print(f"  {ticker_short:35s} {mid:>5s} {spd!s:>7s} {bid_sz:>7s} {yl:>6d} {nl:>6d} {yd1c:>8.0f} {mkr:>7.3f} {mx:>6.0f} {mxc:>6.1f}")
    
    # Overall stats
    print(f"\n{'─'*120}")
    maker_net_all = [b["maker_strategy"]["net_per_contract_cents"] for b in results]
    maker_cap = [b["maker_strategy"]["max_yes_position_at_best"] for b in results]
    maker_profits = [b["maker_strategy"]["max_net_profit_at_best"] for b in results]
    if maker_net_all:
        print(f"  Maker net profit range: ${min(maker_net_all):.3f}c to ${max(maker_net_all):.3f}c per contract")
        print(f"  Maker position capacity: {min(maker_cap):.0f} to {max(maker_cap):.0f} contracts")
        print(f"  Max profit at best bid: ${min(maker_profits):.1f} to ${max(maker_profits):.1f}")
        print(f"  Total theoretical profit capacity: ${sum(maker_profits):.1f}")
    print(f"{'─'*120}")


def save_deep_results(results, timestamp, tag=""):
    # Save structured JSON for downstream analysis
    path = OUTPUT_DIR / f"deep_orderbook_{timestamp.split('T')[0]}{tag}.json"
    with open(path, "w") as f:
        json.dump({
            "timestamp": timestamp,
            "n_brackets": len(results),
            "results": results,
        }, f, indent=2, default=str)
    print(f"\nSaved: {path}")
    
    # Also save a CSV summary
    csv_path = RESULTS_DIR / "market_making_depth_summary.csv"
    write_header = not csv_path.exists()
    with open(csv_path, "a") as f:
        import csv as csv_mod
        w = csv_mod.writer(f)
        if write_header:
            w.writerow([
                "timestamp", "series", "event", "ticker", "midpoint", "spread_bps",
                "best_yes_bid", "best_yes_ask", "bid_size", "yes_levels", "no_levels",
                "yes_depth_1c", "yes_depth_2c", "yes_depth_5c",
                "maker_net_cents", "max_position", "max_profit_cents",
                "volume", "open_interest"
            ])
        for b in results:
            w.writerow([
                timestamp, b.get("series_ticker"), b.get("event_ticker"), b.get("ticker"),
                b.get("midpoint"), b.get("spread_bps"),
                b.get("best_yes_bid"), b.get("best_yes_ask"),
                b.get("yes_depth", {}).get("best_size"),
                b.get("yes_depth", {}).get("levels"),
                b.get("no_depth", {}).get("levels"),
                b.get("yes_depth", {}).get("depth_by_delta", {}).get("0.01"),
                b.get("yes_depth", {}).get("depth_by_delta", {}).get("0.02"),
                b.get("yes_depth", {}).get("depth_by_delta", {}).get("0.05"),
                b.get("maker_strategy", {}).get("net_per_contract_cents"),
                b.get("maker_strategy", {}).get("max_yes_position_at_best"),
                b.get("maker_strategy", {}).get("max_net_profit_at_best"),
                b.get("volume"), b.get("open_interest"),
            ])
    print(f"Appended to: {csv_path}")


def analyze_single_bracket(ticker):
    """Analyze and display a single bracket's full order book."""
    analysis = analyze_full_order_book(ticker)
    if analysis is None:
        print(f"No order book data for {ticker}")
        return
    
    print(f"\n{'='*60}")
    print(f"  ORDER BOOK ANALYSIS: {ticker}")
    print(f"{'='*60}")
    print(f"  Best YES Bid:  ${analysis['best_yes_bid']:.4f}  (size: {analysis['yes_depth']['best_size']:.0f})")
    print(f"  Best YES Ask:  ${analysis['best_yes_ask']:.4f}  (implied from NO bid)")
    print(f"  Spread:        ${analysis['spread']:.4f}  ({analysis['spread_bps']} bps)")
    print(f"  Midpoint:      ${analysis['midpoint']:.4f}")
    
    print(f"\n  ── YES Depth ({analysis['yes_depth']['levels']} levels, {analysis['yes_depth']['total_size']:.0f} total) ──")
    for step, vol in analysis['yes_depth']['depth_by_delta'].items():
        print(f"    Within ${step} of best bid: {vol:.0f} contracts")
    print(f"    Concentration:")
    for n, info in analysis['yes_depth']['concentration'].items():
        print(f"      Top {n:2d} levels: {info['volume']:.0f} contracts ({info['pct']:.1f}%)")
    
    print(f"\n  ── NO Depth ({analysis['no_depth']['levels']} levels, {analysis['no_depth']['total_size']:.0f} total) ──")
    for step, vol in analysis['no_depth']['depth_by_delta'].items():
        print(f"    Within ${step} of best NO bid: {vol:.0f} contracts")
    for n, info in analysis['no_depth']['concentration'].items():
        print(f"      Top {n:2d} levels: {info['volume']:.0f} contracts ({info['pct']:.1f}%)")
    
    print(f"\n  ── Market Making Strategy ──")
    ms = analysis['maker_strategy']
    print(f"    Gross per contract:     {ms['gross_per_contract_cents']:.3f}c")
    print(f"    + Maker rebate:         +{ms['rebate_per_contract_cents']:.3f}c")
    print(f"    - Exit taker fee:       -{ms['exit_fee_cents']:.3f}c")
    print(f"    ─────────────────────────────")
    print(f"    Net per contract:       {ms['net_per_contract_cents']:.3f}c")
    print(f"    Max position at best:   {ms['max_yes_position_at_best']:.0f} contracts")
    print(f"    Max profit at best:     ${ms['max_net_profit_at_best']:.2f}")
    
    # Full order book visual
    ob = fetch_orderbook(ticker)
    yes_dollars = ob.get("yes_dollars", [])
    no_dollars = ob.get("no_dollars", [])
    
    print(f"\n  ── Full Order Book ──")
    print(f"  ASK (implied from NO bids):")
    if no_dollars:
        for p, c in reversed(no_dollars[-15:]):
            implied_ask = 1.0 - float(p)
            print(f"    ${implied_ask:.4f}  x  {c:>10s}")
    print(f"  ───────────────── $1.00 ─────")
    print(f"  BID (YES bids):")
    if yes_dollars:
        for p, c in reversed(yes_dollars[-15:]):
            print(f"    ${float(p):.4f}  x  {c:>10s}")


# ---------------------------------------------------------------------------
# Historical spread regression (time-to-close, volume, etc.)
# ---------------------------------------------------------------------------

def analyze_historical_spread_regression():
    """Build a model of spread ~ time_to_close + volume + city + midpoint.
    
    Uses 1-min KXHIGH data to understand what drives spread dynamics.
    """
    if pd is None:
        print("pandas needed")
        return
    
    data_dir = ROOT / "data" / "raw" / "kalshi_1min"
    if not data_dir.exists():
        print(f"No data at {data_dir}")
        return
    
    print("\nBuilding spread regression model from 1-min data...")
    
    samples = []
    for fpath in sorted(data_dir.glob("KXHIGH*_1min_2026.csv"))[:5]:  # 5 cities
        city_code = fpath.stem.replace("_1min_2026", "")
        df = pd.read_csv(fpath, nrows=100_000)
        df["candle_ts_utc"] = pd.to_datetime(df["candle_ts_utc"])
        df["hour_utc"] = df["candle_ts_utc"].dt.hour
        
        for col in ['yes_bid_close', 'yes_ask_close', 'trade_volume']:
            if col in df.columns:
                df[col] = pd.to_numeric(df[col], errors='coerce')
        
        valid = df.dropna(subset=['yes_bid_close', 'yes_ask_close']).copy()
        valid = valid[valid['yes_ask_close'] > valid['yes_bid_close']]
        
        if len(valid) > 0:
            valid["spread_bps"] = (valid["yes_ask_close"] - valid["yes_bid_close"]) * 10000
            valid["midpoint"] = (valid["yes_bid_close"] + valid["yes_ask_close"]) / 2
            valid["log_volume"] = np.log1p(valid["trade_volume"])
            valid["city"] = city_code
            
            samples.append(valid[["spread_bps", "midpoint", "hour_utc", "log_volume", "city"]])
    
    if not samples:
        print("No data")
        return
    
    full = pd.concat(samples, ignore_index=True)
    print(f"\nTotal observations: {len(full):,}")
    print(f"Mean spread: {full['spread_bps'].mean():.1f} bps")
    print(f"Median spread: {full['spread_bps'].median():.1f} bps")
    
    # Correlation matrix
    numeric = full.select_dtypes(include=[np.number]).dropna()
    corr = numeric.corr()["spread_bps"].sort_values(ascending=False)
    print(f"\n  Correlation with spread:")
    print(f"    {corr.to_string()}")
    
    # Grouped means
    print(f"\n  Spread by hour:")
    hour_means = full.groupby("hour_utc")["spread_bps"].agg(["mean", "median", "count"])
    for h, row in hour_means.iterrows():
        print(f"    UTC {h:02d}: mean={row['mean']:.0f} median={row['median']:.0f} n={row['count']:,.0f}")
    
    print(f"\n  Spread by midpoint bucket:")
    full["mp_bucket"] = pd.cut(full["midpoint"], 
                                bins=[0, 0.1, 0.2, 0.3, 0.4, 0.5, 0.6, 0.7, 0.8, 0.9, 1.0],
                                labels=["0-10c","10-20c","20-30c","30-40c","40-50c",
                                        "50-60c","60-70c","70-80c","80-90c","90-100c"])
    mp_means = full.groupby("mp_bucket", observed=True)["spread_bps"].agg(["mean", "median", "count"])
    for b, row in mp_means.iterrows():
        print(f"    {b:>8s}: mean={row['mean']:.0f} median={row['median']:.0f} n={row['count']:,.0f}")
    
    # Save
    output = {
        "total_obs": len(full),
        "overall_mean_bps": round(full["spread_bps"].mean(), 1),
        "overall_median_bps": round(full["spread_bps"].median(), 1),
        "spread_std_bps": round(full["spread_bps"].std(), 1),
        "correlation_with_spread": corr.to_dict(),
        "by_hour": {str(h): {"mean": round(r["mean"], 1), "median": round(r["median"], 1), "n": int(r["count"])}
                    for h, r in hour_means.iterrows()},
        "by_midpoint": {str(b): {"mean": round(r["mean"], 1), "median": round(r["median"], 1), "n": int(r["count"])}
                       for b, r in mp_means.iterrows()},
    }
    path = RESULTS_DIR / "spread_regression.json"
    with open(path, "w") as f:
        json.dump(output, f, indent=2, default=str)
    print(f"\nSaved: {path}")
    
    return output


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

SIGNIFICANT = ["KXHIGHTPHX", "KXHIGHLAX", "KXHIGHTHOU", "KXHIGHMIA", "KXHIGHTMIN", "KXHIGHTLV"]
ALL_KXHIGH = [
    "KXHIGHTPHX", "KXHIGHLAX", "KXHIGHTHOU", "KXHIGHMIA", "KXHIGHTMIN", "KXHIGHTLV",
    "KXHIGHNY", "KXHIGHCHI", "KXHIGHSFO", "KXHIGHDEN", "KXHIGHSEA", "KXHIGHATL",
    "KXHIGHBOS", "KXHIGHDAL", "KXHIGHORL", "KXHIGHPHL", "KXHIGHPOR", "KXHIGHDTW",
]


def main():
    import argparse
    parser = argparse.ArgumentParser(description="Kalshi Market Making Depth Analysis")
    parser.add_argument("--bracket", type=str, help="Single bracket ticker to analyze")
    parser.add_argument("--deep-scan", action="store_true", help="Deep scan all significant cities")
    parser.add_argument("--regression", action="store_true", help="Historical spread regression analysis")
    parser.add_argument("--series", choices=["significant", "kxhigh", "all"], default="significant")
    
    args = parser.parse_args()
    
    if args.bracket:
        analyze_single_bracket(args.bracket)
        return
    
    if args.regression:
        analyze_historical_spread_regression()
        return
    
    if args.deep_scan:
        series = {
            "significant": SIGNIFICANT,
            "kxhigh": ALL_KXHIGH,
            "all": ALL_KXHIGH + ["KXLOWTLAX", "KXLOWTCHI", "KXLOWTSFO"],
        }[args.series]
        results, ts = run_deep_scan(series)
        print_deep_summary(results)
        save_deep_results(results, ts)
        return
    
    # Default: single bracket from a known event
    print("Analyzing first available bracket from Los Angeles...")
    events = fetch_events_for_series("KXHIGHLAX", status="open")
    if events:
        markets = events[0].get("markets", [])
        if markets:
            # Pick mid-range bracket
            mid_markets = [m for m in markets if 0.05 < pf(m.get("yes_bid_dollars")) < 0.95]
            target = mid_markets[0] if mid_markets else markets[0]
            analyze_single_bracket(target["ticker"])
        else:
            print("No markets found")
    else:
        print("No open events for KXHIGHLAX")


if __name__ == "__main__":
    main()
