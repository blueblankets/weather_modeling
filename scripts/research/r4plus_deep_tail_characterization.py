"""
r4plus_deep_tail_characterization.py
======================================
Deep characterization of R4+ (deepest tail) bracket overpricing.

Questions answered:
1. R4+ PnL dominance: do deep tails contribute the bulk of tail-selling edge?
2. Bracket depth: R4 vs R5 vs R6+ — is edge monotonic with rank?
3. Greater vs Less: which side is more overpriced?
4. City-level robustness: universal or concentrated in specific cities?
5. Time-to-expiry: does the edge strengthen as settlement approaches?
6. Bracket distance: does edge increase with distance from implied center?
7. Per-city rank decomposition: which ranks work in which cities?

Output:
  reports/research/r4plus_characterization/aggregate_findings.json
  reports/research/r4plus_characterization/per_city_results.json
"""
import pandas as pd
import numpy as np
from pathlib import Path
from scipy import stats
import json, os, time, gc, warnings
warnings.filterwarnings('ignore')

ROOT = Path(r"E:\Projects\kalshi_weather_agent_loops")
DATA_DIR = ROOT / "data" / "processed" / "merged_1min"
OUT_DIR = ROOT / "reports" / "research" / "r4plus_characterization"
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
    'KXHIGHTATL': 'Atlanta',
    'KXHIGHTHOU': 'Houston',
    'KXHIGHTDAL': 'Dallas',
    'KXHIGHTPHX': 'Phoenix',
    'KXHIGHTOKC': 'OKC',
    'KXHIGHTMIN': 'Minneapolis',
    'KXHIGHTSEA': 'Seattle',
    'KXHIGHTNOLA': 'NOLA',
    'KXHIGHTDC': 'DC',
    'KXHIGHPHIL': 'Philadelphia',
    'KXHIGHAUS': 'Austin',
}

SETTLEMENT_HOUR = 20  # UTC, Kalshi daily high temp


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
    return df


def analyze_r4plus(df, series_ticker, city_name):
    """Core R4+ analysis for one city."""
    results = {
        'city': city_name,
        'series': series_ticker,
        'rows_analyzed': len(df),
    }

    valid = df[df['yes_bid_open'] > 0].copy()
    if len(valid) == 0:
        return results

    # Take first observation per (event_date, bracket_ticker)
    first = valid.sort_values('datetime').groupby(
        ['event_date', 'bracket_ticker'], as_index=False
    ).first().copy()

    # Rank brackets within each event
    first = first.sort_values('midpoint', ascending=False)
    first['rank'] = first.groupby('event_date').cumcount() + 1
    first['won'] = first.apply(lambda r: 1 if r['result'] == 'yes' else 0, axis=1)

    # ----------------------------------------------------------------
    # 1. Per-rank PnL decomposition (all brackets)
    # ----------------------------------------------------------------
    per_rank = {}
    for rank_val in sorted(first['rank'].unique()):
        subset = first[first['rank'] == rank_val].copy()
        if len(subset) < 3:
            continue
        subset['pnl'] = subset.apply(
            lambda r: sell_tail_pnl(r['yes_bid_open'], r['won']), axis=1
        )
        n = len(subset)
        total = subset['pnl'].sum()
        avg = subset['pnl'].mean()
        std = subset['pnl'].std()
        sharpe = avg / std * np.sqrt(365) if std > 0 else 0
        t_stat, p_val = stats.ttest_1samp(subset['pnl'], 0)
        wr = (subset['pnl'] > 0).mean()
        per_rank[int(rank_val)] = {
            'n_trades': n,
            'total_pnl_cents': round(total * 100, 2),
            'avg_pnl_cents': round(avg * 100, 4),
            'sharpe': round(sharpe, 3),
            'p_value': round(p_val, 6),
            'win_rate': round(wr, 4),
        }
    results['per_rank'] = per_rank

    # ----------------------------------------------------------------
    # 2. Tail bracket decomposition (R3 vs R4 vs R5 vs R6+)
    # ----------------------------------------------------------------
    rank_groups = {
        'total_tail': lambda r: r['rank'] >= 3,
        'r3': lambda r: r['rank'] == 3,
        'r4': lambda r: r['rank'] == 4,
        'r5': lambda r: r['rank'] == 5,
        'r4plus': lambda r: r['rank'] >= 4,
        'r5plus': lambda r: r['rank'] >= 5,
        'r6plus': lambda r: r['rank'] >= 6,
    }
    for label, mask_fn in rank_groups.items():
        subset = first[mask_fn(first)].copy()
        if len(subset) < 3:
            continue
        subset['pnl'] = subset.apply(
            lambda r: sell_tail_pnl(r['yes_bid_open'], r['won']), axis=1
        )
        n = len(subset)
        total = subset['pnl'].sum()
        avg = subset['pnl'].mean()
        std = subset['pnl'].std()
        sharpe = avg / std * np.sqrt(365) if std > 0 else 0
        t_stat, p_val = stats.ttest_1samp(subset['pnl'], 0)
        wr = (subset['pnl'] > 0).mean()
        results[f'tail_{label}'] = {
            'n_trades': n,
            'total_pnl_cents': round(total * 100, 2),
            'avg_pnl_cents': round(avg * 100, 4),
            'sharpe': round(sharpe, 3),
            'p_value': round(p_val, 6),
            'win_rate': round(wr, 4),
        }

    # ----------------------------------------------------------------
    # 3. Greater vs Less side decomposition (R4+ only)
    # ----------------------------------------------------------------
    r4plus = first[first['rank'] >= 4].copy()
    if len(r4plus) >= 6:
        r4plus['pnl'] = r4plus.apply(
            lambda r: sell_tail_pnl(r['yes_bid_open'], r['won']), axis=1
        )
        r4plus['is_greater'] = r4plus['bracket_ticker'].str.contains('>', na=False)
        for side_label, side_mask in [('greater', True), ('less', False)]:
            side = r4plus[r4plus['is_greater'] == side_mask]
            if len(side) < 3:
                continue
            n = len(side)
            total = side['pnl'].sum()
            avg = side['pnl'].mean()
            std = side['pnl'].std()
            sharpe = avg / std * np.sqrt(365) if std > 0 else 0
            t_stat, p_val = stats.ttest_1samp(side['pnl'], 0)
            wr = (side['pnl'] > 0).mean()
            results[f'r4plus_{side_label}'] = {
                'n_trades': n,
                'total_pnl_cents': round(total * 100, 2),
                'avg_pnl_cents': round(avg * 100, 4),
                'sharpe': round(sharpe, 3),
                'p_value': round(p_val, 6),
                'win_rate': round(wr, 4),
            }

    # ----------------------------------------------------------------
    # 4. Time-to-expiry decomposition (R4+ only, by remaining hours)
    # ----------------------------------------------------------------
    # Compute remaining hours to settlement (20 UTC on event_date)
    r4plus_full = r4plus.copy() if len(r4plus) >= 6 else first[first['rank'] >= 4].copy()
    if len(r4plus_full) >= 15:
        r4plus_full['pnl'] = r4plus_full.apply(
            lambda r: sell_tail_pnl(r['yes_bid_open'], r['won']), axis=1
        )
        # Compute TTE: hours from this observation's datetime to settlement (20 UTC on event_date)
        r4plus_full['event_date_dt'] = pd.to_datetime(r4plus_full['event_date'])
        r4plus_full['settlement_dt'] = r4plus_full['event_date_dt'] + pd.Timedelta(hours=SETTLEMENT_HOUR)
        r4plus_full['tten_remaining'] = (r4plus_full['settlement_dt'] - r4plus_full['datetime']).dt.total_seconds() / 3600
        r4plus_full['tte_bucket'] = pd.cut(
            r4plus_full['tten_remaining'],
            bins=[0, 2, 6, 12, 24, 48, 96, float('inf')],
            labels=['0-2h', '2-6h', '6-12h', '12-24h', '24-48h', '48-96h', '96h+'],
        )
        tte_results = {}
        for bucket_name in ['0-2h', '2-6h', '6-12h', '12-24h', '24-48h', '48-96h', '96h+']:
            subset = r4plus_full[r4plus_full['tte_bucket'] == bucket_name]
            if len(subset) < 3:
                continue
            n = len(subset)
            total = subset['pnl'].sum()
            avg = subset['pnl'].mean()
            std = subset['pnl'].std()
            sharpe = avg / std * np.sqrt(365) if std > 0 else 0
            t_stat, p_val = stats.ttest_1samp(subset['pnl'], 0)
            wr = (subset['pnl'] > 0).mean()
            tte_results[bucket_name] = {
                'n_trades': n,
                'total_pnl_cents': round(total * 100, 2),
                'avg_pnl_cents': round(avg * 100, 4),
                'sharpe': round(sharpe, 3),
                'win_rate': round(wr, 4),
                'median_tte_hours': round(float(subset['tten_remaining'].median()), 1),
            }
        results['tte_r4plus'] = tte_results

    # ----------------------------------------------------------------
    # 5. Bracket distance from center analysis
    # ----------------------------------------------------------------
    # For each event, find the highest-midpoint price (center bracket).
    # Compute distance as the absolute difference between this bracket's
    # midpoint and the event's center midpoint, divided by center price.
    event_center = first.groupby('event_date')['midpoint'].max().reset_index()
    event_center.columns = ['event_date', 'center_midpoint']
    first_with_center = first.merge(event_center, on='event_date')
    first_with_center['center_distance'] = (
        first_with_center['center_midpoint'] - first_with_center['midpoint']
    ) / first_with_center['center_midpoint'].replace(0, np.nan)

    r4plus_dist = first_with_center[first_with_center['rank'] >= 4].copy()
    if len(r4plus_dist) >= 15:
        r4plus_dist['pnl'] = r4plus_dist.apply(
            lambda r: sell_tail_pnl(r['yes_bid_open'], 1 if r['result'] == 'yes' else 0), axis=1
        )
        # Bucket by center_distance deciles
        deciles = r4plus_dist['center_distance'].quantile([0.25, 0.5, 0.75, 0.9])
        results['r4plus_distance_quantiles'] = {
            'q25': round(float(deciles.iloc[0]), 4),
            'q50': round(float(deciles.iloc[1]), 4),
            'q75': round(float(deciles.iloc[2]), 4),
            'q90': round(float(deciles.iloc[3]), 4),
        }
        # Correlation: does edge increase with distance from center?
        corr = r4plus_dist[['center_distance', 'pnl']].dropna().corr().iloc[0, 1]
        results['r4plus_distance_pnl_corr'] = round(float(corr), 4)

    # ----------------------------------------------------------------
    # 6. Volume characterization of R4+ brackets
    # ----------------------------------------------------------------
    if len(r4plus_full) >= 6:
        results['r4plus_volume_stats'] = {
            'median_trade_volume': int(r4plus_full['trade_volume'].median()),
            'mean_trade_volume': round(float(r4plus_full['trade_volume'].mean()), 2),
            'pct_zero_volume': round((r4plus_full['trade_volume'] == 0).mean() * 100, 1),
            'median_yes_bid': float(r4plus_full['yes_bid_open'].median()),
            'mean_yes_bid': float(r4plus_full['yes_bid_open'].mean()),
        }

    return results


def aggregate_across_cities(all_city_results):
    """Aggregate per-rank analysis across cities."""
    # Group by rank
    rank_stats = {}  # rank -> list of city dicts
    for city_key, city_res in all_city_results.items():
        pr = city_res.get('per_rank', {})
        for rank_val, rank_info in pr.items():
            rank_stats.setdefault(rank_val, []).append({
                'city': city_key,
                'city_name': city_res.get('city', ''),
                **rank_info,
            })

    rank_aggregate = {}
    for rank_val, city_list in sorted(rank_stats.items()):
        df = pd.DataFrame(city_list)
        rank_aggregate[str(rank_val)] = {
            'n_cities': int(len(df)),
            'total_trades': int(df['n_trades'].sum()),
            'total_pnl_cents': round(df['total_pnl_cents'].sum(), 2),
            'mean_sharpe': round(float(df['sharpe'].mean()), 3),
            'median_sharpe': round(float(df['sharpe'].median()), 3),
            'mean_avg_pnl_cents': round(float(df['avg_pnl_cents'].mean()), 5),
            'mean_win_rate': round(float(df['win_rate'].mean()), 4),
        }

    # Tail group aggregation
    tail_groups = [
        'tail_total_tail', 'tail_r3', 'tail_r4', 'tail_r5', 'tail_r6plus',
        'tail_r4plus', 'tail_r5plus',
        'r4plus_greater', 'r4plus_less',
    ]
    tail_agg = {}
    for tg in tail_groups:
        agg_info = []
        for city_key, city_res in all_city_results.items():
            if tg in city_res:
                agg_info.append({
                    'city': city_key,
                    **city_res[tg],
                })
        if agg_info:
            df = pd.DataFrame(agg_info)
            tail_agg[tg.replace('tail_', '')] = {
                'n_cities': int(len(df)),
                'total_trades': int(df['n_trades'].sum()),
                'total_pnl_cents': round(df['total_pnl_cents'].sum(), 2),
                'mean_sharpe': round(float(df['sharpe'].mean()), 3),
                'median_sharpe': round(float(df['sharpe'].median()), 3),
                'mean_avg_pnl_cents': round(float(df['avg_pnl_cents'].mean()), 5),
                'mean_win_rate': round(float(df['win_rate'].mean()), 4),
                'mean_p_value': round(float(df['p_value'].mean()), 6),
            }

    # TTE aggregation (keep per-city, just average key metrics)
    tte_agg = {}
    for bucket_label in ['0-2h', '2-6h', '6-12h', '12-24h', '24-48h', '48-96h', '96h+']:
        agg_info = []
        for city_key, city_res in all_city_results.items():
            tte = city_res.get('tte_r4plus', {})
            if bucket_label in tte:
                agg_info.append({
                    'city': city_key,
                    **tte[bucket_label],
                })
        if agg_info:
            df = pd.DataFrame(agg_info)
            tte_agg[bucket_label] = {
                'n_cities': int(len(df)),
                'total_trades': int(df['n_trades'].sum()),
                'total_pnl_cents': round(df['total_pnl_cents'].sum(), 2),
                'mean_sharpe': round(float(df['sharpe'].mean()), 3),
                'mean_win_rate': round(float(df['win_rate'].mean()), 4),
                'mean_median_tte': round(float(df['median_tte_hours'].mean()), 1),
            }

    return {
        'per_rank': rank_aggregate,
        'tail_groups': tail_agg,
        'time_to_expiry': tte_agg,
    }


def print_findings(agg, city_results):
    """Print structured findings."""
    print("\n" + "=" * 70)
    print("R4+ DEEP TAIL CHARACTERIZATION RESULTS")
    print("=" * 70)

    print(f"\nCities analyzed: {agg.get('n_cities', len(city_results))}")

    # Per-rank PnL
    print("\n--- 1. Per-Rank PnL Decomposition (All Brackets) ---")
    print(f"{'Rank':>6s} {'Cities':>6s} {'Trades':>7s} {'PnL':>9s} {'Sharpe':>7s} {'AvgPnl(c)':>11s} {'WR':>5s}")
    print("-" * 51)
    for rank_str in sorted(agg.get('per_rank', {}).keys(), key=int):
        r = agg['per_rank'][rank_str]
        print(f"  R{rank_str:>2s}   {r['n_cities']:4d}  {r['total_trades']:6d}  ${r['total_pnl_cents']/100:+7.2f}  {r['mean_sharpe']:+5.2f}  {r['mean_avg_pnl_cents']:+9.4f}  {r['mean_win_rate']:.3f}")

    # Tail group comparison
    print("\n--- 2. Tail Group Comparison ---")
    print(f"{'Group':>10s} {'Cities':>6s} {'Trades':>7s} {'PnL':>9s} {'Sharpe':>7s} {'AvgPnl(c)':>11s} {'WR':>5s}")
    print("-" * 55)
    for group_label in ['r3', 'r4', 'r5', 'r6plus', 'r4plus', 'total_tail']:
        tg = agg.get('tail_groups', {}).get(group_label, {})
        if tg:
            print(f"  {group_label:>8s} {tg['n_cities']:4d}  {tg['total_trades']:6d}  ${tg['total_pnl_cents']/100:+7.2f}  {tg['mean_sharpe']:+5.2f}  {tg['mean_avg_pnl_cents']:+9.4f}  {tg['mean_win_rate']:.3f}")

    # R4+ Greater vs Less
    print("\n--- 3. R4+ Greater vs Less Side ---")
    for side in ['greater', 'less']:
        tg = agg.get('tail_groups', {}).get(f'r4plus_{side}', {})
        if tg:
            print(f"  {side:>10s}: ${tg['total_pnl_cents']/100:+7.2f}  Sharpe={tg['mean_sharpe']:+5.2f}  WR={tg['mean_win_rate']:.3f}  trades={tg['total_trades']}")

    # Time-to-Expiry
    print("\n--- 4. R4+ by Time-to-Expiry ---")
    print(f"{'Bucket':>10s} {'Cities':>6s} {'Trades':>7s} {'PnL':>9s} {'Sharpe':>7s} {'WR':>5s} {'MedTTE':>8s}")
    print("-" * 52)
    for bucket in ['96h+', '48-96h', '24-48h', '12-24h', '6-12h', '2-6h', '0-2h']:
        tte = agg.get('time_to_expiry', {}).get(bucket, {})
        if tte:
            print(f"  {bucket:>8s} {tte['n_cities']:4d}  {tte['total_trades']:6d}  ${tte['total_pnl_cents']/100:+7.2f}  {tte['mean_sharpe']:+5.2f}  {tte['mean_win_rate']:.3f}  {tte['mean_median_tte']:4.0f}h")

    # City-level breakdown (top/bottom 5 by R4+ Sharpe)
    print("\n--- 5. City-Level R4+ Performance ---")
    city_sharpes = []
    for ck, cr in city_results.items():
        t = cr.get('tail_r4plus', {})
        if t and t.get('n_trades', 0) >= 10:
            city_sharpes.append({
                'city': cr.get('city', ck),
                'trades': t['n_trades'],
                'pnl': t['total_pnl_cents'],
                'sharpe': t['sharpe'],
                'wr': t['win_rate'],
                'pval': t.get('p_value', 1.0),
            })
    city_df = pd.DataFrame(city_sharpes).sort_values('sharpe', ascending=False)
    print(f"{'City':>20s} {'Trades':>7s} {'PnL':>9s} {'Sharpe':>7s} {'WR':>5s} {'p-val':>6s}")
    print("-" * 54)
    for _, row in city_df.head(10).iterrows():
        print(f"  {row['city']:>18s} {row['trades']:6d}  ${row['pnl']/100:+7.2f}  {row['sharpe']:+5.2f}  {row['wr']:.3f}  {row['pval']:.4f}")
    print("  ...")
    for _, row in city_df.tail(5).iterrows():
        print(f"  {row['city']:>18s} {row['trades']:6d}  ${row['pnl']/100:+7.2f}  {row['sharpe']:+5.2f}  {row['wr']:.3f}  {row['pval']:.4f}")

    # Per-rank city summary: which cities have significant R4+ edge (p<0.05, positive Sharpe)?
    print("\n--- 6. R4+ Significant Edge by City (p<0.05, positive Sharpe) ---")
    sig_pos = [(ck, cr) for ck, cr in city_results.items()
               if cr.get('tail_r4plus', {}).get('p_value', 1) < 0.05
               and cr.get('tail_r4plus', {}).get('sharpe', 0) > 0]
    sig_neg = [(ck, cr) for ck, cr in city_results.items()
               if cr.get('tail_r4plus', {}).get('p_value', 1) < 0.05
               and cr.get('tail_r4plus', {}).get('sharpe', 0) < 0]
    print(f"  Significant positive edge: {len(sig_pos)}/{len(city_results)} cities")
    print(f"  Significant negative edge: {len(sig_neg)}/{len(city_results)} cities")
    if sig_pos:
        print(f"  Top positive: {', '.join(cr['city'] for _, cr in sig_pos[:5])}")
    if sig_neg:
        print(f"  Negative cities: {', '.join(cr['city'] for _, cr in sig_neg)}")

    print("\n" + "=" * 70)


def main():
    log("=" * 60)
    log("R4+ DEEP TAIL CHARACTERIZATION")
    log("=" * 60)

    all_city_results = {}
    total_rows = 0
    city_count = 0

    for series_ticker, city_name in sorted(SERIES_MAP.items()):
        log(f"\n--- {city_name} ({series_ticker}) ---")
        df = load_city_data(series_ticker)
        if df is None or len(df) == 0:
            log(f"  SKIP: no data")
            continue
        log(f"  Loaded {len(df):,} rows")
        total_rows += len(df)
        city_count += 1

        results = analyze_r4plus(df, series_ticker, city_name)
        all_city_results[series_ticker] = results

        # Print city snapshot
        t = results.get('tail_r4plus', {})
        if t:
            r3 = results.get('tail_r3', {})
            r4 = results.get('tail_r4', {})
            r5 = results.get('tail_r5', {})
            log(f"  R4+: {t['n_trades']} trades, ${t['total_pnl_cents']/100:+7.2f}, Sharpe={t['sharpe']:+5.2f}, WR={t['win_rate']:.2f}")
            if r3:
                log(f"    vs R3: {r3['n_trades']} trades, ${r3['total_pnl_cents']/100:+7.2f}, Sharpe={r3['sharpe']:+5.2f}")
            if r4:
                log(f"    vs R4: {r4['n_trades']} trades, ${r4['total_pnl_cents']/100:+7.2f}, Sharpe={r4['sharpe']:+5.2f}")
            if r5:
                log(f"    vs R5: {r5['n_trades']} trades, ${r5['total_pnl_cents']/100:+7.2f}, Sharpe={r5['sharpe']:+5.2f}")

        del df; gc.collect()

    log(f"\n{'=' * 60}")
    log(f"AGGREGATING {city_count} CITIES ({total_rows:,} rows)")
    log(f"{'=' * 60}")

    aggregate = aggregate_across_cities(all_city_results)
    aggregate['n_cities'] = city_count
    aggregate['total_rows_analyzed'] = total_rows

    # Save aggregate
    agg_path = OUT_DIR / "aggregate_findings.json"
    with open(agg_path, 'w') as f:
        json.dump(aggregate, f, indent=2)
    log(f"Saved: {agg_path}")

    # Save per-city
    per_city_path = OUT_DIR / "per_city_results.json"
    summary = {}
    for ck, cr in all_city_results.items():
        summary[ck] = {
            'city': cr.get('city', ''),
            'rows': cr.get('rows_analyzed', 0),
            'per_rank': cr.get('per_rank', {}),
            'tail_total_tail': cr.get('tail_total_tail'),
            'tail_r3': cr.get('tail_r3'),
            'tail_r4': cr.get('tail_r4'),
            'tail_r5': cr.get('tail_r5'),
            'tail_r4plus': cr.get('tail_r4plus'),
            'tail_r5plus': cr.get('tail_r5plus'),
            'tail_r6plus': cr.get('tail_r6plus'),
            'r4plus_greater': cr.get('r4plus_greater'),
            'r4plus_less': cr.get('r4plus_less'),
            'tte_r4plus': cr.get('tte_r4plus'),
            'r4plus_distance_quantiles': cr.get('r4plus_distance_quantiles'),
            'r4plus_distance_pnl_corr': cr.get('r4plus_distance_pnl_corr'),
            'r4plus_volume_stats': cr.get('r4plus_volume_stats'),
        }
    with open(per_city_path, 'w') as f:
        json.dump(summary, f, indent=2)
    log(f"Saved: {per_city_path}")

    print_findings(aggregate, all_city_results)
    log(f"\nDone.")


if __name__ == "__main__":
    main()
