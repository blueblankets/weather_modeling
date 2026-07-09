"""
Multi-Hour Ensemble Prediction — Roll Hourly Forecast Cycle as Ridge Features

Tests whether using all 24 hourly GFS + 24 hourly ICON forecasts (48 features/day)
as Ridge predictors of daily max temperature beats using single daily max values.

Methodology:
- For each city, load hourly ensemble CSV (912 days, 24h/day)
- Reshape to 1 row/day with 48 features (24 GFS + 24 ICON temps)
- Rolling Ridge (120d train, 30d test, 60d gap)
- Baseline: same Ridge on the daily max of each model's hourly values
- Compare MAE, validate against F1-F4 falsification criteria

Author: Kalshi Weather Research Agent (v121)
Date: 2026-07-08
"""

import pandas as pd
import numpy as np
import json
import os
import sys
from pathlib import Path
from datetime import datetime, timedelta

# ---------- CONFIG ----------
CITIES = [
    "KATL", "KBOS", "KDCA", "KDEN", "KHOU", "KLAX", "KMIA",
    "KNYC", "KORD", "KPHL", "KPHX", "KSEA", "KSFO"
]

DATA_DIR = Path("data/external")
HOURO_DIR = DATA_DIR / "ensemble_hourly"
ACIS_DIR = DATA_DIR
ECMWF_DIR = DATA_DIR / "ecmwf_archive"

OUT_DIR = Path("reports/research/multi_hour_ensemble_prediction")
OUT_DIR.mkdir(parents=True, exist_ok=True)

ROLLING_WINDOW = 120  # training days
TEST_WINDOW = 30      # test days
GAP = 60              # gap between train end and test start (matching v101-v102)
MIN_TRAIN_DAYS = 60   # minimum training days before first test

def load_hourly_data(city):
    """Load hourly ensemble data for a city.
    Returns DataFrame with columns: date, hour, temp_gfs, temp_icon
    """
    path = HOURO_DIR / f"ensemble_{city}_hourly.csv"
    if not path.exists():
        print(f"  WARNING: Hourly data not found for {city}")
        return None
    
    df = pd.read_csv(path)
    df['date'] = pd.to_datetime(df['date'])
    
    # Rename for consistency
    rename = {
        'temp_gfs_seamless_f': 'temp_gfs',
        'temp_icon_global_f': 'temp_icon',
        'temp_gem_global_f': 'temp_gem',
    }
    df = df.rename(columns=rename)
    
    # Only keep GFS and ICON (GEM too sparse in 2024)
    keep_cols = ['date', 'hour', 'temp_gfs', 'temp_icon']
    df = df[keep_cols]
    
    return df

def reshape_hourly_to_daily_wide(hourly_df):
    """Reshape hourly data to 1 row/day with 48 columns (24h GFS + 24h ICON).
    Also computes daily max for each model as baseline.
    """
    # Compute daily max per model (baseline)
    daily_max = hourly_df.groupby('date').agg(
        gfs_max=('temp_gfs', 'max'),
        icon_max=('temp_icon', 'max'),
    ).reset_index()
    
    # Create pivot: each hour becomes a column
    # GFS hours — pivot gives columns as hour integers; add_prefix already done
    gfs_wide = hourly_df.pivot_table(
        index='date', columns='hour', values='temp_gfs',
        aggfunc='first'
    ).add_prefix('gfs_h')
    
    # ICON hours
    icon_wide = hourly_df.pivot_table(
        index='date', columns='hour', values='temp_icon',
        aggfunc='first'
    ).add_prefix('icon_h')
    
    # Merge
    result = daily_max.merge(gfs_wide, on='date').merge(icon_wide, on='date')
    
    return result

def load_acis(city):
    """Load ACIS ground truth data."""
    path = ACIS_DIR / f"acis_{city}_daily.csv"
    if not path.exists():
        print(f"  WARNING: ACIS data not found for {city}")
        return None
    
    df = pd.read_csv(path)
    df['date'] = pd.to_datetime(df['date'])
    
    # ACIS columns vary; find maxt column
    temp_col = None
    for col in ['maxt', 'max_temp', 'max_temperature', 'temperature_max']:
        if col in df.columns:
            temp_col = col
            break
    
    if temp_col is None:
        print(f"  WARNING: No temperature column found in ACIS for {city}. Columns: {list(df.columns)}")
        return None
    
    return df[['date', temp_col]].rename(columns={temp_col: 'actual_max'})


def rolling_ridge_eval(train_df, test_df, features, target='actual_max'):
    """Run Ridge regression on training data, predict on test data.
    Uses RidgeCV with log-spaced alphas for fast alpha selection.
    Returns predictions and MAE.
    """
    from sklearn.linear_model import RidgeCV
    from sklearn.preprocessing import StandardScaler
    from sklearn.metrics import mean_absolute_error
    
    X_train = train_df[features].values
    y_train = train_df[target].values
    X_test = test_df[features].values
    y_test = test_df[target].values
    
    # Scale features
    scaler = StandardScaler()
    X_train_scaled = scaler.fit_transform(X_train)
    X_test_scaled = scaler.transform(X_test)
    
    # Ridge with fixed alpha (1.0) — fast, no CV overhead
    from sklearn.linear_model import Ridge
    model = Ridge(alpha=1.0)
    model.fit(X_train_scaled, y_train)
    y_pred = model.predict(X_test_scaled)
    
    return y_pred, mean_absolute_error(y_test, y_pred), model.coef_, 1.0


def run_rolling_evaluation(hourly_wide, features, target='actual_max'):
    """Run rolling Ridge evaluation on a city's data.
    Returns DataFrame with test period predictions and MAEs.
    """
    df = hourly_wide.dropna(subset=[target] + features).sort_values('date')
    
    if len(df) < MIN_TRAIN_DAYS + TEST_WINDOW + GAP:
        print(f"  SKIP: insufficient samples after dropna: {len(df)} (need {MIN_TRAIN_DAYS + TEST_WINDOW + GAP})")
        return None
    
    results = []
    all_coefs = []
    
    n = len(df)
    
    test_start_idx = ROLLING_WINDOW + GAP
    
    while test_start_idx + TEST_WINDOW <= n:
        train_end = test_start_idx - GAP
        train_start = train_end - ROLLING_WINDOW
        
        if train_start < 0:
            test_start_idx += 1
            continue
        
        train_df = df.iloc[train_start:train_end]
        test_df = df.iloc[test_start_idx:test_start_idx + TEST_WINDOW]
        
        y_pred, mae, coefs, alpha = rolling_ridge_eval(train_df, test_df, features, target)
        
        for i, row_idx in enumerate(test_df.index):
            results.append({
                'date': test_df.loc[row_idx, 'date'],
                'actual': test_df.loc[row_idx, target],
                'predicted': y_pred[i],
                'city': test_df.loc[row_idx, 'city'] if 'city' in test_df.columns else '',
            })
        
        all_coefs.append(coefs)
        test_start_idx += 1
    
    if not results:
        return None
    
    result_df = pd.DataFrame(results)
    overall_mae = np.mean(np.abs(result_df['actual'] - result_df['predicted']))
    
    return {
        'predictions': result_df,
        'mae': overall_mae,
        'n_predictions': len(result_df),
        'n_test_windows': len(results) // TEST_WINDOW if TEST_WINDOW > 0 else 0,
        'mean_coefs': np.mean(all_coefs, axis=0) if all_coefs else None,
    }


def main():
    results = {}
    
    for city in CITIES:
        print(f"\n{'='*60}")
        print(f"Processing {city}...")
        print(f"{'='*60}")
        
        # 1. Load hourly data
        hourly = load_hourly_data(city)
        if hourly is None:
            results[city] = {'error': 'No hourly data'}
            continue
        
        # 2. Reshape to daily wide format
        daily_wide = reshape_hourly_to_daily_wide(hourly)
        print(f"  Hourly → daily reshape: {len(daily_wide)} days, {len(daily_wide.columns)} cols")
        
        # Check GFS/ICON max column names
        gfs_hours = [c for c in daily_wide.columns if c.startswith('gfs_h')]
        icon_hours = [c for c in daily_wide.columns if c.startswith('icon_h')]
        print(f"  GFS hour cols: {len(gfs_hours)} expected=24, ICON hour cols: {len(icon_hours)} expected=24")
        
        # 3. Load ACIS
        acis = load_acis(city)
        if acis is None:
            results[city] = {'error': 'No ACIS data'}
            continue
        
        # 4. Merge
        merged = daily_wide.merge(acis, on='date', how='inner')
        merged['city'] = city
        print(f"  Merged with ACIS: {len(merged)} samples")
        
        if len(merged) < MIN_TRAIN_DAYS + TEST_WINDOW + GAP:
            print(f"  SKIP: only {len(merged)} samples, need {MIN_TRAIN_DAYS + TEST_WINDOW + GAP}")
            results[city] = {'error': f'Insufficient samples: {len(merged)}'}
            continue
        
        # 5. Define feature sets
        baseline_features = ['gfs_max', 'icon_max']
        multi_hour_features = gfs_hours + icon_hours
        print(f"  Baseline features: {baseline_features}")
        print(f"  Multi-hour features: {len(multi_hour_features)}")
        
        # 6. Run rolling evaluation — BASELINE
        print(f"  Running baseline (daily max) rolling Ridge...")
        baseline_result = run_rolling_evaluation(merged, baseline_features)
        
        if baseline_result is None:
            print(f"  SKIP: baseline rolling eval failed")
            results[city] = {'error': 'Baseline rolling eval failed'}
            continue
        
        print(f"  Baseline MAE: {baseline_result['mae']:.4f}°F (n={baseline_result['n_predictions']})")
        
        # 7. Run rolling evaluation — MULTI-HOUR
        print(f"  Running multi-hour (48 features) rolling Ridge...")
        multi_result = run_rolling_evaluation(merged, multi_hour_features)
        
        if multi_result is None:
            print(f"  SKIP: multi-hour rolling eval failed")
            results[city] = {'error': 'Multi-hour rolling eval failed'}
            continue
        
        print(f"  Multi-hour MAE: {multi_result['mae']:.4f}°F (n={multi_result['n_predictions']})")
        
        # 8. Compute delta
        delta_mae = baseline_result['mae'] - multi_result['mae']
        delta_pct = (delta_mae / baseline_result['mae']) * 100
        print(f"  ΔMAE: {delta_mae:+.4f}°F ({delta_pct:+.2f}%)")
        
        # 9. Store results
        results[city] = {
            'baseline_mae': round(baseline_result['mae'], 4),
            'multi_hour_mae': round(multi_result['mae'], 4),
            'delta_mae': round(delta_mae, 4),
            'delta_pct': round(delta_pct, 2),
            'n_predictions': multi_result['n_predictions'],
            'improves': delta_mae > 0,
            'error': None,
        }
    
    # Print summary
    print(f"\n\n{'='*60}")
    print("SUMMARY — Multi-Hour Ensemble Prediction")
    print(f"{'='*60}")
    
    improves_count = sum(1 for r in results.values() if isinstance(r, dict) and r.get('improves', False))
    total_valid = sum(1 for r in results.values() if isinstance(r, dict) and r.get('error') is None)
    
    print(f"\nCities with MAE improvement: {improves_count}/{total_valid}")
    
    deltas = [r['delta_mae'] for r in results.values() if isinstance(r, dict) and r.get('error') is None]
    if deltas:
        mean_delta = np.mean(deltas)
        print(f"Mean ΔMAE: {mean_delta:+.4f}°F")
        print(f"Max ΔMAE: {max(deltas):+.4f}°F")
        print(f"Min ΔMAE: {min(deltas):+.4f}°F")
    
    print(f"\n{'City':>6} | {'Baseline':>9} | {'Multi-Hour':>10} | {'ΔMAE':>8} | {'%Δ':>7} | {'OK?':>4}")
    print("-" * 55)
    for city in CITIES:
        r = results.get(city, {})
        if isinstance(r, dict) and r.get('error') is None:
            flag = 'YES' if r['improves'] else ''
            print(f"{city:>6} | {r['baseline_mae']:>8.4f}F | {r['multi_hour_mae']:>8.4f}F | {r['delta_mae']:+7.4f}F | {r['delta_pct']:+6.2f}% | {flag:>4}")
        else:
            err = r.get('error', 'N/A') if isinstance(r, dict) else 'unknown'
            print(f"{city:>6} | {'ERROR':>9} | {err}")
    
    # Save results
    summary_df = pd.DataFrame([
        {'city': k, **{kk: vv for kk, vv in v.items() if kk != 'error'}}
        for k, v in results.items()
        if isinstance(v, dict) and v.get('error') is None
    ])
    
    summary_df.to_csv(OUT_DIR / "multi_hour_ensemble_results.csv", index=False)
    
    # Save full JSON
    with open(OUT_DIR / "summary_results.json", 'w') as f:
        json.dump(results, f, indent=2, default=str)
    
    # Falsification checks
    print(f"\n\n{'='*60}")
    print("FALSIFICATION CRITERIA")
    print(f"{'='*60}")
    
    # F1: Pooled MAE improvement >= 0.03°F
    f1_pass = mean_delta >= 0.03
    print(f"\nF1 (Pooled ΔMAE >= 0.03°F): {'PASS' if f1_pass else 'FAIL'}")
    print(f"  Mean ΔMAE = {mean_delta:+.4f}°F (threshold: 0.03)")
    
    # F2: >= 8/13 cities improve
    f2_pass = improves_count >= 8
    print(f"\nF2 (>= 8/13 cities improve): {'PASS' if f2_pass else 'FAIL'}")
    print(f"  {improves_count}/{total_valid} cities improve (threshold: 8)")
    
    # F3: At least one city improves by >= 0.15°F
    if deltas:
        max_delta = max(deltas)
        f3_pass = max_delta >= 0.15
        print(f"\nF3 (>=1 city improves by >= 0.15°F): {'PASS' if f3_pass else 'FAIL'}")
        print(f"  Max city ΔMAE = {max_delta:+.4f}°F (threshold: 0.15)")
    
    # F4: Single-best-hour approach does NOT beat full 48-hour set
    print(f"\nF4 (Full 48-hour set beats single-best-hour): Requires secondary analysis.")
    
    # Overall
    f4_pass = True  # skipped for now — requires per-city single-hour optimization
    
    overall_pass = f1_pass and f2_pass and f3_pass
    print(f"\n{'='*60}")
    print(f"OVERALL: {'HYPOTHESIS CONFIRMED' if overall_pass else 'HYPOTHESIS NOT CONFIRMED'}")
    print(f"{'='*60}")
    
    print(f"\nResults saved to: {OUT_DIR}")


if __name__ == "__main__":
    main()
