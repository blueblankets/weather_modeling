"""
intraday_ensemble_dynamics.py
==============================
Analyze the merged 1-minute Kalshi + ensemble weather dataset for
high-frequency trading insights.

Questions addressed:
1. How does ensemble_spread (model disagreement) relate to bid-ask spread?
2. Do price jumps occur around GFS/ICON/GEM update times?
3. Can we model spread capture opportunities from 1-minute data?
4. How does tail overpricing vary intraday?
5. Volume-weighted analysis: best hours/minutes for trade entry?

Usage:
    .\\.venv\Scripts\python.exe scripts/research/intraday_ensemble_dynamics.py

Outputs:
    - reports/research/intraday_dynamics/aggregate_findings.json
    - reports/research/intraday_dynamics/*.csv (per-city summaries)
"""

import pandas as pd
import numpy as np
import json, os, time
from pathlib import Path
from datetime import time as dttime

ROOT = Path(r"E:\Projects\kalshi_weather_agent_loops")
DATA_DIR = ROOT / "data" / "processed" / "merged_1min"
OUT_DIR = ROOT / "reports" / "research" / "intraday_dynamics"
OUT_DIR.mkdir(parents=True, exist_ok=True)

SERIES_MAP = {
    'KXHIGHAUS': 'Austin', 'KXHIGHCHI': 'Chicago', 'KXHIGHDEN': 'Denver',
    'KXHIGHLAX': 'Los Angeles', 'KXHIGHMIA': 'Miami', 'KXHIGHNY': 'NYC',
    'KXHIGHPHIL': 'Philadelphia', 'KXHIGHTATL': 'Atlanta', 'KXHIGHTBOS': 'Boston',
    'KXHIGHTDAL': 'Dallas', 'KXHIGHTDC': 'DC', 'KXHIGHTHOU': 'Houston',
    'KXHIGHTLV': 'Las Vegas', 'KXHIGHTMIN': 'Minneapolis', 'KXHIGHTNOLA': 'NOLA',
    'KXHIGHTOKC': 'OKC', 'KXHIGHTPHX': 'Phoenix', 'KXHIGHTSEA': 'Seattle',
    'KXHIGHTSFO': 'SF',
}

# Model update hours (UTC) — approximate, actual varies
# GFS runs at 00/06/12/18, available ~3-4h later
# ICON runs at 00/06/12/18, available ~2-3h later
# GEM runs at 00/12, available ~3-4h later
MODEL_UPDATE_HOURS = {
    'gfs_seamless': [3, 9, 15, 21],    # UTC, approximate availability
    'icon_global': [2, 8, 14, 20],
    'gem_global': [3, 15],
}

def log(msg):
    print(f"[{time.strftime('%H:%M:%S')}] {msg}", flush=True)

def load_city_data(series_ticker, nrows=None):
    """Load a single merged city file with memory-efficient dtypes."""
    path = DATA_DIR / f"{series_ticker}_merged.csv"
    if not path.exists():
        return None
    df = pd.read_csv(path, nrows=nrows, low_memory=False)
    df['datetime'] = pd.to_datetime(df['datetime'])
    df['hour'] = df['datetime'].dt.hour
    df['minute'] = df['datetime'].dt.minute
    df['day_of_week'] = df['datetime'].dt.dayofweek
    df['is_weekend'] = df['datetime'].dt.dayofweek >= 5
    return df

def analyze_intraday_patterns(df, series_ticker, city_name):
    """Core analysis for one city's merged data."""
    results = {}
    
    # 1. Bid-ask spread vs ensemble_spread
    df['bid_ask_spread'] = df['yes_ask_open'] - df['yes_bid_open']
    df['rel_spread'] = df['bid_ask_spread'] / df['midpoint'].replace(0, np.nan)
    
    valid = df[df['yes_bid_open'] > 0].copy()  # Only rows with actual quotes
    
    # Spread vs ensemble spread correlation
    spread_corr = valid[['bid_ask_spread', 'ensemble_spread_f']].dropna().corr().iloc[0, 1]
    results['spread_vs_ensemble_spread_corr'] = round(float(spread_corr), 4)
    
    # Mean spread by hour
    hourly_spread = valid.groupby('hour')['bid_ask_spread'].agg(['mean', 'median', 'std'])
    results['hourly_spread'] = {
        str(int(h)): {
            'mean_bidask': round(r['mean'], 4),
            'median_bidask': round(r['median'], 4),
        }
        for h, r in hourly_spread.iterrows()
    }
    
    # 2. Volume patterns by hour
    hourly_vol = df.groupby('hour')['trade_volume'].agg(['sum', 'mean', 'median'])
    results['hourly_volume'] = {
        str(int(h)): {
            'total_volume': int(r['sum']),
            'mean_volume': round(r['mean'], 1),
            'median_volume': round(r['median'], 1),
        }
        for h, r in hourly_vol.iterrows()
    }
    
    # 3. Ensemble spread pattern by hour (model disagreement)
    hourly_ens_spread = df.groupby('hour')['ensemble_spread_f'].agg(['mean', 'median', 'std'])
    results['hourly_ensemble_spread'] = {
        str(int(h)): {
            'mean': round(r['mean'], 3),
            'median': round(r['median'], 3),
        }
        for h, r in hourly_ens_spread.iterrows()
    }
    
    # 4. Tail bracket analysis by hour
    tail_mask = df['strike_type'] == 'greater'
    df_tail = df[tail_mask].copy()
    
    if len(df_tail) > 0:
        # Tail bracket volume by hour
        tail_vol_hourly = df_tail.groupby('hour')['trade_volume'].sum()
        all_vol_hourly = df.groupby('hour')['trade_volume'].sum()
        tail_pct_hourly = (tail_vol_hourly / all_vol_hourly.replace(0, np.nan) * 100).dropna()
        results['tail_volume_pct_by_hour'] = {
            str(int(h)): round(float(pct), 2)
            for h, pct in tail_pct_hourly.items()
        }
        
        # Tail bid-ask spread
        tail_spread = df_tail[df_tail['yes_bid_open'] > 0]['bid_ask_spread'].dropna()
        results['tail_bidask_spread'] = {
            'mean': round(float(tail_spread.mean()), 4) if len(tail_spread) > 0 else None,
            'median': round(float(tail_spread.median()), 4) if len(tail_spread) > 0 else None,
            'p25': round(float(tail_spread.quantile(0.25)), 4) if len(tail_spread) > 0 else None,
            'p75': round(float(tail_spread.quantile(0.75)), 4) if len(tail_spread) > 0 else None,
        }
        
        # Compare tail vs between bracket spreads
        between_mask = df['strike_type'] == 'between'
        between_spread = df[between_mask & (df['yes_bid_open'] > 0)]['bid_ask_spread'].dropna()
        results['between_bidask_spread'] = {
            'mean': round(float(between_spread.mean()), 4) if len(between_spread) > 0 else None,
            'median': round(float(between_spread.median()), 4) if len(between_spread) > 0 else None,
        }
    
    # 5. Rank-3 bracket analysis (best signal from tail selling)
    # Need bracket ranking per event — do a subset
    df_events = df[df['yes_bid_open'] > 0].copy()
    # Rank brackets by midpoint price within each (city, event_date)
    df_events['bracket_rank'] = df_events.groupby('event_date')['midpoint'].rank(pct=True)
    df_events['bracket_rank_int'] = (df_events['bracket_rank'] * 5).round().clip(0, 5).astype(int)
    
    rank3 = df_events[df_events['bracket_rank_int'] == 3]
    if len(rank3) > 0:
        rank3_by_hour = rank3.groupby('hour').agg(
            n_trades=('trade_volume', 'count'),
            mean_bidask_spread=('bid_ask_spread', 'mean'),
            mean_volume=('trade_volume', 'mean'),
        ).reset_index()
        results['rank3_by_hour'] = {
            str(int(r['hour'])): {
                'n_observations': int(r['n_trades']),
                'mean_bidask_spread': round(float(r['mean_bidask_spread']), 4),
                'mean_volume': round(float(r['mean_volume']), 1),
            }
            for _, r in rank3_by_hour.iterrows()
        }
    
    # 6. Weekend vs weekday patterns
    if not df.empty:
        weekend = df[df['is_weekend']]
        weekday = df[~df['is_weekend']]
        results['weekend_vs_weekday'] = {
            'weekday': {
                'mean_bidask_spread': round(float(weekday['bid_ask_spread'].mean()), 4) if len(weekday) > 0 else None,
                'mean_volume': round(float(weekday['trade_volume'].mean()), 1) if len(weekday) > 0 else None,
                'n_rows': len(weekday),
            },
            'weekend': {
                'mean_bidask_spread': round(float(weekend['bid_ask_spread'].mean()), 4) if len(weekend) > 0 else None,
                'mean_volume': round(float(weekend['trade_volume'].mean()), 1) if len(weekend) > 0 else None,
                'n_rows': len(weekend),
            },
        }
    
    # 7. Half-hour window model update analysis
    # Check if spread widens during model update times (indicates information arrival)
    model_update_spreads = {}
    for hour in range(24):
        # Check if this hour and the next half-hour overlap with model updates
        update_overlap = False
        for model, hours in MODEL_UPDATE_HOURS.items():
            for uh in hours:
                if abs(hour - uh) <= 1:  # Within 1 hour of an update
                    update_overlap = True
                    break
        window = valid[valid['hour'] == hour]
        if len(window) > 0 and window['bid_ask_spread'].notna().sum() > 100:
            key = f'h{hour:02d}_update_window' if update_overlap else f'h{hour:02d}_normal'
            model_update_spreads[key] = {
                'hour': hour,
                'near_update': update_overlap,
                'mean_bidask': round(float(window['bid_ask_spread'].mean()), 4),
                'median_bidask': round(float(window['bid_ask_spread'].median()), 4),
                'n_obs': int(window['bid_ask_spread'].notna().sum()),
            }
    results['model_update_spread_impact'] = model_update_spreads
    
    return results


def main():
    log("=" * 60)
    log("INTRADAY ENSEMBLE DYNAMICS ANALYSIS")
    log("=" * 60)
    
    log(f"Loading data from {DATA_DIR}")
    all_results = {}
    total_rows = 0
    
    for series_ticker, city_name in sorted(SERIES_MAP.items()):
        log(f"\n--- {city_name} ({series_ticker}) ---")
        
        # Load subset for analysis (first 200K rows for fastest turnaround)
        # Full dataset is 500K-1M rows per city; 200K gives representative intraday patterns
        df = load_city_data(series_ticker, nrows=200_000)
        if df is None or len(df) == 0:
            log(f"  SKIP: no data")
            continue
        
        log(f"  Loaded {len(df):,} rows")
        total_rows += len(df)
        
        results = analyze_intraday_patterns(df, series_ticker, city_name)
        results['city'] = city_name
        results['series'] = series_ticker
        results['rows_analyzed'] = len(df)
        all_results[series_ticker] = results
        
        log(f"  Spread-ensemble corr: {results.get('spread_vs_ensemble_spread_corr', 'N/A')}")
    
    # Aggregate across cities
    log(f"\n{'=' * 60}")
    log(f"AGGREGATING RESULTS ACROSS {len(all_results)} CITIES")
    log(f"{'=' * 60}")
    
    # Cross-city mean bid-ask spread by hour
    hourly_means = {}
    for hour in range(24):
        spreads = []
        for city_res in all_results.values():
            hs = city_res.get('hourly_spread', {})
            if str(hour) in hs:
                spreads.append(hs[str(hour)]['mean_bidask'])
        if spreads:
            hourly_means[str(hour)] = {
                'mean': round(float(np.mean(spreads)), 4),
                'median': round(float(np.median(spreads)), 4),
                'n_cities': len(spreads),
            }
    
    aggregate = {
        'n_cities': len(all_results),
        'total_rows_analyzed': total_rows,
        'cross_city_hourly_bidask': hourly_means,
    }
    
    # Find best hours for trade entry (lowest spreads)
    sorted_hours = sorted(hourly_means.items(), key=lambda x: x[1]['mean'])
    aggregate['best_entry_hours_lowest_spread'] = [
        {'hour': int(h), 'mean_spread': v['mean'], 'n_cities': v['n_cities']}
        for h, v in sorted_hours[:6]
    ]
    aggregate['worst_entry_hours_highest_spread'] = [
        {'hour': int(h), 'mean_spread': v['mean'], 'n_cities': v['n_cities']}
        for h, v in sorted_hours[-6:]
    ]
    
    # Save
    out_path = OUT_DIR / "aggregate_findings.json"
    with open(out_path, 'w') as f:
        json.dump(aggregate, f, indent=2)
    log(f"Aggregate findings saved to {out_path}")
    
    per_city_path = OUT_DIR / "per_city_results.json"
    # Strip large hourly dicts for cleaner summary
    summary_results = {}
    for k, v in all_results.items():
        summary_results[k] = {k2: v2 for k2, v2 in v.items() if k2 not in ('hourly_spread', 'hourly_volume', 'hourly_ensemble_spread', 'model_update_spread_impact', 'tail_volume_pct_by_hour', 'rank3_by_hour')}
    with open(per_city_path, 'w') as f:
        json.dump(summary_results, f, indent=2)
    log(f"Per-city summary saved to {per_city_path}")
    log(f"\nAnalysis complete. {len(all_results)} cities analyzed, {total_rows:,} rows total.")
    
    # Print key findings
    log("\n=== KEY FINDINGS ===")
    log(f"Cities analyzed: {len(all_results)}")
    best = aggregate.get('best_entry_hours_lowest_spread', [])
    if best:
        log(f"Best entry hours (lowest spread): {[b['hour'] for b in best]}")
    worst = aggregate.get('worst_entry_hours_highest_spread', [])
    if worst:
        log(f"Worst entry hours (highest spread): {[w['hour'] for w in worst]}")
    
    # Spread vs ensemble spread
    corrs = [v.get('spread_vs_ensemble_spread_corr', None) for v in all_results.values() 
             if v.get('spread_vs_ensemble_spread_corr') is not None]
    if corrs:
        log(f"Spread-ensemble correlation: mean={np.mean(corrs):.4f}, range=[{min(corrs):.4f}, {max(corrs):.4f}]")


if __name__ == "__main__":
    main()
