"""
lowt_min_temp_ridge.py
======================
Train LOWT-specific ridge coefficients on daily MINIMUM temperature.
Uses hourly ensemble forecasts → daily min, matched against ACIS mint.

This addresses the blocker in LOOP_STATE.md: the live ensemble discrepancy
signal for LOWT contracts currently uses MAX-temp ridge coefficients.
"""

import pandas as pd
import numpy as np
import json
import os
import warnings
from pathlib import Path

warnings.filterwarnings('ignore')

ROOT = Path(r"E:\Projects\kalshi_weather_agent_loops")
EXT = ROOT / "data" / "external"
OUT = ROOT / "strategies" / "weather_modeling"
OUT.mkdir(parents=True, exist_ok=True)

LOWT_STATIONS = {
    'KLAX': 'Los Angeles',
    'KORD': 'Chicago',  # hourly data uses KMDW for Chicago
    'KSFO': 'San Francisco',
}

# Map KORD → KMDW for hourly ensemble data
STATION_TO_HOURLY = {
    'KLAX': 'KLAX',
    'KORD': 'KMDW',  # Chicago Midway
    'KSFO': 'KSFO',
}

print("=" * 60)
print("LOWT MIN-TEMP RIDGE COEFFICIENTS")
print("=" * 60)

from sklearn.linear_model import Ridge
from sklearn.metrics import mean_absolute_error

ridge_results = {}

for st, city_name in LOWT_STATIONS.items():
    print(f"\n  {st} ({city_name}):")
    
    # Load hourly ensemble data
    hourly_st = STATION_TO_HOURLY.get(st, st)
    hourly_path = EXT / "ensemble_hourly" / f"ensemble_{hourly_st}_hourly.csv"
    if not hourly_path.exists():
        print(f"    No hourly data for {st}")
        continue
    
    hourly = pd.read_csv(hourly_path)
    hourly['datetime'] = pd.to_datetime(hourly['datetime'])
    hourly['date'] = pd.to_datetime(hourly['date'])
    
    # Compute daily minimum from hourly forecasts
    daily_min = hourly.groupby('date').agg({
        'temp_gfs_seamless_f': 'min',
        'temp_icon_global_f': 'min',
        'temp_gem_global_f': 'min',
        'temp_gfs_seamless_f': lambda x: hourly.loc[x.index, 'temp_gfs_seamless_f'].min(),
        'temp_icon_global_f': lambda x: hourly.loc[x.index, 'temp_icon_global_f'].min(),
        'temp_gem_global_f': lambda x: hourly.loc[x.index, 'temp_gem_global_f'].min(),
    })
    
    # Fix: compute per-model daily min properly
    daily_mins = []
    for date, grp in hourly.groupby('date'):
        row = {'date': date}
        for model in ['temp_gfs_seamless_f', 'temp_icon_global_f', 'temp_gem_global_f']:
            vals = grp[model].dropna()
            if len(vals) > 0:
                row[f'{model}_min'] = vals.min()
                row[f'{model}_mean'] = vals.mean()
                row[f'{model}_max'] = vals.max()
            else:
                row[f'{model}_min'] = np.nan
                row[f'{model}_mean'] = np.nan
                row[f'{model}_max'] = np.nan
        
        # Also compute daily ensemble stats
        models_at_hour = grp[['temp_gfs_seamless_f', 'temp_icon_global_f', 'temp_gem_global_f']]
        row['ensemble_daily_mean'] = models_at_hour.values.mean()
        row['ensemble_daily_min'] = models_at_hour.values.min()
        row['ensemble_daily_max'] = models_at_hour.values.max()
        row['ensemble_daily_spread'] = row['ensemble_daily_max'] - row['ensemble_daily_min']
        
        daily_mins.append(row)
    
    daily_df = pd.DataFrame(daily_mins)
    daily_df['date'] = pd.to_datetime(daily_df['date'])
    
    print(f"    Hourly data: {len(hourly)} rows → {len(daily_df)} daily records")
    print(f"    Date range: {daily_df['date'].min().date()} to {daily_df['date'].max().date()}")
    
    # Load ACIS ground truth (min temp)
    acis_path = EXT / f"acis_{st}_daily.csv"
    if not acis_path.exists():
        print(f"    No ACIS data for {st}")
        continue
    
    acis = pd.read_csv(acis_path)
    acis['date'] = pd.to_datetime(acis['date'])
    acis = acis[['date', 'mint']].dropna()
    
    # Merge
    merged = daily_df.merge(acis, on='date', how='inner')
    merged = merged.dropna(subset=['temp_gfs_seamless_f_min', 'temp_icon_global_f_min', 'temp_gem_global_f_min', 'mint'])
    
    # Add ECMWF if available
    ecmwf_path = EXT / "ecmwf_archive" / f"{st}_ecmwf.csv"
    if ecmwf_path.exists():
        ecmwf = pd.read_csv(ecmwf_path)
        ecmwf['date'] = pd.to_datetime(ecmwf['date'])
        if 'temp_ecmwf_ifs025' in ecmwf.columns:
            ecmwf['temp_ecmwf_ifs025_f'] = ecmwf['temp_ecmwf_ifs025'] * 9/5 + 32
            merged = merged.merge(ecmwf[['date', 'temp_ecmwf_ifs025_f']], on='date', how='left')
    
    print(f"    Merged training data: {len(merged)} rows")
    
    # Split train/test
    merged = merged.sort_values('date').reset_index(drop=True)
    train = merged[merged['date'] < '2026-01-01'].copy()
    test = merged[merged['date'] >= '2026-01-01'].copy()
    
    print(f"    Train: {len(train)} rows, Test: {len(test)} rows")
    
    if len(train) < 40:
        print(f"    Insufficient training data")
        continue
    
    # Train ridge on daily min temp
    model_cols = ['temp_gfs_seamless_f_min', 'temp_icon_global_f_min', 'temp_gem_global_f_min']
    X_train = train[model_cols].values
    y_train = train['mint'].values  # ACIS min temp
    
    ridge = Ridge(alpha=1.0)
    ridge.fit(X_train, y_train)
    
    # Test
    X_test = test[model_cols].values
    y_test = test['mint'].values
    preds = ridge.predict(X_test)
    
    train_mae = mean_absolute_error(y_train, ridge.predict(X_train))
    test_mae = mean_absolute_error(y_test, preds)
    gfs_mae = mean_absolute_error(y_test, test['temp_gfs_seamless_f_min'].values)
    
    print(f"    GFS min temp MAE: {gfs_mae:.3f}F")
    print(f"    Ridge (min temp) train MAE: {train_mae:.3f}F")
    print(f"    Ridge (min temp) test MAE:  {test_mae:.3f}F  (improvement: {(gfs_mae - test_mae)/gfs_mae*100:+.1f}%)")
    print(f"    Coefficients: GFS={ridge.coef_[0]:.3f} ICON={ridge.coef_[1]:.3f} GEM={ridge.coef_[2]:.3f}")
    print(f"    Intercept: {ridge.intercept_:.2f}")
    
    # Try with ECMWF
    if 'temp_ecmwf_ifs025_f' in merged.columns:
        ecmwf_test = test.dropna(subset=model_cols + ['temp_ecmwf_ifs025_f', 'mint'])
        if len(ecmwf_test) > 10:
            X4 = ecmwf_test[model_cols + ['temp_ecmwf_ifs025_f']].values
            y4 = ecmwf_test['mint'].values
            ridge4 = Ridge(alpha=1.0)
            ridge4.fit(train[model_cols + ['temp_ecmwf_ifs025_f']].dropna().values,
                       train.loc[train[model_cols + ['temp_ecmwf_ifs025_f']].dropna().index, 'mint'].values)
            if len(ecmwf_test) > 5:
                pred4 = ridge4.predict(X4)
                ridge4_test_mae = mean_absolute_error(y4, pred4)
                print(f"    Ridge4 (min temp) test MAE: {ridge4_test_mae:.3f}F")
    
    ridge_results[st] = {
        'city': city_name,
        'type': 'min_temp',
        'gfs_min_mae': round(gfs_mae, 3),
        'ridge_min_mae': round(test_mae, 3),
        'improvement_pct': round((gfs_mae - test_mae) / gfs_mae * 100, 1),
        'n_train': len(train),
        'n_test': len(test),
        'gfs_coef': round(float(ridge.coef_[0]), 4),
        'icon_coef': round(float(ridge.coef_[1]), 4),
        'gem_coef': round(float(ridge.coef_[2]), 4),
        'intercept': round(float(ridge.intercept_), 4),
    }

# Summary
print("\n" + "=" * 60)
print("MIN-TEMP RIDGE SUMMARY")
print("=" * 60)
for st, r in ridge_results.items():
    print(f"  {st} ({r['city']:15s}): GFS_min_MAE={r['gfs_min_mae']:.3f}F  "
          f"Ridge_min_MAE={r['ridge_min_mae']:.3f}F  ({r['improvement_pct']:+.1f}%)")

# Save as LOWT-specific coefficients
coefs_lowt = {}
for st, r in ridge_results.items():
    coefs_lowt[st] = {
        'gfs': r['gfs_coef'],
        'icon': r['icon_coef'],
        'gem': r['gem_coef'],
        'intercept': r['intercept'],
    }

with open(OUT / "ridge_coefficients_lowt_min_temp.json", "w") as f:
    json.dump(coefs_lowt, f, indent=2)
print(f"\nSaved LOWT min-temp coefficients to {OUT / 'ridge_coefficients_lowt_min_temp.json'}")

# Also save summary
pd.DataFrame(list(ridge_results.values())).to_csv(
    OUT / "lowt_min_temp_ridge_results.csv", index=False)
print(f"Saved results to {OUT / 'lowt_min_temp_ridge_results.csv'}")

print("\nDone.")
