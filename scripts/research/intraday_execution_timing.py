"""
intraday_execution_timing.py — v2
===================================
Test intraday execution timing for tail selling using 1-minute data.

Questions answered:
1. Hourly-gated tail selling: does restricting to best-spread hours improve Sharpe?
2. Volume-weighted entry: filter minutes with above-median volume?
3. Hourly rank-3 bracket dynamics: does rank-3 mispricing vary by hour?
4. Weekend effect: does tail edge hold on weekends?

This version:
- Uses the correct maker fee: 0.25 * 0.07 * price * (1 - price)
- Computes per-city results and aggregates cross-sectionally
- Per-hour analysis only for hours with sufficient sample size
- Includes rank-3 specific analysis
"""

import pandas as pd
import numpy as np
from pathlib import Path
from scipy import stats
import json, os, time, gc, warnings
warnings.filterwarnings('ignore')

ROOT = Path(r"E:\Projects\kalshi_weather_agent_loops")
DATA_DIR = ROOT / "data" / "processed" / "merged_1min"
OUT_DIR = ROOT / "reports" / "research" / "intraday_timing_execution"
OUT_DIR.mkdir(parents=True, exist_ok=True)

SERIES_MAP = {
    'KXHIGHLAX': 'Los Angeles',
    'KXHIGHMIA': 'Miami',
    'KXHIGHTLV': 'Las Vegas',
    'KXHIGHDEN': 'Denver',
    'KXHIGHCHI': 'Chicago',
    'KXHIGHTSFO': 'San Francisco',
    'KXHIGHNY': 'NYC',
    'KXHIGHTBOS': 'Boston',
}

ENTRY_WINDOWS = {
    'best_spread': {
        'label': 'Best spread hours (3-5, 8-9, 13-14 UTC)',
        'hours': [3, 4, 5, 8, 9, 13, 14],
    },
    'moderate_spread': {
        'label': 'Moderate spread hours (0-2, 6-7, 10-11, 15-17 UTC)',
        'hours': [0, 1, 2, 6, 7, 10, 11, 15, 16, 17],
    },
    'worst_spread': {
        'label': 'Worst spread hours (18-23 UTC)',
        'hours': [18, 19, 20, 21, 22, 23],
    },
    'any': {
        'label': 'Any hour (baseline)',
        'hours': list(range(24)),
    },
    'morning_us': {
        'label': 'US morning (13-16 UTC = 8-11am ET)',
        'hours': [13, 14, 15, 16],
    },
    'overnight': {
        'label': 'Overnight (3-9 UTC = 10pm-4am ET)',
        'hours': [3, 4, 5, 6, 7, 8, 9],
    },
}


def log(msg):
    print(f"[{time.strftime('%H:%M:%S')}] {msg}", flush=True)


def maker_fee(price):
    return 0.25 * 0.07 * price * (1 - price)


def sell_tail_pnl(received_bid, won):
    """PnL for selling a tail bracket at bid (maker)."""
    fee = maker_fee(received_bid)
    if won == 0:
        return received_bid - fee
    else:
        return -(1 - received_bid) - fee


def load_city_data(series_ticker, nrows=None):
    path = DATA_DIR / f"{series_ticker}_merged.csv"
    if not path.exists():
        return None
    log(f"  Loading {path.name}...")
    df = pd.read_csv(path, nrows=nrows, low_memory=False)
    df['datetime'] = pd.to_datetime(df['datetime'])
    df['hour'] = df['datetime'].dt.hour
    df['day_of_week'] = df['datetime'].dt.dayofweek
    df['is_weekend'] = df['datetime'].dt.dayofweek >= 5
    return df


def analyze_hourly_entry_timing(df, series_ticker, city_name):
    """Core analysis for one city."""
    results = {}
    
    valid = df[df['yes_bid_open'] > 0].copy()
    if len(valid) == 0:
        return results
    
    valid['bid_ask_spread'] = valid['yes_ask_open'] - valid['yes_bid_open']
    
    # ----------------------------------------------------------------
    # 1. Hourly-gated tail selling: entry windows
    # ----------------------------------------------------------------
    # For each bracket/event, take the FIRST observation within the 
    # candidate hour window, then rank all brackets by midpoint.
    for window_key, window_def in ENTRY_WINDOWS.items():
        window_hours = window_def['hours']
        bracket_entry = valid[valid['hour'].isin(window_hours)].copy()
        if len(bracket_entry) == 0:
            continue
        
        bracket_entry = bracket_entry.sort_values('datetime')
        first_entry = bracket_entry.groupby(
            ['event_date', 'bracket_ticker'], as_index=False
        ).first()
        
        if len(first_entry) < 6:
            continue
        
        # Rank brackets within each event
        first_entry = first_entry.sort_values('midpoint', ascending=False)
        first_entry['rank'] = first_entry.groupby('event_date').cumcount() + 1
        
        # Sell tail brackets (R3+)
        tail = first_entry[first_entry['rank'] >= 3].copy()
        if len(tail) == 0:
            continue
        
        tail['won'] = tail.apply(lambda r: 1 if r['result'] == 'yes' else 0, axis=1)
        tail['pnl'] = tail.apply(
            lambda r: sell_tail_pnl(r['yes_bid_open'], r['won']), axis=1
        )
        
        n = len(tail)
        total_pnl = tail['pnl'].sum()
        avg_pnl = tail['pnl'].mean()
        std_pnl = tail['pnl'].std()
        sharpe = avg_pnl / std_pnl * np.sqrt(365) if std_pnl > 0 else 0
        t_stat, p_val = stats.ttest_1samp(tail['pnl'], 0)
        win_rate = (tail['pnl'] > 0).mean()
        mean_spread = tail['bid_ask_spread'].mean()
        
        # Decompose PnL by bracket
        r3 = tail[tail['rank'] == 3]
        r4plus = tail[tail['rank'] >= 4]
        
        results[window_key] = {
            'label': window_def['label'],
            'n_trades': n,
            'n_events': int(tail['event_date'].nunique()),
            'n_brackets': int(tail['bracket_ticker'].nunique()),
            'n_r3': int(len(r3)),
            'n_r4plus': int(len(r4plus)),
            'total_pnl_cents': round(total_pnl * 100, 2),
            'avg_pnl_cents': round(avg_pnl * 100, 4),
            'sharpe': round(sharpe, 3),
            'p_value': round(p_val, 4),
            'win_rate': round(win_rate, 4),
            'r3_pnl_cents': round(r3['pnl'].sum() * 100, 2) if len(r3) > 0 else 0,
            'r4plus_pnl_cents': round(r4plus['pnl'].sum() * 100, 2) if len(r4plus) > 0 else 0,
            'mean_entry_spread': round(float(mean_spread), 4),
        }
    
    # ----------------------------------------------------------------
    # 2. Per-hour tail selling (first observation at that hour)
    # ----------------------------------------------------------------
    hourly_results = {}
    for hour in range(24):
        hour_data = valid[valid['hour'] == hour].copy()
        if len(hour_data) < 10:
            continue
        
        first_at_hour = hour_data.sort_values('datetime').groupby(
            ['event_date', 'bracket_ticker'], as_index=False
        ).first()
        
        if len(first_at_hour) < 6:
            continue
        
        first_at_hour = first_at_hour.sort_values('midpoint', ascending=False)
        first_at_hour['rank'] = first_at_hour.groupby('event_date').cumcount() + 1
        
        tail = first_at_hour[first_at_hour['rank'] >= 3].copy()
        if len(tail) < 3:
            continue
        
        tail['won'] = tail.apply(lambda r: 1 if r['result'] == 'yes' else 0, axis=1)
        tail['pnl'] = tail.apply(lambda r: sell_tail_pnl(r['yes_bid_open'], r['won']), axis=1)
        
        n = len(tail)
        total_pnl = tail['pnl'].sum()
        avg_pnl = tail['pnl'].mean()
        std_pnl = tail['pnl'].std()
        sharpe = avg_pnl / std_pnl * np.sqrt(365) if std_pnl > 0 else 0
        t_stat, p_val = stats.ttest_1samp(tail['pnl'], 0)
        win_rate = (tail['pnl'] > 0).mean()
        mean_spread = tail['bid_ask_spread'].mean()
        
        # Rank-3 specific
        rank3 = tail[tail['rank'] == 3]
        r3_info = {}
        if len(rank3) > 0:
            r3_avg = rank3['pnl'].mean()
            r3_std = rank3['pnl'].std()
            r3_info = {
                'n': int(len(rank3)),
                'pnl_cents': round(rank3['pnl'].sum() * 100, 2),
                'avg_pnl_cents': round(r3_avg * 100, 4),
                'sharpe': round(r3_avg / r3_std * np.sqrt(365), 3) if r3_std > 0 else 0,
                'win_rate': round((rank3['pnl'] > 0).mean(), 4),
                'mean_spread': round(rank3['bid_ask_spread'].mean(), 4),
            }
        
        hourly_results[str(hour)] = {
            'n_trades': n,
            'n_events': int(tail['event_date'].nunique()),
            'total_pnl_cents': round(total_pnl * 100, 2),
            'avg_pnl_cents': round(avg_pnl * 100, 4),
            'sharpe': round(sharpe, 3),
            'p_value': round(p_val, 4),
            'win_rate': round(win_rate, 4),
            'mean_entry_spread': round(float(mean_spread), 4),
            'rank3': r3_info,
        }
    
    results['per_hour'] = hourly_results
    
    # ----------------------------------------------------------------
    # 3. Volume-weighted entry
    # ----------------------------------------------------------------
    # Most minutes have zero volume; split on "any volume" vs "no volume"
    # For deeper analysis, split on median of non-zero volume
    nonzero_vol = valid[valid['trade_volume'] > 0]
    nonzero_med = nonzero_vol['trade_volume'].median() if len(nonzero_vol) > 0 else 0
    
    vol_high = valid[valid['trade_volume'] > 0].copy()
    vol_low = valid[valid['trade_volume'] == 0].copy()
    
    # Also try: above-median-of-nonzero volume for better discrimination
    if nonzero_med > 0:
        vol_very_high = valid[valid['trade_volume'] > nonzero_med].copy()
    
    for vol_label, vol_subset in [
        ('volume_weighted', vol_high), 
        ('low_volume', vol_low)
    ]:
        if len(vol_subset) < 10:
            continue
        first_vol = vol_subset.sort_values('datetime').groupby(
            ['event_date', 'bracket_ticker'], as_index=False
        ).first()
        
        if len(first_vol) < 6:
            continue
        
        first_vol = first_vol.sort_values('midpoint', ascending=False)
        first_vol['rank'] = first_vol.groupby('event_date').cumcount() + 1
        tail_v = first_vol[first_vol['rank'] >= 3].copy()
        
        if len(tail_v) == 0:
            continue
        
        tail_v['won'] = tail_v.apply(lambda r: 1 if r['result'] == 'yes' else 0, axis=1)
        tail_v['pnl'] = tail_v.apply(lambda r: sell_tail_pnl(r['yes_bid_open'], r['won']), axis=1)
        
        n = len(tail_v)
        total = tail_v['pnl'].sum()
        avg = tail_v['pnl'].mean()
        std = tail_v['pnl'].std()
        sharpe = avg / std * np.sqrt(365) if std > 0 else 0
        t, p = stats.ttest_1samp(tail_v['pnl'], 0)
        wr = (tail_v['pnl'] > 0).mean()
        
        city_median_vol = valid['trade_volume'].median()
        results[vol_label] = {
            'label': f'Above-median volume entry' if vol_label == 'volume_weighted' else 'Below-median volume entry',
            'city_median_volume': int(city_median_vol),
            'n_trades': n,
            'n_events': int(tail_v['event_date'].nunique()),
            'total_pnl_cents': round(total * 100, 2),
            'avg_pnl_cents': round(avg * 100, 4),
            'sharpe': round(sharpe, 3),
            'p_value': round(p, 4),
            'win_rate': round(wr, 4),
        }
    
    # ----------------------------------------------------------------
    # 4. Weekend effect
    # ----------------------------------------------------------------
    results['weekday_vs_weekend'] = {}
    for period_label, period_df in [('weekday', valid[~valid['is_weekend']]), ('weekend', valid[valid['is_weekend']])]:
        if len(period_df) < 10:
            continue
        
        first_p = period_df.sort_values('datetime').groupby(
            ['event_date', 'bracket_ticker'], as_index=False
        ).first()
        
        if len(first_p) < 6:
            continue
        
        first_p = first_p.sort_values('midpoint', ascending=False)
        first_p['rank'] = first_p.groupby('event_date').cumcount() + 1
        tail_p = first_p[first_p['rank'] >= 3].copy()
        if len(tail_p) < 3:
            continue
        
        tail_p['won'] = tail_p.apply(lambda r: 1 if r['result'] == 'yes' else 0, axis=1)
        tail_p['pnl'] = tail_p.apply(lambda r: sell_tail_pnl(r['yes_bid_open'], r['won']), axis=1)
        
        n = len(tail_p)
        total = tail_p['pnl'].sum()
        avg = tail_p['pnl'].mean()
        std = tail_p['pnl'].std()
        sharpe = avg / std * np.sqrt(365) if std > 0 else 0
        t, p = stats.ttest_1samp(tail_p['pnl'], 0)
        wr = (tail_p['pnl'] > 0).mean()
        
        results['weekday_vs_weekend'][period_label] = {
            'n_trades': n,
            'n_events': int(tail_p['event_date'].nunique()),
            'total_pnl_cents': round(total * 100, 2),
            'avg_pnl_cents': round(avg * 100, 4),
            'sharpe': round(sharpe, 3),
            'p_value': round(p, 4),
            'win_rate': round(wr, 4),
            'mean_spread': round(float(tail_p['bid_ask_spread'].mean()), 4),
        }
    
    return results


def aggregate_across_cities(all_city_results):
    """Aggregate results across cities."""
    
    # Entry windows
    windows_agg = {}
    for window_key in ENTRY_WINDOWS:
        agg_info = []
        for city_key, city_res in all_city_results.items():
            if window_key in city_res:
                w = city_res[window_key]
                agg_info.append({
                    'city': city_key,
                    'n_trades': w['n_trades'],
                    'pnl_cents': w['total_pnl_cents'],
                    'sharpe': w['sharpe'],
                    'win_rate': w['win_rate'],
                    'mean_spread': w['mean_entry_spread'],
                    'r3_pnl': w['r3_pnl_cents'],
                    'r4plus_pnl': w['r4plus_pnl_cents'],
                })
        
        if agg_info:
            df = pd.DataFrame(agg_info)
            windows_agg[window_key] = {
                'n_cities': len(df),
                'total_trades': int(df['n_trades'].sum()),
                'total_pnl_cents': round(df['pnl_cents'].sum(), 2),
                'mean_sharpe': round(float(df['sharpe'].mean()), 3),
                'median_sharpe': round(float(df['sharpe'].median()), 3),
                'mean_win_rate': round(float(df['win_rate'].mean()), 4),
                'mean_entry_spread': round(float(df['mean_spread'].mean()), 4),
                'total_r3_pnl_cents': round(df['r3_pnl'].sum(), 2),
                'total_r4plus_pnl_cents': round(df['r4plus_pnl'].sum(), 2),
            }
    
    # Per-hour
    hourly_agg = {}
    for hour in range(24):
        h_results = []
        for city_key, city_res in all_city_results.items():
            ph = city_res.get('per_hour', {})
            if str(hour) in ph:
                h_results.append(ph[str(hour)])
        
        if len(h_results) >= 3:
            total_pnl = sum(r['total_pnl_cents'] for r in h_results)
            total_trades = sum(r['n_trades'] for r in h_results)
            sharpes = [r['sharpe'] for r in h_results if r['sharpe'] is not None]
            wrs = [r['win_rate'] for r in h_results]
            spreads = [r['mean_entry_spread'] for r in h_results if r.get('mean_entry_spread')]
            
            hourly_agg[str(hour)] = {
                'n_cities': len(h_results),
                'n_trades': total_trades,
                'total_pnl_cents': round(total_pnl, 2),
                'mean_sharpe': round(float(np.mean(sharpes)), 3) if sharpes else None,
                'mean_win_rate': round(float(np.mean(wrs)), 4),
                'mean_entry_spread': round(float(np.mean(spreads)), 4) if spreads else None,
            }
    
    # Volume-weighted
    vol_agg = {}
    for vol_key in ['volume_weighted', 'low_volume']:
        agg_info = []
        for city_key, city_res in all_city_results.items():
            if vol_key in city_res:
                v = city_res[vol_key]
                agg_info.append(v)
        
        if agg_info:
            df = pd.DataFrame(agg_info)
            vol_agg[vol_key] = {
                'n_cities': len(df),
                'total_trades': int(df['n_trades'].sum()),
                'total_pnl_cents': round(df['total_pnl_cents'].sum(), 2),
                'mean_sharpe': round(float(df['sharpe'].mean()), 3),
                'median_sharpe': round(float(df['sharpe'].median()), 3),
                'mean_win_rate': round(float(df['win_rate'].mean()), 4),
            }
    
    # Weekend
    weekend_agg = {}
    for period_label in ['weekday', 'weekend']:
        period_info = []
        for city_key, city_res in all_city_results.items():
            w = city_res.get('weekday_vs_weekend', {})
            if period_label in w:
                period_info.append(w[period_label])
        
        if period_info:
            df = pd.DataFrame(period_info)
            weekend_agg[period_label] = {
                'n_cities': len(period_info),
                'total_trades': int(df['n_trades'].sum()),
                'total_pnl_cents': round(df['total_pnl_cents'].sum(), 2),
                'mean_sharpe': round(float(df['sharpe'].mean()), 3),
                'median_sharpe': round(float(df['sharpe'].median()), 3),
                'mean_win_rate': round(float(df['win_rate'].mean()), 4),
                'mean_spread': round(float(df['mean_spread'].mean()), 4),
            }
    
    return {
        'entry_windows': windows_agg,
        'hourly': hourly_agg,
        'volume_weighted': vol_agg,
        'weekend': weekend_agg,
    }


def print_findings(aggregate):
    """Print structured findings."""
    agg = aggregate
    
    print("\n" + "=" * 70)
    print("KEY FINDINGS: INTRADAY TAIL SELLING EXECUTION")
    print("=" * 70)
    print(f"Cities analyzed: {agg['n_cities']}")
    
    print("\n--- 1. Entry Window Comparison ---")
    print(f"{'Window':50s} {'PnL':>8s} {'Sharpe':>7s} {'WR':>5s} {'Spread':>7s} {'Trades':>7s}")
    print("-" * 84)
    for wk in ENTRY_WINDOWS:
        if wk in agg.get('entry_windows', {}):
            w = agg['entry_windows'][wk]
            print(f"{ENTRY_WINDOWS[wk]['label']:50s} ${w['total_pnl_cents']/100:+7.2f} {w['mean_sharpe']:+6.2f} {w['mean_win_rate']:.3f} {w['mean_entry_spread']:.4f} {w['total_trades']:7d}")
    
    # Best vs worst comparison
    ew = agg.get('entry_windows', {})
    if 'best_spread' in ew and 'worst_spread' in ew:
        best = ew['best_spread']
        worst = ew['worst_spread']
        pnl_ratio = best['total_pnl_cents'] / worst['total_pnl_cents'] if worst['total_pnl_cents'] != 0 else float('inf')
        print(f"\n  Best/Worst PnL ratio: {pnl_ratio:.2f}x")
        print(f"  Best spread is {(1 - best['mean_entry_spread']/worst['mean_entry_spread']) * 100:.1f}% tighter")
    
    # R3 vs R4+ decomposition
    if 'best_spread' in ew:
        b = ew['best_spread']
        total_tail = b['total_r3_pnl_cents'] + b['total_r4plus_pnl_cents']
        print(f"\n  R3 contribution: ${b['total_r3_pnl_cents']/100:+7.2f} ({b['total_r3_pnl_cents']/total_tail*100:.0f}%)")
        print(f"  R4+ contribution: ${b['total_r4plus_pnl_cents']/100:+7.2f} ({b['total_r4plus_pnl_cents']/total_tail*100:.0f}%)")
    
    print("\n--- 2. Best vs Worst Individual Hours ---")
    hourly_data = agg.get('hourly', {})
    if hourly_data:
        # Filter to hours with decent trade count
        valid_hours = [(int(h), v) for h, v in hourly_data.items() if v['n_trades'] >= 100]
        sorted_by_sharpe = sorted(valid_hours, key=lambda x: x[1]['mean_sharpe'], reverse=True)
        
        print(f"{'Hour UTC':>10s} {'PnL':>8s} {'Sharpe':>7s} {'WR':>5s} {'Spread':>7s} {'Trades':>7s}")
        print("-" * 44)
        for h, v in sorted_by_sharpe[:5]:
            print(f"  Hour {h:2d}     ${v['total_pnl_cents']/100:+7.2f} {v['mean_sharpe']:+6.2f} {v['mean_win_rate']:.3f} {v['mean_entry_spread']:.4f} {v['n_trades']:7d}")
        print("  ...")
        for h, v in sorted_by_sharpe[-5:]:
            print(f"  Hour {h:2d}     ${v['total_pnl_cents']/100:+7.2f} {v['mean_sharpe']:+6.2f} {v['mean_win_rate']:.3f} {v['mean_entry_spread']:.4f} {v['n_trades']:7d}")
    
    print("\n--- 3. Volume-Weighted Entry ---")
    for vk in ['volume_weighted', 'low_volume']:
        if vk in agg.get('volume_weighted', {}):
            v = agg['volume_weighted'][vk]
            label = 'Above-median volume' if vk == 'volume_weighted' else 'Below-median volume'
            print(f"  {label:25s}: ${v['total_pnl_cents']/100:+7.2f}  Sharpe={v['mean_sharpe']:+5.2f}  WR={v['mean_win_rate']:.3f}  trades={v['total_trades']}")
    
    print("\n--- 4. Weekend vs Weekday ---")
    for pk in ['weekday', 'weekend']:
        if pk in agg.get('weekend', {}):
            p = agg['weekend'][pk]
            print(f"  {pk:10s}: ${p['total_pnl_cents']/100:+7.2f}  Sharpe={p['mean_sharpe']:+5.2f}  WR={p['mean_win_rate']:.3f}  spread={p['mean_spread']:.4f}  trades={p['total_trades']}")


def main():
    log("=" * 60)
    log("INTRADAY EXECUTION TIMING ANALYSIS v2")
    log("=" * 60)
    
    all_city_results = {}
    total_rows = 0
    
    for series_ticker, city_name in sorted(SERIES_MAP.items()):
        log(f"\n--- {city_name} ({series_ticker}) ---")
        df = load_city_data(series_ticker)
        if df is None or len(df) == 0:
            log(f"  SKIP: no data")
            continue
        
        log(f"  Loaded {len(df):,} rows")
        total_rows += len(df)
        
        results = analyze_hourly_entry_timing(df, series_ticker, city_name)
        results['city'] = city_name
        results['series'] = series_ticker
        results['rows_analyzed'] = len(df)
        all_city_results[series_ticker] = results
        
        for wk in ['best_spread', 'any', 'worst_spread']:
            if wk in results:
                w = results[wk]
                log(f"  {wk:15s}: N={w['n_trades']:4d}  PnL=${w['total_pnl_cents']/100:+7.2f}  Sharpe={w['sharpe']:+5.2f}  WR={w['win_rate']:.2f}")
        
        del df; gc.collect()
    
    log(f"\n{'=' * 60}")
    log(f"AGGREGATING {len(all_city_results)} CITIES")
    log(f"{'=' * 60}")
    
    aggregate = aggregate_across_cities(all_city_results)
    aggregate['n_cities'] = len(all_city_results)
    aggregate['total_rows_analyzed'] = total_rows
    
    # Save
    agg_path = OUT_DIR / "aggregate_findings.json"
    with open(agg_path, 'w') as f:
        json.dump(aggregate, f, indent=2)
    log(f"Saved: {agg_path}")
    
    # Per-city summary (compact)
    per_city_path = OUT_DIR / "per_city_results.json"
    summary = {}
    for ck, cr in all_city_results.items():
        summary[ck] = {
            'city': cr.get('city', ''),
            'rows': cr.get('rows_analyzed', 0),
            'entry_windows': {k: v for k, v in cr.items() if k in ENTRY_WINDOWS},
            'volume_weighted': cr.get('volume_weighted'),
            'low_volume': cr.get('low_volume'),
            'weekday_vs_weekend': cr.get('weekday_vs_weekend'),
        }
    with open(per_city_path, 'w') as f:
        json.dump(summary, f, indent=2)
    log(f"Saved: {per_city_path}")
    
    print_findings(aggregate)
    log(f"\nDone.")


if __name__ == "__main__":
    main()
