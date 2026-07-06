"""
ecmwf_backfill_and_ensemble.py
===============================
Backfill ECMWF model data from Open-Meteo's archive API for all 13 cities,
then rebuild the ridge ensemble with 4 models (GFS + ICON + GEM + ECMWF),
and re-evaluate the market vs ensemble trading signal.

Usage:
  .venv/Scripts/python.exe scripts/research/ecmwf_backfill_and_ensemble.py
"""

import pandas as pd, numpy as np, os, json, time, requests
from pathlib import Path
from datetime import datetime, timedelta
from sklearn.linear_model import Ridge
from scipy import stats
import warnings
warnings.filterwarnings('ignore')

ROOT = Path(r"E:\Projects\kalshi_weather_agent_loops")
EXT = ROOT / "data" / "external"
DATA = ROOT / "data" / "processed"
OUT = ROOT / "strategies" / "weather_modeling"
OUT.mkdir(parents=True, exist_ok=True)

# Station coordinates for Open-Meteo (airport lat/lon)
STATION_COORDS = {
    'KLAX': (33.94, -118.41),
    'KNYC': (40.78, -73.97),   # Central Park
    'KORD': (41.98, -87.90),   # Chicago O'Hare
    'KMIA': (25.79, -80.29),
    'KDEN': (39.86, -104.67),
    'KPHL': (39.87, -75.24),
    'KHOU': (29.99, -95.34),
    'KATL': (33.64, -84.43),
    'KSEA': (47.45, -122.31),
    'KPHX': (33.43, -112.02),
    'KBOS': (42.36, -71.01),
    'KDCA': (38.85, -77.04),
    'KSFO': (37.62, -122.38),
}

API_DELAY = 0.25  # seconds between API calls (rate limiting)

def fetch_ecmwf_historical(station, lat, lon, start_date='2024-01-01', end_date='2026-07-05'):
    """Fetch ECMWF IFS04 and IFS025 from Open-Meteo archive API."""
    url = "https://archive-api.open-meteo.com/v1/archive"
    params = {
        'latitude': lat,
        'longitude': lon,
        'start_date': start_date,
        'end_date': end_date,
        'daily': 'temperature_2m_max',
        'models': 'ecmwf_ifs04,ecmwf_ifs025,gfs_seamless,icon_global,gem_global',
        'timezone': 'GMT',
    }
    for attempt in range(3):
        try:
            r = requests.get(url, params=params, timeout=60)
            if r.status_code == 200:
                data = r.json()
                if 'daily' in data and data['daily']['time']:
                    # Build dataframe
                    df = pd.DataFrame({
                        'date': pd.to_datetime(data['daily']['time']),
                        'temp_ecmwf_ifs04': data['daily'].get('temperature_2m_max_ecmwf_ifs04', [np.nan]*len(data['daily']['time'])),
                        'temp_ecmwf_ifs025': data['daily'].get('temperature_2m_max_ecmwf_ifs025', [np.nan]*len(data['daily']['time'])),
                        'temp_gfs_seamless': data['daily'].get('temperature_2m_max_gfs_seamless', [np.nan]*len(data['daily']['time'])),
                        'temp_icon_global': data['daily'].get('temperature_2m_max_icon_global', [np.nan]*len(data['daily']['time'])),
                        'temp_gem_global': data['daily'].get('temperature_2m_max_gem_global', [np.nan]*len(data['daily']['time'])),
                    })
                    df['station'] = station
                    # Filter out NaN dates
                    df = df.dropna(subset=['date'])
                    return df
            elif r.status_code == 429:
                print(f"  Rate limited, waiting {2*(attempt+1)}s...")
                time.sleep(2 * (attempt + 1))
            else:
                print(f"  HTTP {r.status_code}, attempt {attempt+1}")
                time.sleep(2)
        except Exception as e:
            print(f"  Error: {e}, attempt {attempt+1}")
            time.sleep(2)
    return None

# ============================================================
# Phase 1: Backfill ECMWF for all cities
# ============================================================
print("=" * 70)
print("PHASE 1: ECMWF Backfill for all 13 cities")
print("=" * 70)

ecmwf_dir = EXT / "ecmwf_archive"
ecmwf_dir.mkdir(parents=True, exist_ok=True)

for station, (lat, lon) in STATION_COORDS.items():
    cache_file = ecmwf_dir / f"{station}_ecmwf.csv"
    if cache_file.exists():
        print(f"  {station}: cached ({cache_file.stat().st_size:,} bytes), skipping")
        continue
    
    print(f"  {station} ({lat:.2f}, {lon:.2f}): fetching...", end=' ')
    df = fetch_ecmwf_historical(station, lat, lon)
    if df is not None:
        df.to_csv(cache_file, index=False)
        print(f"{len(df)} days saved")
    else:
        print("FAILED")
    
    time.sleep(API_DELAY)

print("\nECMWF backfill complete.")

# ============================================================
# Phase 2: Load all data and merge with ACIS ground truth
# ============================================================
print("\n" + "=" * 70)
print("PHASE 2: Load, merge, and build 4-model ensemble")
print("=" * 70)

# Load ECMWF data
all_ecmwf = []
for fname in sorted(os.listdir(ecmwf_dir)):
    if not fname.endswith('.csv'):
        continue
    st = fname.replace('_ecmwf.csv', '')
    df = pd.read_csv(ecmwf_dir / fname)
    df['station'] = st
    all_ecmwf.append(df)

ecmwf_df = pd.concat(all_ecmwf, ignore_index=True)
ecmwf_df['date'] = pd.to_datetime(ecmwf_df['date'])

# Also load existing openmeteo data for comparison
existing_om = {}
for fname in sorted(os.listdir(EXT)):
    if not fname.startswith('openmeteo_') or not fname.endswith('.csv'):
        continue
    st = fname.replace('openmeteo_', '').replace('_models.csv', '')
    df = pd.read_csv(EXT / fname)
    df['date'] = pd.to_datetime(df['date'])
    existing_om[st] = df

# Load ACIS ground truth
acis_data = {}
for fname in sorted(os.listdir(EXT)):
    if not fname.startswith('acis_') or not fname.endswith('.csv'):
        continue
    st = fname.replace('acis_', '').replace('_daily.csv', '')
    df = pd.read_csv(EXT / fname)
    df['date'] = pd.to_datetime(df['date'])
    acis_data[st] = df

# Merge ECMWF data with ACIS
merged_list = []
for st in ecmwf_df['station'].unique():
    ecmwf_st = ecmwf_df[ecmwf_df['station'] == st].copy()
    
    if st in acis_data:
        ecmwf_st = ecmwf_st.merge(
            acis_data[st][['date', 'maxt']],
            on='date', how='inner'
        )
        ecmwf_st.rename(columns={'maxt': 'actual_temp_f'}, inplace=True)
    else:
        print(f"  WARNING: No ACIS data for {st}")
        ecmwf_st['actual_temp_f'] = np.nan
    
    # Convert model temps C -> F
    for col in ['temp_ecmwf_ifs04', 'temp_ecmwf_ifs025', 'temp_gfs_seamless',
                'temp_icon_global', 'temp_gem_global']:
        if col in ecmwf_st.columns:
            ecmwf_st[f'{col}_f'] = ecmwf_st[col] * 9/5 + 32
    
    # Model mean (simple average of available models)
    model_cols_f = [f'{c}_f' for c in ['temp_gfs_seamless', 'temp_icon_global', 'temp_gem_global',
                                         'temp_ecmwf_ifs04', 'temp_ecmwf_ifs025'] if f'{c}_f' in ecmwf_st.columns]
    ecmwf_st['model_mean_f'] = ecmwf_st[model_cols_f].mean(axis=1)
    ecmwf_st['model_spread_f'] = ecmwf_st[model_cols_f].std(axis=1)
    ecmwf_st['n_models'] = ecmwf_st[model_cols_f].notna().sum(axis=1)
    
    merged_list.append(ecmwf_st)

merged_df = pd.concat(merged_list, ignore_index=True)
merged_df = merged_df.dropna(subset=['actual_temp_f'])
merged_df['month'] = merged_df['date'].dt.month
merged_df['year'] = merged_df['date'].dt.year

print(f"\nTotal merged: {len(merged_df)} rows, {merged_df['station'].nunique()} cities")
print(f"Date range: {merged_df['date'].min().date()} to {merged_df['date'].max().date()}")

# ============================================================
# Phase 3: ECMWF coverage and model performance comparison
# ============================================================
print("\n" + "=" * 70)
print("PHASE 3: ECMWF coverage analysis")
print("=" * 70)

for st, grp in merged_df.groupby('station'):
    total = len(grp)
    ecmwf04 = grp['temp_ecmwf_ifs04'].notna().sum()
    ecmwf25 = grp['temp_ecmwf_ifs025'].notna().sum()
    gfs_n = grp['temp_gfs_seamless'].notna().sum()
    icon_n = grp['temp_icon_global'].notna().sum()
    gem_n = grp['temp_gem_global'].notna().sum()
    print(f"  {st}: total={total}, gfs={gfs_n}, ecmwf04={ecmwf04}, ecmwf25={ecmwf25}, icon={icon_n}, gem={gem_n}")

# ============================================================
# Phase 4: Build per-city Ridge ensembles (3-model vs 4-model)
# ============================================================
print("\n" + "=" * 70)
print("PHASE 4: Ridge ensemble — 3-model vs 4-model comparison")
print("=" * 70)

# Split: train on 2024-2025, test on 2026
train_df = merged_df[merged_df['year'] < 2026].copy()
test_df = merged_df[merged_df['year'] == 2026].copy()

print(f"\nTrain: {len(train_df)} rows ({train_df['station'].nunique()} cities, {train_df['year'].unique()})")
print(f"Test:  {len(test_df)} rows ({test_df['station'].nunique()} cities)")

results_3model = []  # GFS + ICON + GEM
results_4model = []  # GFS + ICON + GEM + ECMWF_IFS04

ridge_coefs_3 = {}
ridge_coefs_4 = {}

for st in sorted(merged_df['station'].unique()):
    train_st = train_df[train_df['station'] == st].dropna(subset=[
        'temp_gfs_seamless_f', 'temp_icon_global_f', 'temp_gem_global_f', 'actual_temp_f'
    ])
    test_st = test_df[test_df['station'] == st].dropna(subset=[
        'temp_gfs_seamless_f', 'temp_icon_global_f', 'temp_gem_global_f', 'actual_temp_f'
    ])
    
    # --- 3-model Ridge ---
    if len(train_st) > 30 and len(test_st) > 5:
        X_train = train_st[['temp_gfs_seamless_f', 'temp_icon_global_f', 'temp_gem_global_f']].values
        y_train = train_st['actual_temp_f'].values
        X_test = test_st[['temp_gfs_seamless_f', 'temp_icon_global_f', 'temp_gem_global_f']].values
        y_test = test_st['actual_temp_f'].values
        
        ridge = Ridge(alpha=1.0)
        ridge.fit(X_train, y_train)
        preds_3 = ridge.predict(X_test)
        err_3 = y_test - preds_3
        
        ridge_coefs_3[st] = {
            'gfs': float(ridge.coef_[0]),
            'icon': float(ridge.coef_[1]),
            'gem': float(ridge.coef_[2]),
            'intercept': float(ridge.intercept_),
        }
        
        mae_3 = np.abs(err_3).mean()
        bias_3 = err_3.mean()
        rmse_3 = np.sqrt((err_3**2).mean())
    else:
        mae_3 = bias_3 = rmse_3 = np.nan
        preds_3 = None
    
    # --- 4-model Ridge (GFS + ICON + GEM + ECMWF_IFS025 — better coverage) ---
    # Use ECMWF_IFS025 as it has 876/909 days vs IFS04's 431/909
    train_st4 = train_df[train_df['station'] == st].dropna(subset=[
        'temp_gfs_seamless_f', 'temp_icon_global_f', 'temp_gem_global_f', 'temp_ecmwf_ifs025_f', 'actual_temp_f'
    ])
    test_st4 = test_df[test_df['station'] == st].dropna(subset=[
        'temp_gfs_seamless_f', 'temp_icon_global_f', 'temp_gem_global_f', 'temp_ecmwf_ifs025_f', 'actual_temp_f'
    ])
    
    if len(train_st4) > 30 and len(test_st4) > 5:
        X_train4 = train_st4[['temp_gfs_seamless_f', 'temp_icon_global_f', 'temp_gem_global_f', 'temp_ecmwf_ifs025_f']].values
        y_train4 = train_st4['actual_temp_f'].values
        X_test4 = test_st4[['temp_gfs_seamless_f', 'temp_icon_global_f', 'temp_gem_global_f', 'temp_ecmwf_ifs025_f']].values
        y_test4 = test_st4['actual_temp_f'].values
        
        ridge4 = Ridge(alpha=1.0)
        ridge4.fit(X_train4, y_train4)
        preds_4 = ridge4.predict(X_test4)
        err_4 = y_test4 - preds_4
        
        ridge_coefs_4[st] = {
            'gfs': float(ridge4.coef_[0]),
            'icon': float(ridge4.coef_[1]),
            'gem': float(ridge4.coef_[2]),
            'ecmwf': float(ridge4.coef_[3]),
            'intercept': float(ridge4.intercept_),
        }
        
        mae_4 = np.abs(err_4).mean()
        bias_4 = err_4.mean()
        rmse_4 = np.sqrt((err_4**2).mean())
    else:
        mae_4 = bias_4 = rmse_4 = np.nan
        preds_4 = None
    
    # Also compute GFS baseline
    gfs_err = test_st['actual_temp_f'] - test_st['temp_gfs_seamless_f']
    gfs_mae = np.abs(gfs_err).mean() if len(gfs_err) > 0 else np.nan
    
    results_3model.append({
        'station': st,
        'gfs_mae': round(gfs_mae, 3) if pd.notna(gfs_mae) else None,
        'ridge3_mae': round(mae_3, 3) if pd.notna(mae_3) else None,
        'ridge3_bias': round(bias_3, 3) if pd.notna(bias_3) else None,
        'ridge3_rmse': round(rmse_3, 3) if pd.notna(rmse_3) else None,
        'ridge3_n_test': len(test_st) if preds_3 is not None else 0,
    })
    
    results_4model.append({
        'station': st,
        'ridge4_mae': round(mae_4, 3) if pd.notna(mae_4) else None,
        'ridge4_bias': round(bias_4, 3) if pd.notna(bias_4) else None,
        'ridge4_rmse': round(rmse_4, 3) if pd.notna(rmse_4) else None,
        'ridge4_n_test': len(test_st4) if preds_4 is not None else 0,
    })

r3_df = pd.DataFrame(results_3model)
r4_df = pd.DataFrame(results_4model)

# Merge comparison
comp = r3_df.merge(r4_df, on='station', how='outer')
comp['improvement'] = comp['ridge3_mae'] - comp['ridge4_mae']  # positive = 4-model better

print("\nRidge Ensemble: 3-model vs 4-model (2026 test set)")
print(f"{'City':10s} {'GFS':>7s} {'Ridge3':>8s} {'Ridge4':>8s} {'Improv':>8s} {'N3':>5s} {'N4':>5s}")
print("-" * 55)
for _, row in comp.sort_values('station').iterrows():
    imp = f"{row['improvement']:+.3f}" if pd.notna(row.get('improvement')) else "N/A"
    r3m = f"{row['ridge3_mae']:.3f}" if pd.notna(row.get('ridge3_mae')) else "N/A"
    r4m = f"{row['ridge4_mae']:.3f}" if pd.notna(row.get('ridge4_mae')) else "N/A"
    gfs_m = f"{row['gfs_mae']:.3f}" if pd.notna(row.get('gfs_mae')) else "N/A"
    n3 = int(row['ridge3_n_test']) if pd.notna(row.get('ridge3_n_test')) else 0
    n4 = int(row['ridge4_n_test']) if pd.notna(row.get('ridge4_n_test')) else 0
    print(f"{row['station']:10s} {gfs_m:>7s} {r3m:>8s} {r4m:>8s} {imp:>8s} {n3:>5d} {n4:>5d}")

# Aggregate metrics
agg = {}
for name, res_df in [('3-model', r3_df), ('4-model', r4_df)]:
    maes = res_df[res_df[f'ridge{name[0]}_mae'].notna()][f'ridge{name[0]}_mae']
    if len(maes) > 0:
        agg[name] = {
            'mean_mae': maes.mean(),
            'mean_bias': res_df[res_df[f'ridge{name[0]}_bias'].notna()][f'ridge{name[0]}_bias'].mean(),
            'best_city': res_df.loc[maes.idxmin(), 'station'],
            'best_mae': maes.min(),
        }

print("\nAggregate:")
for name, metrics in agg.items():
    print(f"  {name}: mean MAE = {metrics['mean_mae']:.2f}F, best = {metrics['best_city']} ({metrics['best_mae']:.2f}F)")

# Compute simple mean ensemble as baseline
print("\nSimple mean ensemble (all 4 models) vs GFS:")
for st, grp in test_df.groupby('station'):
    sub = grp.dropna(subset=['model_mean_f', 'temp_gfs_seamless_f', 'actual_temp_f'])
    if len(sub) < 5:
        continue
    mean_err = sub['actual_temp_f'] - sub['model_mean_f']
    gfs_err = sub['actual_temp_f'] - sub['temp_gfs_seamless_f']
    print(f"  {st}: mean_MAE={mean_err.abs().mean():.2f}F, gfs_MAE={gfs_err.abs().mean():.2f}F  "
          f"improvement={(gfs_err.abs().mean()-mean_err.abs().mean())/gfs_err.abs().mean()*100:+.1f}%")

# ============================================================
# Phase 5: Merge with Kalshi data and re-evaluate trading signal
# ============================================================
print("\n" + "=" * 70)
print("PHASE 5: Market vs 4-model ensemble trading signal")
print("=" * 70)

kdf = pd.read_csv(DATA / "kalshi_allcities_t24h_2026_with_ground_truth.csv")
kdf['event_date'] = pd.to_datetime(kdf['event_date'])

# Compute mu_k for each city-event
def estimate_mu_k(event_df):
    sorted_event = event_df.sort_values('t24h_midpoint', ascending=False)
    r1 = sorted_event.iloc[0]
    if r1['strike_type'] == 'between' and pd.notna(r1['floor_strike']) and pd.notna(r1['cap_strike']):
        return (r1['floor_strike'] + r1['cap_strike']) / 2
    elif r1['strike_type'] == 'greater' and pd.notna(r1['floor_strike']):
        return r1['floor_strike'] + 0.5
    elif r1['strike_type'] == 'less' and pd.notna(r1['cap_strike']):
        return r1['cap_strike'] - 0.5
    return None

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

# Station map for merging
station_map = {
    'KLAX':'KLAX','KNYC':'KNYC','KMDW':'KORD',
    'KMIA':'KMIA','KDEN':'KDEN','KPHL':'KPHL',
    'KAUS':None,'KHOU':'KHOU','KDFW':None,
    'KATL':'KATL','KSEA':'KSEA','KPHX':'KPHX',
    'KBOS':'KBOS','KDCA':'KDCA','KSFO':'KSFO',
    'KOKC':None,'KMSY':None,'KLAS':None,
    'KMSP':None,'KSAT':None,
}
mu_df['om_station'] = mu_df['nws_station'].map(station_map)

# Apply 4-model ridge to test_df to get ridge4_pred
test_df_ridge = test_df.copy()
for st in test_df_ridge['station'].unique():
    if st not in ridge_coefs_4:
        continue
    coef = ridge_coefs_4[st]
    mask = test_df_ridge['station'] == st
    sub = test_df_ridge.loc[mask].dropna(subset=['temp_gfs_seamless_f', 'temp_icon_global_f', 'temp_gem_global_f', 'temp_ecmwf_ifs025_f'])
    if len(sub) < 3:
        continue
    X = sub[['temp_gfs_seamless_f', 'temp_icon_global_f', 'temp_gem_global_f', 'temp_ecmwf_ifs025_f']].values
    preds = X @ np.array([coef['gfs'], coef['icon'], coef['gem'], coef['ecmwf']]) + coef['intercept']
    test_df_ridge.loc[sub.index, 'ridge4_pred'] = preds

# Merge
merged = mu_df.merge(
    test_df_ridge[['station', 'date', 'ridge4_pred', 'temp_gfs_seamless_f', 'model_mean_f', 'model_spread_f']],
    left_on=['om_station', 'event_date'],
    right_on=['station', 'date'],
    how='inner'
)
print(f"Merged with Kalshi: {len(merged)} events ({merged['city'].nunique()} cities)")

# Error comparison
merged['market_err'] = merged['actual_temp'] - merged['mu_k']
merged['ridge4_err'] = merged['actual_temp'] - merged['ridge4_pred']
merged['gfs_err'] = merged['actual_temp'] - merged['temp_gfs_seamless_f']
merged['ridge4_advantage'] = merged['market_err'].abs() - merged['ridge4_err'].abs()
merged['gfs_advantage'] = merged['market_err'].abs() - merged['gfs_err'].abs()

print(f"\nError comparison:")
print(f"  Market |error|: {merged['market_err'].abs().mean():.2f}F")
print(f"  4-model Ridge |error|: {merged['ridge4_err'].abs().mean():.2f}F")
print(f"  GFS |error|: {merged['gfs_err'].abs().mean():.2f}F")

adv = merged['ridge4_advantage']
t_stat, p_val = stats.ttest_1samp(adv.dropna(), 0)
print(f"\n  Ridge4 advantage over market: {adv.mean():+.3f}F")
print(f"  H0: mean = 0 -> t={t_stat:.3f}, p={p_val:.4f}")
print(f"  Significant at 5%: {'YES' if p_val < 0.05 else 'NO'}")
print(f"  Advantage > 0: {(adv > 0).mean()*100:.0f}% of events")

# Per-city breakdown
print("\nPer city (4-model ridge vs market):")
city_results = []
for city, grp in merged.groupby('city'):
    mkt_err = grp['market_err'].abs().mean()
    rdg_err = grp['ridge4_err'].abs().mean()
    imp = (mkt_err - rdg_err) / mkt_err * 100 if mkt_err > 0 else 0
    t, p = stats.ttest_1samp(grp['ridge4_advantage'].dropna(), 0)
    n = len(grp)
    print(f"  {city:20s}: market_MAE={mkt_err:.2f}F  ridge4_MAE={rdg_err:.2f}F  "
          f"improv={imp:+.1f}%  p={p:.4f}  N={n}")
    city_results.append({
        'city': city,
        'market_mae': round(mkt_err, 3),
        'ridge4_mae': round(rdg_err, 3),
        'improvement_pct': round(imp, 1),
        'p_value': round(p, 4),
        'n': n,
    })

# ============================================================
# Phase 6: Trading signal with 4-model ensemble
# ============================================================
print("\n" + "=" * 70)
print("PHASE 6: Trading signal — ensemble discrepancy tail selling")
print("=" * 70)

merged['disc'] = merged['ridge4_pred'] - merged['mu_k']  # positive = ensemble says warmer than market

# Discrepancy categories
for threshold in [0.5, 1.0, 1.5, 2.0]:
    for disc_type, condition, direction in [
        (f'disc > {threshold}F (mkt too cold)', merged['disc'] > threshold, 'greater'),  # warm-side overpriced
        (f'disc < -{threshold}F (mkt too warm)', merged['disc'] < -threshold, 'less'),    # cool-side overpriced
    ]:
        sub = merged[condition]
        if len(sub) < 3:
            continue
        mkt_err = sub['market_err'].mean()
        mkt_abserr = sub['market_err'].abs().mean()
        ridge_abserr = sub['ridge4_err'].abs().mean()
        print(f"  {disc_type:40s}: N={len(sub):3d}  market_err={mkt_err:+.2f}F  "
              f"market_|err|={mkt_abserr:.2f}F  ridge_|err|={ridge_abserr:.2f}F")

# Decile analysis
merged['disc_decile'] = pd.qcut(merged['disc'], 10, labels=False, duplicates='drop')
print("\nBy discrepancy decile (ridge4 - market mu_k):")
for d in sorted(merged['disc_decile'].unique()):
    sub = merged[merged['disc_decile'] == d]
    lo = sub['disc'].min()
    hi = sub['disc'].max()
    mkt_err = sub['market_err'].mean()
    mkt_abserr = sub['market_err'].abs().mean()
    n = len(sub)
    print(f"  Decile {d}: disc=[{lo:.2f}, {hi:.2f}]  market_err={mkt_err:+.2f}F  |err|={mkt_abserr:.2f}F  N={n}")

# ============================================================
# Save results
# ============================================================
print("\n" + "=" * 70)
print("SAVING RESULTS")
print("=" * 70)

# Save ensemble comparison
comp.to_csv(OUT / "ensemble_comparison_3v4.csv", index=False)
print(f"  Saved: {OUT / 'ensemble_comparison_3v4.csv'}")

# Save ridge coefficients
with open(OUT / "ridge_coefficients_4model.json", "w") as f:
    json.dump(ridge_coefs_4, f, indent=2)
print(f"  Saved: {OUT / 'ridge_coefficients_4model.json'}")

# Save merged market data
merged_out = merged[['city', 'event_date', 'mu_k', 'actual_temp', 'ridge4_pred',
                     'model_spread_f', 'market_err', 'ridge4_err',
                     'ridge4_advantage', 'disc']].copy()
merged_out.to_csv(OUT / "market_vs_ensemble_4model.csv", index=False)
print(f"  Saved: {OUT / 'market_vs_ensemble_4model.csv'}")

# Save summary
summary = {
    'n_cities': merged['city'].nunique(),
    'n_events': len(merged),
    'market_mae': round(merged['market_err'].abs().mean(), 3),
    'ridge4_mae': round(merged['ridge4_err'].abs().mean(), 3),
    'ridge4_advantage_mean': round(adv.mean(), 3),
    'ridge4_advantage_pvalue': round(p_val, 4),
    'ridge4_advantage_pct_positive': round((adv > 0).mean() * 100, 1),
    'per_city': city_results,
}
with open(OUT / "market_vs_ensemble_4model_results.json", "w") as f:
    json.dump(summary, f, indent=2)
print(f"  Saved: {OUT / 'market_vs_ensemble_4model_results.json'}")

print("\nDone! ECMWF backfill and 4-model ensemble analysis complete.")
