"""
market_making_orderbook.py
==========================
Analyze live Kalshi order book data for market making research.

Uses the public Kalshi API (no auth needed) to:
1. Fetch full order book depth for all open weather event brackets
2. Calculate spread, depth, order flow imbalance
3. Compute market making viability metrics per bracket
4. Historical order book snapshot collection

Usage:
  python scripts/research/market_making_orderbook.py [--collect N] [--analyse]
"""

import sys
import json
import time
import csv
from datetime import datetime, timezone
from pathlib import Path
from collections import defaultdict

try:
    import requests
except ImportError:
    print("ERROR: 'requests' is required. pip install requests", file=sys.stderr)
    sys.exit(1)

try:
    import pandas as pd
    import numpy as np
except ImportError:
    pd = None
    np = None
    print("WARNING: pandas not available. Install with: pip install pandas numpy")

# ---------------------------------------------------------------------------
# Configuration
# ---------------------------------------------------------------------------

ROOT = Path(__file__).resolve().parent.parent.parent

API_BASE = "https://api.elections.kalshi.com/trade-api/v2"

# 18 cities with KXHIGH series
ALL_KXHIGH_SERIES = [
    "KXHIGHTPHX", "KXHIGHLAX", "KXHIGHTHOU", "KXHIGHMIA", "KXHIGHTMIN", "KXHIGHTLV",
    "KXHIGHNY", "KXHIGHCHI", "KXHIGHSFO", "KXHIGHDEN", "KXHIGHSEA", "KXHIGHATL",
    "KXHIGHBOS", "KXHIGHDAL", "KXHIGHORL", "KXHIGHPHL", "KXHIGHPOR", "KXHIGHDTW",
]

# 3 LOWT series
LOWT_SERIES = ["KXLOWTLAX", "KXLOWTCHI", "KXLOWTSFO"]

ALL_SERIES = ALL_KXHIGH_SERIES + LOWT_SERIES

SIGNIFICANT_CITIES = [
    "KXHIGHTPHX", "KXHIGHLAX", "KXHIGHTHOU", "KXHIGHMIA", "KXHIGHTMIN", "KXHIGHTLV",
]

API_DELAY = 0.35  # seconds between API calls
API_TIMEOUT = 30

OUTPUT_DIR = ROOT / "data" / "market_making"
OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

RESULTS_DIR = ROOT / "reports" / "research" / "market_making"
RESULTS_DIR.mkdir(parents=True, exist_ok=True)


# ---------------------------------------------------------------------------
# API helpers
# ---------------------------------------------------------------------------

def api_get(path, params=None):
    """GET request to Kalshi public API with retry."""
    for attempt in range(3):
        try:
            r = requests.get(f"{API_BASE}{path}", params=params, timeout=API_TIMEOUT)
            if r.status_code == 200:
                return r.json()
            if r.status_code == 429:
                time.sleep(2 * (attempt + 1))
                continue
            if r.status_code in (400, 404):
                return None
        except requests.RequestException:
            time.sleep(2)
    return None


def fetch_events_for_series(series_ticker, status="open"):
    """Get all events for a given series ticker (e.g. KXHIGHTPHX).
    Returns list of event dicts with nested markets.
    """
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
    """Get full order book for a market ticker.
    Returns dict with yes_dollars and no_dollars arrays.
    """
    data = api_get(f"/markets/{ticker}/orderbook")
    if not data:
        return {"yes_dollars": [], "no_dollars": []}
    return data.get("orderbook_fp", {"yes_dollars": [], "no_dollars": []})


def parse_fp(val, default=0.0):
    """Parse fixed-point string to float."""
    if val is None:
        return default
    try:
        return float(val)
    except (ValueError, TypeError):
        return default


# ---------------------------------------------------------------------------
# Market Making Analysis
# ---------------------------------------------------------------------------

def analyze_market(market, orderbook):
    """Analyze a single market/bracket for market making viability.
    
    Parameters
    ----------
    market : dict - from events API (has yes_bid_dollars, yes_ask_dollars, etc.)
    orderbook : dict - from orderbook API (has yes_dollars, no_dollars arrays)
    
    Returns
    -------
    dict with market making metrics
    """
    ticker = market.get("ticker", "")
    
    yes_bid = parse_fp(market.get("yes_bid_dollars"))
    yes_ask = parse_fp(market.get("yes_ask_dollars"))
    yes_bid_size = parse_fp(market.get("yes_bid_size_fp"))
    yes_ask_size = parse_fp(market.get("yes_ask_size_fp"))
    volume = parse_fp(market.get("volume_fp"))
    volume_24h = parse_fp(market.get("volume_24h_fp"))
    open_interest = parse_fp(market.get("open_interest_fp"))
    last_price = parse_fp(market.get("last_price_dollars"))
    previous_yes_bid = parse_fp(market.get("previous_yes_bid_dollars"))
    no_bid = parse_fp(market.get("no_bid_dollars"))
    no_ask = parse_fp(market.get("no_ask_dollars"))
    
    yes_bids = orderbook.get("yes_dollars", [])
    no_bids = orderbook.get("no_dollars", [])
    
    # Implied ask: 1.0 - best NO bid
    best_no_bid = parse_fp(no_bids[-1][0]) if no_bids else None
    implied_yes_ask = 1.0 - best_no_bid if best_no_bid is not None and best_no_bid < 1.0 else yes_ask
    
    best_yes_bid = parse_fp(yes_bids[-1][0]) if yes_bids else yes_bid
    
    # Spread calculation
    spread = implied_yes_ask - best_yes_bid if best_yes_bid is not None and implied_yes_ask is not None else None
    spread_bps = spread * 10000 if spread is not None and spread > 0 else None
    
    # Depth calculations
    yes_depth_levels = len(yes_bids)
    no_depth_levels = len(no_bids)
    
    # Total YES bid size (sum across all levels)
    total_yes_bid_size = sum(parse_fp(c) for _, c in yes_bids)
    total_no_bid_size = sum(parse_fp(c) for _, c in no_bids)
    
    # Top-5 YES bid depth (contracts within 5 ticks of best bid)
    top5_yes_size = sum(parse_fp(c) for _, c in yes_bids[-5:]) if len(yes_bids) >= 5 else sum(parse_fp(c) for _, c in yes_bids)
    top5_no_size = sum(parse_fp(c) for _, c in no_bids[-5:]) if len(no_bids) >= 5 else sum(parse_fp(c) for _, c in no_bids)
    
    # Implied from order book: available maker depth at best level
    best_yes_bid_size = parse_fp(yes_bids[-1][1]) if yes_bids else 0
    maker_yes_depth = best_yes_bid_size  # contracts you could join at best bid
    
    # Spread-to-depth ratio (wider spread + deep = better for MM)
    depth_score = None
    if spread_bps and best_yes_bid_size > 0:
        depth_score = spread_bps / (best_yes_bid_size ** 0.5)  # sqrt scaling
    
    # Midpoint
    midpoint = (best_yes_bid + implied_yes_ask) / 2 if best_yes_bid is not None and implied_yes_ask is not None else None
    
    # Price change from previous bid
    price_change = best_yes_bid - previous_yes_bid if best_yes_bid is not None and previous_yes_bid is not None else 0
    
    # Implied no spread
    implied_no_ask = 1.0 - best_yes_bid if best_yes_bid is not None else None
    best_no_bid_actual = parse_fp(no_bids[-1][0]) if no_bids else no_bid
    no_spread = implied_no_ask - best_no_bid_actual if implied_no_ask is not None and best_no_bid_actual is not None else None
    
    # Market making viability
    # Maker strategy: post at best bid (earn rebate), exit at implied ask (taker fee)
    maker_gross = spread  # gross = ask - bid
    maker_rebate = 0.25 * 0.07 * best_yes_bid * (1 - best_yes_bid) if best_yes_bid is not None and best_yes_bid > 0 else 0
    maker_taker_exit_fee = 0.70 * 0.07 * implied_yes_ask * (1 - implied_yes_ask) if implied_yes_ask is not None else 0
    maker_net = (maker_gross + maker_rebate - maker_taker_exit_fee) if maker_gross is not None else None
    maker_net_cents = maker_net * 100 if maker_net is not None else None
    
    # Taker strategy: buy at best YES bid, sell at implied YES ask (pay both fees)
    taker_fee_entry = 0.70 * 0.07 * best_yes_bid * (1 - best_yes_bid) if best_yes_bid is not None else 0
    taker_fee_exit = 0.70 * 0.07 * implied_yes_ask * (1 - implied_yes_ask) if implied_yes_ask is not None else 0
    taker_net = (maker_gross - taker_fee_entry - taker_fee_exit) if maker_gross is not None else None
    taker_net_cents = taker_net * 100 if taker_net is not None else None
    
    return {
        "ticker": ticker,
        "yes_bid": best_yes_bid,
        "yes_ask": implied_yes_ask,
        "midpoint": midpoint,
        "spread": spread,
        "spread_bps": spread_bps,
        "yes_bid_size_top": best_yes_bid_size,
        "yes_bid_size_top5": top5_yes_size,
        "yes_bid_size_total": total_yes_bid_size,
        "no_bid_size_top5": top5_no_size,
        "yes_depth_levels": yes_depth_levels,
        "no_depth_levels": no_depth_levels,
        "volume": volume,
        "volume_24h": volume_24h,
        "open_interest": open_interest,
        "last_price": last_price,
        "price_change_from_prev": price_change,
        "maker_net_cents": round(maker_net_cents, 3) if maker_net_cents is not None else None,
        "maker_rebate_cents": maker_rebate * 100,
        "maker_taker_exit_fee_cents": maker_taker_exit_fee * 100 if maker_taker_exit_fee is not None else None,
        "taker_net_cents": round(taker_net_cents, 3) if taker_net_cents is not None else None,
        "taker_fee_entry_cents": taker_fee_entry * 100,
        "taker_fee_exit_cents": taker_fee_exit * 100,
        "maker_viable": maker_net_cents is not None and maker_net_cents > 0 if maker_net_cents is not None else None,
        "maker_gross_bps": spread_bps,
        "maker_net_bps": maker_net * 10000 if maker_net is not None else None,
        "no_spread": no_spread,
    }


def analyze_event(event):
    """Analyze all brackets for a single event."""
    event_ticker = event.get("event_ticker", "")
    series_ticker = event.get("series_ticker", "")
    title = event.get("title", "")
    close_time = event.get("close_time", "")
    markets = event.get("markets", [])
    
    results = []
    for m in markets:
        ticker = m.get("ticker", "")
        ob = fetch_orderbook(ticker)
        analysis = analyze_market(m, ob)
        analysis["event_ticker"] = event_ticker
        analysis["series_ticker"] = series_ticker
        analysis["event_title"] = title
        analysis["close_time"] = close_time
        analysis["strike_type"] = m.get("strike_type", "")
        analysis["cap_strike"] = m.get("cap_strike")
        analysis["yes_sub_title"] = m.get("yes_sub_title", "")
        results.append(analysis)
        time.sleep(API_DELAY)
    
    return results


def scan_all_events(series_list=None, max_events_per_series=5):
    """Scan all series for open events and analyze each."""
    if series_list is None:
        series_list = ALL_SERIES
    
    all_results = []
    timestamp = datetime.now(timezone.utc).isoformat()
    
    print(f"Scanning {len(series_list)} series for open events...")
    
    for idx, series in enumerate(series_list):
        print(f"  [{idx+1}/{len(series_list)}] {series}...", end=" ")
        events = fetch_events_for_series(series, status="open")
        
        if not events:
            later = fetch_events_for_series(series, status="open")
            if not later:
                print("no open events")
                continue
        
        # Limit events per series
        events = events[:max_events_per_series]
        print(f"{len(events)} event(s)")
        
        for ev in events:
            event_ticker = ev.get("event_ticker", "")
            title = ev.get("title", "")
            print(f"    Event: {event_ticker} - {title[:60]}")
            
            bracket_results = analyze_event(ev)
            
            for br in bracket_results:
                br["scan_timestamp"] = timestamp
                all_results.append(br)
            
            # Summary
            viable_maker = [b for b in bracket_results if b.get("maker_viable")]
            print(f"      Brackets: {len(bracket_results)}, Maker-viable: {len(viable_maker)}/{len(bracket_results)}")
        
        time.sleep(API_DELAY)
    
    return all_results, timestamp


# ---------------------------------------------------------------------------
# Reporting
# ---------------------------------------------------------------------------

def print_summary_table(results):
    """Print a formatted summary of market making viability."""
    if not results:
        print("No results to display.")
        return
    
    print(f"\n{'='*120}")
    print(f"MARKET MAKING ORDER BOOK ANALYSIS — {len(results)} brackets from {len(set(r['series_ticker'] for r in results))} series")
    print(f"{'='*120}")
    
    # Group by series
    by_series = defaultdict(list)
    for r in results:
        by_series[r["series_ticker"]].append(r)
    
    total_maker_viable = 0
    total_brackets = 0
    
    for series in sorted(by_series.keys()):
        brackets = by_series[series]
        total_brackets += len(brackets)
        maker_viable = sum(1 for b in brackets if b.get("maker_viable"))
        total_maker_viable += maker_viable
        
        # Sort by midpoint
        brackets_sorted = sorted(brackets, key=lambda x: x.get("midpoint", 0) or 0)
        
        print(f"\n{'─'*120}")
        print(f"  {series} ({len(brackets)} brackets)")
        print(f"{'─'*120}")
        print(f"  {'Ticker':35s} {'Mid':>5s} {'Spread':>7s} {'TopBidSz':>9s} {'Top5BidSz':>10s} {'DepthLvls':>9s} {'Vol':>8s} {'OI':>8s} {'MkrNt¢':>7s} {'TkrNt¢':>7s} {'Viab':>5s}")
        print(f"  {'─'*120}")
        
        for b in brackets_sorted:
            mid = f"{b['midpoint']:.3f}" if b['midpoint'] is not None else "N/A"
            spread = f"{b['spread_bps']:.0f}" if b['spread_bps'] is not None else "N/A"
            bid_sz = f"{b['yes_bid_size_top']:.0f}"
            bid5 = f"{b['yes_bid_size_top5']:.0f}"
            depth = f"{b['yes_depth_levels']}/{b['no_depth_levels']}"
            vol = f"{b['volume']:.0f}"
            oi = f"{b['open_interest']:.0f}"
            mkr = f"{b['maker_net_cents']:.1f}" if b['maker_net_cents'] is not None else "N/A"
            tkr = f"{b['taker_net_cents']:.1f}" if b['taker_net_cents'] is not None else "N/A"
            viab = "YES" if b.get("maker_viable") else "no"
            
            ticker_short = b['ticker'].replace(f"{series}-", "") if series in b['ticker'] else b['ticker']
            print(f"  {ticker_short:35s} {mid:>5s} {spread:>7s} {bid_sz:>9s} {bid5:>10s} {depth:>9s} {vol:>8s} {oi:>8s} {mkr:>7s} {tkr:>7s} {viab:>5s}")
    
    print(f"\n{'─'*120}")
    print(f"  SUMMARY: {total_maker_viable}/{total_brackets} brackets maker-viable ({total_maker_viable/max(total_brackets,1)*100:.1f}%)")
    
    # Aggregate stats
    maker_viable_brackets = [b for b in results if b.get("maker_viable")]
    if maker_viable_brackets:
        spreads = [b["spread_bps"] for b in maker_viable_brackets if b["spread_bps"] is not None]
        profits = [b["maker_net_cents"] for b in maker_viable_brackets if b["maker_net_cents"] is not None]
        depths = [b["yes_bid_size_top"] for b in maker_viable_brackets if b["yes_bid_size_top"] is not None]
        if spreads:
            print(f"  Avg maker spread: {np.mean(spreads):.0f} bps (median {np.median(spreads):.0f})")
        if profits:
            print(f"  Avg maker profit: {np.mean(profits):.3f}c per trade (median {np.median(profits):.3f}c)")
        if depths:
            print(f"  Avg top-level bid size: {np.mean(depths):.0f} contracts")
            print(f"  Median top-level bid size: {np.median(depths):.0f} contracts")
    
    print(f"{'─'*120}")


def save_snapshot(results, timestamp):
    """Save results to JSON and CSV."""
    # JSON
    snapshot_path = OUTPUT_DIR / f"orderbook_snapshot_{timestamp.replace(':', '-')}.json"
    with open(snapshot_path, "w") as f:
        json.dump({
            "timestamp": timestamp,
            "n_brackets": len(results),
            "results": results,
        }, f, indent=2, default=str)
    print(f"\nSaved snapshot: {snapshot_path}")
    
    # CSV summary
    csv_path = OUTPUT_DIR / "orderbook_snapshots.csv"
    write_header = not csv_path.exists()
    with open(csv_path, "a", newline="") as f:
        writer = csv.writer(f)
        if write_header:
            writer.writerow([
                "timestamp", "series_ticker", "event_ticker", "ticker",
                "midpoint", "spread_bps", "yes_bid", "yes_ask",
                "yes_bid_size_top", "yes_bid_size_top5", "yes_bid_size_total",
                "yes_depth_levels", "no_depth_levels",
                "volume", "volume_24h", "open_interest",
                "maker_net_cents", "taker_net_cents",
                "maker_viable",
            ])
        for r in results:
            writer.writerow([
                timestamp, r.get("series_ticker"), r.get("event_ticker"), r.get("ticker"),
                r.get("midpoint"), r.get("spread_bps"), r.get("yes_bid"), r.get("yes_ask"),
                r.get("yes_bid_size_top"), r.get("yes_bid_size_top5"), r.get("yes_bid_size_total"),
                r.get("yes_depth_levels"), r.get("no_depth_levels"),
                r.get("volume"), r.get("volume_24h"), r.get("open_interest"),
                r.get("maker_net_cents"), r.get("taker_net_cents"),
                r.get("maker_viable"),
            ])
    print(f"Appended to: {csv_path}")


# ---------------------------------------------------------------------------
# Historical data analysis (using 1-min data)
# ---------------------------------------------------------------------------

def analyze_historical_depth():
    """Analyze spread dynamics across the 1-min historical dataset.
    
    Key questions for market making:
    1. How does spread vary by time-to-close?
    2. How does spread vary by volume/open interest?
    3. Which cities have the tightest/most consistent spreads?
    4. What's the optimal time to enter maker positions?
    """
    if pd is None:
        print("ERROR: pandas required for historical analysis")
        return
    
    data_dir = ROOT / "data" / "raw" / "kalshi_1min"
    if not data_dir.exists():
        print(f"ERROR: data dir not found at {data_dir}")
        return
    
    csv_files = sorted(data_dir.glob("KXHIGH*_1min_2026.csv"))
    print(f"\n{'='*60}")
    print(f"HISTORICAL SPREAD DYNAMICS ANALYSIS")
    print(f"{'='*60}")
    print(f"Found {len(csv_files)} city CSV files\n")
    
    all_summaries = []
    
    for fpath in csv_files:
        city_code = fpath.stem.replace("_1min_2026", "")
        print(f"  Analyzing {city_code}...", end=" ", flush=True)
        
        # Sample 200K rows per city for speed
        df = pd.read_csv(fpath, nrows=200_000)
        df["candle_ts_utc"] = pd.to_datetime(df["candle_ts_utc"])
        df["event_date"] = pd.to_datetime(df["event_date"])
        df["hour_utc"] = df["candle_ts_utc"].dt.hour
        
        for col in ['yes_bid_close', 'yes_ask_close', 'midpoint', 'trade_volume', 'open_interest']:
            if col in df.columns:
                df[col] = pd.to_numeric(df[col], errors='coerce')
        
        valid = df.dropna(subset=['yes_bid_close', 'yes_ask_close']).copy()
        valid = valid[valid['yes_ask_close'] > valid['yes_bid_close']]
        
        if len(valid) == 0:
            print("no valid data")
            continue
        
        valid["spread"] = valid["yes_ask_close"] - valid["yes_bid_close"]
        valid["spread_bps"] = valid["spread"] * 10000
        
        # Overall stats
        n = len(valid)
        mean_spread = valid["spread_bps"].mean()
        med_spread = valid["spread_bps"].median()
        p25 = valid["spread_bps"].quantile(0.25)
        p75 = valid["spread_bps"].quantile(0.75)
        
        # Time-to-close analysis (if we have close_time info)
        # We don't have close_time in the 1-min data, so approximate by hour
        
        # Hourly spread pattern
        hourly = valid.groupby("hour_utc")["spread_bps"].agg(["mean", "median", "count", "std"])
        hourly.columns = ["mean_spread", "median_spread", "n_obs", "std_spread"]
        
        # Best/worst hours for tight spreads
        best_hours = hourly.nsmallest(3, "median_spread")
        worst_hours = hourly.nlargest(3, "median_spread")
        
        # Volume buckets
        vol_col = "trade_volume" if "trade_volume" in valid.columns else None
        vol_spread = None
        if vol_col and valid[vol_col].notna().sum() > 100 and valid[vol_col].nunique() > 5:
            try:
                valid["vol_rank"] = valid[vol_col].rank(pct=True)
                valid["vol_bucket"] = pd.cut(valid["vol_rank"], bins=5, labels=["VL", "L", "M", "H", "VH"])
                vol_spread = valid.groupby("vol_bucket", observed=True)["spread_bps"].agg(["mean", "median", "count"])
            except Exception:
                vol_spread = None
        
        # Spread by midpoint bucket
        mid = (valid["yes_bid_close"] + valid["yes_ask_close"]) / 2
        mp_bins = [0, 0.1, 0.2, 0.3, 0.4, 0.5, 0.6, 0.7, 0.8, 0.9, 1.0]
        mp_labels = ["0-10c","10-20c","20-30c","30-40c","40-50c","50-60c","60-70c","70-80c","80-90c","90-100c"]
        valid["mp_bucket"] = pd.cut(mid, bins=mp_bins, labels=mp_labels)
        
        mp_stats = valid.groupby("mp_bucket", observed=True)["spread_bps"].agg(["mean", "median", "count"])
        
        summary = {
            "city": city_code,
            "n_obs": n,
            "mean_spread_bps": round(mean_spread, 1),
            "median_spread_bps": round(med_spread, 1),
            "p25_spread_bps": round(p25, 1),
            "p75_spread_bps": round(p75, 1),
            "spread_std": round(valid["spread_bps"].std(), 1),
            "best_hours": [int(h) for h in best_hours.index.tolist()],
            "best_hour_spread": round(best_hours["median_spread"].iloc[0], 1) if len(best_hours) > 0 else None,
            "worst_hours": [int(h) for h in worst_hours.index.tolist()],
            "worst_hour_spread": round(worst_hours["median_spread"].iloc[0], 1) if len(worst_hours) > 0 else None,
            "hourly": {str(h): {"mean": round(r["mean_spread"], 1), "median": round(r["median_spread"], 1), "n": r["n_obs"]} 
                       for h, r in hourly.iterrows()},
            "by_midpoint": {str(b): {"mean": round(r["mean"], 1), "median": round(r["median"], 1), "n": r["count"]}
                           for b, r in mp_stats.iterrows()},
        }
        
        if vol_spread is not None:
            summary["by_volume"] = {str(b): {"mean": round(r["mean"], 1), "median": round(r["median"], 1), "n": r["count"]}
                                   for b, r in vol_spread.iterrows()}
        
        all_summaries.append(summary)
        print(f"spread={med_spread:.0f} bps median, {mean_spread:.0f} mean, n={n:,}")
    
    # Cross-city comparison
    print(f"\n{'─'*60}")
    print(f"CROSS-CITY SPREAD COMPARISON")
    print(f"{'─'*60}")
    print(f"  {'City':>15s} {'N':>10s} {'MedSprd':>8s} {'MeanSprd':>9s} {'P25':>6s} {'P75':>6s} {'BestHr':>8s} {'WorstHr':>9s}")
    print(f"  {'─'*60}")
    for s in sorted(all_summaries, key=lambda x: x["median_spread_bps"]):
        bh = f"UTC{s['best_hours'][0]}" if s.get("best_hours") else "N/A"
        wh = f"UTC{s['worst_hours'][0]}" if s.get("worst_hours") else "N/A"
        print(f"  {s['city']:>15s} {s['n_obs']:>10,d} {s['median_spread_bps']:>7.0f}bps {s['mean_spread_bps']:>8.0f}bps {s['p25_spread_bps']:>5.0f} {s['p75_spread_bps']:>5.0f} {bh:>8s} {wh:>9s}")
    
    # Save
    output_path = RESULTS_DIR / "historical_spread_dynamics.json"
    with open(output_path, "w") as f:
        json.dump({
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "total_cities": len(all_summaries),
            "summaries": all_summaries,
        }, f, indent=2, default=str)
    print(f"\nSaved historical analysis: {output_path}")
    
    return all_summaries


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

def main():
    import argparse
    
    parser = argparse.ArgumentParser(description="Kalshi Market Making Order Book Analysis")
    parser.add_argument("--collect", type=int, default=0,
                        help="Take N snapshots (every 30s). 0 = one-shot")
    parser.add_argument("--analyse", action="store_true",
                        help="Analyse historical 1-min data for spread dynamics")
    parser.add_argument("--series", nargs="+", choices=["all", "significant", "kxhigh", "lowt"],
                        default=["significant"],
                        help="Series to scan (default: significant cities)")
    parser.add_argument("--output", type=str,
                        help="Save full results to this JSON file")
    parser.add_argument("--depth", action="store_true",
                        help="Show full order book depth for each bracket")
    
    args = parser.parse_args()
    
    # Select series
    if args.series == ["all"] or "all" in (args.series or []):
        series_list = ALL_SERIES
    elif "significant" in (args.series or []):
        series_list = SIGNIFICANT_CITIES
    elif "kxhigh" in (args.series or []):
        series_list = ALL_KXHIGH_SERIES
    elif "lowt" in (args.series or []):
        series_list = LOWT_SERIES
    else:
        series_list = args.series
    
    if args.analyse:
        analyze_historical_depth()
        return
    
    if args.collect > 0:
        # Collect multiple snapshots
        print(f"Collecting {args.collect} snapshots (30s apart)...")
        for i in range(args.collect):
            print(f"\n{'='*60}")
            print(f"Snapshot {i+1}/{args.collect}")
            print(f"{'='*60}")
            
            results, timestamp = scan_all_events(series_list)
            save_snapshot(results, timestamp)
            print_summary_table(results)
            
            if i < args.collect - 1:
                print(f"\nWaiting 30s before next snapshot...")
                time.sleep(30)
    else:
        # One-shot scan
        results, timestamp = scan_all_events(series_list)
        save_snapshot(results, timestamp)
        print_summary_table(results)
        
        if args.output:
            output_path = Path(args.output)
            with open(output_path, "w") as f:
                json.dump({
                    "timestamp": timestamp,
                    "n_brackets": len(results),
                    "results": results,
                }, f, indent=2, default=str)
            print(f"\nFull results saved to: {output_path.resolve()}")


if __name__ == "__main__":
    main()
