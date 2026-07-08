"""
LAX KXLOWT Data Validation and mu_k Analysis
===============================================
After collecting LAX KXLOWT T-24h data, validate quality, compute
market mu_k, and check the Section C gate with the 4-model ensemble.

Usage: python scripts/research/lax_lowt_t24h_validation.py
"""

import pandas as pd
import numpy as np
import json
import sys
from pathlib import Path
from collections import defaultdict

ROOT = Path(r"E:\Projects\kalshi_weather_agent_loops")
OUT = ROOT / "reports" / "research" / "lax_lowt_t24h_data_collection"
OUT.mkdir(parents=True, exist_ok=True)

print("=" * 60)
print("LAX KXLOWT T-24h Data Validation and mu_k Analysis")
print("=" * 60)

# ============================================================
# STEP 1: Load the collected T-24h data
# ============================================================
print("\n" + "=" * 60)
print("STEP 1: Load Collected T-24h Data")
print("=" * 60)

t24h_path = OUT / "lax_lowt_t24h_prices.csv"
df = pd.read_csv(t24h_path)
print(f"Loaded {len(df)} rows, {df['event_ticker'].nunique()} events")
print(f"Date range: {df['event_date'].min()} to {df['event_date'].max()}")
print(f"Resolved events: {df['actual_temp'].notna().sum() // 6}")

# Quality checks
mid_missing = df['t24h_midpoint'].isna().sum()
print(f"Missing midpoint: {mid_missing} ({mid_missing / len(df) * 100:.1f}%)")

# Parse prices
df['t24h_midpoint'] = pd.to_numeric(df['t24h_midpoint'], errors='coerce')
df['t24h_yes_bid'] = pd.to_numeric(df['t24h_yes_bid'], errors='coerce')
df['t24h_yes_ask'] = pd.to_numeric(df['t24h_yes_ask'], errors='coerce')
df['actual_temp'] = pd.to_numeric(df['actual_temp'], errors='coerce')
df['total_volume'] = pd.to_numeric(df['total_volume'], errors='coerce').fillna(0)
df['hours_from_target'] = pd.to_numeric(df['hours_from_target'], errors='coerce')

# ============================================================
# STEP 2: Estimate mu_k (probability-weighted mean)
# ============================================================
print("\n" + "=" * 60)
print("STEP 2: Estimate Market mu_k")
print("=" * 60)


def bracket_center(row):
    """Get the center temperature of a bracket."""
    st = str(row['strike_type']).strip()
    try:
        if st in ('between', 'Between'):
            floor = float(row['floor_strike']) if not pd.isna(row['floor_strike']) else np.nan
            cap = float(row['cap_strike']) if not pd.isna(row['cap_strike']) else np.nan
            if not np.isnan(floor) and not np.isnan(cap):
                return (floor + cap) / 2
        elif st in ('less', 'Less'):
            cap = float(row['cap_strike']) if not pd.isna(row['cap_strike']) else np.nan
            if not np.isnan(cap):
                return cap - 0.5
        elif st in ('greater', 'Greater'):
            floor = float(row['floor_strike']) if not pd.isna(row['floor_strike']) else np.nan
            if not np.isnan(floor):
                return floor
    except (ValueError, TypeError):
        pass
    return None


def estimate_mu_k(event_df):
    """Estimate mu_k using probability-weighted mean."""
    brackets = []
    for _, row in event_df.iterrows():
        center = bracket_center(row)
        if center is not None and row['t24h_midpoint'] > 0:
            brackets.append({'center': center, 'midpoint': row['t24h_midpoint']})
    
    if not brackets:
        return None, None
    
    total_prob = sum(b['midpoint'] for b in brackets)
    if total_prob <= 0:
        return None, None
    
    mu = sum(b['center'] * (b['midpoint'] / total_prob) for b in brackets)
    
    # R1 baseline (highest midpoint)
    brackets.sort(key=lambda x: x['midpoint'], reverse=True)
    r1_center = brackets[0]['center'] if brackets else None
    
    return mu, r1_center


# Compute mu_k per event
event_results = []
for event_ticker, event_data in df.groupby('event_ticker'):
    date = event_data['event_date'].iloc[0]
    actual_temp = event_data['actual_temp'].iloc[0]
    result = event_data['result'].iloc[0]
    total_vol = event_data['total_volume'].sum()
    mid_sum = event_data['t24h_midpoint'].sum()
    max_mid = event_data['t24h_midpoint'].max()
    min_mid = event_data['t24h_midpoint'].min()
    avg_spread = (event_data['t24h_yes_ask'] - event_data['t24h_yes_bid']).mean()
    
    mu_k, r1_center = estimate_mu_k(event_data)
    
    event_results.append({
        'event_ticker': event_ticker,
        'event_date': date,
        'mu_k': mu_k,
        'mu_k_baseline': r1_center,
        'mu_k_method': 'pw_mean',
        'actual_temp': actual_temp,
        'result': result,
        'n_brackets': len(event_data),
        'total_mid_sum': mid_sum,
        'max_midpoint': max_mid,
        'min_midpoint': min_mid,
        'avg_spread': avg_spread,
        'total_volume': total_vol,
    })

results_df = pd.DataFrame(event_results)
print(f"Computed mu_k for {len(results_df)} events")

# Error analysis
resolved = results_df[results_df['actual_temp'].notna()].copy()
resolved['abs_error'] = np.abs(resolved['actual_temp'] - resolved['mu_k'])
resolved['abs_error_baseline'] = np.abs(resolved['actual_temp'] - resolved['mu_k_baseline'])
resolved['error'] = resolved['actual_temp'] - resolved['mu_k']

mae = resolved['abs_error'].mean()
mae_bl = resolved['abs_error_baseline'].mean()
mean_err = resolved['error'].mean()

print(f"\nMarket mu_k quality (LAX KXLOWT, {len(resolved)} resolved events):")
print(f"  MAE (pw_mean):    {mae:.3f}F")
print(f"  MAE (R1 baseline): {mae_bl:.3f}F")
print(f"  Mean error:       {mean_err:+.3f}F (positive = market colder than actual)")
print(f"  25th %ile error:  {resolved['error'].quantile(0.25):+.3f}F")
print(f"  75th %ile error:  {resolved['error'].quantile(0.75):+.3f}F")

# Save mu_k results
results_df.to_csv(OUT / "lax_lowt_mu_k_results.csv", index=False)
print(f"\nSaved mu_k results to laz_lowt_mu_k_results.csv")

# ============================================================
# STEP 3: Section C Gate — Does ensemble beat market?
# ============================================================
print("\n" + "=" * 60)
print("STEP 3: Section C Gate — Ensemble vs Market")
print("=" * 60)

# Load 4-model ensemble predictions (from hrrr_lowt_min_temp_integration)
ensemble_path = ROOT / "reports" / "research" / "hrrr_lowt_min_temp_integration" / "daily_min_data.csv"
ridge_coef_path = ROOT / "reports" / "research" / "hrrr_lowt_min_temp_integration" / "ridge_coefficients.json"
if not ridge_coef_path.exists():
    # Fall back to 3-model coefficients
    ridge_coef_path = ROOT / "strategies" / "weather_modeling" / "ridge_coefficients_lowt_min_temp.json"

if not ensemble_path.exists():
    print(f"WARNING: No ensemble data at {ensemble_path}")
    print("Cannot compute Section C gate without ensemble predictions.")
    gate_possible = False
else:
    gate_possible = True
    daily = pd.read_csv(ensemble_path)
    print(f"Loaded ensemble data: {len(daily)} rows")
    
    # Filter for LAX
    lax_daily = daily[daily['station'] == 'KLAX'].copy()
    print(f"LAX rows: {len(lax_daily)}")
    
    # Load 4-model coefficients
    with open(ridge_coef_path) as f:
        coefs = json.load(f)
    
    lax_coef = coefs.get('KLAX', coefs.get('KLAX', None))
    if not lax_coef:
        print("ERROR: No LAX coefficients found!")
        gate_possible = False
    else:
        print(f"LAX coefficients: GFS={lax_coef['gfs']:.4f} ICON={lax_coef['icon']:.4f} "
              f"GEM={lax_coef['gem']:.4f} HRRR={lax_coef.get('hrrr', 0):.4f} "
              f"intercept={lax_coef['intercept']:.2f}")
        
        lax_daily['date'] = pd.to_datetime(lax_daily['date']).dt.date
        
        # Compute ensemble prediction
        if 'hrrr_min_f' in lax_daily.columns:
            lax_daily['ensemble_pred'] = (
                lax_coef['gfs'] * lax_daily['gfs_min_f'] +
                lax_coef['icon'] * lax_daily['icon_min_f'] +
                lax_coef['gem'] * lax_daily['gem_min_f'] +
                lax_coef.get('hrrr', 0) * lax_daily['hrrr_min_f'] +
                lax_coef['intercept']
            )
            model_str = "4-model (GFS/ICON/GEM/HRRR)"
        else:
            lax_daily['ensemble_pred'] = (
                lax_coef['gfs'] * lax_daily['gfs_min_f'] +
                lax_coef['icon'] * lax_daily['icon_min_f'] +
                lax_coef['gem'] * lax_daily['gem_min_f'] +
                lax_coef['intercept']
            )
            model_str = "3-model (GFS/ICON/GEM)"
        
        lax_daily['abs_error'] = np.abs(lax_daily['actual_min_f'] - lax_daily['ensemble_pred'])
        
        # Merge with market mu_k
        resolved['event_date_dt'] = pd.to_datetime(resolved['event_date']).dt.date
        
        # Rename columns to avoid conflicts
        resolved_renamed = resolved.rename(columns={'abs_error': 'mu_k_abs_error', 'error': 'mu_k_error', 'abs_error_baseline': 'mu_k_abs_error_bl'})
        merged = resolved_renamed.merge(lax_daily, left_on='event_date_dt', right_on='date', how='inner')
        
        print(f"\nMerged events: {len(merged)} (market + ensemble data overlap)")
        
        if len(merged) >= 5:
            ensemble_mae = merged['abs_error'].mean()
            market_mae = merged['mu_k_abs_error'].mean()  # market abs_error
            advantage = ensemble_mae - market_mae
            
            print(f"\nSection C Gate Results (LAX KXLOWT, {model_str}):")
            print(f"  Ensemble MAE:   {ensemble_mae:.3f}F")
            print(f"  Market MAE:     {market_mae:.3f}F (mu_k pw_mean)")
            print(f"  Advantage:      {advantage:+.3f}F ({'ensemble better' if advantage < 0 else 'ensemble worse'})")
            print(f"  Gate PASS:      {'YES' if advantage < 0 else 'NO'}")
            
            # Also check with 3-model only
            if 'hrrr_min_f' in lax_daily.columns:
                lax_daily['ensemble_pred_3'] = (
                    lax_coef['gfs'] * lax_daily['gfs_min_f'] +
                    lax_coef['icon'] * lax_daily['icon_min_f'] +
                    lax_coef['gem'] * lax_daily['gem_min_f'] +
                    lax_coef['intercept']
                )
                lax_daily['abs_error_3'] = np.abs(lax_daily['actual_min_f'] - lax_daily['ensemble_pred_3'])
                merged_3 = resolved.merge(lax_daily, left_on='event_date_dt', right_on='date', how='inner')
                ensemble_mae_3 = merged_3['abs_error_3'].mean()
                advantage_3 = ensemble_mae_3 - market_mae
                print(f"\n  3-model only:")
                print(f"  Ensemble MAE:   {ensemble_mae_3:.3f}F")
                print(f"  Advantage:      {advantage_3:+.3f}F ({'ensemble better' if advantage_3 < 0 else 'ensemble worse'})")
            
            # Comparison with v92 HRRR results
            print(f"\n  vs Heuristic (v92, no market data): Table below")
            print(f"  {'Metric':<40} {'Value'}")
            print(f"  {'─' * 40} {'─' * 20}")
            print(f"  {'Ensemble MAE (4-model)':<40} {ensemble_mae:.3f}F")
            print(f"  {'Market mu_k MAE (pw_mean)':<40} {market_mae:.3f}F")
            print(f"  {'HRRR-based ensemble improvement':<40} {'+10.1% (known from v92)'}")
            
            # Save gate results
            gate_row = {
                'station': 'KLAX',
                'series_ticker': 'KXLOWTLAX',
                'n_events': len(merged),
                'model': model_str,
                'ensemble_mae_f': round(float(ensemble_mae), 3),
                'market_mae_f': round(float(market_mae), 3),
                'advantage_f': round(float(advantage), 3),
                'gate_pass': advantage < 0,
                'market_mae_baseline_f': round(float(merged['mu_k_abs_error_bl'].mean()), 3),
            }
            gate_df = pd.DataFrame([gate_row])
            gate_df.to_csv(OUT / "lax_lowt_section_c_gate.csv", index=False)
            print(f"\nSaved gate results to lax_lowt_section_c_gate.csv")
            
            # Save merged data
            merged.to_csv(OUT / "lax_lowt_market_ensemble_merged.csv", index=False)
            print(f"Saved merged market+ensemble data")
        else:
            print(f"ERROR: Only {len(merged)} merged events — insufficient for gate evaluation")
            gate_possible = False

# ============================================================
# STEP 4: Summary Statistics and Data Quality Report
# ============================================================
print("\n" + "=" * 60)
print("STEP 4: Data Quality Summary")
print("=" * 60)

print(f"\nCollection summary:")
print(f"  Total rows:            {len(df)}")
print(f"  Total events:          {df['event_ticker'].nunique()}")
print(f"  Resolved events:       {int(df['actual_temp'].notna().sum() / 6)}")
print(f"  Date range:            {df['event_date'].min()} to {df['event_date'].max()}")
print(f"  All midpoints present: {'YES' if mid_missing == 0 else 'NO'}")
print(f"  Avg spread:            {df['t24h_yes_ask'].sub(df['t24h_yes_bid']).mean():.4f}")
print(f"  Events with prob <0.5: {(results_df['total_mid_sum'] < 0.5).sum()}")
print(f"  Events with prob >2.0: {(results_df['total_mid_sum'] > 2.0).sum()}")

print(f"\nmu_k quality (resolved events):")
print(f"  MAE (pw_mean):         {mae:.3f}F")
print(f"  MAE (R1 baseline):     {mae_bl:.3f}F")
print(f"  Mean error:            {mean_err:+.3f}F")
print(f"  RMSE:                  {np.sqrt((resolved['error']**2).mean()):.3f}F")
print(f"  N resolved:            {len(resolved)}")

if gate_possible:
    print(f"\nSection C gate:")
    print(f"  Gate PASS:            {'YES' if advantage < 0 else 'NO'}")
    print(f"  Ensemble advantage:   {advantage:+.3f}F")
    print(f"  Ensemble MAE:         {ensemble_mae:.3f}F")
    print(f"  Market MAE:           {market_mae:.3f}F")

print(f"\nOutputs saved to: {OUT}")
print(f"  - lax_lowt_t24h_prices.csv (collected T-24h data)")
print(f"  - lax_lowt_mu_k_results.csv (mu_k estimates)")
if gate_possible:
    print(f"  - lax_lowt_section_c_gate.csv (Section C gate result)")
    print(f"  - lax_lowt_market_ensemble_merged.csv (merged data)")
