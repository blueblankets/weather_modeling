"""
volume_liquidity_analysis.py
============================
Test whether volume/open interest predicts bracket mispricing.

Based on Becker (2026):
- Low liquidity markets have wider maker-taker gaps
- Sophisticated makers entered high-volume markets first
- Weather has 2.57pp gap — may be concentrated in low-volume brackets

If low-volume brackets are more overpriced, we can filter trades
to high-volume (more efficiently priced) or low-volume (more 
mispriced) brackets depending on the direction.
"""
import pandas as pd
import numpy as np
from pathlib import Path
from scipy import stats

ROOT = Path(__file__).parent.parent.parent.parent
RAW = ROOT / "strategies" / "weather_model_error_lax_t24h" / "data" / "raw"
STRAT = ROOT / "strategies" / "volume_liquidity_analysis"

df1 = pd.read_csv(RAW / "kalshi_lax_t24h_prices.csv")
df2 = pd.read_csv(RAW / "kalshi_lax_t24h_prices_2026.csv")
df = pd.concat([df1, df2], ignore_index=True)

for idx, row in df.iterrows():
    if pd.isna(row['strike_type']) and pd.notna(row['bracket_ticker']):
        bt = str(row['bracket_ticker'])
        if '-B' in bt:
            num = float(bt.split('-B')[-1])
            df.at[idx, 'strike_type'] = 'between'
            df.at[idx, 'floor_strike'] = int(np.floor(num))
            df.at[idx, 'cap_strike'] = int(np.floor(num)) + 1
        elif '-T' in bt:
            num = float(bt.split('-T')[-1])
            if pd.notna(row['result']) and pd.notna(row['actual_temp']):
                if row['actual_temp'] >= num:
                    df.at[idx, 'strike_type'] = 'greater'
                    df.at[idx, 'floor_strike'] = num
                else:
                    df.at[idx, 'strike_type'] = 'less'
                    df.at[idx, 'cap_strike'] = num

valid = df.dropna(subset=['t24h_midpoint', 'result', 'actual_temp']).copy()
valid['kalshi_won'] = (valid['result'] == 'yes').astype(int)
valid['event_date'] = pd.to_datetime(valid['event_date'])
valid['t24h_yes_bid'] = pd.to_numeric(valid['t24h_yes_bid'], errors='coerce')
valid['t24h_yes_ask'] = pd.to_numeric(valid['t24h_yes_ask'], errors='coerce')
valid['total_volume'] = pd.to_numeric(valid['total_volume'], errors='coerce')

def maker_fee(price):
    return 0.25 * 0.07 * price * (1 - price)

def rank_brackets(group):
    group = group.sort_values('t24h_midpoint', ascending=False)
    group['rank'] = range(1, len(group) + 1)
    return group

valid = valid.groupby('event_date', group_keys=False).apply(rank_brackets)
valid = valid.sort_values('event_date').reset_index(drop=True)

print("=" * 70)
print("VOLUME / LIQUIDITY ANALYSIS")
print("=" * 70)

# 1. Is there a relationship between volume and mispricing?
print("\n1. VOLUME VS MISPRICING (by bracket rank)")
print("-" * 50)

for rank in [1, 2, 3, 4]:
    sub = valid[valid['rank'] == rank].dropna(subset=['total_volume', 't24h_midpoint'])
    if len(sub) < 20:
        continue
    sub['vol_q'] = pd.qcut(sub['total_volume'], 3, labels=['Low', 'Med', 'High'], duplicates='drop')
    print(f"\n  Rank {rank}:")
    for q, grp in sub.groupby('vol_q', observed=True):
        edge = grp['t24h_midpoint'].mean() - grp['kalshi_won'].mean()
        print(f"    {q:6s} vol: N={len(grp):4d}  avg_vol={grp['total_volume'].mean():.0f}  "
              f"avg_price={grp['t24h_midpoint'].mean():.3f}  hit={grp['kalshi_won'].mean():.3f}  "
              f"edge={edge:+.4f}")

# 2. Does volume predict bracket-level PnL?
print("\n\n2. VOLUME AS A TRADE FILTER")
print("-" * 50)

# Strategy: vol trade (buy R1, sell R3+), split by volume
for vol_filter, vol_mask in [
    ("All volumes", slice(None)),
    ("High vol only", valid['total_volume'] > valid['total_volume'].median()),
    ("Low vol only", valid['total_volume'] <= valid['total_volume'].median()),
]:
    sub = valid.iloc[vol_mask] if isinstance(vol_mask, slice) else valid[vol_mask]
    
    buy = sub[sub['rank'] == 1].copy()
    sell = sub[sub['rank'] >= 3].copy()
    
    buy['net'] = buy.apply(lambda r: (1 - r['t24h_yes_ask']) if r['kalshi_won'] == 1 else -r['t24h_yes_ask'], axis=1) - buy['t24h_yes_ask'].apply(maker_fee)
    sell['net'] = sell.apply(lambda r: r['t24h_yes_bid'] if r['kalshi_won'] == 0 else -(1 - r['t24h_yes_bid']), axis=1) - sell['t24h_yes_bid'].apply(maker_fee)
    
    combined = pd.concat([buy['net'], sell['net']])
    total = combined.sum()
    mean_n = combined.mean()
    sh = mean_n / combined.std() * np.sqrt(365) if combined.std() > 0 else 0
    t, p = stats.ttest_1samp(combined, 0)
    
    print(f"  {vol_filter:20s}: N={len(combined):4d}  Net=${total*100:+8.2f}  Sharpe={sh:+.2f}  p={p:.4f}")

# 3. Open interest as a predictor
print("\n\n3. OPEN INTEREST ANALYSIS")
print("-" * 50)
# The dataset has 'open_interest' in the newer collector but not in the historical CSV
# Check if it exists
if 'open_interest' in valid.columns:
    valid['open_interest'] = pd.to_numeric(valid['open_interest'], errors='coerce')
    has_oi = valid['open_interest'].notna().sum()
    print(f"  Open interest data available: {has_oi} rows")
else:
    print("  Open interest not available in historical dataset")

# 4. Time trend: does the mispricing decrease over time?
print("\n\n4. TIME TREND IN MISPRICING")
print("-" * 50)
print("  (Based on Becker: makers entered post-2024, so bias should be")
print("   decreasing over our sample period Feb 2025 - Apr 2026)")

valid['month'] = valid['event_date'].dt.to_period('M')
monthly = valid.groupby('month').agg(
    n=('kalshi_won', 'count'),
    avg_price=('t24h_midpoint', 'mean'),
    hit_rate=('kalshi_won', 'mean'),
    avg_vol=('total_volume', 'mean'),
)

print(f"\n  {'Month':>8} {'N':>5} {'Price':>7} {'Hit':>7} {'Edge':>8} {'Vol':>10}")
for month, row in monthly.iterrows():
    edge = row['avg_price'] - row['hit_rate']
    print(f"  {month}: {int(row['n']):5d} {row['avg_price']:.3f} {row['hit_rate']:.3f} {edge:+8.4f} {row['avg_vol']:>10.0f}")

# 5. Spread analysis
print("\n\n5. SPREAD ANALYSIS (by rank)")
print("-" * 50)
valid['spread'] = valid['t24h_yes_ask'] - valid['t24h_yes_bid']
for rank in [1, 2, 3, 4]:
    sub = valid[valid['rank'] == rank].dropna(subset=['spread'])
    if len(sub) > 0:
        print(f"  Rank {rank}: mean_spread={sub['spread'].mean()*100:.2f}¢  "
              f"median={sub['spread'].median()*100:.2f}¢  "
              f"vol={sub['total_volume'].mean():.0f}")
