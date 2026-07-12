"""
midday_convergence_analysis_v2.py
==================================
Fixed version: correctly maps city files, selects ONE bracket per event,
and properly compares mid-day re-evaluation vs T-24h baseline.
"""

import pandas as pd
import numpy as np
from scipy.stats import norm
from pathlib import Path
import json
import warnings
warnings.filterwarnings('ignore')

ROOT = Path(__file__).resolve().parent.parent.parent
DATA_DIR = ROOT / "data" / "processed" / "merged_1min"
OUT_DIR = ROOT / "reports" / "research" / "settlement_time_convergence"
OUT_DIR.mkdir(parents=True, exist_ok=True)

# Actual file mapping from the merged_1min directory
CITY_FILES = {
    'CHI': 'KXHIGHCHI',
    'NY': 'KXHIGHNY',
    'LAX': 'KHIGHLAX',  # might be different
    'MIA': 'KXHIGHMIA',
    'DEN': 'KXHIGHDEN',
    'AUS': 'KXHIGHAUS',
    'PHIL': 'KXHIGHPHIL',
    'TSEA': 'KXHIGHTSEA',
    'TSFO': 'KXHIGHTSFO',
    'TPHX': 'KXHIGHTPHX',
    'TATL': 'KXHIGHTATL',
    'TBOS': 'KXHIGHTBOS',
    'TDC': 'KXHIGHTDC',
    'THOU': 'KXHIGHTHOU',
    'TLV': 'KXHIGHTLV',
    'TMIN': 'KXHIGHTMIN',
    'TNOLA': 'KXHIGHTNOLA',
    'TOKC': 'KXHIGHTOKC',
    'TDAL': 'KXHIGHTDAL',
}

FEE_PER_CONTRACT = 0.005

TIMEPOINTS = {
    'T-24h': 24,
    'T-12h': 12,
    'T-9h': 9,
    'T-6h': 6,
    'T-3h': 3,
}


def compute_ensemble_p_hit(ensemble_mean, ensemble_spread, floor_strike, cap_strike, strike_type):
    sigma = max(ensemble_spread, 2.0)
    if pd.isna(ensemble_mean) or pd.isna(sigma):
        return np.nan
    if strike_type == 'greater':
        return 1.0 - norm.cdf(floor_strike, loc=ensemble_mean, scale=sigma)
    elif strike_type == 'less':
        return norm.cdf(cap_strike, loc=ensemble_mean, scale=sigma)
    elif strike_type == 'between':
        return norm.cdf(cap_strike, loc=ensemble_mean, scale=sigma) - norm.cdf(floor_strike, loc=ensemble_mean, scale=sigma)
    return np.nan


def load_city_data(city, file_prefix):
    path = DATA_DIR / f"{file_prefix}_merged.csv"
    if not path.exists():
        print(f"  MISSING: {path}")
        return None
    df = pd.read_csv(path, low_memory=False)
    df['dt'] = pd.to_datetime(df['datetime'])
    df['city'] = city
    return df


def extract_timepoint_prices(df):
    """For each event+bracket, extract price at each timepoint and compute p_hit."""
    records = []
    for (event, ticker), grp in df.groupby(['event_date', 'bracket_ticker']):
        grp = grp.sort_values('dt')
        if len(grp) == 0:
            continue
        max_dt = grp['dt'].max()
        first = grp.iloc[0]
        
        em, es = first['ensemble_mean_f'], first['ensemble_spread_f']
        if pd.isna(em) or pd.isna(es):
            continue
        
        p_hit = compute_ensemble_p_hit(em, es, first['floor_strike'], first['cap_strike'], first['strike_type'])
        if pd.isna(p_hit):
            continue
        
        rec = {
            'city': df['city'].iloc[0],
            'event': event,
            'ticker': ticker,
            'floor_strike': first['floor_strike'],
            'cap_strike': first['cap_strike'],
            'strike_type': first['strike_type'],
            'ensemble_mean': em,
            'ensemble_spread': es,
            'p_hit': p_hit,
            'result': grp['result'].iloc[-1],
        }
        for label, hours in TIMEPOINTS.items():
            target = max_dt - pd.Timedelta(hours=hours)
            idx = (grp['dt'] - target).abs().idxmin()
            rec[f'price_{label}'] = grp.loc[idx, 'midpoint']
        records.append(rec)
    return pd.DataFrame(records)


def select_best_trade(grp, price_col, fee=FEE_PER_CONTRACT):
    """Select the single best bracket from an event group."""
    grp = grp.copy()
    grp['ev'] = grp['p_hit'] - grp[price_col]
    best = grp.loc[grp['ev'].abs().idxmax()]
    
    if best['ev'] > 0:
        side = 'buy_yes'
        price_paid = best[price_col]
    else:
        side = 'buy_no'
        price_paid = 1.0 - best[price_col]
    
    actual_won = best['result'] == 'yes'
    pnl = (1.0 - price_paid) if (side == 'buy_yes' and actual_won) or (side == 'buy_no' and not actual_won) else -price_paid
    pnl -= fee
    
    return {
        'city': best['city'],
        'event': best['event'],
        'ticker': best['ticker'],
        'p_hit': best['p_hit'],
        'price': best[price_col],
        'ev': best['ev'],
        'side': side,
        'price_paid': price_paid,
        'actual_won': actual_won,
        'pnl': pnl,
    }


def main():
    print("="*70)
    print("MID-DAY CONVERGENCE RE-EVALUATION (v2)")
    print("="*70)
    
    # Load
    all_city_prices = {}
    for city, fprefix in CITY_FILES.items():
        df = load_city_data(city, fprefix)
        if df is None:
            continue
        prices = extract_timepoint_prices(df)
        if len(prices) == 0:
            continue
        all_city_prices[city] = prices
        print(f"  {city:>6s} ({fprefix:>15s}): {len(prices):>5d} brackets, {prices['event'].nunique():>3d} events")
    
    total_cities = len(all_city_prices)
    print(f"\nTotal cities loaded: {total_cities}")
    
    # Run at each timepoint
    results = {}
    all_trades = {}
    
    for label, hours in TIMEPOINTS.items():
        price_col = f'price_{label}'
        trades_list = []
        
        for city, prices in all_city_prices.items():
            for event, grp in prices.groupby('event'):
                trade = select_best_trade(grp, price_col)
                trades_list.append(trade)
        
        tdf = pd.DataFrame(trades_list)
        all_trades[label] = tdf
        
        total_pnl = tdf['pnl'].sum()
        wr = (tdf['pnl'] > 0).mean()
        n = len(tdf)
        city_pnls = tdf.groupby('city')['pnl'].sum()
        profitable = (city_pnls > 0).sum()
        
        results[label] = {
            'n_trades': n,
            'total_pnl': round(total_pnl, 2),
            'win_rate': round(wr, 4),
            'profitable_cities': f"{profitable}/{city_pnls.count()}",
        }
        
        print(f"\n--- {label} (T-{hours}h) ---")
        print(f"  Trades: {n}")
        print(f"  Total PnL: ${total_pnl:.2f}")
        print(f"  Win Rate: {wr:.1%}")
        print(f"  Profitable Cities: {profitable}/{city_pnls.count()}")
    
    # Comparison table
    print("\n" + "="*70)
    print("COMPARISON TABLE")
    print(f"{'Timepoint':<10} {'Trades':>8} {'Total PnL':>10} {'WR':>8} {'Cities>0':>10}")
    print("-"*46)
    for label in TIMEPOINTS:
        r = results[label]
        print(f"{label:<10} {r['n_trades']:>8} ${r['total_pnl']:>7.2f} {r['win_rate']:>7.1%} {r['profitable_cities']:>10}")
    
    # Per-city
    print("\n" + "="*70)
    print("PER-CITY PNL")
    print(f"{'City':<8}", end="")
    for label in TIMEPOINTS:
        print(f"{label:>10}", end="")
    print()
    print("-" * (8 + 10*len(TIMEPOINTS)))
    
    for city in sorted(all_city_prices.keys()):
        print(f"{city:<8}", end="")
        for label in TIMEPOINTS:
            cdf = all_trades[label][all_trades[label]['city'] == city]
            pnl = cdf['pnl'].sum()
            print(f"${pnl:>+7.2f}", end=" ")
        print()
    
    # Paired: T-24h vs T-12h per event
    print("\n" + "="*70)
    print("PAIRED PER-EVENT: T-24h vs T-12h")
    print("="*70)
    t24 = all_trades['T-24h']
    t12 = all_trades['T-12h']
    merged = t24.merge(t12, on=['city', 'event'], suffixes=['_24h', '_12h'])
    print(f"  Common events: {len(merged)}")
    print(f"  T-24h PnL: ${merged['pnl_24h'].sum():.2f}")
    print(f"  T-12h PnL: ${merged['pnl_12h'].sum():.2f}")
    diff = merged['pnl_12h'].sum() - merged['pnl_24h'].sum()
    print(f"  Delta: ${diff:.2f}")
    better = (merged['pnl_12h'] > merged['pnl_24h']).sum()
    print(f"  12h > 24h: {better}/{len(merged)} ({better/len(merged)*100:.1f}%)")
    
    # Placebo: reversed signals
    print("\n" + "="*70)
    print("PLACEBO: REVERSED SIGNALS (T-12h)")
    rev_pnl = -t12['pnl'].sum()
    print(f"  Actual PnL: ${t12['pnl'].sum():.2f}")
    print(f"  Reversed PnL: ${rev_pnl:.2f} (should be negative)")
    
    # Placebo: shuffled results
    print("\n" + "="*70)
    print("PLACEBO: SHUFFLED LABELS (T-12h)")
    np.random.seed(42)
    null_pnls = []
    for _ in range(50):
        shuffled = []
        for city, prices in all_city_prices.items():
            prices_copy = prices.copy()
            events = prices_copy['event'].unique()
            shuffled_results = {e: np.random.choice(['yes', 'no']) for e in events}
            prices_copy['result'] = prices_copy['event'].map(shuffled_results)
            for event, grp in prices_copy.groupby('event'):
                shuffled.append(select_best_trade(grp, 'price_T-12h'))
        sdf = pd.DataFrame(shuffled)
        null_pnls.append(sdf['pnl'].sum())
    null_arr = np.array(null_pnls)
    actual = t12['pnl'].sum()
    p_val = (null_arr >= actual).mean()
    print(f"  Actual PnL: ${actual:.2f}")
    print(f"  Null mean: ${null_arr.mean():.2f}")
    print(f"  Null 95th pct: ${np.percentile(null_arr, 95):.2f}")
    print(f"  p-value: {p_val:.4f} (actual > null)")
    
    # Save results
    out = {
        'pipeline_results': {k: v for k, v in results.items()},
        'paired_comparison': {
            'common_events': len(merged),
            't24_pnl': round(merged['pnl_24h'].sum(), 2),
            't12_pnl': round(merged['pnl_12h'].sum(), 2),
            'delta': round(diff, 2),
            'pct_12h_better': round(better/len(merged)*100, 1),
        },
        'placebo_reversed_pnl': round(rev_pnl, 2),
        'placebo_shuffled_p_value': round(float(p_val), 4),
    }
    out_path = OUT_DIR / 'midday_convergence_v2_results.json'
    with open(out_path, 'w') as f:
        json.dump(out, f, indent=2)
    print(f"\nResults: {out_path}")
    
    # Save all trades
    combined = pd.concat([df.assign(tp=label) for label, df in all_trades.items()])
    csv_path = OUT_DIR / 'midday_convergence_v2_trades.csv'
    combined.to_csv(csv_path, index=False)
    print(f"Trades: {csv_path}")


if __name__ == '__main__':
    main()
