"""
weather_model_strategy.py
=========================
Combine weather ensemble predictions with the proven low-volume tail selling strategy.

Two approaches:
1. **Directional overlay**: When our ensemble says the market is significantly wrong
   on a specific bracket (e.g., warm-side bracket too expensive when ensemble says cooler),
   increase the tail selling on that side.
2. **Conditional filter**: Only sell tails on events where our ensemble disagrees
   with the market's implied temp by more than a threshold.

Hypothesis: When the ensemble is more accurate than the market (as in KLAX),
the tail mispricing is larger because the market has two problems: (a) wrong center,
(b) too-wide tails.
"""

import pandas as pd, numpy as np, os, json
from pathlib import Path
from scipy import stats
import warnings
warnings.filterwarnings('ignore')

ROOT = Path(r"E:\Projects\kalshi_weather_agent_loops")
DATA = ROOT / "data" / "processed"
EXT = ROOT / "data" / "external"
OUT = ROOT / "strategies" / "weather_modeling"
OUT.mkdir(parents=True, exist_ok=True)

# ============================================================
# Load all data
# ============================================================
kdf = pd.read_csv(DATA / "kalshi_allcities_t24h_2026_with_ground_truth.csv")
kdf['event_date'] = pd.to_datetime(kdf['event_date'])

# Station map
station_map = {
    'KLAX':'KLAX','KNYC':'KNYC','KMDW':'KORD',
    'KMIA':'KMIA','KDEN':'KDEN','KPHL':'KPHL',
    'KAUS':None,'KHOU':'KHOU','KDFW':None,
    'KATL':'KATL','KSEA':'KSEA','KPHX':'KPHX',
    'KBOS':'KBOS','KDCA':'KDCA','KSFO':'KSFO',
    'KOKC':None,'KMSY':None,'KLAS':None,
    'KMSP':None,'KSAT':None,
}

# Load market vs ensemble comparison
mve = pd.read_csv(OUT / "market_vs_ensemble.csv")
mve['event_date'] = pd.to_datetime(mve['event_date'])

# Merge with full Kalshi bracket data
kdf_mve = kdf.merge(
    mve[['city','event_date','ridge_pred','mu_k','ridge_advantage','disc','signal']],
    on=['city', 'event_date'],
    how='inner'
)

print(f"Merged Kalshi + ensemble: {len(kdf_mve)} rows, {kdf_mve['city'].nunique()} cities")

# Rank brackets
def rank_brackets(g):
    g = g.sort_values('t24h_midpoint', ascending=False)
    g['rank'] = range(1, len(g) + 1)
    return g

kdf_mve = kdf_mve.groupby(['city', 'event_date'], group_keys=False).apply(rank_brackets)
kdf_mve['won'] = (kdf_mve['result'] == 'yes').astype(int)

def maker_fee(p):
    return 0.25 * 0.07 * p * (1 - p)

def sell_tail_pnl(r):
    if r['won'] == 0:
        return r['t24h_yes_bid'] - maker_fee(r['t24h_yes_bid'])
    else:
        return -(1 - r['t24h_yes_bid']) - maker_fee(r['t24h_yes_bid'])

# ============================================================
# Strategy 1: Conditional on discrepancy direction
# ============================================================
print("\n" + "=" * 60)
print("STRATEGY 1: DIRECTIONAL TAIL SELLING CONDITIONAL ON DISCREPANCY")
print("=" * 60)

vol_med = kdf_mve['total_volume'].median()

# When ridge says warmer than market (disc > 0): market too cold -> buy warm, sell less side
# When ridge says cooler than market (disc < 0): market too warm -> sell warm side more aggressively

for disc_label, disc_cond in [
    ("Ridge >> Market (disc > 1F)", kdf_mve['disc'] > 1.0),
    ("Ridge > Market (disc 0.5 to 1F)", (kdf_mve['disc'] > 0.5) & (kdf_mve['disc'] <= 1.0)),
    ("Close (|disc| < 0.5F)", kdf_mve['disc'].abs() < 0.5),
    ("Market > Ridge (disc -0.5 to -1F)", (kdf_mve['disc'] < -0.5) & (kdf_mve['disc'] >= -1.0)),
    ("Market >> Ridge (disc < -1F)", kdf_mve['disc'] < -1.0),
]:
    sub = kdf_mve[disc_cond & (kdf_mve['total_volume'] <= vol_med)]
    sell = sub[sub['rank'] == 3].copy()
    if len(sell) < 20:
        print(f"  {disc_label:35s}: N={len(sell):4d} — too few")
        continue
    sell['pnl'] = sell.apply(sell_tail_pnl, axis=1)
    total = sell['pnl'].sum()
    n = len(sell)
    avg = sell['pnl'].mean()
    std = sell['pnl'].std()
    sh = avg / std * np.sqrt(365) if std > 0 else 0
    t, p = stats.ttest_1samp(sell['pnl'], 0)
    wr = (sell['pnl'] > 0).mean()
    print(f"  {disc_label:35s}: N={n:5d}  PnL=\${total*100:+8.2f}  Sharpe={sh:+5.2f}  p={p:.4f}  WR={wr:.2f}")

# ============================================================
# Strategy 2: Only trade in cities where ensemble beats the market
# ============================================================
print("\n" + "=" * 60)
print("STRATEGY 2: ENSEMBLE-ADVANTAGE CITIES ONLY")
print("=" * 60)

# Cities where ridge_advantage > 0 (ensemble beats market on avg)
adv_cities = ['Los Angeles', 'Atlanta', 'Boston', 'Miami', 'New York City']  # from the per-city analysis
for label, cities_list in [
    ("Advantage cities (ridge beats market)", adv_cities),
    ("LA only (strongest advantage)", ['Los Angeles']),
    ("Disadvantage cities", [c for c in kdf_mve['city'].unique() if c not in adv_cities]),
]:
    sub = kdf_mve[kdf_mve['city'].isin(cities_list) & (kdf_mve['total_volume'] <= vol_med)]
    sell = sub[sub['rank'] == 3].copy()
    if len(sell) < 20:
        print(f"  {label:45s}: N={len(sell):4d} — too few")
        continue
    sell['pnl'] = sell.apply(sell_tail_pnl, axis=1)
    total = sell['pnl'].sum()
    n = len(sell)
    avg = sell['pnl'].mean()
    std = sell['pnl'].std()
    sh = avg / std * np.sqrt(365) if std > 0 else 0
    t, p = stats.ttest_1samp(sell['pnl'], 0)
    wr = (sell['pnl'] > 0).mean()
    print(f"  {label:45s}: N={n:5d}  PnL=\${total*100:+8.2f}  Sharpe={sh:+5.2f}  p={p:.4f}  WR={wr:.2f}")

# ============================================================
# Strategy 3: Selectively trade on side where ensemble disagrees
# ============================================================
print("\n" + "=" * 60)
print("STRATEGY 3: SIDE-SPECIFIC TAIL SELLING")
print("=" * 60)

# When disc > 0 (ridge > market, market too cold): 
# Market underprices warm side -> warm brackets are too cheap -> buy warm, sell cool side
# When disc < 0 (market > ridge, market too warm):
# Market overprices warm side -> warm brackets too expensive -> sell warm side harder

for disc_label, disc_cond, side_label in [
    ("Disc > 1 (mkt too cold)", kdf_mve['disc'] > 1.0, "greater"),  # sell greater = sell warm^2
    ("Disc > 1 (mkt too cold)", kdf_mve['disc'] > 1.0, "less"),
    ("Disc < -1 (mkt too warm)", kdf_mve['disc'] < -1.0, "greater"),  # sell greater hard
    ("Disc < -1 (mkt too warm)", kdf_mve['disc'] < -1.0, "less"),
]:
    sub = kdf_mve[disc_cond & (kdf_mve['total_volume'] <= vol_med)]
    sub = sub[sub['strike_type'] == side_label]
    # Sell rank 3 and above
    sell = sub[sub['rank'] >= 3].copy()
    if len(sell) < 10:
        continue
    sell['pnl'] = sell.apply(sell_tail_pnl, axis=1)
    total = sell['pnl'].sum()
    n = len(sell)
    avg = sell['pnl'].mean()
    std = sell['pnl'].std()
    sh = avg / std * np.sqrt(365) if std > 0 else 0
    t, p = stats.ttest_1samp(sell['pnl'], 0)
    wr = (sell['pnl'] > 0).mean()
    print(f"  {disc_label:30s} sell {side_label:8s}: N={n:4d}  PnL=\${total*100:+8.2f}  Sharpe={sh:+5.2f}  p={p:.4f}  WR={wr:.2f}")

# ============================================================
# Strategy 4: Combined — best city + high discrepancy
# ============================================================
print("\n" + "=" * 60)
print("STRATEGY 4: BEST CITY + HIGH DISCREPANCY")
print("=" * 60)

for label, city_filter in [
    ("LA + |disc| > 1F", ['Los Angeles']),
    ("LA + ATL + disc>1", ['Los Angeles', 'Atlanta']),
    ("Advantage cities + disc>1", adv_cities),
]:
    sub = kdf_mve[
        (kdf_mve['city'].isin(city_filter)) &
        (kdf_mve['disc'].abs() > 1.0) &
        (kdf_mve['total_volume'] <= vol_med)
    ]
    sell = sub[sub['rank'] == 3].copy()
    if len(sell) < 10:
        print(f"  {label:35s}: N={len(sell):4d} — too few")
        continue
    sell['pnl'] = sell.apply(sell_tail_pnl, axis=1)
    total = sell['pnl'].sum()
    n = len(sell)
    avg = sell['pnl'].mean()
    std = sell['pnl'].std()
    sh = avg / std * np.sqrt(365) if std > 0 else 0
    t, p = stats.ttest_1samp(sell['pnl'], 0)
    wr = (sell['pnl'] > 0).mean()
    print(f"  {label:35s}: N={n:4d}  PnL=\${total*100:+8.2f}  Sharpe={sh:+5.2f}  p={p:.4f}  WR={wr:.2f}")

print("\nDone.")
