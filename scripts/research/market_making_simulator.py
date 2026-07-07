"""
market_making_simulator.py
===========================
Live market making simulator using the Kalshi public API.

Simulates posting virtual limit orders on open weather event brackets,
then re-queries the order book after a configurable delay to determine
whether the virtual orders would have filled.

Models three strategies:
1. Spread capture: Post at mid, flip when spread narrows
2. Inside-the-spread: Post 1 tick inside best bid/ask
3. Carry-to-settlement: Post at best ask, hold to settlement

Usage:
  python scripts/research/market_making_simulator.py
  python scripts/research/market_making_simulator.py --cities LAX,CHI,NY
  python scripts/research/market_making_simulator.py --delay 120 --rounds 3
"""

import sys
import json
import time
import math
import csv
from pathlib import Path
from datetime import datetime, timezone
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
    pd = np = None
    print("INFO: pandas recommended for analysis. pip install pandas numpy")


# ---------------------------------------------------------------------------
# Configuration
# ---------------------------------------------------------------------------

ROOT = Path(__file__).resolve().parent.parent.parent

# EV pipeline output — loaded when --ev-screen is active
EV_PIPELINE_LATEST = ROOT / "strategies" / "weather_modeling" / "ev_pipeline" / "ev_pipeline_live_latest.csv"
EV_MODEL_ADVANTAGE_THRESHOLD = 0.15  # |model P(hit) - market P(hit)| must exceed 15%

API_BASE = "https://api.elections.kalshi.com/trade-api/v2"
API_DELAY = 0.35  # seconds between API calls
API_TIMEOUT = 30

# Default significant cities to scan
DEFAULT_SERIES = [
    "KXHIGHTPHX", "KXHIGHLAX", "KXHIGHTHOU", "KXHIGHMIA",
    "KXHIGHTMIN", "KXHIGHTLV",
]

# City label map
SERIES_LABEL = {
    "KXHIGHTPHX": "Phoenix", "KXHIGHLAX": "LA", "KXHIGHTHOU": "Houston",
    "KXHIGHMIA": "Miami", "KXHIGHTMIN": "Minneapolis", "KXHIGHTLV": "Vegas",
    "KXHIGHNY": "NYC", "KXHIGHCHI": "Chicago", "KXHIGHSFO": "SF",
    "KXHIGHDEN": "Denver", "KXHIGHSEA": "Seattle", "KXHIGHATL": "Atlanta",
    "KXHIGHBOS": "Boston", "KXHIGHDAL": "Dallas", "KXHIGHORL": "Orlando",
    "KXHIGHPHL": "Philly", "KXHIGHPOR": "Portland", "KXHIGHDTW": "Detroit",
    "KXLOWTLAX": "LA (LOWT)", "KXLOWTCHI": "Chicago (LOWT)", "KXLOWTSFO": "SF (LOWT)",
}

OUTPUT_DIR = ROOT / "data" / "market_making"
OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
RESULTS_DIR = ROOT / "reports" / "research" / "market_making"
RESULTS_DIR.mkdir(parents=True, exist_ok=True)

# Strategy parameters
STRATEGIES = ["spread_capture", "inside_spread", "carry_to_settlement"]
VIRTUAL_SIZE = 10  # default virtual order size in contracts
QUOTE_INSIDE_TICKS = 1  # how many ticks inside the spread to post


# ---------------------------------------------------------------------------
# Fee helpers
# ---------------------------------------------------------------------------

def maker_rebate(price):
    """Maker rebate per contract. 0.25 bps × 0.07 × p × (1-p)."""
    return 0.25 * 0.07 * price * (1.0 - price)


def taker_fee(price):
    """Taker fee per contract. 0.70 bps × 0.07 × p × (1-p)."""
    return 0.70 * 0.07 * price * (1.0 - price)


def round_trip_cost(entry_price, exit_price, entry_as_maker, exit_as_maker):
    """Total cost of round-trip trade (entry + exit fees)."""
    entry_cost = maker_rebate(entry_price) if entry_as_maker else taker_fee(entry_price)
    exit_cost = maker_rebate(exit_price) if exit_as_maker else taker_fee(exit_price)
    return entry_cost + exit_cost


# ---------------------------------------------------------------------------
# API helpers
# ---------------------------------------------------------------------------

class RateLimiter:
    def __init__(self, delay=API_DELAY):
        self.delay = delay
        self._last = 0.0

    def wait(self):
        elapsed = time.time() - self._last
        if elapsed < self.delay:
            time.sleep(self.delay - elapsed)
        self._last = time.time()


rate_limiter = RateLimiter()


# ---------------------------------------------------------------------------
# EV screen — load pipeline output for model-advantage filtering
# ---------------------------------------------------------------------------

def load_ev_screen():
    """Load the latest EV pipeline live output and return a set of bracket_tickers
    where our model has significant advantage over the market price.

    Model advantage = |model P(hit) - market P(hit)| > EV_MODEL_ADVANTAGE_THRESHOLD

    Returns a set of bracket_ticker strings, or None if EV data is unavailable.
    """
    if not EV_PIPELINE_LATEST.exists():
        print("  [EV SCREEN] No EV pipeline data found at", EV_PIPELINE_LATEST)
        return None
    try:
        df = pd.read_csv(EV_PIPELINE_LATEST)
        if df.empty:
            print("  [EV SCREEN] EV pipeline data is empty.")
            return None

        # Compute model advantage = |model P(hit) - market midpoint|
        df["model_advantage"] = (df["p_hit"] - df["midpoint"]).abs()
        screened = df[df["model_advantage"] >= EV_MODEL_ADVANTAGE_THRESHOLD]

        tickers = set(screened["bracket_ticker"].dropna().unique())
        print(f"  [EV SCREEN] Loaded {len(df)} EV brackets, "
              f"{len(tickers)} pass model-advantage threshold "
              f"(|P(hit) - mid| > {EV_MODEL_ADVANTAGE_THRESHOLD:.0%})")
        if len(tickers) < 20:
            for _, r in screened.iterrows():
                adv = r.get("model_advantage", 0)
                print(f"    {r['city']:6s} {r['event_date']:12s} "
                      f"B{int(r['floor'])}-{int(r['cap'])}F "
                      f"P(hit)={r['p_hit']:.1%} mid={r['midpoint']:.3f} "
                      f"advantage={adv:.1%}")
        return tickers
    except Exception as e:
        print(f"  [EV SCREEN] Error loading EV pipeline data: {e}")
        return None


def api_get(path, params=None):
    """GET request to Kalshi public API with retry and rate limiting."""
    for attempt in range(3):
        rate_limiter.wait()
        try:
            r = requests.get(f"{API_BASE}{path}", params=params, timeout=API_TIMEOUT)
            if r.status_code == 200:
                return r.json()
            if r.status_code == 429:
                time.sleep(2 * (attempt + 1))
                continue
            if r.status_code in (400, 404):
                return None
            print(f"  WARN: API {r.status_code} on {path}", file=sys.stderr)
        except requests.RequestException as e:
            print(f"  WARN: Request failed for {path}: {e}", file=sys.stderr)
            time.sleep(2)
    return None


def fetch_events_for_series(series_ticker, status="open"):
    """Get all open events for a given series ticker (e.g. KXHIGHTPHX)."""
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


def fetch_order_book(ticker):
    """Fetch full order book for a market ticker."""
    data = api_get(f"/markets/{ticker}/orderbook", {"depth": 0})
    if not data:
        return None, None
    ob = data.get("orderbook_fp", {})
    yes_bids = [(p, c) for p, c in ob.get("yes_dollars", [])]
    no_bids = [(p, c) for p, c in ob.get("no_dollars", [])]
    return yes_bids, no_bids


# ---------------------------------------------------------------------------
# Order book helpers
# ---------------------------------------------------------------------------

def best_yes_bid(yes_bids):
    """Best (highest) YES bid price and size."""
    if not yes_bids:
        return 0.0, 0
    price, size = yes_bids[-1]
    return float(price), int(float(size))


def best_no_bid(no_bids):
    """Best (highest) NO bid price and size."""
    if not no_bids:
        return 0.0, 0
    price, size = no_bids[-1]
    return float(price), int(float(size))


def implied_yes_ask(no_bids):
    """YES ask is implied by NO bids: YES_ask = 1.0 - best_NO_bid."""
    p, _ = best_no_bid(no_bids)
    return 1.0 - p


def implied_no_ask(yes_bids):
    """NO ask is implied by YES bids: NO_ask = 1.0 - best_YES_bid."""
    p, _ = best_yes_bid(yes_bids)
    return 1.0 - p


def spread_and_mid(yes_bids, no_bids):
    """Calculate bid, ask, spread, and midpoint for YES contracts."""
    bid, bid_size = best_yes_bid(yes_bids)
    ask = implied_yes_ask(no_bids)
    if bid <= 0 or ask <= 0:
        return bid, ask, 0.0, 0.0, bid_size, 0
    spread = ask - bid
    mid = (bid + ask) / 2.0
    return bid, ask, spread, mid, bid_size, 0  # ask_size via implied


def depth_within_ticks(yes_bids, ticks=5, tick_size=0.01):
    """Total YES bid size within N ticks of best bid."""
    if not yes_bids:
        return 0, 0
    best_price, _ = yes_bids[-1]
    best_price = float(best_price)
    total_size = 0
    count = 0
    for price, size in reversed(yes_bids):
        if float(price) - best_price <= tick_size * ticks:
            total_size += int(float(size))
            count += 1
        else:
            break
    return total_size, count


def no_depth_within_ticks(no_bids, ticks=5, tick_size=0.01):
    """Total NO bid size within N ticks of best NO bid."""
    if not no_bids:
        return 0, 0
    best_price, _ = no_bids[-1]
    best_price = float(best_price)
    total_size = 0
    count = 0
    for price, size in reversed(no_bids):
        if float(price) - best_price <= tick_size * ticks:
            total_size += int(float(size))
            count += 1
        else:
            break
    return total_size, count


# ---------------------------------------------------------------------------
# Simulator
# ---------------------------------------------------------------------------

def simulate_round(events_data, virtual_size=VIRTUAL_SIZE, ev_screen_tickers=None):
    """
    For each event bracket, simulate placing virtual limit orders.
    
    When ev_screen_tickers is a set of bracket_ticker strings, only those
    brackets are simulated (model advantage filter for Phase 2a).
    
    Returns a list of simulation results dicts.
    """
    results = []
    
    for ev in events_data:
        series_ticker = ev.get("series_ticker", "?")
        event_ticker = ev.get("ticker", "?")
        close_time = ev.get("close_time", 0)
        markets = ev.get("markets", [])
        
        for mkt in markets:
            ticker = mkt.get("ticker", "")
            strike_type = mkt.get("strike_type", "")
            floor_strike = mkt.get("floor_strike")
            cap_strike = mkt.get("cap_strike")
            yes_bid = float(mkt.get("yes_bid_dollars", 0) or 0)
            yes_ask = float(mkt.get("yes_ask_dollars", 0) or 0)
            yes_bid_size = int(float(mkt.get("yes_bid_size_fp", 0) or 0))
            yes_ask_size = int(float(mkt.get("yes_ask_size_fp", 0) or 0))
            volume = float(mkt.get("volume_fp", 0) or 0)
            oi = float(mkt.get("open_interest_fp", 0) or 0)
            last_price = float(mkt.get("last_price_dollars", 0) or 0)
            
            if yes_bid <= 0 or yes_ask <= 0 or yes_ask <= yes_bid:
                continue

            # ---- EV Screen: skip brackets where model has no advantage ----
            if ev_screen_tickers is not None:
                if ticker not in ev_screen_tickers:
                    continue

            # Fetch order book for detailed depth
            yes_bids, no_bids = fetch_order_book(ticker)
            if not yes_bids or not no_bids:
                continue
            
            bid, ask, spread, mid, bid_size, _ = spread_and_mid(yes_bids, no_bids)
            if spread <= 0:
                continue
            
            # Depth info
            yes_depth_5, yes_depth_count = depth_within_ticks(yes_bids)
            no_depth_10k, _ = no_depth_within_ticks(no_bids, ticks=100, tick_size=0.01)
            
            # ---- Strategy 1: Spread Capture (enter at mid, exit when tighter) ----
            entry_price_sc = mid
            entry_cost_sc = taker_fee(entry_price_sc)
            # Target exit: if spread narrows by 50% (very conservative)
            # For simulation we use current best ask as exit price
            exit_price_sc = bid  # sell at bid
            exit_cost_sc = maker_rebate(exit_price_sc)
            gross_pnl_sc = (exit_price_sc - entry_price_sc) * virtual_size
            net_pnl_sc = gross_pnl_sc - (entry_cost_sc + exit_cost_sc) * virtual_size
            
            # ---- Strategy 2: Inside Spread (post 1 tick inside) ----
            tick = 0.01
            bid_inside = bid + tick * QUOTE_INSIDE_TICKS
            ask_inside = ask - tick * QUOTE_INSIDE_TICKS
            
            if bid_inside < ask_inside:
                entry_price_is = bid_inside
                entry_cost_is = maker_rebate(entry_price_is)  # entry as maker
                exit_price_is = ask_inside  # exit at ask
                exit_cost_is = taker_fee(exit_price_is)  # exit as taker
                gross_pnl_is = (exit_price_is - entry_price_is) * virtual_size
                net_pnl_is = gross_pnl_is - (entry_cost_is + exit_cost_is) * virtual_size
                
                entry_price_is_rev = ask_inside
                entry_cost_is_rev = maker_rebate(entry_price_is_rev)
                exit_price_is_rev = bid_inside
                exit_cost_is_rev = taker_fee(exit_price_is_rev)
                gross_pnl_is_rev = (exit_price_is_rev - entry_price_is_rev) * virtual_size
                net_pnl_is_rev = gross_pnl_is_rev - (entry_cost_is_rev + exit_cost_is_rev) * virtual_size
            else:
                entry_price_is = exit_price_is = gross_pnl_is = net_pnl_is = 0.0
                entry_cost_is = exit_cost_is = 0.0
                entry_price_is_rev = exit_price_is_rev = gross_pnl_is_rev = net_pnl_is_rev = 0.0
            
            # ---- Strategy 3: Carry to Settlement (buy at best ask, hold) ----
            entry_price_carry = ask
            entry_cost_carry = taker_fee(entry_price_carry)
            # Settlement value: YES = 1.0 if bracket wins, 0.0 if loses
            # We don't know the outcome, so we model expected settlement = mid
            expected_settlement = mid
            gross_pnl_carry = (expected_settlement - entry_price_carry) * virtual_size
            net_pnl_carry = gross_pnl_carry - entry_cost_carry * virtual_size
            
            result = {
                "series_ticker": series_ticker,
                "event_ticker": event_ticker,
                "bracket_ticker": ticker,
                "strike_type": strike_type,
                "floor_strike": floor_strike,
                "cap_strike": cap_strike,
                "close_time": close_time,
                "close_time_str": datetime.fromtimestamp(close_time, tz=timezone.utc).isoformat() if close_time else "",
                
                "bid": round(bid, 4),
                "ask": round(ask, 4),
                "spread": round(spread, 4),
                "spread_bps": round(spread * 10000, 1),
                "midpoint": round(mid, 4),
                "bid_size": bid_size,
                "yes_depth_5ticks": yes_depth_5,
                "no_depth_10k": no_depth_10k,
                "volume": volume,
                "open_interest": oi,
                "last_price": last_price,
                
                # Strategy 1: Spread Capture (taker entry, maker exit)
                "sc_entry": round(entry_price_sc, 4),
                "sc_exit": round(exit_price_sc, 4),
                "sc_gross_pnl": round(gross_pnl_sc, 2),
                "sc_net_pnl": round(net_pnl_sc, 2),
                "sc_entry_cost": round(entry_cost_sc, 4),
                "sc_exit_cost": round(exit_cost_sc, 4),
                
                # Strategy 2a: Inside Spread (buy at bid+1tick, sell at ask-1tick)
                "is_entry": round(entry_price_is, 4),
                "is_exit": round(exit_price_is, 4),
                "is_gross_pnl": round(gross_pnl_is, 2),
                "is_net_pnl": round(net_pnl_is, 2),
                "is_entry_cost": round(entry_cost_is, 4),
                "is_exit_cost": round(exit_cost_is, 4),
                
                # Strategy 2b: Inside Spread reverse (sell at bid+1tick, buy at ask-1tick)
                "is_rev_entry": round(entry_price_is_rev, 4),
                "is_rev_exit": round(exit_price_is_rev, 4),
                "is_rev_gross_pnl": round(gross_pnl_is_rev, 2),
                "is_rev_net_pnl": round(net_pnl_is_rev, 2),
                
                # Strategy 3: Carry to Settlement (buy at ask, hold to expiry)
                "carry_entry": round(entry_price_carry, 4),
                "carry_gross_pnl": round(gross_pnl_carry, 2),
                "carry_net_pnl": round(net_pnl_carry, 2),
                "carry_entry_cost": round(entry_cost_carry, 4),
            }
            results.append(result)
    
    return results


def run_simulation(series_list=None, virtual_size=VIRTUAL_SIZE, rounds=1, delay_sec=60, ev_screen=False):
    """Run one or more simulation rounds on specified series."""
    if series_list is None:
        series_list = DEFAULT_SERIES
    
    timestamp = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")

    # Phase 2a: EV screen — load model-advantage brackets if requested
    ev_screen_tickers = None
    if ev_screen:
        print(f"\n  [Phase 2a] EV screen enabled — filtering to model-advantage brackets only\n")
        ev_screen_tickers = load_ev_screen()
        if ev_screen_tickers is None:
            print("  [Phase 2a] WARNING: No EV screen data. Running unfiltered.\n")
    
    all_results = []
    
    for round_num in range(1, rounds + 1):
        print(f"\n{'='*60}")
        print(f"Round {round_num}/{rounds} — {datetime.now(timezone.utc).isoformat()}")
        print(f"{'='*60}")
        
        round_events = []
        for series in series_list:
            label = SERIES_LABEL.get(series, series)
            print(f"\nFetching {label} ({series})...")
            events = fetch_events_for_series(series)
            if events:
                print(f"  {len(events)} events, {sum(len(e.get('markets', [])) for e in events)} brackets")
                round_events.extend(events)
            else:
                print(f"  No events found")
        
        if not round_events:
            print("No events found across all series. Can't simulate.")
            continue
        
        print(f"\nSimulating {len(round_events)} events...")
        round_results = simulate_round(round_events, virtual_size, ev_screen_tickers)
        all_results.extend(round_results)
        
        # Summary
        if round_results:
            sc_net = [r["sc_net_pnl"] for r in round_results]
            is_net = [r["is_net_pnl"] for r in round_results if r["is_net_pnl"] != 0]
            carry_net = [r["carry_net_pnl"] for r in round_results]
            
            sc_pos = sum(1 for v in sc_net if v > 0)
            is_pos = sum(1 for v in is_net if v > 0)
            carry_pos = sum(1 for v in carry_net if v > 0)
            
            print(f"\n{'─'*60}")
            print(f"  Round {round_num} Summary ({len(round_results)} brackets)")
            print(f"{'─'*60}")
            print(f"  Spread Capture:   avg=${sum(sc_net)/len(sc_net):+.2f}  pos={sc_pos}/{len(sc_net)} ({sc_pos/len(sc_net)*100:.0f}%)")
            if is_net:
                print(f"  Inside Spread:    avg=${sum(is_net)/len(is_net):+.2f}  pos={is_pos}/{len(is_net)} ({is_pos/len(is_net)*100:.0f}%)")
            print(f"  Carry Settlement: avg=${sum(carry_net)/len(carry_net):+.2f}  pos={carry_pos}/{len(carry_net)} ({carry_pos/len(carry_net)*100:.0f}%)")
            
            # Top opportunities
            sorted_sc = sorted(round_results, key=lambda r: r["sc_net_pnl"], reverse=True)
            print(f"\n  Top 5 Spread Capture:")
            for r in sorted_sc[:5]:
                lbl = SERIES_LABEL.get(r["series_ticker"], r["series_ticker"])
                print(f"    {lbl} {r['bracket_ticker']}: ${r['sc_net_pnl']:.2f} (spread={r['spread_bps']:.0f}bps)")
        
        if rounds > 1 and round_num < rounds:
            print(f"\nWaiting {delay_sec}s before next round...")
            time.sleep(delay_sec)
    
    return all_results


def summarize_results(all_results, output_prefix=None):
    """Print and save structured summary of simulation results."""
    if not all_results:
        print("No results to summarize.")
        return
    
    timestamp = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
    
    # Per-strategy stats
    for strategy_name, net_key, gross_key in [
        ("Spread Capture (taker→maker)", "sc_net_pnl", "sc_gross_pnl"),
        ("Inside Spread (maker→taker)", "is_net_pnl", "is_gross_pnl"),
        ("Carry to Settlement (taker→hold)", "carry_net_pnl", "carry_gross_pnl"),
    ]:
        vals = [r[net_key] for r in all_results if r[net_key] != 0]
        gross_vals = [r[gross_key] for r in all_results if r[gross_key] != 0]
        if not vals:
            continue
        
        n = len(vals)
        total = sum(vals)
        mean = total / n
        pos = sum(1 for v in vals if v > 0)
        neg = sum(1 for v in vals if v < 0)
        win_rate = pos / n * 100
        
        gross_total = sum(gross_vals)
        fee_burden = gross_total - total
        
        print(f"\n{'='*60}")
        print(f"  {strategy_name}")
        print(f"{'='*60}")
        print(f"  Brackets:       {n}")
        print(f"  Total net PnL:  ${total:+.2f}")
        print(f"  Mean per trade: ${mean:+.4f}")
        print(f"  Win rate:       {win_rate:.1f}% ({pos}W / {neg}L)")
        print(f"  Gross PnL:      ${gross_total:+.2f}")
        print(f"  Fee burden:     ${fee_burden:+.2f}")
    
    # Per-city stats
    print(f"\n{'='*60}")
    print(f"  Per-City Summary (Spread Capture)")
    print(f"{'='*60}")
    city_groups = defaultdict(list)
    for r in all_results:
        city_groups[r["series_ticker"]].append(r)
    
    for series in sorted(city_groups.keys()):
        entries = city_groups[series]
        sc_vals = [e["sc_net_pnl"] for e in entries]
        total = sum(sc_vals)
        n = len(sc_vals)
        pos = sum(1 for v in sc_vals if v > 0)
        mean_spread = sum(e["spread_bps"] for e in entries) / n
        total_yes_depth = sum(e["yes_depth_5ticks"] for e in entries)
        label = SERIES_LABEL.get(series, series)
        print(f"  {label:20s}  PnL=${total:>+7.2f}  n={n:3d}  WR={pos/n*100:5.1f}%  spread={mean_spread:5.0f}bps  depth5={total_yes_depth:>6d}")
    
    # Save to CSV
    if output_prefix is None:
        output_prefix = f"mm_sim_{timestamp}"
    
    csv_path = OUTPUT_DIR / f"{output_prefix}.csv"
    json_path = RESULTS_DIR / f"{output_prefix}.json"
    
    # CSV output
    if all_results:
        keys = all_results[0].keys()
        with open(csv_path, "w", newline="") as f:
            writer = csv.DictWriter(f, fieldnames=keys)
            writer.writeheader()
            writer.writerows(all_results)
        print(f"\nCSV saved: {csv_path}")
    
    # JSON output
    summary = {
        "timestamp": timestamp,
        "n_brackets": len(all_results),
        "strategies": {},
        "cities": {},
    }
    for strategy_name, net_key in [
        ("spread_capture", "sc_net_pnl"),
        ("inside_spread", "is_net_pnl"),
        ("carry_to_settlement", "carry_net_pnl"),
    ]:
        vals = [r[net_key] for r in all_results if r[net_key] != 0]
        if not vals:
            continue
        summary["strategies"][strategy_name] = {
            "n": len(vals),
            "total_pnl": round(sum(vals), 2),
            "mean_pnl": round(sum(vals) / len(vals), 4),
            "win_rate": round(sum(1 for v in vals if v > 0) / len(vals) * 100, 1),
        }
    for series in sorted(city_groups.keys()):
        entries = city_groups[series]
        sc_vals = [e["sc_net_pnl"] for e in entries]
        summary["cities"][series] = {
            "n": len(sc_vals),
            "total_pnl": round(sum(sc_vals), 2),
            "mean_spread_bps": round(sum(e["spread_bps"] for e in entries) / len(entries), 0),
        }
    
    with open(json_path, "w") as f:
        json.dump(summary, f, indent=2)
    print(f"JSON saved: {json_path}")
    
    return summary


def run_continuous_collection(series_list=None, rounds=5, delay_sec=120, virtual_size=VIRTUAL_SIZE, ev_screen=False):
    """Run simulation rounds at intervals to track changes."""
    if series_list is None:
        series_list = DEFAULT_SERIES
    
    print(f"\n{'#'*60}")
    print(f"# Continuous Market Making Simulation")
    print(f"# Series: {', '.join(series_list)}")
    print(f"# Rounds: {rounds}, Delay: {delay_sec}s")
    print(f"{'#'*60}")
    
    all_rounds = []
    for round_num in range(1, rounds + 1):
        results = run_simulation(series_list, virtual_size, rounds=1, ev_screen=ev_screen)
        if results:
            all_rounds.extend(results)
        
        if round_num < rounds:
            remaining = rounds - round_num
            eta = remaining * delay_sec
            print(f"\n⏳ Round {round_num}/{rounds} done. Next in {delay_sec}s (ETA ~{eta}s)...")
            time.sleep(delay_sec)
    
    # Summarize all rounds together
    print(f"\n\n{'#'*60}")
    print(f"# Final Summary — {rounds} rounds")
    print(f"{'#'*60}")
    summarize_results(all_rounds, output_prefix=f"mm_sim_continuous_{datetime.now(timezone.utc).strftime('%Y%m%d_%H%M%S')}")
    
    return all_rounds


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    import argparse
    
    parser = argparse.ArgumentParser(
        description="Live market making simulator for Kalshi weather markets"
    )
    parser.add_argument(
        "--cities", type=str, default=None,
        help="Comma-separated series tickers (e.g., LAX,CHI,NY)"
    )
    parser.add_argument(
        "--rounds", type=int, default=1,
        help="Number of simulation rounds (default: 1)"
    )
    parser.add_argument(
        "--delay", type=int, default=120,
        help="Delay between rounds in seconds (default: 120)"
    )
    parser.add_argument(
        "--size", type=int, default=VIRTUAL_SIZE,
        help=f"Virtual order size in contracts (default: {VIRTUAL_SIZE})"
    )
    parser.add_argument(
        "--continuous", action="store_true",
        help="Run continuous collection mode"
    )
    parser.add_argument(
        "--all", action="store_true",
        help="Scan all 18 KXHIGH + 3 LOWT cities"
    )
    parser.add_argument(
        "--ev-screen", action="store_true",
        help="Phase 2a: only simulate brackets where model has significant advantage "
             "(|model P(hit) - market P(hit)| > 15%) per latest EV pipeline output"
    )
    
    args = parser.parse_args()
    
    if args.all:
        series = [
            "KXHIGHTPHX", "KXHIGHLAX", "KXHIGHTHOU", "KXHIGHMIA", "KXHIGHTMIN", "KXHIGHTLV",
            "KXHIGHNY", "KXHIGHCHI", "KXHIGHSFO", "KXHIGHDEN", "KXHIGHSEA", "KXHIGHATL",
            "KXHIGHBOS", "KXHIGHDAL", "KXHIGHORL", "KXHIGHPHL", "KXHIGHPOR", "KXHIGHDTW",
            "KXLOWTLAX", "KXLOWTCHI", "KXLOWTSFO",
        ]
    elif args.cities:
        mapping = {
            "LAX": "KXHIGHLAX", "CHI": "KXHIGHCHI", "NY": "KXHIGHNY",
            "PHX": "KXHIGHTPHX", "HOU": "KXHIGHTHOU", "MIA": "KXHIGHMIA",
            "DEN": "KXHIGHDEN", "SFO": "KXHIGHSFO", "SEA": "KXHIGHSEA",
            "ATL": "KXHIGHATL", "BOS": "KXHIGHBOS", "DAL": "KXHIGHDAL",
            "ORL": "KXHIGHORL", "PHL": "KXHIGHPHL", "POR": "KXHIGHPOR",
            "DTW": "KXHIGHDTW", "MIN": "KXHIGHTMIN", "LV": "KXHIGHTLV",
            "LAXL": "KXLOWTLAX", "CHIL": "KXLOWTCHI", "SFOL": "KXLOWTSFO",
        }
        tokens = [t.strip() for t in args.cities.split(",")]
        series = []
        for t in tokens:
            if t in mapping:
                series.append(mapping[t])
            else:
                series.append(t)  # pass through raw ticker
    else:
        series = DEFAULT_SERIES
    
    print(f"Kalshi Market Making Simulator")
    print(f"Series: {', '.join(SERIES_LABEL.get(s, s) for s in series)}")
    print(f"Virtual order size: {args.size} contracts")
    print(f"Strategies: {', '.join(STRATEGIES)}")
    if args.ev_screen:
        print(f"EV Screen (Phase 2a): ON — model advantage threshold = {EV_MODEL_ADVANTAGE_THRESHOLD:.0%}")

    if args.rounds > 1 or args.continuous:
        rounds = args.rounds if not args.continuous else 5
        delay = args.delay if args.delay else 120
        all_results = run_continuous_collection(series, rounds, delay, args.size, ev_screen=args.ev_screen)
    else:
        all_results = run_simulation(series, args.size, args.rounds, ev_screen=args.ev_screen)
        if all_results:
            summarize_results(all_results)
