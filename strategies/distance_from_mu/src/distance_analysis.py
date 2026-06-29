"""
distance_from_mu.py
====================
Test whether distance from market-implied mean (mu_k) in sigma units
is a better predictor of mispricing than simple rank.

Becker (2026) found NO outperforms YES at 69 of 99 price levels.
But price is a function of distance from mu_k in sigma units.
A bracket at 20¢ could be rank 3 or rank 4 depending on the day.
Distance from mu_k in sigma should be a more precise measure.
"""
import pandas as pd
import numpy as np
from pathlib import Path
from scipy import stats
from scipy.stats import norm

ROOT = Path(__file__).parent.parent.parent.parent
RAW = ROOT / "strategies" / "weather_model_error_lax_t24h" / "data" / "raw"
DATA = ROOT / "strategies" / "weather_model_error_lax_t24h" / "data" / "processed"
STRAT = ROOT / "strategies" / "distance_from_mu"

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

# Load mu_k and sigma_k
ml = pd.read_csv(DATA / "ml_dataset.csv")
ml['event_date'] = pd.to_datetime(ml['event_date'])
valid = valid.merge(ml[['event_date', 'mu_k', 'sigma_k']], on='event_date', how='left')

# For each bracket, compute distance from mu_k in sigma units
# E.g., a bracket at 72F when mu_k=70F and sigma_k=2F has z = (72-70)/2 = 1.0
# For between brackets: use the midpoint
# For greater: use floor_strike (the threshold)
# For less: use cap_strike (the threshold)
valid['bracket_center'] = np.where(
    valid['strike_type'] == 'between',
    (valid['floor_strike'] + valid['cap_strike']) / 2,
    np.where(
        valid['strike_type'] == 'greater',
        valid['floor_strike'],
        valid['cap_strike']
    )
)

# Distance from mu_k in sigma units
valid['z_distance'] = (valid['bracket_center'] - valid['mu_k']) / valid['sigma_k']

def maker_fee(price):
    return 0.25 * 0.07 * price * (1 - price)

def rank_brackets(group):
    group = group.sort_values('t24h_midpoint', ascending=False)
    group['rank'] = range(1, len(group) + 1)
    return group

valid = valid.groupby('event_date', group_keys=False).apply(rank_brackets)
valid = valid.sort_values('event_date').reset_index(drop=True)

print("=" * 70)
print("DISTANCE FROM MU_K vs RANK: PREDICTING MISPRICING")
print("=" * 70)

# 1. Compare z_distance to rank
print("\n1. MISPRICING BY Z-DISTANCE (sigma units from mu_k)")
print("-" * 50)

valid['z_q'] = pd.qcut(valid['z_distance'].clip(-3, 3), 7, labels=['<-2σ','-2σ','-1σ','0σ','+1σ','+2σ','>+2σ'], duplicates='drop')
print(f"  {'Z-Distance':>10} {'N':>5} {'Price':>7} {'Hit':>7} {'Edge':>8} {'E(pnl)':>10}")
for zq, grp in valid.groupby('z_q', observed=True):
    price = grp['t24h_midpoint'].mean()
    hit = grp['kalshi_won'].mean()
    edge = price - hit
    # Expected PnL of buying YES at ask
    epnl = grp.apply(lambda r: (1 - r['t24h_yes_ask']) if r['kalshi_won'] == 1 else -r['t24h_yes_ask'], axis=1).mean()
    print(f"  {zq:>10}: N={len(grp):4d}  {price:.3f}  {hit:.3f}  {edge:+8.4f}  {epnl*100:>+8.2f}¢")

# 2. Compare z_distance vs rank for our strategy
print("\n\n2. STRATEGY: sell longshots by z_distance, not by rank")
print("-" * 50)

# Strategy variants
variants = []

# By rank (old method)
for sell_rank in [3, 4]:
    buy = valid[valid['rank'] <= 2].copy()
    sell = valid[valid['rank'] >= sell_rank].copy()
    buy['net'] = buy.apply(lambda r: (1 - r['t24h_yes_ask']) if r['kalshi_won'] == 1 else -r['t24h_yes_ask'], axis=1) - buy['t24h_yes_ask'].apply(maker_fee)
    sell['net'] = sell.apply(lambda r: r['t24h_yes_bid'] if r['kalshi_won'] == 0 else -(1 - r['t24h_yes_bid']), axis=1) - sell['t24h_yes_bid'].apply(maker_fee)
    c = pd.concat([buy['net'], sell['net']])
    sh = c.mean() / c.std() * np.sqrt(365) if c.std() > 0 else 0
    variants.append((f"Buy R1-2, Sell R{sell_rank}+", len(c), c.sum()*100, sh))

# By z_distance (new method) - sell brackets with |z| > threshold
for z_thresh in [1.0, 1.5, 2.0]:
    buy = valid[valid['z_distance'].abs() <= z_thresh/2].copy()  # close to mu
    sell = valid[valid['z_distance'].abs() >= z_thresh].copy()   # far from mu
    
    buy['net'] = buy.apply(lambda r: (1 - r['t24h_yes_ask']) if r['kalshi_won'] == 1 else -r['t24h_yes_ask'], axis=1) - buy['t24h_yes_ask'].apply(maker_fee)
    sell['net'] = sell.apply(lambda r: r['t24h_yes_bid'] if r['kalshi_won'] == 0 else -(1 - r['t24h_yes_bid']), axis=1) - sell['t24h_yes_bid'].apply(maker_fee)
    
    if len(buy) > 0 and len(sell) > 0:
        c = pd.concat([buy['net'], sell['net']])
        sh = c.mean() / c.std() * np.sqrt(365) if c.std() > 0 else 0
        variants.append((f"Buy |z|<={z_thresh/2}, Sell |z|>={z_thresh}", len(c), c.sum()*100, sh))

# By z_distance + volume filter
z_thresh = 1.5
low_vol = valid['total_volume'] <= valid['total_volume'].median()
buy = valid[(valid['z_distance'].abs() <= z_thresh/2) & low_vol].copy()
sell = valid[(valid['z_distance'].abs() >= z_thresh) & low_vol].copy()
buy['net'] = buy.apply(lambda r: (1 - r['t24h_yes_ask']) if r['kalshi_won'] == 1 else -r['t24h_yes_ask'], axis=1) - buy['t24h_yes_ask'].apply(maker_fee)
sell['net'] = sell.apply(lambda r: r['t24h_yes_bid'] if r['kalshi_won'] == 0 else -(1 - r['t24h_yes_bid']), axis=1) - sell['t24h_yes_bid'].apply(maker_fee)
if len(buy) > 0 and len(sell) > 0:
    c = pd.concat([buy['net'], sell['net']])
    sh = c.mean() / c.std() * np.sqrt(365) if c.std() > 0 else 0
    variants.append((f"Z-dist + low vol", len(c), c.sum()*100, sh))

print(f"  {'Variant':<45s} {'N':>5} {'Net_PnL':>10} {'Sharpe':>8}")
print(f"  {'-'*45} {'-'*5} {'-'*10} {'-'*8}")
for name, n, pnl, sh in sorted(variants, key=lambda x: x[3], reverse=True):
    print(f"  {name:<45s} {n:5d} ${pnl:>+8.2f} {sh:>+7.2f}")

# 3. Is there a clean way to trade just the edges (|z| large)?
print(f"\n\n3. SIMPLE EDGE TRADE: Buy NO on |z| >= 1.5 (longshot brackets)")
print("-" * 50)

for vol_label, vol_mask in [
    ("All volume", slice(None)),
    ("Low volume", valid['total_volume'] <= valid['total_volume'].median()),
    ("High volume", valid['total_volume'] > valid['total_volume'].median()),
]:
    sub = valid.iloc[vol_mask] if isinstance(vol_mask, slice) else valid[vol_mask]
    edges = sub[sub['z_distance'].abs() >= 1.5].copy()
    if len(edges) < 5:
        continue
    edges['net'] = edges.apply(lambda r: r['t24h_yes_bid'] if r['kalshi_won'] == 0 else -(1 - r['t24h_yes_bid']), axis=1) - edges['t24h_yes_bid'].apply(maker_fee)
    total = edges['net'].sum()
    sh = edges['net'].mean() / edges['net'].std() * np.sqrt(365) if edges['net'].std() > 0 else 0
    t, p = stats.ttest_1samp(edges['net'], 0)
    print(f"  {vol_label:15s}: N={len(edges):4d}  Net=${total*100:+8.2f}  Sharpe={sh:+.2f}  p={p:.4f}")
