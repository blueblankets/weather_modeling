"""
kxhigh_fill_tracker.py
======================
Continuous depth collection + fill probability model for KXHIGH markets.

LOWT has wide spreads (300-3300bps) where ~20% fill rates were observed.
KXHIGH has tighter spreads (typically 100-500bps for active cities).
This tool measures whether maker orders fill at all in the tighter-spread
KXHIGH environment — critical for deciding whether market making is viable
on our primary trading market.

Design adapted from lowt_fill_tracker.py, generalized to support
any series list and with a lighter output for faster live rounds.

Architecture:
  1. Scan KXHIGH events for selected cities, fetch full order books
  2. Place virtual limit orders at inside-spread prices (maker entry)
  3. Log the full state
  4. Sleep for configurable delay
  5. Re-query the same markets' order books
  6. Determine fill status: did the price level disappear or get crossed?
  7. Accumulate fill probability statistics per bracket

Usage:
  python scripts/research/kxhigh_fill_tracker.py --delay 60 --rounds 30
  python scripts/research/kxhigh_fill_tracker.py --delay 120 --rounds 15
  python scripts/research/kxhigh_fill_tracker.py --delay 300 --rounds 6
  python scripts/research/kxhigh_fill_tracker.py --analyze <csv_path>
"""

import sys
import json
import time
import csv
import math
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
    pd = None
    np = None
    print("INFO: pandas recommended for analysis. pip install pandas numpy")

# ---------------------------------------------------------------------------
# Configuration
# ---------------------------------------------------------------------------

ROOT = Path(__file__).resolve().parent.parent.parent

API_BASE = "https://api.elections.kalshi.com/trade-api/v2"
API_DELAY = 0.35  # seconds between API calls
API_TIMEOUT = 30

# Focus KXHIGH cities (our active trading set)
KXHIGH_SERIES = [
    "KXHIGHTATL",  # KATL
    "KXHIGHTBOS",  # KBOS
    "KXHIGHTDC",   # KDCA
    "KXHIGHLAX",   # KLAX
]

SERIES_LABEL = {
    "KXHIGHTATL": "Atlanta (HIGH) *Priority*",
    "KXHIGHTBOS": "Boston (HIGH)",
    "KXHIGHTDC":  "Washington DC (HIGH)",
    "KXHIGHLAX":  "Los Angeles (HIGH) *Priority* — best fill rate & spread availability",
}

OUTPUT_DIR = ROOT / "data" / "market_making"
OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

VIRTUAL_SIZE = 10  # contracts per virtual order
QUOTE_INSIDE_TICKS = 1  # how many ticks inside the spread to post
TICK_SIZE = 0.01  # 1 cent per tick

# Minimum spread for a viable maker entry (below this, the inside spread
# is too narrow to matter — place no virtual order)
MIN_SPREAD_BPS = 20

# Smart bracket selection: only place virtual orders on brackets with
# spread > 100bps (the tick-minimum barrier). Research shows 83.3% of
# KXHIGH brackets are stuck at exactly 100bps with no inside room.
# Those >100bps are 100% persistent — once wide, stays wide.
SMART_FILTER_THRESHOLD_BPS = 100  # Only bracket spreads > this get virtual orders


# ---------------------------------------------------------------------------
# Fee helpers (from Kalshi docs)
# ---------------------------------------------------------------------------

def maker_rebate(price):
    """Maker rebate per contract. 0.25 bps × 0.07 × p × (1-p)."""
    return 0.25 * 0.07 * price * (1.0 - price)


def taker_fee(price):
    """Taker fee per contract. 0.70 bps × 0.07 × p × (1-p)."""
    return 0.70 * 0.07 * price * (1.0 - price)


# ---------------------------------------------------------------------------
# Rate limiter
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
# API helpers
# ---------------------------------------------------------------------------

def api_get(path, params=None):
    """GET request to Kalshi public API with retry."""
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
    """Get all open events for a given series ticker."""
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
    yes_bids = [(float(p), int(float(c))) for p, c in ob.get("yes_dollars", [])]
    no_bids = [(float(p), int(float(c))) for p, c in ob.get("no_dollars", [])]
    return yes_bids, no_bids


# ---------------------------------------------------------------------------
# Order book analysis
# ---------------------------------------------------------------------------

def best_yes_bid(yes_bids):
    """Best (highest) YES bid price and size."""
    if not yes_bids:
        return 0.0, 0
    price, size = yes_bids[-1]
    return float(price), int(size)


def best_no_bid(no_bids):
    """Best (highest) NO bid price and size."""
    if not no_bids:
        return 0.0, 0
    price, size = no_bids[-1]
    return float(price), int(size)


def implied_yes_ask(no_bids):
    """YES ask = 1.0 - best_NO_bid."""
    p, _ = best_no_bid(no_bids)
    return 1.0 - p


def spread_and_mid(yes_bids, no_bids):
    """Calculate bid, ask, spread, midpoint."""
    bid, bid_size = best_yes_bid(yes_bids)
    ask = implied_yes_ask(no_bids)
    if bid <= 0 or ask <= 0:
        return bid, ask, 0.0, 0.0, bid_size, 0
    spread = ask - bid
    mid = (bid + ask) / 2.0
    return bid, ask, spread, mid, bid_size, 0


def get_order_book_stats(yes_bids, no_bids):
    """Full stats from order book data."""
    bid, ask, spread, mid, bid_size, _ = spread_and_mid(yes_bids, no_bids)
    spread_bps = round(spread * 10000, 1) if spread > 0 else 0

    # Depth within 5 ticks
    yes_depth_5 = 0
    yes_depth_cnt = 0
    if yes_bids:
        best_price = yes_bids[-1][0]
        for p, s in reversed(yes_bids):
            if p - best_price <= TICK_SIZE * 5:
                yes_depth_5 += s
                yes_depth_cnt += 1
            else:
                break

    no_depth_5 = 0
    no_depth_cnt = 0
    if no_bids:
        best_price = no_bids[-1][0]
        for p, s in reversed(no_bids):
            if p - best_price <= TICK_SIZE * 5:
                no_depth_5 += s
                no_depth_cnt += 1
            else:
                break

    return {
        "bid": bid,
        "ask": ask,
        "spread": spread,
        "spread_bps": spread_bps,
        "midpoint": mid,
        "bid_size": bid_size,
        "yes_depth_5ticks": yes_depth_5,
        "yes_depth_5levels": yes_depth_cnt,
        "no_depth_5ticks": no_depth_5,
        "no_depth_5levels": no_depth_cnt,
        "yes_bid_levels": [p for p, _ in yes_bids],
        "yes_bid_sizes": [s for _, s in yes_bids],
        "no_bid_levels": [p for p, _ in no_bids],
        "no_bid_sizes": [s for _, s in no_bids],
    }


# ---------------------------------------------------------------------------
# Snapshots: collect full book data at a point in time
# ---------------------------------------------------------------------------

def collect_snapshot(events_data):
    """
    For a list of events, fetch full order books for every bracket.
    Returns a list of market snapshot dicts.
    """
    snapshots = []
    ts = datetime.now(timezone.utc).isoformat()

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

            yes_bids, no_bids = fetch_order_book(ticker)
            if not yes_bids or not no_bids:
                continue

            stats = get_order_book_stats(yes_bids, no_bids)
            bid, ask, spread, mid = stats["bid"], stats["ask"], stats["spread"], stats["midpoint"]
            spread_bps = stats["spread_bps"]

            if spread <= 0 or spread_bps < MIN_SPREAD_BPS:
                continue

            # Smart bracket selection: only place virtual orders on brackets
            # with spread > SMART_FILTER_THRESHOLD_BPS. At the tick-minimum
            # 100bps spread, bid+1tick == ask-1tick so there's no inside room.
            if spread_bps <= SMART_FILTER_THRESHOLD_BPS:
                continue

            # Inside-spread maker prices
            bid_inside = round(bid + TICK_SIZE * QUOTE_INSIDE_TICKS, 4)
            ask_inside = round(ask - TICK_SIZE * QUOTE_INSIDE_TICKS, 4)
            has_inside_room = bid_inside < ask_inside

            # Carry-to-settlement: buy at best ask
            entry_cost_carry = taker_fee(ask)
            expected_settlement = mid
            carry_gross = (expected_settlement - ask) * VIRTUAL_SIZE
            carry_net = carry_gross - entry_cost_carry * VIRTUAL_SIZE

            # Inside-spread PnL (if filled)
            if has_inside_room:
                entry_cost_is = maker_rebate(bid_inside)
                exit_cost_is = taker_fee(ask_inside)
                is_gross = (ask_inside - bid_inside) * VIRTUAL_SIZE
                is_net = is_gross - (entry_cost_is + exit_cost_is) * VIRTUAL_SIZE
            else:
                is_gross = 0.0
                is_net = 0.0

            snapshots.append({
                "timestamp": ts,
                "series_ticker": series_ticker,
                "event_ticker": event_ticker,
                "bracket_ticker": ticker,
                "strike_type": strike_type,
                "floor_strike": floor_strike,
                "cap_strike": cap_strike,
                "close_time": close_time,
                **stats,
                # Inside-spread maker entry
                "maker_entry": bid_inside if has_inside_room else None,
                "maker_exit": ask_inside if has_inside_room else None,
                "has_inside_room": has_inside_room,
                # Virtual order
                "virtual_level": bid_inside if has_inside_room else None,
                "virtual_size": VIRTUAL_SIZE if has_inside_room else 0,
                "virtual_is_bid": True,
                # PnL projections
                "is_net_pnl": round(is_net, 2),
                "carry_net_pnl": round(carry_net, 2),
                "carry_entry_cost": round(entry_cost_carry, 6),
            })

    return snapshots


# ---------------------------------------------------------------------------
# Fill check: compare current book against a prior snapshot
# ---------------------------------------------------------------------------

def check_fills(current_snapshots, prior_snapshots):
    """
    Compare current order books against prior snapshots.
    For each bracket that had a virtual order in the prior snapshot,
    determine if it would have filled.
    """
    prior_by_ticker = {s["bracket_ticker"]: s for s in prior_snapshots}
    current_by_ticker = {s["bracket_ticker"]: s for s in current_snapshots}

    fill_results = []

    for ticker, prior in prior_by_ticker.items():
        if ticker not in current_by_ticker:
            continue

        cur = current_by_ticker[ticker]
        virtual_level = prior.get("virtual_level")
        if virtual_level is None:
            continue

        prior_bid = prior["bid"]
        cur_bid = cur["bid"]
        prior_ask = prior["ask"]
        cur_ask = cur["ask"]

        prior_bid_levels = set(prior["yes_bid_levels"])
        cur_bid_levels = set(cur["yes_bid_levels"])

        bid_crossed = cur_bid >= virtual_level
        level_disappeared = (virtual_level in prior_bid_levels) and (virtual_level not in cur_bid_levels)
        level_appeared = (virtual_level not in prior_bid_levels) and (virtual_level in cur_bid_levels)

        filled = bid_crossed or level_disappeared

        # Partial fill cue: size at level decreased
        prior_size_at_level = 0
        cur_size_at_level = 0
        for p, s in zip(prior["yes_bid_levels"], prior["yes_bid_sizes"]):
            if p == virtual_level:
                prior_size_at_level = s
                break
        for p, s in zip(cur["yes_bid_levels"], cur["yes_bid_sizes"]):
            if p == virtual_level:
                cur_size_at_level = s
                break

        size_eroded = prior_size_at_level > 0 and cur_size_at_level < prior_size_at_level

        if filled and size_eroded:
            fill_type = "full_or_partial"
        elif filled:
            fill_type = "likely_full"
        elif size_eroded:
            fill_type = "partial_only"
        else:
            fill_type = "no_fill"

        spread_change = cur["spread_bps"] - prior["spread_bps"]

        # Estimate exit PnL
        actual_exit_price = cur["ask"]
        if prior.get("maker_exit"):
            actual_pnl = (actual_exit_price - virtual_level) * VIRTUAL_SIZE
            actual_exit_fee = taker_fee(actual_exit_price) * VIRTUAL_SIZE
            actual_pnl -= actual_exit_fee
        else:
            actual_pnl = 0.0

        fill_results.append({
            "timestamp": cur["timestamp"],
            "series_ticker": prior["series_ticker"],
            "event_ticker": prior["event_ticker"],
            "bracket_ticker": ticker,
            "strike_type": prior["strike_type"],
            "floor_strike": prior["floor_strike"],
            "cap_strike": prior["cap_strike"],
            "delay_seconds": None,
            "virtual_level": virtual_level,
            "virtual_size": prior["virtual_size"],
            "prior_bid": prior_bid,
            "current_bid": cur_bid,
            "prior_ask": prior_ask,
            "current_ask": cur_ask,
            "prior_spread_bps": prior["spread_bps"],
            "current_spread_bps": cur["spread_bps"],
            "spread_change_bps": round(spread_change, 1),
            "prior_yes_depth_5": prior["yes_depth_5ticks"],
            "current_yes_depth_5": cur["yes_depth_5ticks"],
            "level_disappeared": level_disappeared,
            "bid_crossed": bid_crossed,
            "size_eroded": size_eroded,
            "filled": filled,
            "fill_type": fill_type,
            "prior_size_at_level": prior_size_at_level,
            "cur_size_at_level": cur_size_at_level,
            "projected_is_net_pnl": prior["is_net_pnl"],
            "actual_exit_pnl_if_filled": round(actual_pnl, 2),
        })

    return fill_results


# ---------------------------------------------------------------------------
# Main fill-tracking loop
# ---------------------------------------------------------------------------

def run_fill_tracking(series_list=None, rounds=10, delay_sec=60):
    """
    Continuous fill-tracking loop:
      1. Collect snapshot of all KXHIGH markets for selected cities
      2. Place virtual orders
      3. Sleep delay_sec
      4. Collect new snapshot, check fills
      5. Repeat
    """
    if series_list is None:
        series_list = KXHIGH_SERIES

    ts_start = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
    print(f"\n{'#'*70}")
    print(f"# KXHIGH Fill Tracker [120s default delay + smart bracket selection]")
    print(f"# Series: {', '.join(SERIES_LABEL.get(s, s) for s in series_list)}")
    print(f"# Rounds: {rounds}, Delay: {delay_sec}s")
    print(f"# Virtual size: {VIRTUAL_SIZE} contracts, 1 tick inside spread")
    print(f"# Min spread: {MIN_SPREAD_BPS}bps, Smart filter: >{SMART_FILTER_THRESHOLD_BPS}bps")
    print(f"{'#'*70}")

    all_snapshots = []
    all_fill_results = []

    prior_snapshots = None

    for round_num in range(1, rounds + 1):
        print(f"\n{'='*60}")
        print(f"Round {round_num}/{rounds} — {datetime.now(timezone.utc).isoformat()}")
        print(f"{'='*60}")

        # Fetch events
        round_events = []
        for series in series_list:
            label = SERIES_LABEL.get(series, series)
            print(f"\n  Fetching {label} ({series})...")
            events = fetch_events_for_series(series)
            if events:
                n_mkts = sum(len(e.get("markets", [])) for e in events)
                print(f"    {len(events)} events, {n_mkts} brackets")
                round_events.extend(events)
            else:
                print(f"    No events found")

        if not round_events:
            print("  No events found. Skipping round.")
            if round_num < rounds:
                print(f"\n  Waiting {delay_sec}s...")
                time.sleep(delay_sec)
            continue

        # Collect snapshots
        print(f"\n  Collecting order book snapshots...")
        snapshots = collect_snapshot(round_events)
        print(f"    Got {len(snapshots)} bracket snapshots "
              f"(viable entries: {sum(1 for s in snapshots if s.get('has_inside_room'))})")

        all_snapshots.append({
            "round": round_num,
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "n_brackets": len(snapshots),
            "snapshots": snapshots,
        })

        # Check fills against prior
        if prior_snapshots and snapshots:
            fill_checks = check_fills(snapshots, prior_snapshots)
            for fc in fill_checks:
                fc["delay_seconds"] = delay_sec
                fc["round"] = round_num
            all_fill_results.extend(fill_checks)

            n_filled = sum(1 for fc in fill_checks if fc["filled"])
            n_total = len(fill_checks)
            if n_total > 0:
                print(f"\n  Fill Check: {n_filled}/{n_total} filled ({n_filled/n_total*100:.0f}%)")
                for fc in fill_checks:
                    sym = "FILL" if fc["filled"] else "nope"
                    print(f"    {sym} {fc['bracket_ticker']:35s} "
                          f"entry={fc['virtual_level']:.2f} "
                          f"bid:{fc['prior_bid']:.2f}->{fc['current_bid']:.2f} "
                          f"ask:{fc['prior_ask']:.2f}->{fc['current_ask']:.2f} "
                          f"[{fc['fill_type']}]")
            else:
                print(f"\n  No fill checks this round (no virtual orders placed)")

        # Print per-bracket PnL snapshot
        if snapshots:
            print(f"\n  Per-Bracket Projected PnL:")
            print(f"  {'Bracket':35s} {'Spread':>7s} {'Mid':>5s} {'InsideNet':>10s} {'CarryNet':>10s} {'Depth':>6s}")
            print(f"  {'─'*73}")
            for s in sorted(snapshots, key=lambda x: x["bracket_ticker"]):
                carry_str = f"${s['carry_net_pnl']:+.2f}" if s['carry_net_pnl'] else "N/A"
                inside_str = f"${s['is_net_pnl']:+.2f}" if s.get('is_net_pnl') else "N/A"
                depth = s.get("yes_depth_5ticks", 0)
                print(f"  {s['bracket_ticker']:35s} {s['spread_bps']:>6.0f}bps "
                      f"{s['midpoint']:>5.3f} "
                      f"{inside_str:>10s} {carry_str:>10s} {depth:>5d}ctr")

        prior_snapshots = snapshots

        if round_num < rounds:
            remaining = rounds - round_num
            eta = remaining * delay_sec
            print(f"\n  Round {round_num}/{rounds} done. Next query in {delay_sec}s (ETA ~{eta}s)...")
            time.sleep(delay_sec)

    # ---- Final Summary ----
    print(f"\n\n{'#'*70}")
    print(f"# FINAL RESULTS — KXHIGH Fill Probability Analysis")
    print(f"{'#'*70}")

    if all_fill_results:
        total_check = len(all_fill_results)
        total_filled = sum(1 for fc in all_fill_results if fc["filled"])
        overall_rate = total_filled / total_check * 100 if total_check else 0

        print(f"\n  Total fill checks: {total_check}")
        print(f"  Total fills:       {total_filled} ({overall_rate:.1f}%)")
        print(f"  Delay per round:   {delay_sec}s")

        # Per-bracket stats
        print(f"\n  {'─'*65}")
        print(f"  Per-Bracket Fill Rates")
        print(f"  {'─'*65}")
        bracket_stats = defaultdict(lambda: {"checks": 0, "fills": 0})
        for fc in all_fill_results:
            bt = fc["bracket_ticker"]
            bracket_stats[bt]["checks"] += 1
            if fc["filled"]:
                bracket_stats[bt]["fills"] += 1

        for bt in sorted(bracket_stats.keys()):
            st = bracket_stats[bt]
            rate = st["fills"] / st["checks"] * 100 if st["checks"] else 0
            print(f"    {bt:35s} {st['checks']:3d} checks, {st['fills']:3d} fills ({rate:5.1f}%)")

        # Per-city stats
        print(f"\n  {'─'*65}")
        print(f"  Per-City Fill Rates")
        print(f"  {'─'*65}")
        city_stats = defaultdict(lambda: {"checks": 0, "fills": 0})
        for fc in all_fill_results:
            series = fc.get("series_ticker", "?")
            city_stats[series]["checks"] += 1
            if fc["filled"]:
                city_stats[series]["fills"] += 1
        for series in sorted(city_stats.keys()):
            st = city_stats[series]
            rate = st["fills"] / st["checks"] * 100 if st["checks"] else 0
            label = SERIES_LABEL.get(series, series)
            print(f"    {label:25s} {st['checks']:3d} checks, {st['fills']:3d} fills ({rate:5.1f}%)")

        # Fill type distribution
        type_counts = defaultdict(int)
        for fc in all_fill_results:
            type_counts[fc["fill_type"]] += 1
        if type_counts:
            print(f"\n  Fill Type Breakdown:")
            for ft in ["no_fill", "partial_only", "likely_full", "full_or_partial"]:
                if ft in type_counts:
                    print(f"    {ft:20s}: {type_counts[ft]}")

        # Aggregated PnL
        all_inside_pnl = [s["is_net_pnl"] for snap in all_snapshots
                          for s in snap["snapshots"] if s.get("is_net_pnl")]
        all_carry_pnl = [s["carry_net_pnl"] for snap in all_snapshots
                         for s in snap["snapshots"] if s.get("carry_net_pnl")]

        print(f"\n  {'='*65}")
        print(f"  STRATEGY COMPARISON")
        print(f"  {'='*65}")
        if all_inside_pnl:
            n = len(all_inside_pnl)
            pos = sum(1 for v in all_inside_pnl if v > 0)
            print(f"\n  Inside Spread (maker entry @ bid+1tick, taker exit @ ask-1tick):")
            print(f"    Observations: {n}")
            print(f"    Mean PnL:     ${sum(all_inside_pnl)/n:.4f} per bracket")
            print(f"    Win Rate:     {pos}/{n} ({pos/n*100:.1f}%)")
            print(f"    Total:        ${sum(all_inside_pnl):.2f}")
        if all_carry_pnl:
            n = len(all_carry_pnl)
            pos = sum(1 for v in all_carry_pnl if v > 0)
            print(f"\n  Carry to Settlement (buy @ ask, hold to expiry):")
            print(f"    Observations: {n}")
            print(f"    Mean PnL:     ${sum(all_carry_pnl)/n:.4f} per bracket")
            print(f"    Win Rate:     {pos}/{n} ({pos/n*100:.1f}%)")
            print(f"    Total:        ${sum(all_carry_pnl):.2f}")

        # Save results
        ts_end = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")

        # Flat CSV
        if all_fill_results:
            flat = []
            for fc in all_fill_results:
                row = {k: v for k, v in fc.items()
                       if k not in ("prior_bid_levels", "bid_levels")}
                flat.append(row)
            csv_path = OUTPUT_DIR / f"kxhigh_fill_tracking_{ts_end}.csv"
            if flat:
                keys = flat[0].keys()
                with open(csv_path, "w", newline="") as f:
                    w = csv.DictWriter(f, fieldnames=keys)
                    w.writeheader()
                    w.writerows(flat)
                print(f"\n  CSV saved: {csv_path}")

        # Summary JSON
        summary = {
            "timestamp": ts_end,
            "config": {
                "series": series_list,
                "rounds": rounds,
                "delay_sec": delay_sec,
                "virtual_size": VIRTUAL_SIZE,
                "min_spread_bps": MIN_SPREAD_BPS,
            },
            "fill_analysis": {
                "total_checks": total_check,
                "total_fills": total_filled,
                "overall_fill_rate_pct": round(overall_rate, 1),
                "per_city": {},
                "per_bracket": {},
            },
            "carry_vs_inside": {},
        }

        for bt in sorted(bracket_stats.keys()):
            st = bracket_stats[bt]
            summary["fill_analysis"]["per_bracket"][bt] = {
                "checks": st["checks"],
                "fills": st["fills"],
                "fill_rate_pct": round(st["fills"] / st["checks"] * 100, 1) if st["checks"] else 0,
            }
        for series in sorted(city_stats.keys()):
            st = city_stats[series]
            summary["fill_analysis"]["per_city"][series] = {
                "checks": st["checks"],
                "fills": st["fills"],
                "fill_rate_pct": round(st["fills"] / st["checks"] * 100, 1) if st["checks"] else 0,
            }

        if all_inside_pnl:
            summary["carry_vs_inside"]["inside_spread"] = {
                "n_observations": len(all_inside_pnl),
                "mean_pnl_per_bracket": round(sum(all_inside_pnl) / len(all_inside_pnl), 4),
                "total_pnl_all_brackets": round(sum(all_inside_pnl), 2),
                "positive_count": sum(1 for v in all_inside_pnl if v > 0),
            }
        if all_carry_pnl:
            summary["carry_vs_inside"]["carry_to_settlement"] = {
                "n_observations": len(all_carry_pnl),
                "mean_pnl_per_bracket": round(sum(all_carry_pnl) / len(all_carry_pnl), 4),
                "total_pnl_all_brackets": round(sum(all_carry_pnl), 2),
                "positive_count": sum(1 for v in all_carry_pnl if v > 0),
            }

        json_path = OUTPUT_DIR / f"kxhigh_fill_analysis_summary_{ts_end}.json"
        with open(json_path, "w") as f:
            json.dump(summary, f, indent=2)
        print(f"  JSON summary: {json_path}")
    else:
        print("\n  No fill results collected.")

    return all_snapshots, all_fill_results


# ---------------------------------------------------------------------------
# Analysis-only: load saved CSV and summarize
# ---------------------------------------------------------------------------

def analyze_saved_csv(csv_path):
    """Load a saved fill tracking CSV and produce summary stats."""
    if pd is None:
        print("ERROR: pandas required for analysis mode")
        return
    df = pd.read_csv(csv_path)
    print(f"\nLoaded {len(df)} fill checks from {csv_path}")
    print(f"\n{'='*60}")
    print(f" KXHIGH Fill Probability Analysis (saved data)")
    print(f"{'='*60}")

    total = len(df)
    filled = df["filled"].sum()
    print(f"\n  Overall fill rate: {filled}/{total} ({filled/total*100:.1f}%)")

    print(f"\n  Per-bracket fill rates:")
    for bt, grp in df.groupby("bracket_ticker"):
        chk = len(grp)
        fil = grp["filled"].sum()
        print(f"    {bt:35s} {chk:3d} chk, {fil:3d} fil ({fil/chk*100:.1f}%)")

    city_map = {
        "KXHIGHTATL": "Atlanta", "KXHIGHTBOS": "Boston",
        "KXHIGHTDC": "DC", "KXHIGHLAX": "LA",
    }
    print(f"\n  Per-city fill rates:")
    for series, grp in df.groupby("series_ticker"):
        chk = len(grp)
        fil = grp["filled"].sum()
        label = city_map.get(series, series)
        print(f"    {label:20s} {chk:3d} chk, {fil:3d} fil ({fil/chk*100:.1f}%)")

    print(f"\n  Fill type distribution:")
    print(df["fill_type"].value_counts().to_string())

    print(f"\n  Spread range: {df['prior_spread_bps'].min():.0f}-{df['prior_spread_bps'].max():.0f}bps "
          f"(mean {df['prior_spread_bps'].mean():.0f}bps)")

    return df


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(
        description="KXHIGH Fill Tracker — continuous depth collection + fill probability model"
    )
    parser.add_argument(
        "--delay", type=int, default=120,
        help="Delay between rounds in seconds (default: 120 — captures 79% of 300s benefit at 40% of wait time)"
    )
    parser.add_argument(
        "--rounds", type=int, default=30,
        help="Number of collection rounds (default: 30)"
    )
    parser.add_argument(
        "--size", type=int, default=VIRTUAL_SIZE,
        help=f"Virtual order size in contracts (default: {VIRTUAL_SIZE})"
    )
    parser.add_argument(
        "--analyze", type=str, default=None,
        help="Analyze a saved fill tracking CSV instead of collecting"
    )

    args = parser.parse_args()

    if args.analyze:
        analyze_saved_csv(args.analyze)
    else:
        run_fill_tracking(
            series_list=KXHIGH_SERIES,
            rounds=args.rounds,
            delay_sec=args.delay,
        )
