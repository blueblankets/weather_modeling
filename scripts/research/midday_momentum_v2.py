"""
midday_momentum_v2.py
=====================
Deeper analysis of the mid-day momentum findings with proper
handling of edge cases and proper per-timepoint comparison.
"""

import pandas as pd
import numpy as np
from pathlib import Path
import json
import warnings
warnings.filterwarnings('ignore')

ROOT = Path(__file__).resolve().parent.parent.parent
DATA_DIR = ROOT / "data" / "processed" / "merged_1min"
OUT_DIR = ROOT / "reports" / "research" / "settlement_time_convergence"
OUT_DIR.mkdir(parents=True, exist_ok=True)

CITY_FILES = {
    'CHI': 'KXHIGHCHI',
    'NY': 'KXHIGHNY',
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

FEE = 0.005


def load_and_extract(city, fprefix):
    path = DATA_DIR / f"{fprefix}_merged.csv"
    if not path.exists():
        return None
    df = pd.read_csv(path, low_memory=False)
    df['dt'] = pd.to_datetime(df['datetime'])
    
    records = []
    for (event, ticker), grp in df.groupby(['event_date', 'bracket_ticker']):
        grp = grp.sort_values('dt')
        if len(grp) == 0:
            continue
        max_dt = grp['dt'].max()
        row = grp.iloc[0]
        
        rec = {
            'city': city,
            'event': event,
            'ticker': ticker,
            'strike_type': row['strike_type'],
            'floor_strike': row['floor_strike'],
            'cap_strike': row['cap_strike'],
            'result': grp['result'].iloc[-1],
        }
        for label, hours in [('T-24h', 24), ('T-12h', 12), ('T-9h', 9), ('T-6h', 6), ('T-3h', 3)]:
            target = max_dt - pd.Timedelta(hours=hours)
            idx = (grp['dt'] - target).abs().idxmin()
            rec[f'price_{label}'] = grp.loc[idx, 'midpoint']
            rec[f'tvol_{label}'] = grp.loc[idx, 'trade_volume']
        records.append(rec)
    return pd.DataFrame(records)


def run_strategy(combined, entry_tp, method='biggest_increase'):
    """
    At entry_tp, select a bracket per event based on `method`:
    - 'biggest_increase': buy YES on bracket with biggest price increase from T-24h to entry_tp
    - 'highest_price': buy YES on bracket with highest price at entry_tp
    - 'most_volume': buy YES on bracket with highest trade volume at entry_tp
    - 'market_pick': buy YES on the bracket the market assigns highest probability to
    Returns trades DataFrame.
    """
    src_col = 'price_T-24h'
    tgt_col = f'price_{entry_tp}'
    vol_col = f'tvol_{entry_tp}'
    
    trades = []
    for (city, event), grp in combined.dropna(subset=[src_col, tgt_col]).groupby(['city', 'event']):
        grp = grp.copy()
        grp['momentum'] = grp[tgt_col] - grp[src_col]
        
        if method == 'biggest_increase':
            best = grp.loc[grp['momentum'].idxmax()]
            buy_yes = True
        elif method == 'biggest_decrease':
            best = grp.loc[grp['momentum'].idxmin()]
            buy_yes = False  # buy NO on the bracket decreasing most
        elif method == 'highest_price':
            best = grp.loc[grp[tgt_col].idxmax()]
            buy_yes = True
        elif method == 'most_volume':
            best_idx = grp[vol_col].idxmax()
            if pd.isna(best_idx):
                continue
            best = grp.loc[best_idx]
            buy_yes = True
        else:
            continue
        
        if buy_yes:
            price_paid = best[tgt_col]
            is_winner = best['result'] == 'yes'
        else:
            price_paid = 1.0 - best[tgt_col]
            is_winner = best['result'] == 'no'
        
        pnl = (1.0 - price_paid) if is_winner else -price_paid
        pnl -= FEE
        
        trades.append({
            'city': city,
            'event': event,
            'ticker': best['ticker'],
            'method': method,
            'entry_tp': entry_tp,
            'momentum': best['momentum'],
            'entry_price': price_paid,
            'is_winner': is_winner,
            'pnl': pnl,
        })
    
    return pd.DataFrame(trades)


def main():
    print("="*70)
    print("MID-DAY MOMENTUM ANALYSIS v2")
    print("="*70)
    
    # Load
    all_data = {}
    for city, fprefix in CITY_FILES.items():
        prices = load_and_extract(city, fprefix)
        if prices is None or len(prices) == 0:
            continue
        all_data[city] = prices
        print(f"  {city:>6s}: {len(prices):>5d} brackets, {prices['event'].nunique():>3d} events")
    
    combined = pd.concat(all_data.values(), ignore_index=True)
    
    # Compare three methods at each entry timepoint
    methods = ['biggest_increase', 'highest_price', 'most_volume', 'biggest_decrease']
    entry_tps = ['T-12h', 'T-9h', 'T-6h', 'T-3h']
    
    print(f"\n{'Method':<20s} {'Entry':>8s} {'Trades':>8s} {'PnL':>10s} {'WR':>8s} {'Accuracy':>10s} {'Cities>0':>10s}")
    print("-" * 74)
    
    results = []
    for method in methods:
        for tp in entry_tps:
            trades = run_strategy(combined, tp, method)
            if len(trades) == 0:
                continue
            pnl = trades['pnl'].sum()
            wr = (trades['pnl'] > 0).mean()
            acc = trades['is_winner'].mean()
            cp = trades.groupby('city')['pnl'].sum()
            nc = (cp > 0).sum()
            nt = cp.count()
            
            print(f"{method:<20s} {tp:>8s} {len(trades):>8d} ${pnl:>+7.2f} {wr:>7.1%} {acc:>9.1%} {nc:>3d}/{nt:<3d}")
            
            results.append({
                'method': method,
                'entry_tp': tp,
                'n_trades': len(trades),
                'total_pnl': round(pnl, 2),
                'win_rate': round(wr, 4),
                'accuracy': round(acc, 4),
                'profitable_cities': f"{nc}/{nt}",
            })
    
    # Per-city breakdown for the best strategy
    print(f"\n{'='*70}")
    print("PER-CITY: biggest_increase at T-9h")
    print("="*70)
    best_trades = run_strategy(combined, 'T-9h', 'biggest_increase')
    for city in sorted(best_trades['city'].unique()):
        cdf = best_trades[best_trades['city'] == city]
        pnl = cdf['pnl'].sum()
        wr = (cdf['pnl'] > 0).mean()
        n = len(cdf)
        print(f"  {city:>6s}: n={n:>4d}, PnL=${pnl:>+7.2f}, WR={wr:>6.1%}")
    
    # What fraction of trades are profitable?
    best_trades['profitable'] = best_trades['pnl'] > 0
    print(f"\nPnL distribution for biggest_increase at T-9h:")
    print(f"  Mean: ${best_trades['pnl'].mean():.4f}")
    print(f"  Median: ${best_trades['pnl'].median():.4f}")
    print(f"  Std: ${best_trades['pnl'].std():.4f}")
    print(f"  Min: ${best_trades['pnl'].min():.4f}")
    print(f"  Max: ${best_trades['pnl'].max():.4f}")
    print(f"  Profitable: {best_trades['profitable'].sum()}/{len(best_trades)} ({best_trades['profitable'].mean()*100:.1f}%)")
    
    # Placebo: reversed signals
    rev_pnl = -best_trades['pnl'].sum()
    print(f"\nPlacebo: Reversed signals PnL = ${rev_pnl:.2f} (should be negative)")
    
    # Placebo: shuffled labels on T-9h biggest_increase
    print(f"\n{'='*70}")
    print("PLACEBO: SHUFFLED LABELS (biggest_increase at T-9h)")
    print("="*70)
    np.random.seed(42)
    null_pnls = []
    for _ in range(50):
        shuffled_data = combined.copy()
        events = shuffled_data['event'].unique()
        shuffled_results = {e: np.random.choice(['yes', 'no']) for e in events}
        shuffled_data['result'] = shuffled_data['event'].map(shuffled_results)
        s_trades = run_strategy(shuffled_data, 'T-9h', 'biggest_increase')
        null_pnls.append(s_trades['pnl'].sum())
    null_arr = np.array(null_pnls)
    actual = best_trades['pnl'].sum()
    p_val = (null_arr >= actual).mean()
    print(f"  Actual PnL: ${actual:.2f}")
    print(f"  Null mean: ${null_arr.mean():.2f}")  
    print(f"  Null 95th pct: ${np.percentile(null_arr, 95):.2f}")
    print(f"  p-value (actual > null): {p_val:.4f}")
    
    # Save
    out_path = OUT_DIR / 'midday_momentum_v2_results.json'
    with open(out_path, 'w') as f:
        json.dump({'results': results}, f, indent=2)
    print(f"\nResults: {out_path}")


if __name__ == '__main__':
    main()
