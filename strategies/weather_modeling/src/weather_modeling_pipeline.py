"""
weather_modeling_pipeline.py
=============================
Build weather ensemble models and test them against Kalshi market prices.

Phase 1: Understand the data
- Merge Open-Meteo model data with ACIS ground truth
- Evaluate individual model performance per city
- Build simple ensembles (mean, median, weighted by past error)
- Compare ensemble MAE to GFS alone

Phase 2: Trade the error
- Merge model predictions with Kalshi T-24h market prices
- Can we predict bracket outcomes better than the market?
- Features: model ensemble + model spread + city + season

Phase 3: Predict market error (delta_mu)
- Build on the failed delta_mu prediction from weather_model_error_lax_t24h
- Use ensemble features instead of Tier C weather features
"""

import pandas as pd, numpy as np, os, json
from pathlib import Path
from datetime import datetime
import warnings
warnings.filterwarnings('ignore')

ROOT = Path(r"E:\Projects\kalshi_weather_agent_loops")
EXT = ROOT / "data" / "external"
DATA = ROOT / "data" / "processed"
OUT = ROOT / "strategies" / "weather_modeling"

OUT.mkdir(parents=True, exist_ok=True)

# Station map: Kalshi nws_station -> ACIS/Open-Meteo station code
STATION_MAP = {
    'KLAX':'KLAX','KNYC':'KNYC','KMDW':'KORD',
    'KMIA':'KMIA','KDEN':'KDEN','KPHL':'KPHL',
    'KAUS':None,'KHOU':'KHOU','KDFW':None,
    'KATL':'KATL','KSEA':'KSEA','KPHX':'KPHX',
    'KBOS':'KBOS','KDCA':'KDCA','KSFO':'KSFO',
    'KOKC':None,'KMSY':None,'KLAS':None,
    'KMSP':None,'KSAT':None,
}

# ============================================================
# PHASE 1: Merge models + ACIS across all cities
# ============================================================
print("=" * 60)
print("PHASE 1: Merge Open-Meteo + ACIS data")
print("=" * 60)

all_model_data = []
acis_data = {}

# Load ACIS
for fname in os.listdir(EXT):
    if not fname.startswith('acis_') or not fname.endswith('.csv'):
        continue
    st = fname.replace('acis_','').replace('_daily.csv','')
    acis = pd.read_csv(EXT / fname)
    acis['date'] = pd.to_datetime(acis['date'])
    acis['maxt_f'] = acis['maxt']
    acis_data[st] = acis[['date','maxt_f']]

# Load Open-Meteo and merge with ACIS
for fname in sorted(os.listdir(EXT)):
    if not fname.startswith('openmeteo_') or not fname.endswith('.csv'):
        continue
    st = fname.replace('openmeteo_','').replace('_models.csv','')
    if st not in acis_data:
        print(f"  {st}: no ACIS data, skipping")
        continue
    
    om = pd.read_csv(EXT / fname)
    om['date'] = pd.to_datetime(om['date'])
    
    # Convert model temps from C to F
    for col in ['model_mean','temp_gfs_seamless','temp_icon_global','temp_gem_global']:
        if col in om.columns:
            om[f'{col}_f'] = om[col] * 9/5 + 32
        if col == 'temp_ecmwf_ifs04' and col in om.columns:
            om['temp_ecmwf_f'] = om[col] * 9/5 + 32
    
    # Merge with ACIS
    merged = om.merge(acis_data[st], on='date', how='inner')
    merged['station'] = st
    all_model_data.append(merged)

if not all_model_data:
    print("ERROR: No merged data. Check file paths.")
    exit()

df = pd.concat(all_model_data, ignore_index=True)
df = df.dropna(subset=['maxt_f'])

print(f"Total merged rows: {len(df)}")
print(f"Cities: {df['station'].nunique()}")
print(f"Date range: {df['date'].min().date()} to {df['date'].max().date()}")

# ============================================================
# Evaluate model performance per city
# ============================================================
print("\n" + "=" * 60)
print("MODEL PERFORMANCE PER CITY")
print("=" * 60)

results = []
for st, grp in df.groupby('station'):
    row = {'station': st, 'n': len(grp)}
    
    for model_name, col in [
        ('ensemble_mean', 'model_mean_f'),
        ('gfs', 'temp_gfs_seamless_f'),
        ('icon', 'temp_icon_global_f'),
        ('gem', 'temp_gem_global_f'),
    ]:
        if col in grp.columns:
            sub = grp.dropna(subset=[col])
            if len(sub) > 10:
                err = sub['maxt_f'] - sub[col]
                row[f'{model_name}_mae'] = round(err.abs().mean(), 3)
                row[f'{model_name}_bias'] = round(err.mean(), 3)
                row[f'{model_name}_rmse'] = round(np.sqrt((err**2).mean()), 3)
    
    results.append(row)
    n = row['n']
    print(f"\n  {st}: {n} days")
    for m in ['gfs', 'icon', 'gem', 'ensemble_mean']:
        if f'{m}_mae' in row:
            print(f"    {m:15s}: MAE={row[f'{m}_mae']:.2f}F  bias={row[f'{m}_bias']:+.2f}F  RMSE={row[f'{m}_rmse']:.2f}F")

# Save per-city results
perf_df = pd.DataFrame(results)
perf_df.to_csv(OUT / "model_performance.csv", index=False)
print(f"\nSaved per-city metrics to {OUT / 'model_performance.csv'}")

# Aggregate
print("\n" + "=" * 60)
print("AGGREGATE MODEL PERFORMANCE")
print("=" * 60)

for model_name in ['gfs', 'icon', 'gem', 'ensemble_mean']:
    col = f'{model_name}_mae'
    vals = [r[col] for r in results if col in r]
    if vals:
        print(f"  {model_name:15s}: mean MAE = {np.mean(vals):.2f}F  range = {min(vals):.2f}F - {max(vals):.2f}F")

# ============================================================
# Build a simple weighted ensemble
# ============================================================
print("\n" + "=" * 60)
print("WEIGHTED ENSEMBLE (rolling window)")
print("=" * 60)

# For each city, compute rolling window weights based on past 30 days of error
df = df.sort_values(['station', 'date']).reset_index(drop=True)

# Simple approach: use inverse of recent MAE as weight
for st, grp in df.groupby('station'):
    grp = grp.sort_values('date').copy()
    
    # Compute 30-day rolling MAE for each model
    for model_col, name in [
        ('temp_gfs_seamless_f', 'gfs'),
        ('temp_icon_global_f', 'icon'),
        ('temp_gem_global_f', 'gem'),
    ]:
        if model_col not in grp.columns:
            continue
        err = (grp['maxt_f'] - grp[model_col]).abs()
        grp[f'{name}_rolling_mae'] = err.rolling(30, min_periods=10).mean().shift(1)
    
    # Determine if we have all 3 models
    has_all = all(f'{m}_rolling_mae' in grp.columns for m in ['gfs','icon','gem'])
    if not has_all:
        continue
    
    # Weight by inverse MAE
    for i, row in grp.iterrows():
        maes = {m: row.get(f'{m}_rolling_mae', np.nan) for m in ['gfs','icon','gem']}
        valid = {m: v for m, v in maes.items() if pd.notna(v) and v > 0}
        if len(valid) < 2:
            continue
        inv = {m: 1/v for m, v in valid.items()}
        total = sum(inv.values())
        weights = {m: inv[m]/total for m in valid}
        
        # Compute weighted forecast
        forecast = sum(weights[m] * row.get(f'temp_{m}_seamless_f' if m != 'gem' else f'temp_gem_global_f', np.nan) 
                      if m != 'gem' else weights[m] * row.get('temp_gem_global_f', np.nan)
                      for m in valid)
        
        # This is getting complex. Let me just use inverse-MAE weights
        forecast = 0
        for m in valid:
            if m == 'gfs':
                forecast += weights[m] * row['temp_gfs_seamless_f']
            elif m == 'icon':
                forecast += weights[m] * row['temp_icon_global_f']
            elif m == 'gem':
                forecast += weights[m] * row['temp_gem_global_f']
        
        df.loc[i, 'weighted_ensemble_f'] = forecast
        df.loc[i, 'weighted_ensemble_n'] = len(valid)

# Evaluate weighted ensemble
df_w = df.dropna(subset=['weighted_ensemble_f'])
if len(df_w) > 0:
    err_w = df_w['maxt_f'] - df_w['weighted_ensemble_f']
    print(f"  Weighted ensemble: MAE={err_w.abs().mean():.2f}F  bias={err_w.mean():+.2f}F  N={len(df_w)}")
    
    # Compare to simple mean and GFS
    err_mean = df_w['maxt_f'] - df_w['model_mean_f'] if 'model_mean_f' in df_w.columns else None
    err_gfs = df_w['maxt_f'] - df_w['temp_gfs_seamless_f']
    
    if err_mean is not None:
        print(f"  Simple mean:       MAE={err_mean.abs().mean():.2f}F  bias={err_mean.mean():+.2f}F")
    print(f"  GFS only:          MAE={err_gfs.abs().mean():.2f}F  bias={err_gfs.mean():+.2f}F")
    
    improvement = (err_gfs.abs().mean() - err_w.abs().mean()) / err_gfs.abs().mean() * 100
    print(f"\n  Weighted ensemble improvement over GFS: {improvement:+.1f}%")
else:
    print("  Not enough data for weighted ensemble evaluation")

# Save merged dataset
df_out = df[['station','date','maxt_f','model_mean_f','model_spread','n_models',
             'temp_gfs_seamless_f','temp_icon_global_f','temp_gem_global_f']]
if 'weighted_ensemble_f' in df.columns:
    df_out['weighted_ensemble_f'] = df['weighted_ensemble_f']
df_out.to_csv(OUT / "merged_model_data.csv", index=False)
print(f"\nSaved merged data to {OUT / 'merged_model_data.csv'}")
print(f"  {len(df_out)} rows, {df_out['station'].nunique()} cities")
