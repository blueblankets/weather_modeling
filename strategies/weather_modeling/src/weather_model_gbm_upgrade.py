"""
weather_model_gbm_upgrade.py
=============================
Upgrade the weather ensemble beyond Ridge regression: train GBM, XGBoost, and
LightGBM models with deep feature engineering.

Pipeline:
  1. Load Open-Meteo (2024-2025) + ACIS (2024-2025) as training data
  2. Engineer features: disagreement, relative, time-based, lagged, regime
  3. Train Ridge / GBM / XGBoost / LightGBM on 2024-2025 per city
  4. Test on 2026 merged_1min data (where ensemble features are already embedded)
  5. Evaluate ensemble discrepancy trading signal with fillability adjustment
"""

import pandas as pd
import numpy as np
import json
import os
import warnings
from pathlib import Path
from datetime import datetime, timedelta
from collections import defaultdict

warnings.filterwarnings('ignore')

ROOT = Path(r"E:\Projects\kalshi_weather_agent_loops")
EXT = ROOT / "data" / "external"
DATA = ROOT / "data" / "processed"
OUT = ROOT / "strategies" / "weather_modeling"
OUT.mkdir(parents=True, exist_ok=True)

# Station mapping: Kalshi nws_station / Open-Meteo station code
STATION_MAP = {
    'KLAX':'KLAX','KNYC':'KNYC','KMDW':'KORD',
    'KMIA':'KMIA','KDEN':'KDEN','KPHL':'KPHL',
    'KATL':'KATL','KSEA':'KSEA','KPHX':'KPHX',
    'KBOS':'KBOS','KDCA':'KDCA','KSFO':'KSFO',
    'KHOU':'KHOU',
}

CITY_NAMES = {
    'KLAX':'Los Angeles','KNYC':'New York City','KORD':'Chicago',
    'KMIA':'Miami','KDEN':'Denver','KPHL':'Philadelphia',
    'KATL':'Atlanta','KSEA':'Seattle','KPHX':'Phoenix',
    'KBOS':'Boston','KDCA':'Washington DC','KSFO':'San Francisco',
    'KHOU':'Houston',
}

print("=" * 70)
print("WEATHER MODEL GBM/XGBOOST/LIGHTGBM UPGRADE + FEATURE ENGINEERING")
print("=" * 70)

# ================================================================
# STEP 1: Load training data from Open-Meteo (daily forecasts) + ACIS
# ================================================================
print("\n" + "-" * 70)
print("STEP 1: Load Open-Meteo (training) + ACIS (ground truth)")
print("-" * 70)

acis_data = {}
for fname in sorted(os.listdir(EXT)):
    if not fname.startswith('acis_') or not fname.endswith('.csv'):
        continue
    st = fname.replace('acis_', '').replace('_daily.csv', '')
    acis = pd.read_csv(EXT / fname)
    acis['date'] = pd.to_datetime(acis['date'])
    acis_data[st] = acis

# Load Open-Meteo daily model data
train_dfs = []
for fname in sorted(os.listdir(EXT)):
    if not fname.startswith('openmeteo_') or not fname.endswith('.csv'):
        continue
    st = fname.replace('openmeteo_', '').replace('_models.csv', '')
    if st not in acis_data:
        continue
    
    om = pd.read_csv(EXT / fname)
    om['date'] = pd.to_datetime(om['date'])
    
    # Convert C to F
    for col in ['model_mean', 'temp_gfs_seamless', 'temp_icon_global', 'temp_gem_global']:
        if col in om.columns:
            om[f'{col}_f'] = om[col] * 9/5 + 32
    
    # Merge with ACIS ground truth
    merged = om.merge(acis_data[st][['date', 'maxt']], on='date', how='inner')
    merged.rename(columns={'maxt': 'actual_temp'}, inplace=True)
    merged['station'] = st
    train_dfs.append(merged)

train_df = pd.concat(train_dfs, ignore_index=True)
train_df['date'] = pd.to_datetime(train_df['date'])
print(f"Training data: {len(train_df)} rows, {train_df['station'].nunique()} stations")
print(f"Date range: {train_df['date'].min().date()} to {train_df['date'].max().date()}")

# ================================================================
# STEP 2: Feature engineering on training data
# ================================================================
print("\n" + "-" * 70)
print("STEP 2: Feature engineering on training data")
print("-" * 70)

train_eng = train_df.copy()
train_eng = train_eng.sort_values(['station', 'date']).reset_index(drop=True)

# Time features
train_eng['month'] = train_eng['date'].dt.month
train_eng['day_of_year'] = train_eng['date'].dt.dayofyear
train_eng['year'] = train_eng['date'].dt.year

# Model-relative diff features
train_eng['gfs_icon_diff'] = train_eng['temp_gfs_seamless_f'] - train_eng['temp_icon_global_f']
train_eng['gfs_gem_diff'] = train_eng['temp_gfs_seamless_f'] - train_eng['temp_gem_global_f']
train_eng['icon_gem_diff'] = train_eng['temp_icon_global_f'] - train_eng['temp_gem_global_f']

# Disagreement features
model_cols = ['temp_gfs_seamless_f', 'temp_icon_global_f', 'temp_gem_global_f']
train_eng['model_std'] = train_eng[model_cols].std(axis=1)
train_eng['model_range'] = train_eng[model_cols].max(axis=1) - train_eng[model_cols].min(axis=1)
train_eng['model_n'] = train_eng[model_cols].notna().sum(axis=1)

# Per-station lagged features
for st in train_eng['station'].unique():
    mask = train_eng['station'] == st
    idx = train_eng[mask].index
    
    gfs_err = train_eng.loc[idx, 'temp_gfs_seamless_f'] - train_eng.loc[idx, 'actual_temp']
    
    train_eng.loc[idx, 'gfs_error_today'] = gfs_err
    train_eng.loc[idx, 'gfs_error_lag1'] = gfs_err.shift(1)
    train_eng.loc[idx, 'gfs_error_lag2'] = gfs_err.shift(2)
    train_eng.loc[idx, 'gfs_error_lag3'] = gfs_err.shift(3)
    
    # Rolling biases
    train_eng.loc[idx, 'gfs_bias_3d'] = gfs_err.rolling(3, min_periods=2).mean().shift(1)
    train_eng.loc[idx, 'gfs_bias_7d'] = gfs_err.rolling(7, min_periods=4).mean().shift(1)
    train_eng.loc[idx, 'gfs_mae_3d'] = gfs_err.abs().rolling(3, min_periods=2).mean().shift(1)
    
    # Regime features (per station)
    p90 = train_eng.loc[idx, 'actual_temp'].quantile(0.90)
    p10 = train_eng.loc[idx, 'actual_temp'].quantile(0.10)
    train_eng.loc[idx, 'is_heatwave'] = (train_eng.loc[idx, 'actual_temp'] > p90).astype(float)
    train_eng.loc[idx, 'is_coldsnap'] = (train_eng.loc[idx, 'actual_temp'] < p10).astype(float)
    
    # Temperature trend
    temp_change = train_eng.loc[idx, 'actual_temp'].diff(3)
    train_eng.loc[idx, 'temp_trend_3d'] = temp_change
    train_eng.loc[idx, 'temp_trend_sign'] = np.sign(temp_change).fillna(0)

# Split into train/validation (2024-2025 = train, 2026 = test)
train_set = train_eng[train_eng['year'] < 2026].copy()
test_set = train_eng[train_eng['year'] == 2026].copy()

print(f"Train set (2024-2025): {len(train_set)} rows, {train_set['station'].nunique()} stations")
print(f"Test set (2026):       {len(test_set)} rows, {test_set['station'].nunique()} stations")

# Save engineered dataset
eng_path = OUT / "engineered_features_training.csv"
train_eng.to_csv(eng_path, index=False)
print(f"\nSaved full engineered dataset to {eng_path}")

# ================================================================
# STEP 3: Load ECMWF data and build 4-model feature set
# ================================================================
print("\n" + "-" * 70)
print("STEP 3: Incorporate ECMWF IFS025 data for 4-model ensemble")
print("-" * 70)

ecmwf_data = {}
for fname in sorted(os.listdir(EXT / "ecmwf_archive")):
    if not fname.endswith('_ecmwf.csv'):
        continue
    st = fname.replace('_ecmwf.csv', '')
    ecmwf = pd.read_csv(EXT / "ecmwf_archive" / fname)
    ecmwf['date'] = pd.to_datetime(ecmwf['date'])
    for col in ['temp_ecmwf_ifs04', 'temp_ecmwf_ifs025']:
        if col in ecmwf.columns:
            ecmwf[f'{col}_f'] = ecmwf[col] * 9/5 + 32
    ecmwf_data[st] = ecmwf[['date', 'temp_ecmwf_ifs04_f', 'temp_ecmwf_ifs025_f']].copy()

train_eng = train_set.copy()
test_eng = test_set.copy()

for st in train_eng['station'].unique():
    if st in ecmwf_data:
        # Build IFS025 map indexed by date
        ecmwf_map = ecmwf_data[st].set_index('date')['temp_ecmwf_ifs025_f'].to_dict()
        train_mask = train_eng['station'] == st
        train_eng.loc[train_mask, 'temp_ecmwf_f'] = train_eng.loc[train_mask, 'date'].map(ecmwf_map)
        test_mask = test_eng['station'] == st
        test_eng.loc[test_mask, 'temp_ecmwf_f'] = test_eng.loc[test_mask, 'date'].map(ecmwf_map)

ecmwf_coverage = train_eng['temp_ecmwf_f'].notna().mean() * 100
print(f"ECMWF coverage in train: {ecmwf_coverage:.1f}%")

# ================================================================
# STEP 4: Train models per city
# ================================================================
print("\n" + "-" * 70)
print("STEP 4: Train Ridge / GBM / XGBoost / LightGBM per city")
print("-" * 70)

from sklearn.linear_model import Ridge
from sklearn.ensemble import GradientBoostingRegressor
from sklearn.metrics import mean_absolute_error
import xgboost as xgb
import lightgbm as lgb
from scipy import stats

# Define feature sets
BASE_FEATURES = [
    'temp_gfs_seamless_f', 'temp_icon_global_f', 'temp_gem_global_f',
    'temp_ecmwf_f',
    'model_mean_f', 'model_spread',
    'gfs_icon_diff', 'gfs_gem_diff', 'icon_gem_diff',
    'model_std', 'model_range',
    'month', 'day_of_year',
]

ADV_FEATURES = [
    'gfs_error_lag1', 'gfs_error_lag2', 'gfs_error_lag3',
    'gfs_bias_3d', 'gfs_bias_7d', 'gfs_mae_3d',
    'is_heatwave', 'is_coldsnap', 'temp_trend_3d', 'temp_trend_sign',
]

model_results = []
city_stores = {}  # Store fitted models and metadata

for st in sorted(train_eng['station'].unique()):
    print(f"\n  {st} ({CITY_NAMES.get(st, st)}):")
    
    # Train data
    train_st = train_eng[train_eng['station'] == st].copy()
    test_st = test_eng[test_eng['station'] == st].copy()
    
    # Get actual available features
    avail_feats = [f for f in BASE_FEATURES if f in train_st.columns]
    avail_adv = [f for f in ADV_FEATURES if f in train_st.columns]
    
    train_clean = train_st.dropna(subset=avail_feats + ['actual_temp'])
    test_clean = test_st.dropna(subset=avail_feats + ['actual_temp'])
    
    if len(train_clean) < 40 or len(test_clean) < 10:
        print(f"    Insufficient data: train={len(train_clean)}, test={len(test_clean)}")
        continue
    
    X_train = train_clean[avail_feats].values
    y_train = train_clean['actual_temp'].values
    X_test = test_clean[avail_feats].values
    y_test = test_clean['actual_temp'].values
    
    # === GFS baseline ===
    gfs_pred = test_clean['temp_gfs_seamless_f'].values
    gfs_mae = mean_absolute_error(y_test, gfs_pred)
    
    # === Ridge (3-model: GFS+ICON+GEM) ===
    ridge3_feats = ['temp_gfs_seamless_f', 'temp_icon_global_f', 'temp_gem_global_f']
    r3_avail = [f for f in ridge3_feats if f in train_st.columns]
    X3_train = train_clean[r3_avail].values
    X3_test = test_clean[r3_avail].values
    ridge3 = Ridge(alpha=1.0)
    ridge3.fit(X3_train, y_train)
    ridge3_pred = ridge3.predict(X3_test)
    ridge3_mae = mean_absolute_error(y_test, ridge3_pred)
    
    # === Ridge (4-model: GFS+ICON+GEM+ECMWF) ===
    has_ecmwf = 'temp_ecmwf_f' in test_clean.columns and test_clean['temp_ecmwf_f'].notna().any()
    ridge4_mae = None
    if has_ecmwf:
        ridge4_feats = ['temp_gfs_seamless_f', 'temp_icon_global_f', 'temp_gem_global_f', 'temp_ecmwf_f']
        r4_avail = [f for f in ridge4_feats if f in train_st.columns]
        r4_train = train_clean.dropna(subset=r4_avail + ['actual_temp'])
        r4_test = test_clean.dropna(subset=r4_avail + ['actual_temp'])
        if len(r4_train) > 30 and len(r4_test) > 5:
            X4_train = r4_train[r4_avail].values
            y4_train = r4_train['actual_temp'].values
            X4_test = r4_test[r4_avail].values
            y4_test = r4_test['actual_temp'].values
            ridge4 = Ridge(alpha=1.0)
            ridge4.fit(X4_train, y4_train)
            ridge4_pred = ridge4.predict(X4_test)
            ridge4_mae = mean_absolute_error(y4_test, ridge4_pred)
    
    # === GBM ===
    gbm = GradientBoostingRegressor(n_estimators=200, max_depth=4, learning_rate=0.05,
                                     min_samples_leaf=5, random_state=42)
    gbm.fit(X_train, y_train)
    gbm_pred = gbm.predict(X_test)
    gbm_mae = mean_absolute_error(y_test, gbm_pred)
    
    # === XGBoost ===
    xg = xgb.XGBRegressor(n_estimators=200, max_depth=4, learning_rate=0.05,
                           subsample=0.8, colsample_bytree=0.8,
                           random_state=42, verbosity=0)
    xg.fit(X_train, y_train)
    xg_pred = xg.predict(X_test)
    xg_mae = mean_absolute_error(y_test, xg_pred)
    
    # === LightGBM ===
    lg = lgb.LGBMRegressor(n_estimators=200, max_depth=4, learning_rate=0.05,
                            subsample=0.8, colsample_bytree=0.8,
                            random_state=42, verbose=-1)
    lg.fit(X_train, y_train)
    lg_pred = lg.predict(X_test)
    lg_mae = mean_absolute_error(y_test, lg_pred)
    
    # === XGBoost with advanced features ===
    all_feats = avail_feats + [f for f in avail_adv if f in train_st.columns]
    adv_train = train_clean.dropna(subset=all_feats + ['actual_temp'])
    adv_test = test_clean.dropna(subset=all_feats + ['actual_temp'])
    
    xg_adv_mae = None
    if len(adv_train) > 30 and len(adv_test) > 10:
        Xa_train = adv_train[all_feats].values
        ya_train = adv_train['actual_temp'].values
        Xa_test = adv_test[all_feats].values
        ya_test = adv_test['actual_temp'].values
        xg_adv = xgb.XGBRegressor(n_estimators=200, max_depth=4, learning_rate=0.05,
                                    subsample=0.8, colsample_bytree=0.8,
                                    random_state=42, verbosity=0)
        xg_adv.fit(Xa_train, ya_train)
        xg_adv_pred = xg_adv.predict(Xa_test)
        xg_adv_mae = mean_absolute_error(ya_test, xg_adv_pred)
    
    print(f"      GFS:     MAE={gfs_mae:.3f}F")
    print(f"      Ridge3:  MAE={ridge3_mae:.3f}F" + (f"  Ridge4: MAE={ridge4_mae:.3f}F" if ridge4_mae else ""))
    print(f"      GBM:     MAE={gbm_mae:.3f}F")
    print(f"      XGBoost: MAE={xg_mae:.3f}F")
    print(f"      LightGBM: MAE={lg_mae:.3f}F")
    if xg_adv_mae:
        print(f"      XGB+adv:  MAE={xg_adv_mae:.3f}F")
    
    # Determine best model
    maes = {'ridge3': ridge3_mae, 'gbm': gbm_mae, 'xgboost': xg_mae, 'lightgbm': lg_mae}
    if ridge4_mae:
        maes['ridge4'] = ridge4_mae
    best_name = min(maes, key=maes.get)
    best_mae = maes[best_name]
    improvement = (gfs_mae - best_mae) / gfs_mae * 100
    
    print(f"      Best:    {best_name}  MAE={best_mae:.3f}F  ({improvement:+.1f}% vs GFS)")
    
    row = {
        'station': st, 'city': CITY_NAMES.get(st, st),
        'n_train': len(train_clean), 'n_test': len(test_clean),
        'gfs_mae': round(gfs_mae, 3),
        'ridge3_mae': round(ridge3_mae, 3),
        'ridge4_mae': round(ridge4_mae, 3) if ridge4_mae else None,
        'gbm_mae': round(gbm_mae, 3),
        'xgboost_mae': round(xg_mae, 3),
        'lightgbm_mae': round(lg_mae, 3),
        'xgboost_adv_mae': round(xg_adv_mae, 3) if xg_adv_mae else None,
        'best_model': best_name,
        'best_mae': round(best_mae, 3),
        'improvement_pct': round(improvement, 1),
    }
    model_results.append(row)
    
    # Store model for later trading signal test
    # Store Ridge3 pred + best pred on test set
    city_stores[st] = {
        'best_name': best_name,
        'best_mae': best_mae,
        'test_dates': test_clean['date'].values,
        'test_actual': y_test,
        'gfs_pred': gfs_pred,
        'ridge3_pred': ridge3_pred,
        'best_pred': {
            'ridge3': ridge3_pred,
            'ridge4': ridge4_pred if ridge4_mae else None,
            'gbm': gbm_pred,
            'xgboost': xg_pred,
            'lightgbm': lg_pred,
        }.get(best_name, ridge3_pred),
    }

# Aggregate results
results_df = pd.DataFrame(model_results)

print("\n" + "=" * 70)
print("AGGREGATE MODEL COMPARISON (2026 OOS, Open-Meteo daily)")
print("=" * 70)
print(f"\n{'City':<18} {'GFS':<8} {'Ridge3':<8} {'GBM':<8} {'XGBoost':<10} {'LGBM':<8} {'Best':<10}")
print('-' * 80)
for _, r in results_df.iterrows():
    print(f"{r['city']:<18} {r['gfs_mae']:<8.3f} {r['ridge3_mae']:<8.3f} {r['gbm_mae']:<8.3f} "
          f"{r['xgboost_mae']:<10.3f} {r['lightgbm_mae']:<8.3f} "
          f"{r['best_model']:<5s}({r['best_mae']:.3f})")

print('\nAggregate means:')
for col in ['gfs_mae', 'ridge3_mae', 'gbm_mae', 'xgboost_mae', 'lightgbm_mae']:
    vals = results_df[col].dropna()
    print(f"  {col:20s}: mean MAE = {vals.mean():.3f}F  (n={len(vals)} cities)")

# Save results
results_df.to_csv(OUT / "model_comparison_gbm_upgrade.csv", index=False)
print(f"\nSaved to {OUT / 'model_comparison_gbm_upgrade.csv'}")

# Also save model coefficients for Ridge4 as JSON
ridge4_coefs = {}
for st in sorted(train_eng['station'].unique()):
    train_st = train_eng[train_eng['station'] == st]
    if len(train_st) < 40:
        continue
    ridge4_feats = ['temp_gfs_seamless_f', 'temp_icon_global_f', 'temp_gem_global_f', 'temp_ecmwf_f']
    r4_avail = [f for f in ridge4_feats if f in train_st.columns]
    r4_train = train_st.dropna(subset=r4_avail + ['actual_temp'])
    if len(r4_train) < 30:
        continue
    X4 = r4_train[r4_avail].values
    y4 = r4_train['actual_temp'].values
    ridge4 = Ridge(alpha=1.0)
    ridge4.fit(X4, y4)
    ridge4_coefs[st] = {
        'gfs': float(ridge4.coef_[0]),
        'icon': float(ridge4.coef_[1]),
        'gem': float(ridge4.coef_[2]),
        'ecmwf': float(ridge4.coef_[3]) if len(ridge4.coef_) > 3 else None,
        'intercept': float(ridge4.intercept_),
    }

with open(OUT / "ridge_coefficients_4model.json", "w") as f:
    json.dump(ridge4_coefs, f, indent=2)
print(f"\nUpdated ridge_coefficients_4model.json for {len(ridge4_coefs)} cities")

# ================================================================
# STEP 5: Test ensemble discrepancy signal on Kalshi market data
# ================================================================
print("\n" + "=" * 70)
print("STEP 5: Test ensemble discrepancy signal (Kalshi market)")
print("=" * 70)

kdf = pd.read_csv(DATA / "kalshi_allcities_t24h_2026_with_ground_truth.csv")
kdf['event_date'] = pd.to_datetime(kdf['event_date'])

# Build event-level mu_k
def get_mu_k(event_df):
    r1 = event_df.sort_values('t24h_midpoint', ascending=False).iloc[0]
    if r1['strike_type'] == 'between' and pd.notna(r1['floor_strike']) and pd.notna(r1['cap_strike']):
        return (float(r1['floor_strike']) + float(r1['cap_strike'])) / 2
    elif r1['strike_type'] == 'greater' and pd.notna(r1['floor_strike']):
        return float(r1['floor_strike']) + 0.5
    elif r1['strike_type'] == 'less' and pd.notna(r1['cap_strike']):
        return float(r1['cap_strike']) - 0.5
    return None

events_2026 = kdf.groupby(['city', 'event_date']).first().reset_index()
events_2026['mu_k'] = np.nan
for idx, row in events_2026.iterrows():
    grp = kdf[(kdf['city'] == row['city']) & (kdf['event_date'] == row['event_date'])]
    mu = get_mu_k(grp)
    events_2026.at[idx, 'mu_k'] = mu

events_2026 = events_2026.dropna(subset=['mu_k'])
events_2026['event_date'] = pd.to_datetime(events_2026['event_date'])
events_2026['om_station'] = events_2026['nws_station'].map(STATION_MAP)
events_2026 = events_2026[events_2026['om_station'].notna()].copy()

print(f"Kalshi events with mu_k: {len(events_2026)} across {events_2026['city'].nunique()} cities")

# For each city with a model, merge predictions
event_predictions = []

for st, store in city_stores.items():
    city_name = CITY_NAMES.get(st, st)
    
    # Build prediction dataframe
    pred_df = pd.DataFrame({
        'event_date': pd.to_datetime(store['test_dates']),
        'om_station': st,
        'best_pred': store['best_pred'],
        'ridge3_pred': store['ridge3_pred'],
        'gfs_pred': store['gfs_pred'],
        'best_model': store['best_name'],
    })
    
    # Merge with Kalshi events
    merged = events_2026[events_2026['om_station'] == st].merge(
        pred_df, on=['om_station', 'event_date'], how='inner'
    )
    event_predictions.append(merged)

if event_predictions:
    full_events = pd.concat(event_predictions, ignore_index=True)
    full_events['disc_best'] = full_events['best_pred'] - full_events['mu_k']
    full_events['disc_ridge3'] = full_events['ridge3_pred'] - full_events['mu_k']
    full_events['disc_gfs'] = full_events['gfs_pred'] - full_events['mu_k']
    
    print(f"\nEvents with model predictions: {len(full_events)}")
    
    # Compare model errors vs market errors
    print(f"\n{'City':<18} {'Market MAE':<12} {'GFS MAE':<12} {'Ridge3 MAE':<12} {'Best MAE':<12}")
    print('-' * 66)
    for city in sorted(full_events['city'].unique()):
        sub = full_events[full_events['city'] == city]
        market_mae = (sub['actual_temp'] - sub['mu_k']).abs().mean()
        gfs_mae = (sub['actual_temp'] - sub['gfs_pred']).abs().mean()
        ridge3_mae = (sub['actual_temp'] - sub['ridge3_pred']).abs().mean()
        best_mae = (sub['actual_temp'] - sub['best_pred']).abs().mean()
        print(f"{city:<18} {market_mae:<12.3f} {gfs_mae:<12.3f} {ridge3_mae:<12.3f} {best_mae:<12.3f}")
    
    # Compare: where does best model beat the market?
    print(f"\nPer-city ensemble-vs-market comparison:")
    for city in sorted(full_events['city'].unique()):
        sub = full_events[full_events['city'] == city]
        adv = sub['best_pred'] - sub['mu_k']  # positive = ensemble predicts warmer
        
        # Where ensemble error < market error
        mkt_err = (sub['actual_temp'] - sub['mu_k']).abs()
        model_err = (sub['actual_temp'] - sub['best_pred']).abs()
        beats_market = (model_err < mkt_err).mean() * 100
        mean_adv = (model_err - mkt_err).mean()
        
        t_stat, p_val = stats.ttest_ind(mkt_err, model_err, alternative='greater')
        sig = "***" if p_val < 0.01 else ("**" if p_val < 0.05 else ("*" if p_val < 0.1 else ""))
        
        print(f"  {city:<18}: model beats market {beats_market:.0f}%  "
              f"mean_adv={mean_adv:+.3f}F  p={p_val:.4f}{sig}")
    
    # ============================================================
    # STEP 5b: Fillability-adjusted trading signal on Kalshi brackets
    # ============================================================
    print("\n" + "-" * 70)
    print("STEP 5b: Fillability-adjusted trading signal test")
    print("-" * 70)
    
    # Merge predictions back to bracket-level data
    kdf_sub = kdf.merge(
        full_events[['city', 'event_date', 'best_pred', 'mu_k', 'disc_best', 'disc_ridge3', 'best_model']],
        on=['city', 'event_date'], how='inner'
    )
    
    if len(kdf_sub) > 0:
        print(f"Full bracket-level dataset: {len(kdf_sub)} rows, {kdf_sub['city'].nunique()} cities")
        
        # Rank brackets
        def rank_brackets(g):
            g = g.sort_values('t24h_midpoint', ascending=False)
            g['rank'] = range(1, len(g) + 1)
            return g
        
        kdf_sub = kdf_sub.groupby(['city', 'event_date'], group_keys=False).apply(rank_brackets)
        kdf_sub['won'] = (kdf_sub['result'] == 'yes').astype(int)
        
        # Fillability metrics
        kdf_sub['spread_pct'] = (kdf_sub['t24h_yes_ask'] - kdf_sub['t24h_yes_bid']) / kdf_sub['t24h_yes_bid'].clip(lower=0.001)
        
        vol_med = kdf_sub['total_volume'].median()
        
        # Fillability score (0-1, higher = easier to fill)
        max_vol = kdf_sub['total_volume'].max()
        kdf_sub['fillability_score'] = (
            (1 - kdf_sub['spread_pct'].clip(0, 0.5) / 0.5) * 0.5 +
            (kdf_sub['total_volume'] / max_vol) * 0.5
        )
        fill_med = kdf_sub['fillability_score'].median()
        
        def maker_fee(p):
            return 0.25 * 0.07 * p * (1 - p)
        
        def sell_tail_pnl(r):
            if r['won'] == 0:
                return r['t24h_yes_bid'] - maker_fee(r['t24h_yes_bid'])
            else:
                return -(1 - r['t24h_yes_bid']) - maker_fee(r['t24h_yes_bid'])
        
        def test_trade(subset, label, verbose=True):
            sell = subset[subset['rank'] == 3].copy()
            if len(sell) < 10:
                if verbose:
                    print(f"  {label:58s}: N={len(sell):3d} — too few")
                return None
            sell['pnl'] = sell.apply(sell_tail_pnl, axis=1)
            total = sell['pnl'].sum()
            n = len(sell)
            avg = sell['pnl'].mean()
            std = sell['pnl'].std()
            sh = avg / std * np.sqrt(365) if std > 0 else 0
            t_stat, p_val = stats.ttest_1samp(sell['pnl'], 0)
            wr = (sell['pnl'] > 0).mean()
            if verbose:
                print(f"  {label:58s}: N={n:4d}  PnL=${total*100:+8.2f}  Sharpe={sh:+5.2f}  p={p_val:.4f}  WR={wr:.2f}")
            return {
                'label': label, 'n': n, 'pnl_total': total, 'sharpe': sh,
                'p_value': p_val, 'win_rate': wr, 'mean_pnl': avg, 'std_pnl': std
            }
        
        print(f"\nVolume median: {vol_med:.0f} | Fillability median: {fill_med:.3f}")
        trade_results = []
        
        # 1. Baseline (low volume)
        lv = kdf_sub[kdf_sub['total_volume'] <= vol_med]
        r = test_trade(lv, "1. Baseline: all OOS, low volume")
        if r: trade_results.append(r)
        
        # 2. By best-model discrepancy magnitude
        for label, cond in [
            ("2a. |disc_best| > 1F (best ensemble)",
             kdf_sub['disc_best'].abs() > 1.0),
            ("2b. |disc_best| > 1.5F",
             kdf_sub['disc_best'].abs() > 1.5),
            ("2c. |disc_best| <= 1F",
             kdf_sub['disc_best'].abs() <= 1.0),
            ("2d. disc_best > 1F (ensemble warmer)",
             kdf_sub['disc_best'] > 1.0),
            ("2e. disc_best < -1F (market warmer)",
             kdf_sub['disc_best'] < -1.0),
        ]:
            sub = kdf_sub[cond & (kdf_sub['total_volume'] <= vol_med)]
            r = test_trade(sub, label)
            if r: trade_results.append(r)
        
        # 3. Fillability-adjusted
        for label, cond in [
            ("3a. High fillability only",
             kdf_sub['fillability_score'] > fill_med),
            ("3b. Low fillability",
             kdf_sub['fillability_score'] <= fill_med),
            ("3c. |disc_best|>1 + high fillability",
             (kdf_sub['disc_best'].abs() > 1.0) & (kdf_sub['fillability_score'] > fill_med)),
            ("3d. |disc_best|>1 + low fillability",
             (kdf_sub['disc_best'].abs() > 1.0) & (kdf_sub['fillability_score'] <= fill_med)),
        ]:
            sub = kdf_sub[cond & (kdf_sub['total_volume'] <= vol_med)]
            r = test_trade(sub, label)
            if r: trade_results.append(r)
        
        # 4. Side-specific
        for label, cond, stypes in [
            ("4a. disc<-1F, sell greater (KEY: market too warm)",
             kdf_sub['disc_best'] < -1.0, ['greater']),
            ("4b. disc<-1F, sell less",
             kdf_sub['disc_best'] < -1.0, ['less']),
            ("4c. disc>1F, sell less (market too cold)",
             kdf_sub['disc_best'] > 1.0, ['less']),
            ("4d. disc>1F, sell greater",
             kdf_sub['disc_best'] > 1.0, ['greater']),
        ]:
            sub = kdf_sub[cond & (kdf_sub['total_volume'] <= vol_med) & (kdf_sub['strike_type'].isin(stypes))]
            r = test_trade(sub, label)
            if r: trade_results.append(r)
        
        # 5. Fillability + side-specific
        for label, cond, stypes in [
            ("5a. disc<-1F + high fill + sell greater",
             (kdf_sub['disc_best'] < -1.0) & (kdf_sub['fillability_score'] > fill_med), ['greater']),
            ("5b. disc<-1F + high fill + sell less",
             (kdf_sub['disc_best'] < -1.0) & (kdf_sub['fillability_score'] > fill_med), ['less']),
            ("5c. |disc|>1 + high fill + rank 3+",
             (kdf_sub['disc_best'].abs() > 1.0) & (kdf_sub['fillability_score'] > fill_med), ['greater', 'less', 'between']),
        ]:
            sub = kdf_sub[cond & (kdf_sub['total_volume'] <= vol_med) & (kdf_sub['strike_type'].isin(stypes))]
            r = test_trade(sub, label)
            if r: trade_results.append(r)
        
        # 6. Ridge vs Best-model discrepancy contrast
        print("\n--- Contrast: Ridge3 vs Best-Model Discrepancy ---")
        for label, disc_col, threshold in [
            ("Ridge3: |disc|>1F, low vol", 'disc_ridge3', 1.0),
            ("Best:   |disc|>1F, low vol", 'disc_best', 1.0),
            ("Ridge3: |disc|>1.5F, low vol", 'disc_ridge3', 1.5),
            ("Best:   |disc|>1.5F, low vol", 'disc_best', 1.5),
        ]:
            sub = kdf_sub[(kdf_sub[disc_col].abs() > threshold) & (kdf_sub['total_volume'] <= vol_med)]
            r = test_trade(sub, label)
            if r: trade_results.append(r)
        
        # 7. City-specific
        print("\n--- City-Specific Ensemble Advantage ---")
        for city_name in ['Los Angeles', 'Atlanta', 'Boston', 'Miami', 'Phoenix']:
            cb = kdf_sub[kdf_sub['city'] == city_name]
            if len(cb) < 10:
                continue
            sub = cb[cb['total_volume'] <= vol_med]
            r = test_trade(sub, f"{city_name} (all, low vol)")
            if r: trade_results.append(r)
        
        # Save trade results
        trade_df = pd.DataFrame(trade_results)
        trade_df.to_csv(OUT / "signal_test_fillability_adjusted.csv", index=False)
        print(f"\nSaved trade signal results to {OUT / 'signal_test_fillability_adjusted.csv'}")
        
        # Key findings summary
        if trade_results:
            print("\n" + "=" * 70)
            print("KEY FINDINGS")
            print("=" * 70)
            
            best_sharpe = max(trade_results, key=lambda r: r['sharpe'])
            best_pnl = max(trade_results, key=lambda r: r['pnl_total'])
            
            print(f"\nBest by Sharpe: {best_sharpe['label']}")
            print(f"  Sharpe={best_sharpe['sharpe']:.2f}, PnL=${best_sharpe['pnl_total']*100:.2f}, "
                  f"N={best_sharpe['n']}, WR={best_sharpe['win_rate']:.2f}")
            
            print(f"\nBest by PnL: {best_pnl['label']}")
            print(f"  PnL=${best_pnl['pnl_total']*100:.2f}, Sharpe={best_pnl['sharpe']:.2f}, "
                  f"N={best_pnl['n']}, WR={best_pnl['win_rate']:.2f}")
            
            # Fillability comparison
            fill_signals = [r for r in trade_results if 'fill' in r['label'].lower()]
            if fill_signals:
                print(f"\nFillability-adjusted signals:")
                for r in fill_signals:
                    print(f"  {r['label']}: Sharpe={r['sharpe']:.2f}, WR={r['win_rate']:.2f}, "
                          f"N={r['n']}, PnL=${r['pnl_total']*100:.2f}")

else:
    print("ERROR: No event predictions generated")

print("\n" + "=" * 70)
print("GBM/XGBOOST/LIGHTGBM UPGRADE COMPLETE")
print("=" * 70)
