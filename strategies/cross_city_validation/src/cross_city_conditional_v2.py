"""
cross_city_conditional_v2.py
============================
Corrected conditional analysis.
Key fixes vs v1:
- group ranking by (city, event_date) not just event_date
- Instead of estimating sigma_k (unreliable with 6 brackets), 
  use city-level realized sigma as a proxy for volatility regime
- Test: low-spread subset, high-volatility cities, etc.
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

# Rank brackets within each city-event
def rank_brackets(group):
    group = group.sort_values('t24h_midpoint', ascending=False)
    group['rank'] = range(1, len(group) + 1)
    return group

df = df.groupby(['city', 'event_date'], group_keys=False).apply(rank_brackets)
df['won'] = (df['result'] == 'yes').astype(int)
df['spread'] = df['t24h_yes_ask'] - df['t24h_yes_bid']

# Compute per-city stats
city_spread = df.groupby('city')['spread'].mean()
city_events = df.groupby('city')['event_date'].nunique()

# High-volatility cities (largest std of actual_temp per city)
city_vol = df.groupby('city')['actual_temp'].std()
print(f"City realized sigma range: {city_vol.min():.2f}F ({city_vol.idxmin()}) to {city_vol.max():.2f}F ({city_vol.idxmax()})")
print(f"City avg spread range: {city_spread.min()*100:.2f}¢ ({city_spread.idxmin()}) to {city_spread.max()*100:.2f}¢ ({city_spread.idxmax()})")

# Classify cities
high_vol = city_vol[city_vol > city_vol.median()].index.tolist()
low_vol = city_vol[city_vol <= city_vol.median()].index.tolist()
tight_spread_cities = city_spread[city_spread < 0.025].index.tolist()
wide_spread_cities = city_spread[city_spread >= 0.025].index.tolist()

print(f"\nHigh-vol cities (>median): {high_vol}")
print(f"Low-vol cities (<=median): {low_vol}")
print(f"Tight-spread cities (<2.5¢): {tight_spread_cities}")
print(f"Wide-spread cities (>=2.5¢): {wide_spread_cities}")

def run_vol_trade(subset, label):
    buy_r1 = subset[subset['rank'] == 1].copy()
    sell_r3plus = subset[subset['rank'] >= 3].copy()
    
    buy_r1['pnl'] = buy_r1.apply(
        lambda r: (1 - r['t24h_yes_ask']) - maker_fee(r['t24h_yes_ask']) if r['won'] == 1
        else -r['t24h_yes_ask'] - maker_fee(r['t24h_yes_ask']), axis=1
    )
    sell_r3plus['pnl'] = sell_r3plus.apply(
        lambda r: r['t24h_yes_bid'] - maker_fee(r['t24h_yes_bid']) if r['won'] == 0
        else -(1 - r['t24h_yes_bid']) - maker_fee(r['t24h_yes_bid']), axis=1
    )
    
    combined = pd.concat([buy_r1['pnl'], sell_r3plus['pnl']])
    total_pnl = combined.sum()
    n = len(combined)
    avg = combined.mean()
    std = combined.std()
    sharpe = avg / std * np.sqrt(365) if std > 0 else 0
    t, p = stats.ttest_1samp(combined, 0)
    win_rate = (combined > 0).mean()
    cities = subset['city'].nunique()
    events = subset['event_date'].nunique()
    
    # Buy/sell decomposition
    buy_pnl = buy_r1['pnl'].sum()
    sell_pnl = sell_r3plus['pnl'].sum()
    
    print(f"  {label:55s}: N={n:5d}  PnL=\${total_pnl*100:+8.2f}  Sharpe={sharpe:+5.2f}  p={p:.4f}  WR={win_rate:.2f}  "
          f"buy=\${buy_pnl*100:+6.2f} sell=\${sell_pnl*100:+6.2f}  cities={cities}")
    return {
        'label': label.strip(),
        'n_legs': n,
        'n_events': int(events),
        'n_cities': int(cities),
        'pnl_cents': round(total_pnl * 100, 2),
        'buy_pnl_cents': round(buy_pnl * 100, 2),
        'sell_pnl_cents': round(sell_pnl * 100, 2),
        'sharpe': round(sharpe, 3),
        'p_value': round(p, 4),
        'win_rate': round(win_rate, 4),
    }

print("\n" + "=" * 90)
print("CONDITIONAL VOLATILITY TRADE RESULTS")
print("=" * 90)

results = []

# 1. Baseline
results.append(run_vol_trade(df, "All data (baseline)"))

# 2. By city volatility regime
results.append(run_vol_trade(df[df['city'].isin(high_vol)], "High-volatility cities"))
results.append(run_vol_trade(df[df['city'].isin(low_vol)], "Low-volatility cities"))

# 3. By spread tier
results.append(run_vol_trade(df[df['city'].isin(tight_spread_cities)], "Tight-spread cities (<2.5¢)"))
results.append(run_vol_trade(df[df['city'].isin(wide_spread_cities)], "Wide-spread cities (>=2.5¢)"))

# 4. Combined: vol x spread
hv_tight = df[df['city'].isin(high_vol) & df['city'].isin(tight_spread_cities)]
results.append(run_vol_trade(hv_tight, "High vol + tight spread"))
lv_tight = df[df['city'].isin(low_vol) & df['city'].isin(tight_spread_cities)]
results.append(run_vol_trade(lv_tight, "Low vol + tight spread"))
hv_wide = df[df['city'].isin(high_vol) & df['city'].isin(wide_spread_cities)]
results.append(run_vol_trade(hv_wide, "High vol + wide spread"))
lv_wide = df[df['city'].isin(low_vol) & df['city'].isin(wide_spread_cities)]
results.append(run_vol_trade(lv_wide, "Low vol + wide spread"))

# 5. Per-bracket-level spread filters (not by city)
df['tight_spread_leg'] = df['spread'] <= df['spread'].median()
results.append(run_vol_trade(df[df['tight_spread_leg']], "Tight leg-level spread (below median spread)"))
results.append(run_vol_trade(df[~df['tight_spread_leg']], "Wide leg-level spread (above median spread)"))

# 6. Volume filters
df['high_vol_leg'] = df['total_volume'] > df['total_volume'].median()
results.append(run_vol_trade(df[df['high_vol_leg']], "High leg-level volume (above median)"))
results.append(run_vol_trade(df[~df['high_vol_leg']], "Low leg-level volume (below median)"))

# 7. Top performing individual cities
best_cities = ['Houston', 'Los Angeles', 'Miami', 'Las Vegas', 'Denver']
results.append(run_vol_trade(df[df['city'].isin(best_cities)], f"Best 5 cities: {', '.join(best_cities)}"))

# 8. Worst cities (exclude)
worst_cities = ['New Orleans', 'San Antonio', 'Oklahoma City', 'Washington DC', 'Seattle']
excl_worst = df[~df['city'].isin(worst_cities)]
results.append(run_vol_trade(excl_worst, "Excluding worst 5 cities"))

# Save
out_path = OUT / 'conditional_results_v2.json'
with open(out_path, 'w') as f:
    json.dump(results, f, indent=2)
print(f"\nSaved to {out_path}")
