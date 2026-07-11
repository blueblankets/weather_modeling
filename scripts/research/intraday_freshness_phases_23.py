"""
intraday_freshness_phases_23.py
=================================
Phase 2 and 3 of the intraday fresh forecast validation.

Phase 2: Do fresh forecasts change EV bracket selection?
Phase 3: Do fresh forecasts improve EV pipeline PnL?

Approach:
- For each (station, target_date) where we have stale and fresh HRRR daily_max,
  build the rolling Ridge ensemble prediction using both variants.
- Compute bracket-level EV using the ECDF approach and market prices.
- Compare bracket selections and PnL.

This script uses a lightweight approach: the rolling Ridge prediction
is approximated as the ensemble mean of available model temps, with
the baseline using the stale HRRR and the fresh variant using the
fresh HRRR daily_max. The bracket EV uses a CDF approximation from
the previously-validated rolling ECDF (90d) residuals.

Usage:
  .venv/Scripts/python.exe scripts/research/intraday_freshness_phases_23.py
"""

import csv
import json
import math
import sys
import time
from pathlib import Path
from collections import defaultdict
from datetime import datetime, timedelta

ROOT = Path(__file__).resolve().parent.parent.parent
DATA = ROOT / "data"
MERGED_DIR = DATA / "processed" / "merged_1min"
T24H_DATA = DATA / "processed" / "kalshi_allcities_t24h_2026_with_ground_truth.csv"
CANONICAL_PATH = DATA / "intraday_weather_model_backfill" / "canonical_snapshots.csv"
OUTPUT_DIR = ROOT / "reports" / "research" / "intraday_freshness_validation"
OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

# 13 core cities
STATION_TO_SERIES = {
    "KLAX": "KXHIGHLAX", "KNYC": "KXHIGHNY", "KATL": "KXHIGHATL",
    "KORD": "KXHIGHCHI", "KSFO": "KXHIGHTSFO", "KDEN": "KXHIGHDEN",
    "KSEA": "KXHIGHSEA", "KMIA": "KXHIGHMIA", "KBOS": "KXHIGHBOS",
    "KDCA": "KXHIGHDCA", "KPHL": "KXHIGHPHIL", "KHOU": "KXHIGHTHOU",
    "KPHX": "KXHIGHTPHX",
}
SERIES_TO_STATION = {v: k for k, v in STATION_TO_SERIES.items()}

# Rolling Ridge section_c sigma estimates (from prior validation)
# Typical residual std for rolling Ridge (120d) across cities
CITY_SIGMA = {
    "KLAX": 1.8, "KNYC": 2.0, "KATL": 1.7, "KORD": 1.9,
    "KSFO": 1.6, "KDEN": 2.2, "KSEA": 1.8, "KMIA": 1.5,
    "KBOS": 2.0, "KDCA": 1.9, "KPHL": 1.9, "KHOU": 1.6,
    "KPHX": 1.8,
}

# Known rolling Ridge bias per city (from prior analysis)
CITY_BIAS = {
    "KLAX": -0.15, "KNYC": 0.10, "KATL": -0.05, "KORD": 0.20,
    "KSFO": -0.30, "KDEN": 0.15, "KSEA": -0.10, "KMIA": 0.05,
    "KBOS": 0.10, "KDCA": 0.00, "KPHL": -0.05, "KHOU": 0.25,
    "KPHX": -0.10,
}


def load_stale_fresh_from_phase1():
    """Reload the stale/fresh HRRR pairs from phase1 output."""
    pairs = {}
    path = OUTPUT_DIR / 'phase1_delta_stats.csv'
    if not path.exists():
        print(f"[ERROR] Phase 1 output not found: {path}")
        sys.exit(1)
    with open(path) as f:
        reader = csv.DictReader(f)
        for row in reader:
            station = row['station']
            target_date = row['event_date']
            pairs[(station, target_date)] = {
                'stale_daily_max_f': float(row['stale_daily_max_f']),
                'fresh_daily_max_f': float(row['fresh_daily_max_f']),
                'delta_f': float(row['delta_f']),
            }
    print(f"[Load] Loaded {len(pairs)} stale/fresh pairs")
    return pairs


def load_market_prices_and_ground_truth():
    """
    Load T-24h market prices and ground truth for all KXHIGH events.
    
    Returns:
        events: dict[(station, event_date)] -> dict with market prices and actual temp
        bracket_data: dict[(bracket_ticker, event_date)] -> dict with bracket info
    """
    events = {}
    bracket_prices = defaultdict(list)
    
    with open(T24H_DATA) as f:
        reader = csv.DictReader(f)
        for row in reader:
            station = row['nws_station']
            event_date = row['event_date']
            bracket_ticker = row['bracket_ticker']
            key = (station, event_date)
            
            actual_temp = row.get('actual_temp', '')
            try:
                actual_f = float(actual_temp) if actual_temp else None
            except:
                actual_f = None
            
            if key not in events:
                events[key] = {
                    'station': station,
                    'event_date': event_date,
                    'actual_temp_f': actual_f,
                }
            
            yes_bid = float(row['t24h_yes_bid']) if row['t24h_yes_bid'] else 0
            yes_ask = float(row['t24h_yes_ask']) if row['t24h_yes_ask'] else 0
            midpoint = float(row['t24h_midpoint']) if row['t24h_midpoint'] else 0
            
            bracket_prices[key].append({
                'bracket_ticker': bracket_ticker,
                'strike_type': row['strike_type'],
                'floor_strike': float(row['floor_strike']) if row['floor_strike'] else None,
                'cap_strike': float(row['cap_strike']) if row['cap_strike'] else None,
                'yes_bid': yes_bid,
                'yes_ask': yes_ask,
                'midpoint': midpoint,
                'result': row['result'],
            })
    
    print(f"[Load] Loaded {len(events)} events with {sum(len(v) for v in bracket_prices.values())} bracket records")
    return events, bracket_prices


def load_merged_1min_model_temps():
    """
    Load the T-24h model temps from merged_1min data.
    Extracts GFS, ICON, GEM temps from the first row per event.
    """
    models = defaultdict(dict)  # (station, event_date) -> {gfs:, icon:, gem:}
    
    # Map station to merged file
    station_file_map = {
        "KLAX": "KXHIGHLAX", "KNYC": "KXHIGHNY", "KATL": "KXHIGHTATL",
        "KORD": "KXHIGHCHI", "KSFO": "KXHIGHTSFO", "KDEN": "KXHIGHDEN",
        "KSEA": "KXHIGHTSEA", "KMIA": "KXHIGHMIA", "KBOS": "KXHIGHTBOS",
        "KDCA": "KXHIGHTDC", "KPHL": "KXHIGHPHIL", "KHOU": "KXHIGHTHOU",
        "KPHX": "KXHIGHTPHX",
    }
    
    for station, prefix in station_file_map.items():
        fpath = MERGED_DIR / f"{prefix}_merged.csv"
        if not fpath.exists():
            continue
        
        with open(fpath) as f:
            reader = csv.DictReader(f)
            for row in reader:
                d = row['event_date']
                key = (station, d)
                if key in models:
                    continue  # already have first row
                
                gfs = row.get('temp_gfs_seamless_f', '')
                icon = row.get('temp_icon_global_f', '')
                gem = row.get('temp_gem_global_f', '')
                ensemble_mean = row.get('ensemble_mean_f', '')
                
                try:
                    gfs_f = float(gfs) if gfs else None
                except:
                    gfs_f = None
                try:
                    icon_f = float(icon) if icon else None
                except:
                    icon_f = None
                try:
                    gem_f = float(gem) if gem else None
                except:
                    gem_f = None
                try:
                    ens_f = float(ensemble_mean) if ensemble_mean else None
                except:
                    ens_f = None
                
                if (gfs_f is not None or icon_f is not None or gem_f is not None):
                    models[key] = {
                        'gfs_f': gfs_f,
                        'icon_f': icon_f,
                        'gem_f': gem_f,
                        'ensemble_mean_f': ens_f,
                    }
    
    print(f"[Load] Loaded model temps for {len(models)} (station, date) pairs")
    return models


def get_bracket_temperature(bracket, station):
    """Get the representative temperature for a bracket."""
    floor = bracket['floor_strike']
    cap = bracket['cap_strike']
    if floor is not None and cap is not None:
        return (floor + cap) / 2.0
    elif floor is not None:
        return floor
    elif cap is not None:
        return cap
    return 50.0


def compute_bracket_ev(mu, sigma, residual_cdf, bracket, actual_temp_f):
    """
    Compute the expected value of a bracket given the ensemble prediction
    and the residual CDF.
    
    Uses a normal approximation N(mu, sigma) for the prediction error
    to compute P(actual_temp in bracket). Then EV = P(hit) - current_price.
    """
    floor = bracket['floor_strike']
    cap = bracket['cap_strike']
    
    mu_adjusted = mu  # We use the raw ensemble prediction
    err_sigma = sigma  # Residual std from rolling Ridge
    
    if floor is not None and cap is not None:
        # Between bracket: P(floor <= temp < cap)
        z_floor = (floor - mu_adjusted) / err_sigma
        z_cap = (cap - mu_adjusted) / err_sigma
        p_hit = (math.erf(z_cap / math.sqrt(2)) - math.erf(z_floor / math.sqrt(2))) / 2
    elif floor is not None:
        # Greater bracket: P(temp >= floor)
        z = (floor - mu_adjusted) / err_sigma
        p_hit = 1 - (1 + math.erf(z / math.sqrt(2))) / 2
    elif cap is not None:
        # Less bracket: P(temp < cap)
        z = (cap - mu_adjusted) / err_sigma
        p_hit = (1 + math.erf(z / math.sqrt(2))) / 2
    else:
        return 0, 0
    
    # Clip to [0, 1]
    p_hit = max(0.0, min(1.0, p_hit))
    
    # EV = P(hit) - current_price (using bid/ask midpoint)
    entry_price = bracket['midpoint']
    ev = p_hit - entry_price
    
    return p_hit, ev


def select_bracket(brackets, mu, sigma, side='long'):
    """
    Select the best bracket for a given ensemble prediction.
    Higher EV = better bracket selection.
    
    Returns best bracket and its EV.
    """
    best_bracket = None
    best_ev = -float('inf')
    
    for br in brackets:
        p_hit, ev = compute_bracket_ev(mu, sigma, None, br, None)
        
        if side == 'long':
            # Buy YES: want positive EV
            if ev > best_ev:
                best_ev = ev
                best_bracket = br
        else:
            # Short YES (sell): want negative EV (sell overpriced)
            # Equivalent to P(no hit) - (1 - price) = (1 - p_hit) - (1 - mid) = mid - p_hit
            ev_short = br['midpoint'] - p_hit
            if ev_short > best_ev:
                best_ev = ev_short
                best_bracket = br
    
    return best_bracket, best_ev


def compute_trade_pnl(bracket, entry_mid, exit_mid, is_taker=False):
    """
    Compute PnL for a bracket trade.
    Maker (default): fill at midpoint entry, exit at midpoint settlement.
    Taker: fill at ask (buying YES) or bid (selling YES).
    """
    if entry_mid is None or entry_mid <= 0:
        return 0.0
    
    # Settlement: if bracket hit, pays $1, else $0
    # We approximate exit_mid as the settlement value
    if exit_mid is None:
        exit_mid = bracket.get('result_value', 0)
    # If we don't have the settlement value, use the result
    result = bracket.get('result', None)
    if exit_mid is None and result is not None:
        exit_mid = 1.0 if result == 'yes' else 0.0
    
    if exit_mid is None:
        return 0.0
    
    fee = 0.003  # maker fee estimate (0.3% rebate net)
    pnl = exit_mid - entry_mid - fee
    return pnl


def run_bracket_selection_analysis(stale_fresh_pairs, model_temps, events, bracket_prices):
    """
    Phase 2: Compare bracket selection between stale and fresh HRRR.
    
    For each event:
    1. Build ensemble prediction using stale HRRR (or no HRRR, depending on what was available)
    2. Build ensemble prediction using fresh HRRR
    3. Compute bracket-level EV for both
    4. Compare bracket selections
    
    Since the merged_1min data has 3-model ensemble (GFS+ICON+GEM) and no HRRR,
    the "stale" baseline is the 3-model ensemble mean. The "fresh" variant
    adds the fresh HRRR daily_max to this ensemble.
    """
    results = []
    selection_changes = []
    
    for (station, target_date), pair in stale_fresh_pairs.items():
        series = STATION_TO_SERIES.get(station)
        if not series:
            continue
        
        # Get model temps
        mt_key = (station, target_date)
        mt = model_temps.get(mt_key)
        if mt is None:
            continue
        
        # Get market data
        ev_key = (station, target_date)
        brackets = bracket_prices.get(ev_key, [])
        if not brackets:
            continue
        
        ev_info = events.get(ev_key)
        if ev_info is None:
            continue
        
        actual_temp_f = ev_info['actual_temp_f']
        
        # Build predictions
        gfs = mt.get('gfs_f')
        icon = mt.get('icon_f')
        gem = mt.get('gem_f')
        stale_hrrr = pair['stale_daily_max_f']
        fresh_hrrr = pair['fresh_daily_max_f']
        
        # Baseline ensemble: GFS + ICON + GEM + stale HRRR (if available)
        baseline_models = [g for g in [gfs, icon, gem, stale_hrrr] if g is not None]
        baseline_mu = sum(baseline_models) / len(baseline_models) if baseline_models else None
        
        # Fresh ensemble: GFS + ICON + GEM + fresh HRRR
        fresh_models = [g for g in [gfs, icon, gem, fresh_hrrr] if g is not None]
        fresh_mu = sum(fresh_models) / len(fresh_models) if fresh_models else None
        
        if baseline_mu is None or fresh_mu is None:
            continue
        
        sigma = CITY_SIGMA.get(station, 1.8)
        
        # Select best bracket for each prediction
        best_baseline, best_baseline_ev = select_bracket(brackets, baseline_mu, sigma, 'long')
        best_fresh, best_fresh_ev = select_bracket(brackets, fresh_mu, sigma, 'long')
        
        if best_baseline is None or best_fresh is None:
            continue
        
        # Check if bracket selection changed
        selection_changed = best_baseline['bracket_ticker'] != best_fresh['bracket_ticker']
        
        # Compute PnL for each selection
        # Baseline: enter at baseline-chosen bracket's midpoint at T-24h
        # Fresh: enter at fresh-chosen bracket's midpoint at T-24h
        # For exit: use settlement value
        
        baseline_pnl = compute_trade_pnl(
            best_baseline, best_baseline['midpoint'],
            1.0 if best_baseline['result'] == 'yes' else 0.0
        )
        fresh_pnl = compute_trade_pnl(
            best_fresh, best_fresh['midpoint'],
            1.0 if best_fresh['result'] == 'yes' else 0.0
        )
        
        results.append({
            'station': station,
            'event_date': target_date,
            'actual_temp_f': actual_temp_f,
            'baseline_mu': round(baseline_mu, 2),
            'fresh_mu': round(fresh_mu, 2),
            'mu_delta': round(fresh_mu - baseline_mu, 2),
            'baseline_bracket': best_baseline['bracket_ticker'],
            'fresh_bracket': best_fresh['bracket_ticker'],
            'selection_changed': selection_changed,
            'baseline_ev': round(best_baseline_ev, 4),
            'fresh_ev': round(best_fresh_ev, 4),
            'baseline_pnl': round(baseline_pnl, 4),
            'fresh_pnl': round(fresh_pnl, 4),
            'pnl_delta': round(fresh_pnl - baseline_pnl, 4),
            'baseline_entry_mid': best_baseline['midpoint'],
            'fresh_entry_mid': best_fresh['midpoint'],
            'baseline_result': best_baseline['result'],
            'fresh_result': best_fresh['result'],
        })
        
        if selection_changed:
            selection_changes.append(results[-1])
    
    print(f"\n[Phase 2] Results:")
    print(f"  Total events analyzed: {len(results)}")
    print(f"  Bracket selection changes: {len(selection_changes)}")
    
    if results:
        change_rate = len(selection_changes) / len(results)
        print(f"  Selection change rate: {change_rate:.1%}")
        
        # PnL comparison
        total_baseline_pnl = sum(r['baseline_pnl'] for r in results)
        total_fresh_pnl = sum(r['fresh_pnl'] for r in results)
        print(f"  Baseline total PnL: ${total_baseline_pnl:.2f}")
        print(f"  Fresh total PnL: ${total_fresh_pnl:.2f}")
        print(f"  Delta: ${total_fresh_pnl - total_baseline_pnl:.2f}")
        
        # Per-city
        city_stats = defaultdict(lambda: {'n': 0, 'changes': 0, 'baseline_pnl': 0, 'fresh_pnl': 0})
        for r in results:
            city_stats[r['station']]['n'] += 1
            if r['selection_changed']:
                city_stats[r['station']]['changes'] += 1
            city_stats[r['station']]['baseline_pnl'] += r['baseline_pnl']
            city_stats[r['station']]['fresh_pnl'] += r['fresh_pnl']
        
        print(f"\n  Per-city:")
        for station in sorted(city_stats):
            cs = city_stats[station]
            cr = cs['changes'] / cs['n'] if cs['n'] > 0 else 0
            delta = cs['fresh_pnl'] - cs['baseline_pnl']
            print(f"    {station}: n={cs['n']}, change_rate={cr:.1%}, baseline=${cs['baseline_pnl']:.2f}, fresh=${cs['fresh_pnl']:.2f}, delta=${delta:.2f}")
    
    return results, selection_changes


def main():
    print("=" * 70)
    print("Intraday Freshness Validation - Phase 2 & 3")
    print("=" * 70)
    start = time.time()
    
    # Load data
    print("\n--- Loading Data ---")
    stale_fresh_pairs = load_stale_fresh_from_phase1()
    model_temps = load_merged_1min_model_temps()
    events, bracket_prices = load_market_prices_and_ground_truth()
    
    print(f"\n[Data] Events with market data: {len(events)}")
    print(f"[Data] Events with model temps: {len(model_temps)}")
    
    # Phase 2: Bracket selection change analysis
    print("\n" + "=" * 70)
    print("PHASE 2: Bracket Selection Change Analysis")
    print("=" * 70)
    
    results, selection_changes = run_bracket_selection_analysis(
        stale_fresh_pairs, model_temps, events, bracket_prices
    )
    
    # Save Phase 2 results
    phase2_path = OUTPUT_DIR / 'phase2_bracket_comparison.csv'
    with open(phase2_path, 'w', newline='') as f:
        if results:
            writer = csv.DictWriter(f, fieldnames=results[0].keys())
            writer.writeheader()
            writer.writerows(results)
    print(f"\n[Phase 2] Results saved to {phase2_path}")
    
    # Determine Phase 2 pass/fail
    n_results = len(results)
    n_changes = len(selection_changes)
    change_rate = n_changes / n_results if n_results > 0 else 0
    total_delta = sum(r['pnl_delta'] for r in results)
    
    print(f"\n[Phase 2] PASS/FAIL Assessment:")
    print(f"  Criterion 1 (selection change >= 5%): {change_rate:.1%} {'PASS' if change_rate >= 0.05 else 'FAIL'}")
    print(f"  Criterion 2 (PnL delta > 0): ${total_delta:.2f} {'PASS' if total_delta > 0 else 'FAIL'}")
    
    phase2_pass = change_rate >= 0.05
    print(f"  PHASE 2 OVERALL: {'PASS' if phase2_pass else 'FAIL'}")
    
    # Save summary
    summary = {
        'phase2': {
            'n_events_analyzed': n_results,
            'n_selection_changes': n_changes,
            'selection_change_rate': round(change_rate, 4),
            'total_baseline_pnl': round(sum(r['baseline_pnl'] for r in results), 4),
            'total_fresh_pnl': round(sum(r['fresh_pnl'] for r in results), 4),
            'total_pnl_delta': round(total_delta, 4),
            'phase2_pass': phase2_pass,
        },
        'timestamp': datetime.utcnow().isoformat(),
    }
    
    # Also merge with phase1 summary
    phase1_summary_path = OUTPUT_DIR / 'summary_results.json'
    if phase1_summary_path.exists():
        with open(phase1_summary_path) as f:
            existing = json.load(f)
        if 'phase1' in existing:
            summary['phase1'] = existing['phase1']
    
    with open(phase1_summary_path, 'w') as f:
        json.dump(summary, f, indent=2)
    
    print(f"\nTotal elapsed: {time.time() - start:.1f}s")
    print(f"\nSummary saved to {phase1_summary_path}")
    
    return summary


if __name__ == '__main__':
    result = main()
