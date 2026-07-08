"""
section_c_gate_expansion_v2.py
================================
Properly analyze whether Open-Meteo hourly features + wind-direction bias
corrections can push KPHL, KORD, KDEN past the Section C gate.

Uses the EXACT methodology from train_safe_ridge_coefficients.py:
  - Existing engineered_features_training.csv as base
  - RidgeCV with StandardScaler, last 180 days OOS
  - Open-Meteo hourly features merged by date
  - Wind-direction quadrant bias corrections

Output: reports/research/weather_model_gate_expansion/
"""

import sys, json, warnings
from pathlib import Path
from datetime import datetime

import numpy as np
import pandas as pd
from sklearn.linear_model import RidgeCV
from sklearn.metrics import mean_absolute_error
from sklearn.preprocessing import StandardScaler

warnings.filterwarnings("ignore")

ROOT = Path(__file__).resolve().parent.parent.parent

TARGET_CITIES = ["KPHL", "KORD", "KDEN"]

# Paths
TRAINING_DATA = ROOT / "strategies" / "weather_modeling" / "engineered_features_training.csv"
GATE_RESULTS = ROOT / "strategies" / "weather_modeling" / "section_c_gate_results.csv"
REPORT_DIR = ROOT / "reports" / "research" / "weather_model_gate_expansion"
OPENMETEO_DIR = ROOT / "data" / "openmeteo"
BIAS_CORRECTIONS = ROOT / "reports" / "research" / "station_settlement_mechanics" / "station_bias_corrections.json"
OUTPUT_CSV = REPORT_DIR / "section_c_gate_expansion_v2_results.csv"
OUTPUT_COEFS = REPORT_DIR / "ridge_coefficients_gate_expansion.json"

REPORT_DIR.mkdir(parents=True, exist_ok=True)

# SAFE features already in the training CSV
SAFE_FEATURES = [
    "temp_gfs_seamless_f", "temp_icon_global_f", "temp_gem_global_f",
    "model_spread", "model_std", "model_range",
    "gfs_icon_diff", "gfs_gem_diff", "icon_gem_diff",
    "month", "day_of_year",
]

WIND_QUADRANTS = ["N", "NE", "E", "SE", "S", "SW", "W", "NW", "CALM"]


def wind_quadrant_from_degrees(deg):
    if deg is None or np.isnan(deg):
        return "CALM"
    idx = int((deg + 22.5) % 360 // 45)
    return WIND_QUADRANTS[idx]


def load_gate_market_maes():
    maes = {}
    if GATE_RESULTS.exists():
        df = pd.read_csv(GATE_RESULTS)
        for _, row in df.iterrows():
            if row.get("station") in TARGET_CITIES:
                maes[row["station"]] = float(row["market_mae_f"])
    return maes


def load_hourly_features():
    """Load Open-Meteo hourly features for all 3 target cities."""
    hourly = {}
    for city in TARGET_CITIES:
        path = OPENMETEO_DIR / f"{city}_hourly_features.csv"
        if path.exists():
            df = pd.read_csv(path)
            df["date"] = df["date"].astype(str)
            hourly[city] = df
            print(f"  Loaded {len(df)} hourly rows for {city}")
        else:
            print(f"  WARNING: No hourly features for {city}")
            hourly[city] = None
    return hourly


def load_bias_corrections():
    with open(BIAS_CORRECTIONS) as f:
        return json.load(f)


def build_openmeteo_features(hourly_df, bias_corrections, station):
    """
    Build Open-Meteo daily feature columns from hourly feature data.
    Returns a DataFrame keyed by date.
    """
    if hourly_df is None or len(hourly_df) == 0:
        return None
    
    df = hourly_df.copy()
    df["date"] = df["date"].astype(str)
    
    # Select non-temperature hourly features (temp is in model data already)
    om_features = [
        "wind_speed_mean_mph", "wind_speed_max_mph", "wind_dir_mean_deg",
        "morning_wind_mph", "afternoon_wind_mph",
        "rh_mean", "rh_range", "morning_rh", "afternoon_rh",
        "cloud_mean_pct", "morning_cloud_pct", "afternoon_cloud_pct", "night_cloud_pct",
        "temp_diurnal_range", "marine_suppression", "cloud_humidity_interaction",
        "pressure_mean_hpa", "radiation_sum_wm2", "radiation_max_wm2",
    ]
    
    result = df[["date"] + [f for f in om_features if f in df.columns]].copy()
    
    # Add wind-direction quadrant bias
    city_bias = bias_corrections.get(station, {}).get("quadrant_bias_corrections_F", {})
    # Add wind quadrant as a feature (one-hot for meaningful quadrants)
    result["wind_quadrant"] = result["wind_dir_mean_deg"].apply(
        lambda d: wind_quadrant_from_degrees(d) if pd.notna(d) else "CALM"
    )
    
    # Add bias correction by quadrant
    result["wind_quadrant_bias_F"] = result["wind_quadrant"].map(
        lambda q: city_bias.get(q, 0.0)
    )
    
    # One-hot encode only quadrants with meaningful corrections (|bias| > 0.5F)
    for q in WIND_QUADRANTS:
        q_bias = city_bias.get(q, 0.0)
        if abs(q_bias) > 0.5:
            result[f"wind_dir_{q}"] = (result["wind_quadrant"] == q).astype(float)
    
    # Drop the string quadrant column
    result = result.drop(columns=["wind_quadrant"], errors="ignore")
    
    return result


def run():
    print("=" * 72)
    print("  SECTION C GATE EXPANSION ANALYSIS v2")
    print(f"  Target cities: {', '.join(TARGET_CITIES)}")
    print(f"  {datetime.now().strftime('%Y-%m-%d %H:%M')}")
    print("=" * 72)
    
    market_maes = load_gate_market_maes()
    print(f"\nMarket MAEs from gate results:")
    for city, mae in market_maes.items():
        print(f"  {city}: {mae:.3f}F")
    
    # Load training data
    train_df = pd.read_csv(TRAINING_DATA)
    train_df["date"] = train_df["date"].astype(str)
    print(f"\nLoaded {len(train_df)} training rows across {train_df['station'].nunique()} cities")
    
    # Load hourly features
    print("\nLoading hourly features...")
    hourly_dfs = load_hourly_features()
    
    # Load bias corrections
    bias_corrections = load_bias_corrections()
    
    # Define feature sets to test
    # Note: For KPHL/KORD/KDEN, ECMWF column is all NaN, so SAFE+ECMWF == SAFE
    feature_sets = ["SAFE", "SAFE+H", "SAFE+H+W"]
    
    all_results = []
    all_coefficients = {}
    
    for station in TARGET_CITIES:
        print(f"\n{'=' * 60}")
        print(f"  STATION: {station}")
        print(f"{'=' * 60}")
        
        market_mae = market_maes.get(station)
        if market_mae is None:
            print(f"  ERROR: No market MAE for {station}")
            continue
        
        # Filter to this city
        data = train_df[train_df["station"] == station].copy()
        data = data.sort_values("date").reset_index(drop=True)
        print(f"  Total rows: {len(data)}")
        
        # Build hourly features DataFrame for merge
        om_df = build_openmeteo_features(hourly_dfs.get(station), bias_corrections, station)
        
        for fs in feature_sets:
            print(f"\n  --- Feature set: {fs} ---")
            
            # Build feature list
            feature_cols = [c for c in SAFE_FEATURES if c in data.columns]
            
            # Add ECMWF if available (it's not for these cities, but check anyway)
            if "SAFE+ECMWF" in fs and "temp_ecmwf_f" in data.columns:
                if data["temp_ecmwf_f"].notna().sum() > 10:
                    feature_cols.append("temp_ecmwf_f")
            
            # Merge hourly features
            if "H" in fs and om_df is not None:
                data_with_om = data.merge(om_df, on="date", how="left")
                # Add Open-Meteo feature columns
                om_cols = [c for c in om_df.columns if c not in ["date", "wind_dir_mean_deg"]]
                om_cols_available = [c for c in om_cols if c in data_with_om.columns]
                for col in om_cols_available:
                    if col not in feature_cols:
                        feature_cols.append(col)
                print(f"    Open-Meteo features added: {len(om_cols_available)}")
            else:
                data_with_om = data.copy()
            
            # Add wind-direction features (SAFE+H+W)
            # The wind quadrant features are already in om_df and merged above
            # But we also want the bias correction directly as a feature
            
            if fs == "SAFE+H+W":
                # wind_quadrant_bias_F and wind_dir_* were added in build_openmeteo_features
                pass
            
            # Target
            target_col = "actual_temp"
            
            # Drop rows with missing features
            valid = data_with_om[target_col].notna()
            for c in feature_cols:
                valid = valid & data_with_om[c].notna() if c in data_with_om.columns else valid
            
            data_clean = data_with_om[valid].reset_index(drop=True)
            
            if len(data_clean) < 30:
                print(f"    ERROR: Only {len(data_clean)} valid rows")
                continue
            
            print(f"    Valid rows: {len(data_clean)}")
            
            # Time split: last 180 days OOS
            n_oos = min(180, max(30, len(data_clean) // 4))
            split = len(data_clean) - n_oos
            train = data_clean.iloc[:split]
            test = data_clean.iloc[split:]
            
            X_train = train[feature_cols].values
            y_train = train[target_col].values
            X_test = test[feature_cols].values
            y_test = test[target_col].values
            
            # Scale and train RidgeCV
            scaler = StandardScaler()
            X_train_sc = scaler.fit_transform(X_train)
            X_test_sc = scaler.transform(X_test)
            
            alphas = np.logspace(-1, 3, 20)
            ridge = RidgeCV(alphas=alphas, scoring="neg_mean_absolute_error", fit_intercept=True)
            ridge.fit(X_train_sc, y_train)
            
            train_pred = ridge.predict(X_train_sc)
            test_pred = ridge.predict(X_test_sc)
            train_mae = mean_absolute_error(y_train, train_pred)
            test_mae = mean_absolute_error(y_test, test_pred)
            
            # Un-scale coefficients
            std = scaler.scale_
            mean = scaler.mean_
            coef_raw = ridge.coef_ / std
            intercept_raw = ridge.intercept_ - np.sum(mean * ridge.coef_ / std)
            
            advantage = market_mae - test_mae
            gate_pass = advantage > 0
            
            print(f"    Alpha: {ridge.alpha_:.2f}")
            print(f"    Features: {len(feature_cols)}")
            print(f"    Train MAE: {train_mae:.3f}F (n={len(y_train)})")
            print(f"    Test MAE:  {test_mae:.3f}F (n={len(y_test)})")
            print(f"    Market MAE: {market_mae:.3f}F")
            print(f"    Advantage:  {advantage:+.3f}F")
            print(f"    Gate:       {'PASS' if gate_pass else 'FAIL'}")
            
            # Show top features
            feat_importance = sorted(zip(feature_cols, coef_raw, ridge.coef_),
                                     key=lambda x: abs(x[1]), reverse=True)
            print(f"    Top 5 features (raw coeff):")
            for name, raw, sc in feat_importance[:5]:
                print(f"      {name}: raw={raw:+.4f}  scaled={sc:+.4f}")
            
            all_results.append({
                "station": station,
                "feature_set": fs,
                "train_n": len(y_train),
                "test_n": len(y_test),
                "n_features": len(feature_cols),
                "best_alpha": float(ridge.alpha_),
                "train_mae_f": float(round(train_mae, 3)),
                "test_mae_f": float(round(test_mae, 3)),
                "market_mae_f": float(market_mae),
                "advantage_f": float(round(advantage, 3)),
                "gate_pass": "TRUE" if gate_pass else "FALSE",
            })
            
            # Save coefficients for best feature set
            key = f"{station}_{fs}"
            all_coefficients[key] = {
                "features": feature_cols,
                "coefs_raw": [round(float(c), 6) for c in coef_raw],
                "intercept_raw": round(float(intercept_raw), 6),
                "coefs_scaled": [round(float(c), 6) for c in ridge.coef_],
                "intercept_scaled": round(float(ridge.intercept_), 6),
                "scaler_mean": [round(float(m), 6) for m in mean],
                "scaler_std": [round(float(s), 6) for s in std],
                "alpha": float(ridge.alpha_),
                "feature_set": fs,
                "test_mae_f": float(round(test_mae, 3)),
                "advantage_vs_market": float(round(advantage, 3)),
            }
    
    # Save results
    results_df = pd.DataFrame(all_results)
    results_df.to_csv(OUTPUT_CSV, index=False)
    print(f"\nResults saved to {OUTPUT_CSV}")
    
    with open(OUTPUT_COEFS, "w") as f:
        json.dump(all_coefficients, f, indent=2)
    print(f"Coefficients saved to {OUTPUT_COEFS}")
    
    # Summary table
    print("\n" + "=" * 72)
    print("  SUMMARY TABLE")
    print("=" * 72)
    print(f"{'City':<8} {'Feat Set':<12} {'Ens MAE':<10} {'Mkt MAE':<10} {'Adv':<8} {'Gate':<6}")
    print("-" * 54)
    for r in all_results:
        print(f"{r['station']:<8} {r['feature_set']:<12} {r['test_mae_f']:<10.3f} {r['market_mae_f']:<10.3f} {r['advantage_f']:<+8.3f} {'PASS' if r['gate_pass']=='TRUE' else 'FAIL':<6}")
    
    print("\n  Best improvement per city:")
    for city in TARGET_CITIES:
        city_results = [r for r in all_results if r["station"] == city]
        if city_results:
            base = next((r for r in city_results if r["feature_set"] == "SAFE"), None)
            best = min(city_results, key=lambda r: r["test_mae_f"])
            if base and best:
                improvement = base["test_mae_f"] - best["test_mae_f"]
                print(f"  {city}: SAFE={base['test_mae_f']:.3f}F -> {best['feature_set']}={best['test_mae_f']:.3f}F (Δ={improvement:+.3f}F, {'PASSES' if best['gate_pass']=='TRUE' else 'FAILS'} gate)")
    
    return all_results


if __name__ == "__main__":
    results = run()
