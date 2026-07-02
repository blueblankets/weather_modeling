"""
cross_city_tail_refinement.py
==============================
Refine the low-volume tail selling strategy:

1. Pure short (sell R3+ only, no buy R1) on low-volume brackets
2. Deep tails (R4+) vs moderate tails (R3)
3. OOS temporal split (first half vs second half)
4. Time-to-settlement effect (near vs far from close)
5. Individual bracket-level analysis
"""

import pandas as pd
import numpy as np
from pathlib import Path
from scipy import stats
import json, warnings
warnings.filterwarnings('ignore')

ROOT = Path(__file__).parent.parent.parent.parent
DATA = ROOT / "data" / "processed"
OUT = ROOT / "strategies" / "cross_city_validation"

df = pd.read_csv(DATA / "kalshi_allcities_t24h_2026_with_ground_truth.csv")
df['event_date'] = pd.to_datetime(df['event_date'])

def maker_fee(price):
    return 0.25 * 0.07 * price * (1 - price)

# Rank correctly
def rank_brackets(group):
    group = group.sort_values('t24h_midpoint', ascending=False)
    group['rank'] = range(1, len(group) + 1)
    return group

df = df.groupby(['city', 'event_date'], group_keys=False).apply(rank_brackets)
df['won'] = (df['result'] == 'yes').astype(int)
df['spread'] = df['t24h_yes_ask'] - df['t24h_yes_bid']

# Low volume = below median total_volume per bracket
vol_med = df['total_volume'].median()
df['low_vol'] = df['total_volume'] <= vol_med
df_low = df[df['low_vol']].copy()

def sell_tail_pnl(row, tail_rank):
    """Sell a tail bracket at bid (maker). PnL per contract."""
    if row['won'] == 0:
        return row['t24h_yes_bid'] - maker_fee(row['t24h_yes_bid'])
    else:
        return -(1 - row['t24h_yes_bid']) - maker_fee(row['t24h_yes_bid'])

def run_strategy(subset, label):
    """Run various tail selling strategies."""
    results = {}
    
    # 1. Pure sell R3+ (no buy R1)
    sell_r3 = subset[subset['rank'] >= 3].copy()
    sell_r3['pnl'] = sell_r3.apply(lambda r: sell_tail_pnl(r, None), axis=1)
    total = sell_r3['pnl'].sum(); n = len(sell_r3)
    avg = sell_r3['pnl'].mean(); std = sell_r3['pnl'].std()
    sh = avg / std * np.sqrt(365) if std > 0 else 0
    t, p = stats.ttest_1samp(sell_r3['pnl'], 0)
    wr = (sell_r3['pnl'] > 0).mean()
    results['sell_r3plus'] = {'n': n, 'pnl_cents': round(total*100,2), 'sharpe': round(sh,3), 'p': round(p,4), 'wr': round(wr,4)}
    
    # 2. Pure sell R4+ (deeper tails)
    sell_r4 = subset[subset['rank'] >= 4].copy()
    if len(sell_r4) > 10:
        sell_r4['pnl'] = sell_r4.apply(lambda r: sell_tail_pnl(r, None), axis=1)
        total = sell_r4['pnl'].sum(); n = len(sell_r4)
        avg = sell_r4['pnl'].mean(); std = sell_r4['pnl'].std()
        sh = avg / std * np.sqrt(365) if std > 0 else 0
        t, p = stats.ttest_1samp(sell_r4['pnl'], 0)
        wr = (sell_r4['pnl'] > 0).mean()
        results['sell_r4plus'] = {'n': n, 'pnl_cents': round(total*100,2), 'sharpe': round(sh,3), 'p': round(p,4), 'wr': round(wr,4)}
    
    # 3. Sell R3 only (no deep tails)
    sell_r3_exact = subset[subset['rank'] == 3].copy()
    sell_r3_exact['pnl'] = sell_r3_exact.apply(lambda r: sell_tail_pnl(r, None), axis=1)
    total = sell_r3_exact['pnl'].sum(); n = len(sell_r3_exact)
    avg = sell_r3_exact['pnl'].mean(); std = sell_r3_exact['pnl'].std()
    sh = avg / std * np.sqrt(365) if std > 0 else 0
    t, p = stats.ttest_1samp(sell_r3_exact['pnl'], 0)
    wr = (sell_r3_exact['pnl'] > 0).mean()
    results['sell_r3'] = {'n': n, 'pnl_cents': round(total*100,2), 'sharpe': round(sh,3), 'p': round(p,4), 'wr': round(wr,4)}
    
    # 4. Sell R5+ (deepest possible)
    sell_r5 = subset[subset['rank'] >= 5].copy()
    if len(sell_r5) > 10:
        sell_r5['pnl'] = sell_r5.apply(lambda r: sell_tail_pnl(r, None), axis=1)
        total = sell_r5['pnl'].sum(); n = len(sell_r5)
        avg = sell_r5['pnl'].mean(); std = sell_r5['pnl'].std()
        sh = avg / std * np.sqrt(365) if std > 0 else 0
        t, p = stats.ttest_1samp(sell_r5['pnl'], 0)
        wr = (sell_r5['pnl'] > 0).mean()
        results['sell_r5plus'] = {'n': n, 'pnl_cents': round(total*100,2), 'sharpe': round(sh,3), 'p': round(p,4), 'wr': round(wr,4)}
    
    # 5. Classic vol trade (Buy R1, Sell R3+) for comparison
    buy_r1 = subset[subset['rank'] == 1].copy()
    buy_r1['pnl'] = buy_r1.apply(
        lambda r: (1 - r['t24h_yes_ask']) - maker_fee(r['t24h_yes_ask']) if r['won'] == 1
        else -r['t24h_yes_ask'] - maker_fee(r['t24h_yes_ask']), axis=1
    )
    comb = pd.concat([buy_r1['pnl'], sell_r3['pnl']])
    total = comb.sum(); n = len(comb)
    avg = comb.mean(); std = comb.std()
    sh = avg / std * np.sqrt(365) if std > 0 else 0
    t, p = stats.ttest_1samp(comb, 0)
    results['vol_trade'] = {'n': n, 'pnl_cents': round(total*100,2), 'sharpe': round(sh,3), 'p': round(p,4), 'buy_pnl': round(buy_r1['pnl'].sum()*100,2), 'sell_pnl': round(sell_r3['pnl'].sum()*100,2)}
    
    print(f"\n  {label}:")
    for k, v in results.items():
        if k == 'vol_trade':
            print(f"    Vol trade (R1+R3+): N={v['n']:5d}  PnL=\${v['pnl_cents']/100:+7.2f}  Sharpe={v['sharpe']:+5.2f}  p={v['p']:.4f}  (buy=\${v['buy_pnl']/100:+5.2f} sell=\${v['sell_pnl']/100:+5.2f})")
        else:
            print(f"    {k:15s}: N={v['n']:5d}  PnL=\${v['pnl_cents']/100:+7.2f}  Sharpe={v['sharpe']:+5.2f}  p={v['p']:.4f}  WR={v['wr']:.2f}")
    
    return results

print("=" * 80)
print("TAIL SELLING REFINEMENT (LOW VOLUME BRACKETS ONLY)")
print("=" * 80)

all_results = {}

# 1. All cities, low volume
all_results['all_lowvol'] = run_strategy(df_low, "All cities, low volume")

# 2. Best 5 cities, low volume
best5 = df[(df['city'].isin(['Houston', 'Los Angeles', 'Miami', 'Las Vegas', 'Denver'])) & (df['low_vol'])]
all_results['best5_lowvol'] = run_strategy(best5, "Best 5 cities, low volume")

# 3. Tight spread first 50% = low vol + tight spread
tight_low = df_low[df_low['spread'] <= df_low['spread'].median()]
all_results['tight_lowvol'] = run_strategy(tight_low, "Tight spread + low volume")

# 4. OOS: first half vs second half of data
df_low = df_low.sort_values('event_date')
mid_date = df_low['event_date'].quantile(0.5)
first_half = df_low[df_low['event_date'] <= mid_date]
second_half = df_low[df_low['event_date'] > mid_date]
print(f"\n  OOS split: first half ends {mid_date.date()}")
all_results['first_half'] = run_strategy(first_half, "First half (train)")
all_results['second_half'] = run_strategy(second_half, "Second half (OOS test)")

# 5. By strike type: greater vs less vs between
for st in ['greater', 'less', 'between']:
    st_sub = df_low[df_low['strike_type'] == st]
    if len(st_sub) > 50:
        all_results[f'strike_{st}'] = run_strategy(st_sub, f"Strike: {st}")

# 6. By city climate group
coastal = ['Los Angeles', 'Miami', 'San Francisco', 'Seattle', 'Boston', 'New York City', 'Houston']
desert = ['Phoenix', 'Las Vegas', 'Denver']
inland = ['Chicago', 'Dallas', 'Minneapolis', 'Atlanta', 'Austin', 'Philadelphia']
for name, cities in [('Coastal', coastal), ('Desert/SW', desert), ('Inland', inland)]:
    sub = df_low[df_low['city'].isin(cities)]
    if len(sub) > 50:
        all_results[f'climate_{name.lower().replace("/","_")}'] = run_strategy(sub, f"Climate: {name}")

# Save
out_path = OUT / 'tail_refinement_results.json'
with open(out_path, 'w') as f:
    json.dump(all_results, f, indent=2, default=str)
print(f"\nSaved to {out_path}")
