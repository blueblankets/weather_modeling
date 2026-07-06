"""
paper_tail_seller.py
====================
Real-time scanner and paper trading system that combines three validated
Kalshi weather tail selling signals into an operational order simulator.

Design:
  - Read-only Kalshi API (no auth needed for public market data)
  - Runs as a polling loop (default: every 60 min) or one-shot
  - Persists state to JSON and CSV logs
  - Tracks fillability: what % of R4+ bids have recent trade volume?

Three Signals (applied in priority order):
  1. CROSS_CITY_R3: Sell R3 on below-median-volume brackets
  2. R4PLUS_DEEP_TAIL: Sell R4+ on 6 significant cities
  3. ENSEMBLE_DISCREPANCY: Sell warm-side tails when mkt too warm by >1F

Usage:
  python scripts/execution/paper_tail_seller.py [--oneshot] [--interval-min 60]
"""

import sys
import json
import csv
import time
from datetime import datetime, timezone
from pathlib import Path
from collections import defaultdict

try:
    import requests
except ImportError:
    requests = None
    print("ERROR: 'requests' is required. Install with: pip install requests", file=sys.stderr)
    sys.exit(1)

try:
    import pandas as pd
except ImportError:
    pd = None

# ---------------------------------------------------------------------------
# Configuration
# ---------------------------------------------------------------------------

ROOT = Path(__file__).resolve().parent.parent.parent

# The 6 significant cities for R4+ deep tail selling
SIGNIFICANT_CITIES = {
    "KXHIGHTPHX": "Phoenix",
    "KXHIGHLAX": "Los Angeles",
    "KXHIGHTHOU": "Houston",
    "KXHIGHMIA": "Miami",
    "KXHIGHTMIN": "Minneapolis",
    "KXHIGHTLV": "Las Vegas",
}

# LOWT (low-temperature) series — ensemble discrepancy only, no R4+ signal
LOWT_SERIES = {
    "KXLOWTLAX": "Los Angeles LOWT",
    "KXLOWTCHI": "Chicago LOWT",
    "KXLOWTSFO": "San Francisco LOWT",
}

# Extended city set: all 6 significant + 3 LOWT series
# LOWT series get scanned for ensemble discrepancy signal only
ALL_SERIES = list(SIGNIFICANT_CITIES.keys()) + list(LOWT_SERIES.keys())
# Note: R4+ signal only triggers on the 6 significant cities above.
# Cross-city R3 low-vol can trigger on any of these.

API_BASE = "https://api.elections.kalshi.com/trade-api/v2"

OUTPUT_DIR = ROOT / "data" / "paper_trading"
OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

PAPER_LOG = OUTPUT_DIR / "paper_trades.csv"
SCAN_LOG = OUTPUT_DIR / "scan_snapshots.jsonl"
FILLABILITY_LOG = OUTPUT_DIR / "fillability.csv"
STATE_FILE = OUTPUT_DIR / "scanner_state.json"

# Fee model (maker)
MAKER_FEE_RATE = 0.25  # 25% of the standard 7% fee = 1.75% effective
STALE_BID_HOURS = 6

# Defaults
DEFAULT_INTERVAL_MINUTES = 60
API_DELAY = 0.35  # seconds between API calls
API_TIMEOUT = 30

# ---------------------------------------------------------------------------
# API helpers (public, no auth required)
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
    """Get all open events for a given series ticker (e.g. KXHIGHTPHX).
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


# ---------------------------------------------------------------------------
# Bracket ranking and signal logic
# ---------------------------------------------------------------------------

def rank_brackets(markets):
    """Given a list of market dicts, rank them by midpoint (highest first).
    Returns list of dicts with added 'rank' field.
    """
    ranked = []
    for m in markets:
        yes_bid = parse_dollars(m.get("yes_bid_dollars"))
        yes_ask = parse_dollars(m.get("yes_ask_dollars"))
        volume = parse_fp(m.get("volume_fp", "0"))
        volume_24h = parse_fp(m.get("volume_24h_fp", "0"))

        mid = (yes_bid + yes_ask) / 2 if (yes_bid is not None and yes_ask is not None) else 0

        ranked.append({
            "ticker": m.get("ticker", ""),
            "yes_bid": yes_bid,
            "yes_ask": yes_ask,
            "midpoint": mid,
            "strike_type": m.get("market_type", ""),  # binary, scalar
            "yes_sub_title": m.get("yes_sub_title", ""),
            "no_sub_title": m.get("no_sub_title", ""),
            "volume": volume,
            "volume_24h": volume_24h,
            "open_interest": parse_fp(m.get("open_interest_fp", "0")),
            "status": m.get("status", ""),
            "close_time": m.get("close_time", ""),
            "last_price": parse_dollars(m.get("last_price_dollars")),
            "previous_yes_bid": parse_dollars(m.get("previous_yes_bid_dollars")),
            "yes_bid_size": parse_fp(m.get("yes_bid_size_fp", "0")),
            "yes_ask_size": parse_fp(m.get("yes_ask_size_fp", "0")),
        })

    ranked.sort(key=lambda x: x["midpoint"], reverse=True)
    for i, r in enumerate(ranked):
        r["rank"] = i + 1

    return ranked


def parse_dollars(val):
    """Parse a dollar string like '0.0500' to float, or None."""
    if val is None:
        return None
    try:
        return float(val)
    except (ValueError, TypeError):
        return None


def parse_fp(val):
    """Parse fixed-point string like '10.00' to float."""
    if val is None:
        return 0.0
    try:
        return float(val)
    except (ValueError, TypeError):
        return 0.0


def maker_fee(price):
    """Maker fee for selling at given price."""
    return MAKER_FEE_RATE * 0.07 * price * (1 - price)


def compute_signal_volume_median(all_ranked_brackets):
    """Compute median total_volume across all brackets for volume filter."""
    volumes = [b["volume"] for b in all_ranked_brackets if b["volume"] > 0]
    if not volumes:
        return 0
    volumes.sort()
    return volumes[len(volumes) // 2]


def load_previous_bids():
    """Load previous scan's bids from fillability log for stale check.
    Returns dict: {bracket_ticker: yes_bid}
    """
    prev = {}
    if not FILLABILITY_LOG.exists():
        return prev
    if pd is None:
        return prev
    try:
        df = pd.read_csv(FILLABILITY_LOG)
        if not df.empty:
            # Get latest scan per bracket
            latest = df.sort_values("timestamp_utc").groupby("bracket_ticker").last()
            for ticker, row in latest.iterrows():
                bid = row.get("yes_bid")
                if bid is not None and float(bid) > 0:
                    prev[ticker] = float(bid)
    except Exception:
        pass
    return prev


def evaluate_signals(series_ticker, event_ticker, ranked_brackets, city_vol_median=None, prev_bids=None):
    """Apply all three signals to a single event's ranked brackets.
    
    Returns list of signal dicts with keys:
        signal_name, series_ticker, event_ticker, bracket_ticker,
        rank, bid_price, side, reason, stale_bid
    """
    signals = []

    if not ranked_brackets:
        return signals

    # Compute volume median for this event's brackets
    vol_median = city_vol_median or compute_signal_volume_median(ranked_brackets)

    # Determine city name
    city = SIGNIFICANT_CITIES.get(series_ticker, LOWT_SERIES.get(series_ticker, series_ticker))
    is_significant = series_ticker in SIGNIFICANT_CITIES
    is_lowt = series_ticker in LOWT_SERIES

    now = datetime.now(timezone.utc)
    prev_bids = prev_bids or {}

    for b in ranked_brackets:
        rank = b["rank"]
        bid = b["yes_bid"]
        ask = b["yes_ask"]
        volume = b["volume"]
        vol_24h = b["volume_24h"]

        if bid is None or bid <= 0:
            continue

        # Check stale bid: compare with previous scan's bid for same bracket
        stale = False
        prev_bid = prev_bids.get(b["ticker"])
        if prev_bid is not None and prev_bid > 0:
            stale = abs(bid - prev_bid) < 0.0001

        # -- Signal 1: Cross-city R3 low-volume tail selling --
        if rank == 3 and volume <= vol_median and vol_median > 0:
            signals.append({
                "signal_name": "CROSS_CITY_R3",
                "series_ticker": series_ticker,
                "event_ticker": event_ticker,
                "bracket_ticker": b["ticker"],
                "rank": rank,
                "bid_price": bid,
                "ask_price": ask,
                "volume": volume,
                "vol_median": vol_median,
                "city": city,
                "reason": f"R3 low-vol tail: vol={volume} <= median={vol_median:.0f}",
                "stale_bid": stale,
                "timestamp_utc": now.isoformat(),
            })

        # -- Signal 2: R4+ Deep Tail Selling (significant cities only) --
        if is_significant and rank >= 4:
            signals.append({
                "signal_name": "R4PLUS_DEEP_TAIL",
                "series_ticker": series_ticker,
                "event_ticker": event_ticker,
                "bracket_ticker": b["ticker"],
                "rank": rank,
                "bid_price": bid,
                "ask_price": ask,
                "volume": volume,
                "vol_24h": vol_24h,
                "city": city,
                "reason": f"R{rank} deep tail in significant city {city}",
                "stale_bid": stale,
                "timestamp_utc": now.isoformat(),
            })

    # -- Signal 3: Ensemble Discrepancy (significant cities + LOWT) --
    if is_significant or is_lowt:
        try:
            ensemble_sigs = compute_ensemble_discrepancy_signal(
                series_ticker, event_ticker, ranked_brackets
            )
            signals.extend(ensemble_sigs)
            if ensemble_sigs:
                print(f"      [SIGNAL] {len(ensemble_sigs)} ensemble discrepancy signals")
        except Exception as e:
            # Non-fatal: ensemble API may fail
            pass

    return signals


# -- Signal 3: Ensemble Discrepancy --
# Import the ensemble discrepancy signal module
_ensemble_signal_module = None

def _get_ensemble_signal_module():
    global _ensemble_signal_module
    if _ensemble_signal_module is not None:
        return _ensemble_signal_module
    try:
        # Add project root to sys.path for local imports
        import sys as _sys
        _root = str(ROOT)
        if _root not in _sys.path:
            _sys.path.insert(0, _root)
        from scripts.execution.ensemble_discrepancy_signal import compute_ensemble_signal as ces
        _ensemble_signal_module = ces
        return ces
    except ImportError as e:
        print(f"  [ENSEMBLE] Import error: {e}")
        return None
    except Exception as e:
        print(f"  [ENSEMBLE] Error: {e}")
        return None


def compute_ensemble_discrepancy_signal(series_ticker, event_ticker, ranked_brackets):
    """Wrapper around ensemble_discrepancy_signal.compute_ensemble_signal."""
    fn = _get_ensemble_signal_module()
    if fn is None:
        return []
    try:
        signals = fn(series_ticker, ranked_brackets)
        # Fill in missing fields
        city = SIGNIFICANT_CITIES.get(series_ticker, LOWT_SERIES.get(series_ticker, series_ticker))
        now = datetime.now(timezone.utc)
        for s in signals:
            s['event_ticker'] = event_ticker
            s['city'] = city
            s['timestamp_utc'] = now.isoformat()
        return signals
    except Exception as e:
        print(f"    [ENSEMBLE] Error computing signal: {e}")
        return []


def estimate_mu_k_from_brackets(ranked_brackets, series_ticker=''):
    """Estimate market-implied temperature (mu_k) from ranked bracket prices.

    The bracket with highest midpoint (Rank 1) is the most likely bracket.
    Extract strike info from ticker naming convention:
      - Greater: KXHIGHTPHX-26JUL06-T72  => mu_k approx 72.5
      - Between: KXHIGHTPHX-26JUL06-T68B72 => mu_k approx (68+72)/2 = 70
      - Less: KXLOWTLAX-26JUL06-T66 => mu_k approx 65.5 (T means less-than in LOWT)

    Args:
        ranked_brackets: list of bracket dicts sorted by midpoint descending
        series_ticker: series ticker (for KXHIGH vs KXLOWT bracket semantics)

    Returns: mu_k (float) or None if can't determine
    """
    if not ranked_brackets:
        return None

    # R1 = highest midpoint bracket = most likely
    r1 = ranked_brackets[0]
    ticker = r1.get('ticker', '')
    if not ticker:
        return None

    # Parse ticker: KXHIGHLAX-26JAN01-T68 (greater) or KXHIGHLAX-26JAN01-B67.5 (between)
    try:
        suffix = ticker.rsplit('-', 1)[-1]

        if suffix.startswith('B'):
            # Between bracket: KXHIGHLAX-26JAN01-B67.5
            # The center is the middle of the between range (+/-1F)
            val = float(suffix[1:])
            return val  # B67.5 means the bracket center is 67.5

        elif suffix.startswith('T'):
            # T semantics differ by series type:
            # KXHIGH: T68 means "greater than 68" -> center = 68.5
            # KXLOWT: T66 means "less than 66"  -> center = 65.5
            val = float(suffix[1:])
            if series_ticker.startswith('KXLOWT'):
                # LOWT: T prefix = less-than, center = val - 0.5
                return val - 0.5
            else:
                # KXHIGH: T prefix = greater-than, center = val + 0.5
                return val + 0.5

        return None
    except (ValueError, IndexError):
        return None


# ---------------------------------------------------------------------------
# Paper trade logging
# ---------------------------------------------------------------------------

PAPER_LOG_FIELDS = [
    "timestamp_utc", "scan_id", "signal_name", "series_ticker", "event_ticker",
    "bracket_ticker", "rank", "bid_price", "ask_price",
    "volume", "city", "reason", "stale_bid", "pnl_cents", "resolved",
]


def log_paper_trade(signal, scan_id, pnl_cents=None, resolved=False):
    """Append a paper trade to the CSV log (create header if needed)."""
    exists = PAPER_LOG.exists()
    with open(PAPER_LOG, "a", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=PAPER_LOG_FIELDS)
        if not exists:
            writer.writeheader()
        row = {k: signal.get(k, "") for k in PAPER_LOG_FIELDS if k in signal}
        row["scan_id"] = scan_id
        row["pnl_cents"] = pnl_cents if pnl_cents is not None else ""
        row["resolved"] = "yes" if resolved else ""
        writer.writerow(row)


def log_scan_snapshot(scan_id, timestamp, signals, event_count, bracket_count):
    """Append a scan snapshot to the JSONL log."""
    record = {
        "scan_id": scan_id,
        "timestamp_utc": timestamp,
        "event_count": event_count,
        "bracket_count": bracket_count,
        "signal_count": len(signals),
        "signals": signals,
    }
    with open(SCAN_LOG, "a", encoding="utf-8") as f:
        f.write(json.dumps(record) + "\n")


def log_fillability(scan_id, timestamp, series_ticker, ranked_brackets):
    """Log fillability metrics: which brackets had recent volume."""
    exists = FILLABILITY_LOG.exists()
    with open(FILLABILITY_LOG, "a", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=[
            "scan_id", "timestamp_utc", "series_ticker", "bracket_ticker",
            "rank", "yes_bid", "volume", "volume_24h", "open_interest",
            "bid_size", "ask_size",
        ])
        if not exists:
            writer.writeheader()
        for b in ranked_brackets:
            writer.writerow({
                "scan_id": scan_id,
                "timestamp_utc": timestamp,
                "series_ticker": series_ticker,
                "bracket_ticker": b["ticker"],
                "rank": b["rank"],
                "yes_bid": b["yes_bid"],
                "volume": b["volume"],
                "volume_24h": b["volume_24h"],
                "open_interest": b["open_interest"],
                "bid_size": b["yes_bid_size"],
                "ask_size": b["yes_ask_size"],
            })


# ---------------------------------------------------------------------------
# Main scanner
# ---------------------------------------------------------------------------

def run_scan(scan_id=None):
    """Execute one scan cycle: fetch events, evaluate signals, log results.
    
    Returns dict with scan stats.
    """
    if scan_id is None:
        scan_id = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")

    timestamp_utc = datetime.now(timezone.utc).isoformat()
    print(f"\n{'='*60}")
    print(f"SCAN {scan_id} @ {timestamp_utc}")
    print(f"{'='*60}")

    # Load previous bids for stale detection (cross-scan comparison)
    prev_bids = load_previous_bids()

    all_signals = []
    total_events = 0
    total_brackets = 0
    event_signals_map = defaultdict(list)

    for series_ticker in ALL_SERIES:
        city = SIGNIFICANT_CITIES.get(series_ticker, series_ticker)
        print(f"\n  --- {series_ticker} ({city}) ---")

        events = fetch_events_for_series(series_ticker)
        if not events:
            print("    No open events")
            continue

        print(f"    {len(events)} open events")

        for event in events:
            event_ticker = event.get("event_ticker", "")
            markets = event.get("markets", [])
            if not markets:
                continue

            total_events += 1
            ranked = rank_brackets(markets)
            total_brackets += len(ranked)

            # Log fillability for this event
            log_fillability(scan_id, timestamp_utc, series_ticker, ranked)

            # Evaluate signals with previous bids for stale check
            signals = evaluate_signals(series_ticker, event_ticker, ranked,
                                       prev_bids=prev_bids)
            for s in signals:
                all_signals.append(s)
                event_signals_map[event_ticker].append(s)

            time.sleep(API_DELAY)

        # Per-series delay
        time.sleep(API_DELAY)

    # Log all signals
    for s in all_signals:
        log_paper_trade(s, scan_id)

    # Log scan snapshot
    log_scan_snapshot(scan_id, timestamp_utc, all_signals, total_events, total_brackets)

    # Summary
    print(f"\n{'='*60}")
    print(f"SCAN {scan_id} SUMMARY")
    print(f"{'='*60}")
    print(f"  Events scanned:  {total_events}")
    print(f"  Brackets seen:   {total_brackets}")
    print(f"  Signals found:   {len(all_signals)}")
    signal_counts = defaultdict(int)
    for s in all_signals:
        signal_counts[s["signal_name"]] += 1
    for name, count in sorted(signal_counts.items()):
        print(f"    {name}: {count}")
    print(f"  Log: {PAPER_LOG}")
    print(f"  Fillability: {FILLABILITY_LOG}")

    return {
        "scan_id": scan_id,
        "timestamp": timestamp_utc,
        "events": total_events,
        "brackets": total_brackets,
        "signals": len(all_signals),
        "signal_breakdown": dict(signal_counts),
    }


# ---------------------------------------------------------------------------
# Fillability analysis (from collected data or historical)
# ---------------------------------------------------------------------------

def compute_fillability_stats(fillability_csv_path=None):
    """Analyze fillability: what % of R4+ brackets have recent trade volume?
    
    Reads fillability.csv and computes stats per bracket rank.
    """
    path = fillability_csv_path or FILLABILITY_LOG
    if not path.exists():
        print(f"No fillability data at {path}")
        return {}

    import pandas as pd
    df = pd.read_csv(path)
    if df.empty:
        print("Fillability data is empty")
        return {}

    print(f"\n{'='*60}")
    print("FILLABILITY ANALYSIS")
    print(f"{'='*60}")
    print(f"  Total observations: {len(df)}")
    print(f"  Unique brackets:    {df['bracket_ticker'].nunique()}")

    stats = {}

    for rank_val in sorted(df["rank"].unique()):
        sub = df[df["rank"] == rank_val]
        total = len(sub)
        has_volume = (sub["volume"] > 0).sum()
        has_vol_24h = (sub["volume_24h"] > 0).sum()
        pct_vol = has_volume / total * 100 if total > 0 else 0
        pct_vol_24h = has_vol_24h / total * 100 if total > 0 else 0
        median_vol = sub["volume"].median()
        median_vol_24h = sub["volume_24h"].median()
        median_bid = sub["yes_bid"].median()

        print(f"\n  Rank {rank_val}: N={total}")
        print(f"    With trade_volume > 0:  {has_volume}/{total} ({pct_vol:.1f}%)")
        print(f"    With volume_24h > 0:    {has_vol_24h}/{total} ({pct_vol_24h:.1f}%)")
        print(f"    Median trade_volume:    {median_vol:.0f}")
        print(f"    Median volume_24h:      {median_vol_24h:.0f}")
        print(f"    Median YES bid:         {median_bid:.4f}")

        stats[int(rank_val)] = {
            "n": int(total),
            "pct_with_volume": round(pct_vol, 1),
            "pct_with_volume_24h": round(pct_vol_24h, 1),
            "median_volume": int(median_vol),
            "median_volume_24h": int(median_vol_24h),
            "median_yes_bid": round(float(median_bid), 4),
        }

    # Focus on R4+
    r4plus = df[df["rank"] >= 4]
    if len(r4plus) > 0:
        r4_total = len(r4plus)
        r4_has_vol = (r4plus["volume"] > 0).sum()
        r4_has_vol_24h = (r4plus["volume_24h"] > 0).sum()
        print("\n  --- R4+ Combined ---")
        print(f"    Total observations:    {r4_total}")
        print(f"    With trade_volume > 0: {r4_has_vol}/{r4_total} ({r4_has_vol/r4_total*100:.1f}%)")
        print(f"    With volume_24h > 0:   {r4_has_vol_24h}/{r4_total} ({r4_has_vol_24h/r4_total*100:.1f}%)")
        print(f"    Median YES bid:         {r4plus['yes_bid'].median():.4f}")

    return stats


# ---------------------------------------------------------------------------
# Historical fillability backtest (using existing merged_1min data)
# ---------------------------------------------------------------------------

def historical_fillability_analysis():
    """Use existing merged_1min data to compute real fillability stats.
    
    For each city in the significant set, load merged_1min data and compute
    what % of R4+ bracket observations have trade_volume > 0.
    """
    print(f"\n{'='*60}")
    print("HISTORICAL FILLABILITY ANALYSIS (from merged_1min data)")
    print(f"{'='*60}")

    import pandas as pd

    DATA_DIR = ROOT / "data" / "processed" / "merged_1min"
    results = {}

    # Series ticker map for significant cities
    series_to_city = {
        "KXHIGHTPHX": "Phoenix",
        "KXHIGHLAX": "Los Angeles",
        "KXHIGHTHOU": "Houston",
        "KXHIGHMIA": "Miami",
        "KXHIGHTMIN": "Minneapolis",
        "KXHIGHTLV": "Las Vegas",
    }

    for series_ticker, city in series_to_city.items():
        path = DATA_DIR / f"{series_ticker}_merged.csv"
        if not path.exists():
            print(f"  {city:15s}: no data at {path.name}")
            continue

        print(f"\n  Loading {city} ({path.name})...", end=" ", flush=True)
        df = pd.read_csv(path, nrows=None, low_memory=False,
                         usecols=lambda c: c in [
                             "event_date", "bracket_ticker", "trade_volume",
                             "yes_bid_open", "yes_bid", "yes_ask",
                             "midpoint", "result",
                         ])
        print(f"{len(df):,} rows")

        # Rank brackets per event
        def rank_group(g):
            g = g.drop_duplicates(subset=["event_date", "bracket_ticker"]).copy()
            g = g.sort_values("midpoint", ascending=False)
            g["rank"] = range(1, len(g) + 1)
            return g

        ranked = df.groupby("event_date", group_keys=False).apply(rank_group)
        has_volume = ranked["trade_volume"] > 0

        city_results = {}
        for rank_val in [3, 4, 5]:
            sub = ranked[ranked["rank"] == rank_val]
            if len(sub) == 0:
                continue
            n = len(sub)
            n_with_vol = has_volume[sub.index].sum()
            pct = n_with_vol / n * 100
            med_bid = sub["yes_bid_open"].median()
            med_vol = sub["trade_volume"].median()

            city_results[f"R{rank_val}"] = {
                "n": n,
                "pct_with_volume": round(pct, 1),
                "median_volume": int(med_vol),
                "median_yes_bid_open": round(float(med_bid) if pd.notna(med_bid) else 0, 4),
            }

        r4plus = ranked[ranked["rank"] >= 4]
        if len(r4plus) > 0:
            n = len(r4plus)
            n_with_vol = has_volume[r4plus.index].sum()
            pct = n_with_vol / n * 100
            med_bid = r4plus["yes_bid_open"].median()
            med_vol = r4plus["trade_volume"].median()
            city_results["R4plus"] = {
                "n": n,
                "pct_with_volume": round(pct, 1),
                "median_volume": int(med_vol),
                "median_yes_bid_open": round(float(med_bid) if pd.notna(med_bid) else 0, 4),
            }

        results[city] = city_results

        for k, v in city_results.items():
            print(f"    {k:8s}: N={v['n']:>8,d}  with_vol={v['pct_with_volume']:5.1f}%  "
                  f"med_vol={v['median_volume']:>4d}  med_bid={v['median_yes_bid_open']:.4f}")

    return results


def save_historical_fillability(results):
    """Save historical fillability results to JSON."""
    path = OUTPUT_DIR / "historical_fillability.json"
    with open(path, "w") as f:
        json.dump(results, f, indent=2)
    print(f"\nHistorical fillability saved to {path}")
    return path


# ---------------------------------------------------------------------------
# CLI entry point
# ---------------------------------------------------------------------------

def load_scan_state():
    """Load scanner state from disk."""
    if STATE_FILE.exists():
        with open(STATE_FILE) as f:
            return json.load(f)
    return {"last_scan_id": None, "total_scans": 0, "total_signals": 0}


def save_scan_state(state):
    """Save scanner state to disk."""
    with open(STATE_FILE, "w") as f:
        json.dump(state, f, indent=2)


def main():
    import argparse

    parser = argparse.ArgumentParser(
        description="Kalshi weather tail selling paper scanner and simulator",
    )
    parser.add_argument("--oneshot", action="store_true",
                        help="Run one scan cycle and exit")
    parser.add_argument("--interval-min", type=int, default=DEFAULT_INTERVAL_MINUTES,
                        help=f"Minutes between scan cycles (default: {DEFAULT_INTERVAL_MINUTES})")
    parser.add_argument("--fillability", choices=["live", "historical", "both"], default="live",
                        help="Run fillability analysis mode")
    parser.add_argument("--historical-backtest", action="store_true",
                        help="Run historical fillability backtest using merged_1min data")
    parser.add_argument("--scan-id", default=None,
                        help="Explicit scan ID for one-shot mode")

    args = parser.parse_args()

    # Load persistent state
    state = load_scan_state()
    print(f"Scanner state: {state['total_scans']} prior scans, "
          f"{state['total_signals']} total signals found")

    if args.historical_backtest or args.fillability in ("historical", "both"):
        print("\n=== HISTORICAL FILLABILITY BACKTEST ===")
        hist_results = historical_fillability_analysis()
        save_historical_fillability(hist_results)

    if args.fillability in ("live", "both"):
        print("\n=== LIVE FILLABILITY ANALYSIS ===")
        # Do one scan if not already done
        if not args.historical_backtest:
            run_scan(scan_id=args.scan_id)
        stats = compute_fillability_stats()
        if stats:
            path = OUTPUT_DIR / "live_fillability.json"
            with open(path, "w") as f:
                json.dump(stats, f, indent=2)
            print(f"\nLive fillability saved to {path}")

    if args.fillability in ("live", "historical") and not args.historical_backtest:
        # Only historical or live was run — done
        return

    if args.oneshot:
        result = run_scan(scan_id=args.scan_id)
        state["last_scan_id"] = result["scan_id"]
        state["total_scans"] += 1
        state["total_signals"] += result["signals"]
        save_scan_state(state)
        return

    # Continuous mode: loop until interrupted
    print("\n=== CONTINUOUS SCANNING MODE ===")
    print(f"Interval: {args.interval_min} minutes")
    print("Press Ctrl+C to stop\n")

    try:
        while True:
            state = load_scan_state()
            state["total_scans"] += 1
            scan_id = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
            result = run_scan(scan_id=scan_id)
            state["last_scan_id"] = result["scan_id"]
            state["total_signals"] = (state.get("total_signals", 0) or 0) + result["signals"]
            save_scan_state(state)

            print(f"\n  Next scan in {args.interval_min} minutes...")
            print(f"  (Total scans: {state['total_scans']}, "
                  f"cumulative signals: {state['total_signals']})")
            time.sleep(args.interval_min * 60)
    except KeyboardInterrupt:
        print("\n\nStopped by user.")
        save_scan_state(load_scan_state())  # flush latest state


if __name__ == "__main__":
    main()
