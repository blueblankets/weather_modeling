"""
section_c_gate_expansion_analysis.py
========================================
Test whether Open-Meteo hourly features + wind-direction bias corrections
can push KPHL, KORD, and KDEN past the Section C gate.

Pipeline:
1. Load multi-model forecast data and ACIS ground truth for each city
2. Merge with Open-Meteo hourly features
3. Add wind-direction quadrant features (from station_bias_corrections.json)
4. Train Ridge models with enhanced feature sets
5. Evaluate on 2026 OOS data
6. Compute market MAE from bracket prices
7. Report which cities pass the gate

Output:
- section_c_gate_expansion_results.csv
- section_c_gate_expansion_report.md
"""

import sys
import json
import csv
import math
import re
from pathlib import Path
from datetime import datetime

import numpy as np

# ---------------------------------------------------------------------------
# Paths
# ---------------------------------------------------------------------------
REPO_ROOT = Path(__file__).resolve().parent.parent.parent
DATA_EXTERNAL = REPO_ROOT / "data" / "external"
DATA_OPENMETEO = REPO_ROOT / "data" / "openmeteo"
MODEL_DIR = REPO_ROOT / "strategies" / "weather_modeling"
REPORT_DIR = REPO_ROOT / "reports" / "research" / "weather_model_gate_expansion"
REPORT_DIR.mkdir(parents=True, exist_ok=True)

TARGET_CITIES = ["KPHL", "KORD", "KDEN"]

# Wind direction quadrants
WIND_QUADRANTS = ["N", "NE", "E", "SE", "S", "SW", "W", "NW"]


def wind_quadrant_from_degrees(deg):
    """Convert wind direction in degrees to 8-point quadrant."""
    if deg is None:
        return "CALM"
    # Shift by 22.5 degrees then divide by 45
    idx = int((deg + 22.5) % 360 // 45)
    return WIND_QUADRANTS[idx]


def load_bias_corrections():
    """Load wind-direction bias corrections."""
    path = REPO_ROOT / "reports" / "research" / "station_settlement_mechanics" / "station_bias_corrections.json"
    with open(path, "r") as f:
        return json.load(f)


def load_openmeteo_models(station):
    """Load multi-model forecast CSV."""
    path = DATA_EXTERNAL / f"openmeteo_{station}_models.csv"
    if not path.exists():
        print(f"  WARNING: {path} not found", file=sys.stderr)
        return None
    data = {}
    with open(path, "r") as f:
        reader = csv.DictReader(f)
        for row in reader:
            data[row["date"]] = row
    return data


def load_acis(station):
    """Load ACIS ground truth data."""
    path = DATA_EXTERNAL / f"acis_{station}_daily.csv"
    if not path.exists():
        return None
    data = {}
    with open(path, "r") as f:
        reader = csv.DictReader(f)
        for row in reader:
            data[row["date"]] = row
    return data


def load_hourly_features(station):
    """Load Open-Meteo hourly features."""
    path = DATA_OPENMETEO / f"{station}_hourly_features.csv"
    if not path.exists():
        return None
    data = {}
    with open(path, "r") as f:
        reader = csv.DictReader(f)
        for row in reader:
            data[row["date"]] = row
    return data


def safe_float(val, default=None):
    if val is None or val == "" or val == "NA":
        return default
    try:
        return float(val)
    except (ValueError, TypeError):
        return default


def build_feature_vector(date, models_row, acis_row, hourly_row, bias_corrections, station, feature_set):
    """
    Build a feature vector for a given date and feature set.
    
    Feature sets:
    - "SAFE": model_mean, model_spread, gfs/icon/gem temps (baseline)
    - "SAFE+ECMWF": SAFE + ECMWF temp
    - "SAFE+ECMWF+H": SAFE + ECMWF + hourly features (humidity, wind, cloud, pressure, radiation)
    - "SAFE+ECMWF+H+W": SAFE + ECMWF + hourly + wind-direction correction
    """
    if models_row is None:
        return None
    
    features = []
    feature_names = []
    
    actual = safe_float(acis_row.get("maxt")) if acis_row else None
    if actual is None:
        return None
    
    # Base features (always included)
    model_mean = safe_float(models_row.get("model_mean"))
    model_spread = safe_float(models_row.get("model_spread"))
    temp_gfs = safe_float(models_row.get("temp_gfs_seamless"))
    temp_icon = safe_float(models_row.get("temp_icon_global"))
    temp_gem = safe_float(models_row.get("temp_gem_global"))
    
    # Convert C to F for model temps if needed
    # The CSV has temps in C
    temp_gfs_f = temp_gfs * 9/5 + 32 if temp_gfs is not None else None
    temp_icon_f = temp_icon * 9/5 + 32 if temp_icon is not None else None
    temp_gem_f = temp_gem * 9/5 + 32 if temp_gem is not None else None
    model_mean_f = model_mean * 9/5 + 32 if model_mean is not None else None
    
    target_f = actual  # ACIS maxt is in F
    
    if model_mean_f is None or temp_gfs_f is None:
        return None
    
    # ===== SAFE features =====
    feats = []
    fnames = []
    
    feats.append(model_mean_f)
    fnames.append("model_mean_f")
    
    feats.append(model_spread if model_spread is not None else 0.0)
    fnames.append("model_spread")
    
    for name, val in [("temp_gfs_f", temp_gfs_f), ("temp_icon_f", temp_icon_f), ("temp_gem_f", temp_gem_f)]:
        feats.append(val if val is not None else 0.0)
        fnames.append(name)
    
    # Model disagreement features
    gfs_icon_diff = (temp_gfs_f - temp_icon_f) if temp_gfs_f is not None and temp_icon_f is not None else 0.0
    gfs_gem_diff = (temp_gfs_f - temp_gem_f) if temp_gfs_f is not None and temp_gem_f is not None else 0.0
    icon_gem_diff = (temp_icon_f - temp_gem_f) if temp_icon_f is not None and temp_gem_f is not None else 0.0
    
    feats.extend([gfs_icon_diff, gfs_gem_diff, icon_gem_diff])
    fnames.extend(["gfs_icon_diff", "gfs_gem_diff", "icon_gem_diff"])
    
    model_vals = [v for v in [temp_gfs_f, temp_icon_f, temp_gem_f] if v is not None]
    model_std = np.std(model_vals) if len(model_vals) >= 2 else 0.0
    model_range = max(model_vals) - min(model_vals) if len(model_vals) >= 2 else 0.0
    
    feats.extend([model_std, model_range])
    fnames.extend(["model_std", "model_range"])
    
    # Seasonality
    try:
        dt = datetime.strptime(date, "%Y-%m-%d")
        month = dt.month
        day_of_year = dt.timetuple().tm_yday
    except ValueError:
        month = 1
        day_of_year = 1
    
    feats.extend([month, day_of_year])
    fnames.extend(["month", "day_of_year"])
    
    # ===== ECMWF features (SAFE+ECMWF) =====
    ecmwf_temp_c = safe_float(models_row.get("temp_ecmwf_ifs04"))
    ecmwf_temp_f = ecmwf_temp_c * 9/5 + 32 if ecmwf_temp_c is not None else None
    
    feats.append(ecmwf_temp_f if ecmwf_temp_f is not None else model_mean_f)
    fnames.append("ecmwf_temp_f")
    
    # ECMWF disagreement
    ecmwf_gfs_diff = (ecmwf_temp_f - temp_gfs_f) if ecmwf_temp_f is not None and temp_gfs_f is not None else 0.0
    ecmwf_icon_diff = (ecmwf_temp_f - temp_icon_f) if ecmwf_temp_f is not None and temp_icon_f is not None else 0.0
    ecmwf_gem_diff = (ecmwf_temp_f - temp_gem_f) if ecmwf_temp_f is not None and temp_gem_f is not None else 0.0
    
    feats.extend([ecmwf_gfs_diff, ecmwf_icon_diff, ecmwf_gem_diff])
    fnames.extend(["ecmwf_gfs_diff", "ecmwf_icon_diff", "ecmwf_gem_diff"])
    
    # ===== Hourly features (SAFE+ECMWF+H) =====
    if feature_set in ["SAFE+ECMWF+H", "SAFE+ECMWF+H+W"] and hourly_row is not None:
        # Wind features
        for hf in ["wind_speed_mean_mph", "wind_speed_max_mph", "wind_dir_mean_deg",
                   "morning_wind_mph", "afternoon_wind_mph"]:
            val = safe_float(hourly_row.get(hf))
            feats.append(val if val is not None else 0.0)
            fnames.append(hf)
        
        # Humidity features
        for hf in ["rh_mean", "rh_range", "morning_rh", "afternoon_rh"]:
            val = safe_float(hourly_row.get(hf))
            feats.append(val if val is not None else 0.0)
            fnames.append(hf)
        
        # Cloud cover features
        for hf in ["cloud_mean_pct", "morning_cloud_pct", "afternoon_cloud_pct", "night_cloud_pct"]:
            val = safe_float(hourly_row.get(hf))
            feats.append(val if val is not None else 0.0)
            fnames.append(hf)
        
        # Temperature-derived features (not the actual temp, but diurnal info)
        diurnal_range = safe_float(hourly_row.get("temp_diurnal_range"))
        feats.append(diurnal_range if diurnal_range is not None else 0.0)
        fnames.append("temp_diurnal_range")
        
        marine_supp = safe_float(hourly_row.get("marine_suppression"))
        feats.append(marine_supp if marine_supp is not None else 0.0)
        fnames.append("marine_suppression")
        
        cloud_humidity = safe_float(hourly_row.get("cloud_humidity_interaction"))
        feats.append(cloud_humidity if cloud_humidity is not None else 0.0)
        fnames.append("cloud_humidity_interaction")
        
        pressure = safe_float(hourly_row.get("pressure_mean_hpa"))
        feats.append(pressure if pressure is not None else 1013.0)
        fnames.append("pressure_mean_hpa")
        
        radiation = safe_float(hourly_row.get("radiation_sum_wm2"))
        feats.append(radiation if radiation is not None else 0.0)
        fnames.append("radiation_sum_wm2")
    
    # ===== Wind-direction correction features (SAFE+ECMWF+H+W) =====
    if feature_set == "SAFE+ECMWF+H+W":
        wind_dir = safe_float(hourly_row.get("wind_dir_mean_deg")) if hourly_row is not None else None
        quad = wind_quadrant_from_degrees(wind_dir)
        
        # Get bias correction for this city and quadrant
        city_bias = bias_corrections.get(station, {})
        quad_correction = city_bias.get("quadrant_bias_corrections_F", {}).get(quad, 0.0)
        
        feats.append(quad_correction)
        fnames.append("wind_quadrant_bias_F")
        
        # One-hot encode the quadrant (only for quadrants with non-zero corrections)
        for q in WIND_QUADRANTS:
            q_bias = city_bias.get("quadrant_bias_corrections_F", {}).get(q, 0.0)
            if abs(q_bias) > 0.5:  # Only include quadrants with meaningful corrections
                feats.append(1.0 if quad == q else 0.0)
                fnames.append(f"wind_dir_{q}")
        
        # Calm wind feature
        is_calm = 1.0 if quad == "CALM" else 0.0
        feats.append(is_calm)
        fnames.append("wind_calm")
    
    return np.array(feats, dtype=np.float64), np.array([target_f], dtype=np.float64), fnames


def train_ridge(X, y, alpha=10.0):
    """Simple Ridge regression (closed-form solution)."""
    n, p = X.shape
    # Add intercept column
    X_aug = np.column_stack([np.ones(n), X])
    # Ridge normal equations: (X'X + alpha*I)^{-1} X'y
    I = np.eye(p + 1)
    I[0, 0] = 0  # Don't regularize intercept
    try:
        beta = np.linalg.solve(X_aug.T @ X_aug + alpha * I, X_aug.T @ y.flatten())
    except np.linalg.LinAlgError:
        # Fallback to pseudo-inverse
        beta = np.linalg.lstsq(X_aug.T @ X_aug + alpha * I, X_aug.T @ y.flatten(), rcond=None)[0]
    return beta  # [intercept, coef_1, ..., coef_p]


def predict_ridge(X, beta):
    """Predict using trained Ridge coefficients."""
    n = X.shape[0]
    X_aug = np.column_stack([np.ones(n), X])
    return X_aug @ beta


def compute_mae(y_true, y_pred):
    return np.mean(np.abs(y_true - y_pred))


def load_market_data():
    """Load the existing section_c_gate_results for market MAE comparison."""
    path = MODEL_DIR / "section_c_gate_results.csv"
    market_mae = {}
    if path.exists():
        with open(path, "r") as f:
            reader = csv.DictReader(f)
            for row in reader:
                market_mae[row["station"]] = float(row["market_mae_f"])
    return market_mae


def run():
    print("=" * 70)
    print("SECTION C GATE EXPANSION ANALYSIS")
    print(f"Target cities: {', '.join(TARGET_CITIES)}")
    print(f"Date: {datetime.now().strftime('%Y-%m-%d %H:%M')}")
    print("=" * 70)
    
    bias_corrections = load_bias_corrections()
    market_mae_map = load_market_data()
    
    feature_sets = [
        "SAFE+ECMWF",        # Baseline (current production)
        "SAFE+ECMWF+H",      # + Hourly features
        "SAFE+ECMWF+H+W",    # + Hourly + Wind-direction correction
    ]
    
    results = []
    
    for station in TARGET_CITIES:
        print(f"\n--- {station} ---")
        
        models = load_openmeteo_models(station)
        if models is None:
            print(f"  SKIP: no model data for {station}")
            continue
        
        acis = load_acis(station)
        if acis is None:
            print(f"  SKIP: no ACIS data for {station}")
            continue
        
        hourly = load_hourly_features(station)
        if hourly is None:
            print(f"  WARNING: no hourly features for {station}, using SAFE+ECMWF only")
            hourly = {}
        
        market_mae = market_mae_map.get(station)
        if market_mae is None:
            print(f"  WARNING: no market MAE for {station} in gate results")
            continue
        
        # Build train/val split
        train_dates = []
        val_dates = []
        for date in sorted(models.keys()):
            if date < "2026-01-01":
                train_dates.append(date)
            else:
                val_dates.append(date)
        
        print(f"  Train: {len(train_dates)} days, Val: {len(val_dates)} days")
        print(f"  Market MAE: {market_mae:.3f}F")
        
        for fs in feature_sets:
            print(f"\n  Feature set: {fs}")
            
            # Build train data
            X_train_list = []
            y_train_list = []
            for date in train_dates:
                result = build_feature_vector(
                    date, models.get(date), acis.get(date), hourly.get(date),
                    bias_corrections, station, fs
                )
                if result is not None:
                    X_train_list.append(result[0])
                    y_train_list.append(result[1])
            
            if len(X_train_list) < 10:
                print(f"    SKIP: only {len(X_train_list)} training samples")
                continue
            
            X_train = np.vstack(X_train_list)
            y_train = np.vstack(y_train_list)
            
            # Train Ridge with alpha tuning
            best_alpha = 10.0
            best_val_mae = float("inf")
            
            for alpha in [0.1, 1.0, 5.0, 10.0, 20.0, 50.0, 100.0]:
                # Use last 20% of training as internal validation
                split = int(len(X_train) * 0.8)
                beta = train_ridge(X_train[:split], y_train[:split], alpha=alpha)
                preds = predict_ridge(X_train[split:], beta)
                mae = compute_mae(y_train[split:].flatten(), preds)
                if mae < best_val_mae:
                    best_val_mae = mae
                    best_alpha = alpha
            
            # Retrain on full training set with best alpha
            beta = train_ridge(X_train, y_train, alpha=best_alpha)
            
            # Evaluate on validation (2026)
            X_val_list = []
            y_val_list = []
            for date in val_dates:
                result = build_feature_vector(
                    date, models.get(date), acis.get(date), hourly.get(date),
                    bias_corrections, station, fs
                )
                if result is not None:
                    X_val_list.append(result[0])
                    y_val_list.append(result[1])
            
            if len(X_val_list) < 5:
                print(f"    SKIP: only {len(X_val_list)} validation samples")
                continue
            
            X_val = np.vstack(X_val_list)
            y_val = np.vstack(y_val_list)
            
            val_preds = predict_ridge(X_val, beta)
            ensemble_mae = compute_mae(y_val.flatten(), val_preds)
            advantage = market_mae - ensemble_mae
            gate_pass = advantage > 0
            
            print(f"    Alpha: {best_alpha:.1f}")
            print(f"    Train MAE: {compute_mae(y_train.flatten(), predict_ridge(X_train, beta)):.3f}F")
            print(f"    Val (2026) MAE: {ensemble_mae:.3f}F")
            print(f"    Market MAE: {market_mae:.3f}F")
            print(f"    Advantage: {advantage:+.3f}F")
            print(f"    Gate pass: {'YES' if gate_pass else 'NO'}")
            
            results.append({
                "station": station,
                "feature_set": fs,
                "train_n": len(X_train),
                "val_n": len(X_val),
                "n_features": X_train.shape[1],
                "best_alpha": best_alpha,
                "ensemble_mae_f": round(ensemble_mae, 3),
                "market_mae_f": market_mae,
                "advantage_f": round(advantage, 3),
                "gate_pass": "TRUE" if gate_pass else "FALSE",
            })
    
    # Save results
    results.sort(key=lambda r: (r["station"], r["feature_set"]))
    
    csv_path = REPORT_DIR / "section_c_gate_expansion_results.csv"
    fieldnames = [
        "station", "feature_set", "train_n", "val_n", "n_features",
        "best_alpha", "ensemble_mae_f", "market_mae_f", "advantage_f", "gate_pass"
    ]
    with open(csv_path, "w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(results)
    print(f"\nResults saved to {csv_path}")
    
    # Print summary table
    print("\n" + "=" * 70)
    print("SUMMARY TABLE")
    print("=" * 70)
    print(f"{'City':<8} {'Feature Set':<20} {'Ens MAE':<9} {'Mkt MAE':<9} {'Adv':<8} {'Gate':<6}")
    print("-" * 60)
    for r in results:
        print(f"{r['station']:<8} {r['feature_set']:<20} {r['ensemble_mae_f']:<9.3f} {r['market_mae_f']:<9.3f} {r['advantage_f']:<+8.3f} {'PASS' if r['gate_pass']=='TRUE' else 'FAIL':<6}")
    
    return results


if __name__ == "__main__":
    results = run()
