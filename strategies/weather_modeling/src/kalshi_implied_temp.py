"""
kalshi_implied_temp.py
======================
Compute Kalshi's implied temperature (mu_k) from bracket prices for each city-event,
then compare against our ridge ensemble prediction.

The goal: find events where the ensemble model is significantly more accurate
than the market's implied temperature, creating a potential trading edge.

Key metric: advantage = |market_error| - |ensemble_error| (positive = ensemble better)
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
# 1. Load Kalshi multi-city data and compute mu_k per event
# ============================================================
print("Computing Kalshi implied temperature (mu_k)...")

kdf = pd.read_csv(DATA / "kalshi_allcities_t24h_2026_with_ground_truth.csv")
kdf['event_date'] = pd.to_datetime(kdf['event_date'])

def estimate_mu_k(event_df):
    """Estimate the market's implied mean temperature (mu_k) from bracket prices.
    
    The bracket with the highest midpoint price (Rank 1) is the most likely bracket.
    For a 'between' bracket, mu_k is at (floor+cap)/2.
    For 'greater' brackets: mu_k is slightly above the floor.
    For 'less' brackets: mu_k is slightly below the cap.
    """
    sorted_event = event_df.sort_values('t24h_midpoint', ascending=False)
    r1 = sorted_event.iloc[0]
    
    if r1['strike_type'] == 'between' and pd.notna(r1['floor_strike']) and pd.notna(r1['cap_strike']):
        return (r1['floor_strike'] + r1['cap_strike']) / 2
    elif r1['strike_type'] == 'greater' and pd.notna(r1['floor_strike']):
        return r1['floor_strike'] + 0.5
    elif r1['strike_type'] == 'less' and pd.notna(r1['cap_strike']):
        return r1['cap_strike'] - 0.5
    return None

# Compute mu_k for every city-event
mu_k_records = []
for (city, event_date), grp in kdf.groupby(['city', 'event_date']):
    mu_k = estimate_mu_k(grp)
    if mu_k is not None:
        mu_k_records.append({
            'city': city,
            'event_date': event_date,
            'mu_k': mu_k,
            'actual_temp': grp['actual_temp'].iloc[0],
            'nws_station': grp['nws_station'].iloc[0],
        })

mu_df = pd.DataFrame(mu_k_records)
print(f"Computed mu_k for {len(mu_df)} events ({mu_df['city'].nunique()} cities)")

# Market error
mu_df['market_error'] = mu_df['actual_temp'] - mu_df['mu_k']
mu_df['market_error_abs'] = mu_df['market_error'].abs()

print(f"  Mean market |error|: {mu_df['market_error_abs'].mean():.2f}F")
print(f"  Mean market bias: {mu_df['market_error'].mean():+.2f}F")
print(f"  Market error std: {mu_df['market_error'].std():.2f}F")

# ============================================================
# 2. Load Ridge ensemble predictions
# ============================================================
print("\nLoading Ridge ensemble predictions...")

# Load ensemble results from weather_model_improvement
# We need to re-run the ridge predictions and save them event-level
# First load the merged model data
model_df = pd.read_csv(OUT / "merged_model_data.csv")
model_df['date'] = pd.to_datetime(model_df['date'])
model_df2026 = model_df[model_df['date'].dt.year == 2026].copy()

# Station mapping
station_map = {
    'KLAX':'KLAX','KNYC':'KNYC','KMDW':'KORD',
    'KMIA':'KMIA','KDEN':'KDEN','KPHL':'KPHL',
    'KAUS':None,'KHOU':'KHOU','KDFW':None,
    'KATL':'KATL','KSEA':'KSEA','KPHX':'KPHX',
    'KBOS':'KBOS','KDCA':'KDCA','KSFO':'KSFO',
    'KOKC':None,'KMSY':None,'KLAS':None,
    'KMSP':None,'KSAT':None,
}

# Load ridge coefficients from saved results
with open(OUT / "ensemble_results.json") as f:
    ens_results = json.load(f)

ridge_coefs = ens_results.get('ridge_coefficients', {})

# Apply ridge models to 2026 data
model_df2026['ridge_pred'] = np.nan

for st, grp in model_df2026.groupby('station'):
    if st not in ridge_coefs:
        continue
    coef = ridge_coefs[st]
    sub = grp.dropna(subset=['temp_gfs_seamless_f', 'temp_icon_global_f', 'temp_gem_global_f'])
    if len(sub) < 5:
        continue
    X = sub[['temp_gfs_seamless_f', 'temp_icon_global_f', 'temp_gem_global_f']].values
    preds = X[:, 0] * coef['gfs'] + X[:, 1] * coef['icon'] + X[:, 2] * coef['gem'] + coef['intercept']
    model_df2026.loc[sub.index, 'ridge_pred'] = preds

# ============================================================
# 3. Merge mu_k with ridge predictions
# ============================================================
print("\nMerging market implied temp with ensemble predictions...")

# Map mu_df to station
mu_df['om_station'] = mu_df['nws_station'].map(station_map)

# Merge
merged = mu_df.merge(
    model_df2026[['station', 'date', 'ridge_pred', 'temp_gfs_seamless_f', 'model_mean_f', 'model_spread']],
    left_on=['om_station', 'event_date'],
    right_on=['station', 'date'],
    how='inner'
)

print(f"Merged: {len(merged)} events ({merged['city'].nunique()} cities)")

# ============================================================
# 4. Compare errors: market vs ensemble
# ============================================================
print("\n" + "=" * 60)
print("MARKET vs ENSEMBLE ERROR COMPARISON")
print("=" * 60)

merged['market_err'] = merged['actual_temp'] - merged['mu_k']
merged['ridge_err'] = merged['actual_temp'] - merged['ridge_pred']
merged['gfs_err'] = merged['actual_temp'] - merged['temp_gfs_seamless_f']
merged['ridge_advantage'] = merged['market_err'].abs() - merged['ridge_err'].abs()
merged['gfs_advantage'] = merged['market_err'].abs() - merged['gfs_err'].abs()

print(f"\n  Market |error|: {merged['market_err'].abs().mean():.2f}F")
print(f"  Ridge  |error|: {merged['ridge_err'].abs().mean():.2f}F")
print(f"  GFS    |error|: {merged['gfs_err'].abs().mean():.2f}F")
print(f"\n  Ridge advantage over market: {merged['ridge_advantage'].mean():+.3f}F")
print(f"  GFS advantage over market:   {merged['gfs_advantage'].mean():+.3f}F")

t_stat, p_val = stats.ttest_1samp(merged['ridge_advantage'], 0)
print(f"  H0: mean ridge_advantage = 0 -> t={t_stat:.3f}, p={p_val:.4f}")
print(f"  Significant at 5%: {'YES' if p_val < 0.05 else 'NO'}")

# Per city
print("\nPer city:")
city_results = []
for city, grp in merged.groupby('city'):
    mkt_err = grp['market_err'].abs().mean()
    rdg_err = grp['ridge_err'].abs().mean()
    adv = grp['ridge_advantage'].mean()
    t, p = stats.ttest_1samp(grp['ridge_advantage'], 0)
    n = len(grp)
    print(f"  {city:20s}: market_MAE={mkt_err:.2f}F  ridge_MAE={rdg_err:.2f}F  adv={adv:+.3f}F  p={p:.4f}  N={n}")
    city_results.append({
        'city': city,
        'market_mae': round(mkt_err, 3),
        'ridge_mae': round(rdg_err, 3),
        'ridge_advantage': round(adv, 3),
        'p_value': round(p, 4),
        'n': n,
    })

# Where is the advantage biggest?
print("\n  Top quartile by ridge_advantage:")
top = merged.nlargest(len(merged)//4, 'ridge_advantage')
print(f"    Mean advantage: {top['ridge_advantage'].mean():.3f}F")
print(f"    Mean market |err|: {top['market_err'].abs().mean():.2f}F")
print(f"    Mean ridge |err|: {top['ridge_err'].abs().mean():.2f}F")

# Does model_spread predict advantage?
print("\n  Model spread as advantage predictor:")
high_spread = merged[merged['model_spread'] > merged['model_spread'].median()]
low_spread = merged[merged['model_spread'] <= merged['model_spread'].median()]
print(f"    High spread: adv={high_spread['ridge_advantage'].mean():+.3f}F, N={len(high_spread)}")
print(f"    Low spread:  adv={low_spread['ridge_advantage'].mean():+.3f}F, N={len(low_spread)}")

# ============================================================
# 5. Build a simple trading signal
# ============================================================
print("\n" + "=" * 60)
print("TRADING SIGNAL: Market vs Ensemble")
print("=" * 60)

# The idea: if the market's implied temp is too high (mu_k > ridge_pred + threshold)
# and the ensemble is historically more accurate, we should sell warm-side brackets.
# Conversely, if mu_k is too low, buy warm-side.

merged['signal'] = np.where(
    merged['ridge_pred'] - merged['mu_k'] > 0.5, 'BUY_WARM',  # market too cold
    np.where(
        merged['mu_k'] - merged['ridge_pred'] > 0.5, 'SELL_WARM',  # market too warm
        'NO_SIGNAL'
    )
)

# Evaluate: when signal is SELL_WARM, does the actual tend to be cooler?
for signal in ['BUY_WARM', 'SELL_WARM', 'NO_SIGNAL']:
    sub = merged[merged['signal'] == signal]
    if len(sub) < 5:
        continue
    actual = sub['actual_temp'].mean()
    market = sub['mu_k'].mean()
    ridge = sub['ridge_pred'].mean()
    print(f"  {signal:15s}: N={len(sub):4d}  actual={actual:.1f}F  market={market:.1f}F  ridge={ridge:.1f}F  market_err={sub['market_err'].mean():+.2f}F")

# More granular: decile by discrepancy
merged['disc'] = merged['ridge_pred'] - merged['mu_k']
merged['disc_decile'] = pd.qcut(merged['disc'], 10, labels=False, duplicates='drop')

print("\n  By discrepancy decile (ridge - market mu_k):")
for d in sorted(merged['disc_decile'].unique()):
    sub = merged[merged['disc_decile'] == d]
    lo = sub['disc'].min()
    hi = sub['disc'].max()
    mkt_err = sub['market_err'].mean()
    n = len(sub)
    print(f"    Decile {d}: disc=[{lo:.2f}, {hi:.2f}]  market_err={mkt_err:+.2f}F  N={n}")

# Save
merged_out = merged[['city','event_date','mu_k','actual_temp','ridge_pred','model_spread',
                     'market_err','ridge_err','ridge_advantage','signal','disc']].copy()
merged_out.to_csv(OUT / "market_vs_ensemble.csv", index=False)
print(f"\nSaved to {OUT / 'market_vs_ensemble.csv'}")

with open(OUT / "market_vs_ensemble_results.json", "w") as f:
    json.dump({
        'market_mae': round(merged['market_err'].abs().mean(), 3),
        'ridge_mae': round(merged['ridge_err'].abs().mean(), 3),
        'ridge_advantage_mean': round(merged['ridge_advantage'].mean(), 3),
        'ridge_advantage_pvalue': round(p_val, 4),
        'n_events': len(merged),
        'per_city': city_results,
    }, f, indent=2)

print("Done.")
