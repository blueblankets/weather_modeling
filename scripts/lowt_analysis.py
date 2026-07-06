"""
lowt_analysis.py
================
Analyze LOWT (low-temperature) Kalshi weather data and test whether
the ensemble discrepancy signal works for low-temp contracts.

LOWT cities: Los Angeles (KXLOWTLAX), Chicago (KXLOWTCHI), San Francisco (KXLOWTSFO)

Key differences from KXHIGH* series:
- Contracts pay YES when daily LOW temperature falls below a threshold
- Opposite direction: cold side = greater-than brackets (temp below threshold)
- Need daily min temp forecast, not max temp forecast
- mu_k estimation: Rank 1 bracket = coldest most likely bracket
"""
import sys, json, csv, math
from pathlib import Path
from datetime import datetime, timezone
from collections import defaultdict

ROOT = Path(__file__).resolve().parent.parent

RAW = ROOT / "data" / "raw"
OUT = ROOT / "data" / "processed" / "lowt_analysis"
OUT.mkdir(parents=True, exist_ok=True)

# Station coordinates for Open-Meteo min temp fetch
STATION_COORDS = {
    'KLAX': (33.94, -118.41),
    'KORD': (41.98, -87.90),
    'KSFO': (37.62, -122.38),
}

SERIES_TO_STATION = {
    'KXLOWTLAX': 'KLAX',
    'KXLOWTCHI': 'KORD',
    'KXLOWTSFO': 'KSFO',
}

# Load ridge coefficients (trained on daily MAX temp — may not apply to min temp)
RIDGE_COEF_PATH = ROOT / "strategies" / "weather_modeling" / "ridge_coefficients_4model.json"


def load_ridge_coefficients():
    with open(RIDGE_COEF_PATH) as f:
        return json.load(f)


def load_lowt_csv(fname):
    """Load a unified LOWT CSV into a list of dicts."""
    path = RAW / fname
    rows = []
    with open(path, newline='') as f:
        reader = csv.DictReader(f)
        for row in reader:
            rows.append(row)
    return rows


def parse_bracket_price(val):
    """Parse a price string to float, or None."""
    if val is None or val.strip() == '':
        return None
    try:
        return float(val)
    except (ValueError, TypeError):
        return None


def compute_bracket_rankings(rows):
    """Group rows by (event_date, candle_ts_utc) and compute rankings.
    
    Returns dict: {(event_date, candle_ts): [ranked_bracket_dicts]}
    Each bracket dict has ticker, yes_bid, yes_ask, midpoint, rank, strike_type, etc.
    """
    # Group by snapshot (event_date + candle_ts_utc)
    snapshots = defaultdict(list)
    for row in rows:
        key = (row.get('event_date', ''), row.get('candle_ts_utc', ''))
        if not key[0] or not key[1]:
            continue
        snapshots[key].append(row)

    ranked_snapshots = {}
    for key, bracket_rows in snapshots.items():
        ranked = []
        for r in bracket_rows:
            yes_bid = parse_bracket_price(r.get('yes_bid'))
            yes_ask = parse_bracket_price(r.get('yes_ask'))
            if yes_bid is None or yes_ask is None:
                continue
            mid = (yes_bid + yes_ask) / 2
            ranked.append({
                'ticker': r.get('bracket_ticker', ''),
                'event_ticker': r.get('event_ticker', ''),
                'yes_bid': yes_bid,
                'yes_ask': yes_ask,
                'midpoint': mid,
                'strike_type': r.get('strike_type', ''),
                'floor_strike': r.get('floor_strike', ''),
                'cap_strike': r.get('cap_strike', ''),
                'volume': parse_bracket_price(r.get('volume_fp', '0')) or 0,
                'open_interest': parse_bracket_price(r.get('open_interest', '0')) or 0,
                'actual_temp': parse_bracket_price(r.get('actual_temp')),
                'result': r.get('result', ''),
            })
        # Sort by midpoint descending (high mid = most likely)
        ranked.sort(key=lambda x: x['midpoint'], reverse=True)
        for i, b in enumerate(ranked):
            b['rank'] = i + 1
        ranked_snapshots[key] = ranked

    return ranked_snapshots


def estimate_mu_k_lowt(ranked_brackets):
    """Estimate market-implied temperature from LOWT bracket prices.
    
    For LOWT contracts:
    - T prefix = LESS than threshold (colder side)
    - B prefix = BETWEEN range
    - Rank 1 (highest midpoint) = most likely bracket
    
    In LOWT, a T47 means "temperature < 47F". The bracket center is just below 47.
    A B50.5 means "50 <= temp < 51", center at 50.5.
    """
    if not ranked_brackets:
        return None

    r1 = ranked_brackets[0]
    ticker = r1.get('ticker', '')
    if not ticker:
        return None

    try:
        suffix = ticker.rsplit('-', 1)[-1]

        if suffix.startswith('B'):
            # Between bracket: B50.5 => center at 50.5
            val = float(suffix[1:])
            return val

        elif suffix.startswith('T'):
            # In LOWT: TXX means "less than XX" (cold side)
            # The market thinks temp is below this threshold
            # Estimate mu_k as just below the threshold
            val = float(suffix[1:])
            return val - 0.5

        return None
    except (ValueError, IndexError):
        return None


def analyze_lowt_city(fname, city_label):
    """Full analysis pipeline for one LOWT city."""
    print(f"\n{'='*60}")
    print(f"LOWT ANALYSIS: {city_label} ({fname})")
    print(f"{'='*60}")

    rows = load_lowt_csv(fname)
    print(f"  Raw rows: {len(rows)}")

    # Parse bracket rankings per snapshot
    snapshots = compute_bracket_rankings(rows)
    print(f"  Unique snapshot keys: {len(snapshots)}")

    # Analyze mu_k across snapshots
    mu_k_by_event = defaultdict(list)
    for key, ranked in snapshots.items():
        mu_k = estimate_mu_k_lowt(ranked)
        if mu_k is not None:
            event_ticker = ranked[0]['event_ticker']
            actual = ranked[0]['actual_temp']
            result = ranked[0]['result']
            mu_k_by_event[event_ticker].append({
                'mu_k': mu_k,
                'actual_temp': actual,
                'result': result,
                'key': key,
                'n_brackets': len(ranked),
            })

    print(f"  Events found: {len(mu_k_by_event)}")

    # Show some examples
    sample_events = list(mu_k_by_event.keys())[:5]
    print(f"\n  Sample events (up to 5):")
    for ev in sample_events:
        snaps = mu_k_by_event[ev]
        for s in snaps[:2]:  # show first 2 snapshots per event
            actual_str = f"{s['actual_temp']:.1f}F" if s['actual_temp'] else "?"
            print(f"    {ev}: mu_k={s['mu_k']:.1f}F actual={actual_str} "
                  f"result={s['result']} brackets={s['n_brackets']}")

    # Resolved events: compare mu_k at T-24h to actual
    resolved = []
    for ev, snaps in mu_k_by_event.items():
        actual = snaps[0]['actual_temp']
        result = snaps[0]['result']
        if actual is not None and result in ('yes', 'no'):
            # Use the earliest snapshot (closest to T-24h)
            earliest = sorted(snaps, key=lambda x: x['key'])
            if earliest:
                mu_k = earliest[0]['mu_k']
                resolved.append({
                    'event': ev,
                    'mu_k': mu_k,
                    'actual_temp': actual,
                    'result': result,
                    'error': actual - mu_k,
                    'abs_error': abs(actual - mu_k),
                })

    if resolved:
        errors = [r['abs_error'] for r in resolved]
        mu_errors = [r['error'] for r in resolved]
        print(f"\n  Market MAE (mu_k vs actual): {sum(errors)/len(errors):.2f}F")
        print(f"  Mean signed error: {sum(mu_errors)/len(mu_errors):.2f}F")
        print(f"  Sample size: {len(resolved)} events")

        # Show best/worst
        resolved.sort(key=lambda x: x['abs_error'])
        print(f"\n  Best 3 mu_k estimates:")
        for r in resolved[:3]:
            print(f"    {r['event']}: mu_k={r['mu_k']:.1f}F actual={r['actual_temp']:.1f}F "
                  f"err={r['error']:+.1f}F")
        resolved.sort(key=lambda x: -x['abs_error'])
        print(f"\n  Worst 3 mu_k estimates:")
        for r in resolved[:3]:
            print(f"    {r['event']}: mu_k={r['mu_k']:.1f}F actual={r['actual_temp']:.1f}F "
                  f"err={r['error']:+.1f}F")
    else:
        print(f"\n  No resolved events found")

    return {
        'city': city_label,
        'total_rows': len(rows),
        'snapshots': len(snapshots),
        'events': len(mu_k_by_event),
        'resolved': len(resolved) if resolved else 0,
    }


def test_ensemble_signal_offline(fname, city_label, series_ticker):
    """Offline test: simulate the ensemble discrepancy signal on LOWT data."""
    print(f"\n--- Offline Ensemble Test: {city_label} ---")

    rows = load_lowt_csv(fname)
    snapshots = compute_bracket_rankings(rows)

    # Select the most recent resolved event
    latest_event = None
    latest_ranked = None
    for key, ranked in sorted(snapshots.items(), reverse=True):
        if ranked[0]['actual_temp'] is not None and ranked[0]['result'] in ('yes', 'no'):
            latest_event = key
            latest_ranked = ranked
            break

    if not latest_ranked:
        print("  No resolved events found")
        return

    event_ticker = latest_ranked[0]['event_ticker']
    mu_k = estimate_mu_k_lowt(latest_ranked)
    actual = latest_ranked[0]['actual_temp']

    print(f"  Event: {event_ticker}")
    print(f"  Snapshots: {len(latest_ranked)} brackets")
    for b in latest_ranked:
        print(f"    R{b['rank']}: {b['ticker']} mid={b['midpoint']:.4f} "
              f"bid={b['yes_bid']:.4f} ask={b['yes_ask']:.4f}")
    print(f"  R1 mu_k: {mu_k:.1f}F" if mu_k else "  R1 mu_k: None")
    print(f"  Actual temp: {actual:.1f}F" if actual else "  Actual temp: None")


if __name__ == "__main__":
    print("=== LOWT Weather Data Analysis ===\n")

    results = []
    analyses = [
        ("KXLOWTLAX_prices.csv", "Los Angeles (LAX)"),
        ("KXLOWTCHI_prices.csv", "Chicago (CHI)"),
        ("KXLOWTSFO_prices.csv", "San Francisco (SFO)"),
    ]

    for fname, label in analyses:
        r = analyze_lowt_city(fname, label)
        results.append(r)

    # Summary
    print(f"\n{'='*60}")
    print("SUMMARY")
    print(f"{'='*60}")
    for r in results:
        print(f"  {r['city']:25s}: {r['events']:3d} events, {r['resolved']:4d} resolved")

    # Test ensemble discrepancy offline
    print(f"\n{'='*60}")
    print("OFFLINE ENSEMBLE SIGNAL TEST ON LOWT")
    print(f"{'='*60}")
    for fname, label in analyses:
        series_ticker = fname.replace("_prices.csv", "")
        test_ensemble_signal_offline(fname, label, series_ticker)

    # Save results
    out_path = OUT / "lowt_analysis_results.json"
    with open(out_path, 'w') as f:
        json.dump(results, f, indent=2)
    print(f"\nResults saved to {out_path}")
