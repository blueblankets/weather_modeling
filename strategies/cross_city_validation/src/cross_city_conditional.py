"""
cross_city_conditional.py
=========================
Run conditional variants of the volatility curve trade across all 20 cities.

Computes implied sigma_k by fitting bracket midpoints to a normal CDF.
Then splits on low vs high sigma, tight vs wide spread, etc.
"""

import pandas as pd
import numpy as np
from pathlib import Path
from scipy import stats
from scipy.optimize import minimize_scalar
import json, warnings
warnings.filterwarnings('ignore')

ROOT = Path(__file__).parent.parent.parent.parent
DATA = ROOT / "data" / "processed"
OUT = ROOT / "strategies" / "cross_city_validation"

df = pd.read_csv(DATA / "kalshi_allcities_t24h_2026_with_ground_truth.csv")
df['event_date'] = pd.to_datetime(df['event_date'])
df['event_date_str'] = df['event_date'].dt.date.astype(str)

def maker_fee(price):
    return 0.25 * 0.07 * price * (1 - price)

def estimate_sigma_k(event_df):
    """Estimate sigma_k from bracket midpoints using normal CDF fitting."""
    # Sort ascending by midpoint (lowest price = most extreme tail first)
    sorted_asc = event_df.sort_values('t24h_midpoint', ascending=True).reset_index(drop=True)
    sorted_asc['cum_price'] = sorted_asc['t24h_midpoint'].cumsum()
    
    # Estimate mu from the rank-1 bracket center
    sorted_desc = event_df.sort_values('t24h_midpoint', ascending=False).reset_index(drop=True)
    r1 = sorted_desc.iloc[0]
    if r1['strike_type'] == 'between' and pd.notna(r1['floor_strike']) and pd.notna(r1['cap_strike']):
        mu_est = (r1['floor_strike'] + r1['cap_strike']) / 2
    elif r1['strike_type'] == 'greater' and pd.notna(r1['floor_strike']):
        mu_est = r1['floor_strike'] + 1.0  # slightly above threshold
    elif r1['strike_type'] == 'less' and pd.notna(r1['cap_strike']):
        mu_est = r1['cap_strike'] - 1.0  # slightly below threshold
    else:
        return None, None
    
    def normal_cdf(x, mu, sigma):
        return stats.norm.cdf(x, mu, sigma)
    
    def rmse_sigma(sigma):
        if sigma <= 0:
            return 1e6
        total_err = 0.0
        n = 0
        for _, row in sorted_asc.iterrows():
            target = row['cum_price']
            if row['strike_type'] == 'between' and pd.notna(row['cap_strike']):
                model = normal_cdf(row['cap_strike'], mu_est, sigma)
            elif row['strike_type'] == 'less' and pd.notna(row['cap_strike']):
                model = normal_cdf(row['cap_strike'], mu_est, sigma)
            elif row['strike_type'] == 'greater' and pd.notna(row['floor_strike']):
                model = normal_cdf(row['floor_strike'], mu_est, sigma)
                # For greater, cumulative starts from the right: 
                # P(X <= floor) = 1 - P(X > floor) = 1 - midpoint
                # But we want cumulative from left, so use same formula
            else:
                continue
            total_err += (target - model) ** 2
            n += 1
        if n < 3:  # need minimum brackets
            return 1e6
        return total_err / n
    
    # Search sigma in reasonable range for daily temps: 0.5 to 6.0 F
    result = minimize_scalar(rmse_sigma, bounds=(0.3, 6.0), method='bounded')
    if result.success:
        return result.x, mu_est
    return None, mu_est

# Compute sigma_k
print("Computing sigma_k for each event (this may take a minute)...")
sigma_records = []
failed = 0
for (city, event_date_str), grp in df.groupby(['city', 'event_date_str']):
    sigma_k, mu_k = estimate_sigma_k(grp)
    if sigma_k is not None:
        sigma_records.append({
            'city': city,
            'event_date_str': event_date_str,
            'sigma_k': sigma_k,
            'mu_k': mu_k,
        })
    else:
        failed += 1

sigma_df = pd.DataFrame(sigma_records)
print(f"Computed sigma_k for {len(sigma_df)} events (failed: {failed})")
print(f"Sigma_k: mean={sigma_df['sigma_k'].mean():.2f}F, median={sigma_df['sigma_k'].median():.2f}F")
print(f"Range: {sigma_df['sigma_k'].min():.2f}F to {sigma_df['sigma_k'].max():.2f}F")
print(f"Cities with data: {sigma_df['city'].nunique()}")

# Merge sigma_k back
df = df.merge(sigma_df, on=['city', 'event_date_str'], how='left')
original_len = len(df)
df = df.dropna(subset=['sigma_k'])
print(f"Dropped {original_len - len(df)} rows without sigma_k")

# Rank brackets
def rank_brackets(group):
    group = group.sort_values('t24h_midpoint', ascending=False)
    group['rank'] = range(1, len(group) + 1)
    return group

# Must group by (city, event_date) — not just event_date — because each
# date has brackets from all 20 cities. Mixing them would produce wrong ranks.
df = df.groupby(['city', 'event_date'], group_keys=False).apply(rank_brackets)
df['won'] = (df['result'] == 'yes').astype(int)
df['spread'] = df['t24h_yes_ask'] - df['t24h_yes_bid']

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
    total = combined.sum()
    n = len(combined)
    avg = combined.mean()
    std = combined.std()
    sharpe = avg / std * np.sqrt(365) if std > 0 else 0
    t, p = stats.ttest_1samp(combined, 0)
    win_rate = (combined > 0).mean()
    cities = subset['city'].nunique()
    events = subset['event_date'].nunique()
    
    print(f"  {label:50s}: N={n:5d}  PnL=\${total*100:+8.2f}  Sharpe={sharpe:+5.2f}  p={p:.4f}  WR={win_rate:.2f}  ev={events} ci={cities}")
    return {
        'label': label.strip(),
        'n_legs': n,
        'n_events': int(events),
        'n_cities': int(cities),
        'pnl_cents': round(total * 100, 2),
        'sharpe': round(sharpe, 3),
        'p_value': round(p, 4),
        'win_rate': round(win_rate, 4),
    }

print("\n" + "=" * 80)
print("CONDITIONAL STRATEGY RESULTS")
print("=" * 80)

results = []

# 1. Baseline
results.append(run_vol_trade(df, "All data (baseline)"))

# 2. Low sigma_k vs high sigma_k (per-city median split)
city_sigma_med = df.groupby('city')['sigma_k'].median().to_dict()
df['low_sigma'] = df['sigma_k'] <= df['city'].map(city_sigma_med)

results.append(run_vol_trade(df[df['low_sigma']], "Low sigma (below city median)"))
results.append(run_vol_trade(df[~df['low_sigma']], "High sigma (above city median)"))

# 3. By spread (median split across all data)
df['tight_spread'] = df['spread'] <= df['spread'].median()
results.append(run_vol_trade(df[df['tight_spread']], "Tight spread (below median)"))
results.append(run_vol_trade(df[~df['tight_spread']], "Wide spread (above median)"))

# 4. Combined
results.append(run_vol_trade(df[df['tight_spread'] & df['low_sigma']], "Tight spread + low sigma"))
results.append(run_vol_trade(df[~df['tight_spread'] & df['low_sigma']], "Wide spread + low sigma"))

# 5. By volume
df['high_volume'] = df['total_volume'] > df['total_volume'].median()
results.append(run_vol_trade(df[df['high_volume']], "High volume (above median)"))
results.append(run_vol_trade(df[~df['high_volume']], "Low volume (below median)"))

# 6. High volume + tight spread
results.append(run_vol_trade(df[df['high_volume'] & df['tight_spread']], "High vol + tight spread"))

# 7. Liquid cities subset (avg spread < 2.5¢)
city_avg_spread = df.groupby('city')['spread'].mean()
liquid = city_avg_spread[city_avg_spread < 0.025].index.tolist()
print(f"\nLiquid cities (spread < 2.5¢): {liquid}")
results.append(run_vol_trade(df[df['city'].isin(liquid)], "Liquid cities (spread < 2.5¢) only"))

# 8. Very liquid (spread < 2.0¢)
very_liquid = city_avg_spread[city_avg_spread < 0.020].index.tolist()
print(f"Very liquid (spread < 2.0¢): {very_liquid}")
results.append(run_vol_trade(df[df['city'].isin(very_liquid)], "Very liquid (spread < 2.0¢) only"))

# 9. Liquid + low sigma
results.append(run_vol_trade(df[df['city'].isin(liquid) & df['low_sigma']], "Liquid + low sigma"))

# 10. By sigma_k quartiles
q1 = df['sigma_k'].quantile(0.25)
q2 = df['sigma_k'].quantile(0.50)
q3 = df['sigma_k'].quantile(0.75)
print(f"\nSigma_k quartiles: Q1={q1:.2f} Q2={q2:.2f} Q3={q3:.2f}")
results.append(run_vol_trade(df[df['sigma_k'] <= q1], "Sigma_k Q1 (lowest)"))
results.append(run_vol_trade(df[(df['sigma_k'] > q1) & (df['sigma_k'] <= q2)], "Sigma_k Q2"))
results.append(run_vol_trade(df[(df['sigma_k'] > q2) & (df['sigma_k'] <= q3)], "Sigma_k Q3"))
results.append(run_vol_trade(df[df['sigma_k'] > q3], "Sigma_k Q4 (highest)"))

# Save
out_path = OUT / 'conditional_results.json'
with open(out_path, 'w') as f:
    json.dump(results, f, indent=2)
print(f"\nSaved to {out_path}")
