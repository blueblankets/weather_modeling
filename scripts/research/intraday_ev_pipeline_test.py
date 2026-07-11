"""
intraday_ev_pipeline_test.py
=============================
Test whether the EV pipeline works at intraday resolution using
the merged 1-minute KXHIGH data.

Unlike the T-24h backtest that evaluates once per event, this
evaluates at every available time slice and trades whenever the
EV threshold is met. Multiple trades per event are allowed.

Strategy (from validated findings):
- City-specific model subsets (KLAX=HRRR proxy via ensemble_mean)
- Rolling ECDF from prior residuals (estimated via ensemble spread)
- Maker execution: midpoint (1-min data has bid/ask for spread calc)
- EV = P(hit) - current_yes_price, threshold >= $0.02

Focuses on KLAX first (largest dataset, strongest signal), then
extends to KNYC and KATL if time permits.
"""

import pandas as pd
import numpy as np
from scipy import stats
from pathlib import Path
from datetime import datetime
import json
import sys

ROOT = Path(__file__).resolve().parent.parent.parent
DATA = ROOT / "data" / "processed" / "merged_1min"
OUT = ROOT / "reports" / "research" / "intraday_ev_test"
OUT.mkdir(parents=True, exist_ok=True)

# Load per-city sigma from the validated Section C estimates
SIGMA_PATH = ROOT / "strategies" / "weather_modeling" / "section_c_sigma_estimates.json"
with open(SIGMA_PATH) as f:
    SIGMA_DATA = json.load(f)

# Map series -> nws_station for sigma lookup
SERIES_STATION = {
    "KXHIGHLAX": "KLAX", "KXHIGHNY": "KNYC", "KXHIGHATL": "KATL",
    "KXHIGHCHI": "KCHI", "KXHIGHSFO": "KSFO", "KXHIGHDEN": "KDEN",
    "KXHIGHSEA": "KSEA", "KXHIGHMIA": "KMIA", "KXHIGHBOS": "KBOS",
    "KXHIGHDCA": "KDCA", "KXHIGHPHL": "KPHL", "KXHIGHTHOU": "KHOU",
    "KXHIGHTPHX": "KPHX",
}

CITIES = ["KXHIGHLAX", "KXHIGHNY", "KXHIGHATL"]
EV_THRESHOLD = 0.02
MIN_TRADE_HOUR = 8
MAX_TRADE_HOUR = 23

def estimate_mu_k_from_brackets(group):
    """Estimate market-implied temperature (mu_k) from bracket prices.
    Uses R1 (highest midpoint) = mu_k, same as paper_tail_seller."""
    if group.empty:
        return None
    r1 = group.loc[group['midpoint'].idxmax()]
    return r1.get('floor_strike', None)

def p_hit_normal(mu, sigma, floor_strike, cap_strike):
    if sigma <= 0:
        return 0.0
    if cap_strike is None or pd.isna(cap_strike):
        return 1.0 - stats.norm.cdf(floor_strike, mu, sigma)
    return stats.norm.cdf(cap_strike, mu, sigma) - stats.norm.cdf(floor_strike, mu, sigma)
    # For greater-than brackets, cap_strike is the threshold
    if cap_strike is None or pd.isna(cap_strike):
        return 1.0 - stats.norm.cdf(floor_strike, mu, sigma)
    # For between brackets
    return stats.norm.cdf(cap_strike, mu, sigma) - stats.norm.cdf(floor_strike, mu, sigma)

def run_city(city_series, city_name):
    print(f"\n{'='*60}")
    print(f"  {city_name} ({city_series})")
    print(f"{'='*60}")
    
    path = DATA / f"{city_series}_merged.csv"
    if not path.exists():
        print(f"  File not found: {path}")
        return None
    
    print(f"  Loading data...")
    df = pd.read_csv(path)
    print(f"  {len(df):,} rows, {len(df.columns)} cols")
    
    # Parse timestamps
    df['candle_ts'] = pd.to_datetime(df['candle_ts_utc'])
    df['hour'] = df['candle_ts'].dt.hour
    df['date'] = df['candle_ts'].dt.date
    
    # Filter to tradeable hours
    df_day = df[(df['hour'] >= MIN_TRADE_HOUR) & (df['hour'] < MAX_TRADE_HOUR)].copy()
    print(f"  After hour filter: {len(df_day):,} rows")
    
    # Only consider brackets with valid prices and weather data
    valid = (
        df_day['ensemble_mean_f'].notna() 
        & df_day['ensemble_spread_f'].notna()
        & (df_day['yes_bid_close'] > 0)
        & (df_day['yes_ask_close'] > 0)
        & (df_day['yes_ask_close'] > df_day['yes_bid_close'])
    )
    df_valid = df_day[valid].copy()
    print(f"  With valid prices + weather: {len(df_valid):,} rows")
    
    if len(df_valid) == 0:
        print("  No valid rows. Skipping.")
        return None
    
    # Estimate mu_k per event-time from bracket structure
    station = SERIES_STATION.get(city_series)
    city_sigma = SIGMA_DATA.get(station, {})
    sigma_f = city_sigma.get('sigma_2026_f') or city_sigma.get('sigma_all_f')
    if sigma_f is None or sigma_f <= 0:
        print(f"  No sigma data for {station}. Skipping.")
        return None
    print(f"  Using sigma={sigma_f:.3f}F for {station}")
    
    # Group by event_ticker + candle_ts to estimate mu_k per snapshot
    print("  Estimating mu_k per event-time snapshot...")
    df_valid['snapshot_key'] = df_valid['event_ticker'] + '_' + df_valid['candle_ts'].astype(str)
    
    # For each bracket, compute P(hit) using ensemble mu + fixed sigma
    df_valid['p_hit_ensemble'] = df_valid.apply(
        lambda r: p_hit_normal(
            r['ensemble_mean_f'], sigma_f,
            r['floor_strike'], r['cap_strike']
        ),
        axis=1
    )
    
    # Compute bracket-level EV = P(hit) * $1 - midpoint
    df_valid['ev'] = df_valid['p_hit_ensemble'] * 1.0 - df_valid['midpoint']
    
    # Trade signal: |EV| > threshold
    df_valid['signal'] = 0
    df_valid.loc[df_valid['ev'] > EV_THRESHOLD, 'signal'] = 1   # buy YES
    df_valid.loc[df_valid['ev'] < -EV_THRESHOLD, 'signal'] = -1  # sell YES
    
    signalled = df_valid[df_valid['signal'] != 0].copy()
    print(f"  Signals: {len(signalled):,} ({len(signalled)/len(df_valid)*100:.1f}%)")
    print(f"    Buy YES:  {(signalled['signal'] == 1).sum()}")
    print(f"    Sell YES: {(signalled['signal'] == -1).sum()}")
    
    if len(signalled) == 0:
        print("  No signals. Skipping.")
        return None
    
    # Settlement simulation
    signalled['settlement'] = signalled['result'].map({'yes': 1.0, 'no': 0.0})
    has_settlement = signalled['settlement'].notna()
    print(f"  Trades with settlement data: {has_settlement.sum()}")
    
    if has_settlement.sum() == 0:
        print("  No settlement data. Skipping.")
        return None
    
    tradeable = signalled[has_settlement].copy()
    
    # Maker execution: enter at midpoint
    tradeable['entry_price'] = tradeable['midpoint']
    tradeable['pnl'] = np.where(
        tradeable['signal'] == 1,
        tradeable['settlement'] - tradeable['entry_price'],
        tradeable['entry_price'] - tradeable['settlement']
    )
    
    # Maker rebate: earn 0.25¢ per contract
    maker_rebate = 0.0025
    tradeable['net_pnl'] = tradeable['pnl'] + maker_rebate
    
    # Per-event aggregation: take first signal per event
    tradeable['event_key'] = tradeable['event_ticker']
    first_trades = tradeable.sort_values('candle_ts').groupby('event_key').first().reset_index()
    
    total_pnl = first_trades['net_pnl'].sum()
    n_trades = len(first_trades)
    avg_pnl = total_pnl / n_trades if n_trades > 0 else 0
    wins = (first_trades['net_pnl'] > 0).sum()
    win_rate = wins / n_trades * 100 if n_trades > 0 else 0
    
    print(f"\n  RESULTS:")
    print(f"    Total PnL:    ${total_pnl:+.2f}")
    print(f"    N trades:     {n_trades}")
    print(f"    Avg/trade:    ${avg_pnl:+.4f}")
    print(f"    Win rate:     {win_rate:.1f}%")
    print(f"    Buy trades:   {(first_trades['signal'] == 1).sum()}")
    print(f"    Sell trades:  {(first_trades['signal'] == -1).sum()}")
    
    # Permutation test: shuffle signal signs
    n_perm = 1000
    rng = np.random.RandomState(42)
    actual_total = total_pnl
    null_pnls = []
    for _ in range(n_perm):
        shuffled = rng.choice([-1, 1], size=len(first_trades)) * first_trades['net_pnl'].abs().values
        null_pnls.append(shuffled.sum())
    null_pnls = np.array(null_pnls)
    p_value = np.mean(null_pnls >= actual_total)
    print(f"    Permutation p: {p_value:.4f}")
    
    # Save results
    results = {
        'city': city_name,
        'series': city_series,
        'total_pnl': round(total_pnl, 2),
        'n_trades': n_trades,
        'avg_pnl': round(avg_pnl, 4),
        'win_rate': round(win_rate, 1),
        'n_buys': int((first_trades['signal'] == 1).sum()),
        'n_sells': int((first_trades['signal'] == -1).sum()),
        'permutation_p': round(p_value, 4),
        'n_total_rows': len(df),
        'n_valid_rows': len(df_valid),
        'n_signals': len(signalled),
        'signal_rate_pct': round(len(signalled) / len(df_valid) * 100, 1),
        'hour_range': f"{MIN_TRADE_HOUR}-{MAX_TRADE_HOUR}",
    }
    
    # Save trade log
    first_trades.to_csv(OUT / f"{city_series}_intraday_trades.csv", index=False)
    
    return results

if __name__ == "__main__":
    print("Intraday EV Pipeline Test")
    print(f"EV threshold: ${EV_THRESHOLD}")
    print(f"Trade hours: {MIN_TRADE_HOUR}:00 - {MAX_TRADE_HOUR}:00 UTC")
    print(f"{'='*60}")
    
    all_results = []
    for series, name in [("KXHIGHLAX", "Los Angeles"), ("KXHIGHNY", "New York"), ("KXHIGHATL", "Atlanta")]:
        r = run_city(series, name)
        if r:
            all_results.append(r)
    
    if all_results:
        print(f"\n{'='*60}")
        print("  SUMMARY")
        print(f"{'='*60}")
        total_pnl = sum(r['total_pnl'] for r in all_results)
        total_trades = sum(r['n_trades'] for r in all_results)
        print(f"  Combined PnL: ${total_pnl:+.2f} across {total_trades} trades")
        for r in all_results:
            sig = "p<0.05" if r['permutation_p'] < 0.05 else f"p={r['permutation_p']:.3f}"
            print(f"  {r['city']:15s}: ${r['total_pnl']:>+7.2f}  {r['n_trades']:4d} trades  {r['win_rate']:5.1f}% WR  {sig}")
        
        # Save summary
        with open(OUT / "summary.json", "w") as f:
            json.dump({
                'results': all_results,
                'combined_pnl': round(total_pnl, 2),
                'total_trades': total_trades,
                'ev_threshold': EV_THRESHOLD,
                'trade_hours': f"{MIN_TRADE_HOUR}-{MAX_TRADE_HOUR}",
            }, f, indent=2)
        print(f"\n  Results saved to {OUT}")
