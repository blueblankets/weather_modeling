"""
weather_model_improvement.py
=============================
Build better weather ensemble + bias correction and test against Kalshi.

Key ideas:
1. Per-city model selection: best model varies by city (GFS for KLAX, ICON for KHOU)
2. Bias correction per city-month: systematic biases change with season
3. Model spread as uncertainty proxy: high-spread days = larger expected error
4. Compare ensemble prediction against market's implied temperature
"""

import pandas as pd, numpy as np, os, json
from pathlib import Path
from datetime import datetime
from scipy import stats
import warnings
warnings.filterwarnings('ignore')

ROOT = Path(r"E:\Projects\kalshi_weather_agent_loops")
EXT = ROOT / "data" / "external"
DATA = ROOT / "data" / "processed"
OUT = ROOT / "strategies" / "weather_modeling"
OUT.mkdir(parents=True, exist_ok=True)

# Load merged data from Phase 1
df = pd.read_csv(OUT / "merged_model_data.csv")
df['date'] = pd.to_datetime(df['date'])
df['month'] = df['date'].dt.month
df['year'] = df['date'].dt.year

print("=" * 60)
print("IMPROVED WEATHER ENSEMBLE")
print("=" * 60)

# ============================================================
# Approach 1: Per-city best model + bias correction
# ============================================================
print("\n--- Per-city best model + bias correction ---")

# Train on 2024-2025, test on 2026
df_train = df[df['year'] < 2026].copy()
df_test = df[df['year'] == 2026].copy()

print(f"Train: {len(df_train)} rows ({df_train['station'].nunique()} cities)")
print(f"Test:  {len(df_test)} rows ({df_test['station'].nunique()} cities)")

# For each city, find the best model in training
best_model_map = {}
bias_map = {}

for st, grp in df_train.groupby('station'):
    models = []
    for col, name in [('temp_gfs_seamless_f','gfs'), ('temp_icon_global_f','icon'), ('temp_gem_global_f','gem')]:
        if col in grp.columns:
            sub = grp.dropna(subset=[col])
            if len(sub) > 20:
                mae = (sub['maxt_f'] - sub[col]).abs().mean()
                bias = (sub['maxt_f'] - sub[col]).mean()
                models.append((mae, name, col, bias))
    
    if models:
        models.sort()
        best_model_map[st] = {'model': models[0][1], 'col': models[0][2], 'mae': models[0][0], 'bias': models[0][3]}
        # Also compute per-month bias for all models
        per_month = {}
        for m in range(1, 13):
            msub = grp[grp['month'] == m]
            if len(msub) > 5:
                per_month[m] = {}
                for col, name in [('temp_gfs_seamless_f','gfs'), ('temp_icon_global_f','icon'), ('temp_gem_global_f','gem')]:
                    if col in msub.columns:
                        s = msub.dropna(subset=[col])
                        if len(s) > 3:
                            per_month[m][name] = (s['maxt_f'] - s[col]).mean()
        bias_map[st] = per_month

print("\nBest model per city (trained on 2024-2025):")
for st, info in sorted(best_model_map.items()):
    print(f"  {st}: best={info['model']}, MAE={info['mae']:.2f}F, bias={info['bias']:+.2f}F")

# Apply to test set
df_test['best_model_pred'] = np.nan
df_test['best_model_corrected'] = np.nan
df_test['best_model_name'] = ''

for st, grp in df_test.groupby('station'):
    if st not in best_model_map:
        continue
    info = best_model_map[st]
    col = info['col']
    bias = info['bias']
    
    idx = grp.index
    df_test.loc[idx, 'best_model_pred'] = grp[col].values
    df_test.loc[idx, 'best_model_name'] = info['model']
    
    # Month-bias correction
    for _, row in grp.iterrows():
        m = row['month']
        month_bias = bias_map.get(st, {}).get(m, {}).get(info['model'], bias)
        df_test.loc[row.name, 'best_model_corrected'] = row[col] + month_bias if pd.notna(row[col]) else np.nan

# Evaluate
print("\nTest set (2026) performance:")
for label, col in [('GFS alone', 'temp_gfs_seamless_f'), 
                   ('Best model (per city)', 'best_model_pred'),
                   ('Best model + bias corr', 'best_model_corrected'),
                   ('Simple ensemble mean', 'model_mean_f')]:
    if col not in df_test.columns:
        continue
    sub = df_test.dropna(subset=[col, 'maxt_f'])
    if len(sub) < 10:
        continue
    err = sub['maxt_f'] - sub[col]
    mae = err.abs().mean()
    bias = err.mean()
    rmse = np.sqrt((err**2).mean())
    print(f"  {label:30s}: MAE={mae:.2f}F, bias={bias:+.2f}F, RMSE={rmse:.2f}F, N={len(sub)}")

# ============================================================
# Approach 2: Linear regression combining all models
# ============================================================
print("\n\n--- Linear regression ensemble ---")

from sklearn.linear_model import LinearRegression, Ridge
from sklearn.preprocessing import StandardScaler
from sklearn.metrics import mean_absolute_error

# Per city: train linear regression on model predictions to predict actual
city_models = {}

for st, grp in df_train.groupby('station'):
    grp = grp.dropna(subset=['temp_gfs_seamless_f', 'temp_icon_global_f', 'temp_gem_global_f'])
    if len(grp) < 50:
        continue
    
    X = grp[['temp_gfs_seamless_f', 'temp_icon_global_f', 'temp_gem_global_f']].values
    y = grp['maxt_f'].values
    
    # Ridge regression
    ridge = Ridge(alpha=1.0)
    ridge.fit(X, y)
    
    city_models[st] = {
        'ridge': ridge,
        'coef_gfs': ridge.coef_[0],
        'coef_icon': ridge.coef_[1],
        'coef_gem': ridge.coef_[2],
        'intercept': ridge.intercept_,
        'train_mae': mean_absolute_error(y, ridge.predict(X)),
    }

print("\nRidge regression per city (trained 2024-2025):")
for st, info in sorted(city_models.items()):
    print(f"  {st}: GFS={info['coef_gfs']:.3f} ICON={info['coef_icon']:.3f} GEM={info['coef_gem']:.3f} intercept={info['intercept']:.2f} train_MAE={info['train_mae']:.2f}F")

# Evaluate on test
print("\nTest set (2026) Ridge regression:")
df_test['ridge_pred'] = np.nan
all_test_err = []

for st, grp in df_test.groupby('station'):
    if st not in city_models:
        continue
    grp_sub = grp.dropna(subset=['temp_gfs_seamless_f', 'temp_icon_global_f', 'temp_gem_global_f'])
    if len(grp_sub) < 5:
        continue
    X_test = grp_sub[['temp_gfs_seamless_f', 'temp_icon_global_f', 'temp_gem_global_f']].values
    preds = city_models[st]['ridge'].predict(X_test)
    df_test.loc[grp_sub.index, 'ridge_pred'] = preds
    err = grp_sub['maxt_f'].values - preds
    mae = np.abs(err).mean()
    bias = err.mean()
    all_test_err.extend(err.tolist())
    print(f"  {st}: MAE={mae:.2f}F, bias={bias:+.2f}F, N={len(grp_sub)}")

all_test_err = np.array(all_test_err)
print(f"\n  Overall Ridge: MAE={np.abs(all_test_err).mean():.2f}F, bias={all_test_err.mean():+.2f}F, N={len(all_test_err)}")

# ============================================================
# Compare to market pricing
# ============================================================
print("\n" + "=" * 60)
print("COMPARE ENSEMBLE vs MARKET PRICING")
print("=" * 60)

# Load Kalshi multi-city data
kdf = pd.read_csv(DATA / "kalshi_allcities_t24h_2026_with_ground_truth.csv")
kdf['event_date'] = pd.to_datetime(kdf['event_date'])

# Get unique event-level data (one row per city-date with actual_temp)
events = kdf.groupby(['city', 'event_date'], as_index=False).first()
events = events[['city', 'nws_station', 'event_date', 'actual_temp',
                 't24h_yes_bid', 't24h_yes_ask', 't24h_midpoint']]

# Map to Open-Meteo stations
station_map = {
    'KLAX':'KLAX','KNYC':'KNYC','KMDW':'KORD',
    'KMIA':'KMIA','KDEN':'KDEN','KPHL':'KPHL',
    'KAUS':None,'KHOU':'KHOU','KDFW':None,
    'KATL':'KATL','KSEA':'KSEA','KPHX':'KPHX',
    'KBOS':'KBOS','KDCA':'KDCA','KSFO':'KSFO',
    'KOKC':None,'KMSY':None,'KLAS':None,
    'KMSP':None,'KSAT':None,
}
events['om_station'] = events['nws_station'].map(station_map)

# Merge Ridge predictions
events_merged = events.merge(
    df_test[['station','date','ridge_pred','best_model_corrected','temp_gfs_seamless_f','model_mean_f']],
    left_on=['om_station', 'event_date'],
    right_on=['station', 'date'],
    how='inner'
)

print(f"Merged Kalshi + ensemble: {len(events_merged)} events ({events_merged['city'].nunique()} cities)")

# Compare errors
event_errors = {}
for model_name, col in [('GFS', 'temp_gfs_seamless_f'), ('Ridge ensemble', 'ridge_pred'),
                         ('Best+corr', 'best_model_corrected'), ('Ensemble mean', 'model_mean_f')]:
    sub = events_merged.dropna(subset=[col])
    if len(sub) < 10:
        continue
    err = sub['actual_temp'] - sub[col]
    mae = err.abs().mean()
    bias = err.mean()
    event_errors[model_name] = {'mae': mae, 'bias': bias, 'n': len(sub)}
    print(f"  {model_name:20s}: MAE={mae:.2f}F, bias={bias:+.2f}F, N={len(sub)}")

# Save results
with open(OUT / "ensemble_results.json", "w") as f:
    json.dump({
        'best_model_per_city': {st: info for st, info in best_model_map.items()},
        'ridge_coefficients': {st: {'gfs': info['coef_gfs'], 'icon': info['coef_icon'], 
                                     'gem': info['coef_gem'], 'intercept': info['intercept']}
                               for st, info in city_models.items()},
        'test_set_errors': event_errors,
    }, f, indent=2, default=str)

print(f"\nSaved results to {OUT / 'ensemble_results.json'}")
