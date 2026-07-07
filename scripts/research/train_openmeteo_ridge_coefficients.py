"""
train_openmeteo_ridge_coefficients.py
=======================================
Train per-city Ridge models for KSFO, KPHX, KSEA using Open-Meteo
hourly-derived features. Saves coefficients in the same JSON format
as ridge_coefficients_safe.json for use by the EV pipeline.

At inference time, the EV pipeline needs to fetch Open-Meteo HOURLY
forecast, aggregate to daily features, then apply the saved coefficients.

Usage:
  .venv/Scripts/python.exe scripts/research/train_openmeteo_ridge_coefficients.py

Output:
  strategies/weather_modeling/ridge_coefficients_openmeteo.json
  — Per-city dict with OM features: feature names, coefficients, intercept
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

TRAINING_DATA = ROOT / "strategies" / "weather_modeling" / "engineered_features_training.csv"
ECMWF_DIR = ROOT / "data" / "external" / "ecmwf_archive"
GATE_RESULTS = ROOT / "strategies" / "weather_modeling" / "section_c_gate_results.csv"
OPENMETEO_DIR = ROOT / "data" / "openmeteo"
EXISTING_SAFE = ROOT / "strategies" / "weather_modeling" / "ridge_coefficients_safe.json"
OUTPUT_PATH = ROOT / "strategies" / "weather_modeling" / "ridge_coefficients_openmeteo.json"

# The 3 new gate-passing cities
NEW_CITIES = ["KSFO", "KPHX", "KSEA"]

# SAFE features
SAFE_FEATURES = [
    "temp_gfs_seamless_f", "temp_icon_global_f", "temp_gem_global_f",
    "model_spread", "model_std", "model_range",
    "gfs_icon_diff", "gfs_gem_diff", "icon_gem_diff",
    "month", "day_of_year",
]

# Open-Meteo hourly-derived features used in the experiment
OM_FEATURE_NAMES = [
    "om_rh_mean", "om_rh_range", "om_morning_rh", "om_afternoon_rh",
    "om_wind_mean", "om_wind_max", "om_wind_dir",
    "om_morning_wind", "om_afternoon_wind",
    "om_cloud_mean", "om_morning_cloud", "om_afternoon_cloud", "om_night_cloud",
    "om_diurnal_range", "om_morning_temp", "om_afternoon_temp",
    "om_marine_suppression", "om_cloud_humidity",
    "om_pressure",
    "om_rh_mean_sq", "om_wind_mean_sq", "om_cloud_mean_sq", "om_diurnal_range_sq",
]

# City-specific OM features
CITY_OM_FEATURES = {
    "KSFO": ["om_onshore_wind", "om_marine_composite", "om_temp_winddir"],
    "KPHX": ["om_desert_dryness", "om_dewpoint_depression", "om_heat_accumulation"],
    "KSEA": ["om_onshore_wind", "om_marine_composite", "om_temp_winddir"],
}


def load_market_maes():
    """Load market MAE from gate results."""
    maes = {}
    if GATE_RESULTS.exists():
        df = pd.read_csv(GATE_RESULTS)
        for _, row in df.iterrows():
            station = row.get("station", "")
            if station:
                try:
                    maes[station] = float(row["market_mae_f"])
                except (ValueError, TypeError):
                    pass
    return maes


def compute_openmeteo_features(om_df, station):
    """Compute OM feature columns (same as in failing_cities_nws_features.py)."""
    if om_df is None or len(om_df) == 0:
        return None

    df = om_df.copy()

    features = {
        "date": df["date"],
        # Humidity
        "om_rh_mean": df["rh_mean"],
        "om_rh_range": df["rh_range"],
        "om_morning_rh": df["morning_rh"],
        "om_afternoon_rh": df["afternoon_rh"],
        # Wind
        "om_wind_mean": df["wind_speed_mean_mph"],
        "om_wind_max": df["wind_speed_max_mph"],
        "om_wind_dir": df["wind_dir_mean_deg"],
        "om_morning_wind": df["morning_wind_mph"],
        "om_afternoon_wind": df["afternoon_wind_mph"],
        # Cloud
        "om_cloud_mean": df["cloud_mean_pct"],
        "om_morning_cloud": df["morning_cloud_pct"],
        "om_afternoon_cloud": df["afternoon_cloud_pct"],
        "om_night_cloud": df["night_cloud_pct"],
        # Temperature metrics
        "om_diurnal_range": df["temp_diurnal_range"],
        "om_morning_temp": df["morning_temp_f"],
        "om_afternoon_temp": df["afternoon_temp_f"],
        # Marine layer proxy
        "om_marine_suppression": df["marine_suppression"],
        "om_cloud_humidity": df["cloud_humidity_interaction"],
        # Pressure
        "om_pressure": df["pressure_mean_hpa"],
    }

    # City-specific interactions
    if station in ("KSFO", "KSEA"):
        df["om_onshore_wind"] = (
            (df.get("wind_dir_mean_deg", pd.Series(0, index=df.index)).between(200, 330)).astype(float)
            * df.get("wind_speed_mean_mph", 0)
        )
        features["om_onshore_wind"] = df["om_onshore_wind"]

        marine = (
            (df.get("morning_cloud_pct", 0) > 60).astype(float)
            + (df.get("morning_rh", 0) > 80).astype(float)
            + (df.get("wind_dir_mean_deg", 0).between(200, 330)).astype(float)
        )
        df["om_marine_composite"] = marine
        features["om_marine_composite"] = df["om_marine_composite"]

        df["om_temp_winddir"] = (df["temp_mean_f"] * df.get("wind_dir_mean_deg", 0)) / 100.0
        features["om_temp_winddir"] = df["om_temp_winddir"]

    if station == "KPHX":
        df["om_desert_dryness"] = (100 - df.get("rh_mean", 100)) * (df.get("wind_speed_mean_mph", 0) / 10.0)
        features["om_desert_dryness"] = df["om_desert_dryness"]

        df["om_dewpoint_depression"] = df.get("afternoon_temp_f", 70) - (
            df.get("afternoon_temp_f", 70) - (100.0 - df.get("afternoon_rh", 50)) / 5.0
        )
        features["om_dewpoint_depression"] = df["om_dewpoint_depression"]

        df["om_heat_accumulation"] = df.get("temp_mean_f", 70) - df.get("night_cloud_pct", 50) / 10.0
        features["om_heat_accumulation"] = df["om_heat_accumulation"]

    # Nonlinear expansions
    _col_map = {
        "om_rh_mean": "rh_mean",
        "om_wind_mean": "wind_speed_mean_mph",
        "om_cloud_mean": "cloud_mean_pct",
        "om_diurnal_range": "temp_diurnal_range",
    }
    for feat_key, csv_col in _col_map.items():
        if feat_key in features and csv_col in df.columns:
            sq_name = f"{feat_key}_sq"
            features[sq_name] = df[csv_col] ** 2

    return pd.DataFrame(features)


def train_city(station, train_df, ecmwf_dfs, market_maes):
    """Train Ridge model with SAFE + ECMWF + OM features."""
    print(f"  Loading {station}...")

    # Filter to station
    df = train_df[train_df["station"] == station].copy()
    df = df.sort_values("date").reset_index(drop=True)
    print(f"    {len(df)} rows from training data")

    # Merge ECMWF
    ecmwf = ecmwf_dfs.get(station)
    if ecmwf is not None:
        df = df.merge(ecmwf, on="date", how="left")
        has_ecmwf = df["temp_ecmwf_f"].notna().sum()
        print(f"    ECMWF: {has_ecmwf}/{len(df)} rows available")

    # Merge Open-Meteo features
    om_path = OPENMETEO_DIR / f"{station}_hourly_features.csv"
    if not om_path.exists():
        print(f"    ERROR: Open-Meteo file not found: {om_path}")
        return None

    om_df = pd.read_csv(om_path)
    om_df["date"] = om_df["date"].astype(str)
    om_features = compute_openmeteo_features(om_df, station)
    if om_features is not None:
        df = df.merge(om_features, on="date", how="left")
        print(f"    Open-Meteo features merged ({len(df)} rows)")

    # Build feature list
    # Base: SAFE features
    feature_cols = [c for c in SAFE_FEATURES if c in df.columns]

    # Add ECMWF if available
    if has_ecmwf > 50 and "temp_ecmwf_f" in df.columns:
        if "temp_ecmwf_f" not in feature_cols:
            feature_cols.append("temp_ecmwf_f")

    # Add all available OM features (the ones that exist in the merged df)
    om_cols = [c for c in OM_FEATURE_NAMES if c in df.columns]
    city_om = CITY_OM_FEATURES.get(station, [])
    extra_om = [c for c in city_om if c in df.columns]
    all_om = om_cols + extra_om
    all_om = list(dict.fromkeys(all_om))  # dedup preserving order
    feature_cols += all_om

    print(f"    Total features: {len(feature_cols)}")

    # Target
    target = "actual_temp"

    # Drop NaNs
    valid = df[target].notna()
    for c in feature_cols:
        valid = valid & df[c].notna()
    df = df[valid].reset_index(drop=True)

    if len(df) < 30:
        print(f"    ERROR: Only {len(df)} valid rows after NaN removal")
        return None

    print(f"    Valid rows after NaN removal: {len(df)}")

    # Time split: last 180 days OOS
    n_oos = min(180, max(30, len(df) // 4))
    split = len(df) - n_oos

    train = df.iloc[:split]
    test = df.iloc[split:]

    X_train = train[feature_cols].values
    y_train = train[target].values
    X_test = test[feature_cols].values
    y_test = test[target].values

    # Scale
    scaler = StandardScaler()
    X_train_sc = scaler.fit_transform(X_train)
    X_test_sc = scaler.transform(X_test)

    # Train Ridge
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
    coefs_scaled = ridge.coef_
    intercept_scaled = ridge.intercept_

    coef_raw = coefs_scaled / std
    intercept_raw = intercept_scaled - np.sum(mean * coefs_scaled / std)

    # Market comparison
    market_mae = market_maes.get(station)
    advantage = (market_mae - test_mae) if market_mae else None

    print(f"    Alpha: {ridge.alpha_:.2f}")
    print(f"    Train MAE: {train_mae:.3f}F")
    print(f"    Test MAE:  {test_mae:.3f}F")
    print(f"    N train: {len(y_train)}, N test: {len(y_test)}")
    if market_mae:
        print(f"    Market MAE: {market_mae:.3f}F")
        print(f"    Advantage:  {advantage:+.3f}F")

    return {
        "features": feature_cols,
        "coefs": [round(float(c), 6) for c in coef_raw],
        "intercept": round(float(intercept_raw), 6),
        "alpha": float(ridge.alpha_),
        "feature_set": "SAFE+ECMWF+OM" if "temp_ecmwf_f" in feature_cols else "SAFE+OM",
        "coefs_scaled": [round(float(c), 6) for c in coefs_scaled],
        "intercept_scaled": round(float(intercept_scaled), 6),
        "scaler_mean": [round(float(m), 6) for m in mean],
        "scaler_std": [round(float(s), 6) for s in std],
        "train_mae_f": round(train_mae, 3),
        "test_mae_f": round(test_mae, 3),
        "n_train": len(y_train),
        "n_test": len(y_test),
        "n_features": len(feature_cols),
        "market_mae_f": round(market_mae, 3) if market_mae else None,
        "advantage_vs_market": round(advantage, 3) if advantage is not None else None,
        "om_feature_names": all_om,
        "station": station,
    }


def load_ecmwf_data():
    """Load ECMWF IFS025 data for each city."""
    ecmwf = {}
    for station in NEW_CITIES:
        path = ECMWF_DIR / f"{station}_ecmwf.csv"
        if path.exists():
            df = pd.read_csv(path)
            df["date"] = df["date"].astype(str)
            if "temp_ecmwf_ifs025" in df.columns:
                df["temp_ecmwf_f"] = df["temp_ecmwf_ifs025"] * 9.0 / 5.0 + 32.0
            elif "temp_ecmwf_ifs04" in df.columns:
                df["temp_ecmwf_f"] = df["temp_ecmwf_ifs04"] * 9.0 / 5.0 + 32.0
            ecmwf[station] = df[["date", "temp_ecmwf_f"]]
    return ecmwf


def main():
    print("=" * 72)
    print("  TRAIN OPEN-METEO RIDGE COEFFICIENTS — KSFO/KPHX/KSEA")
    print(f"  {datetime.now().strftime('%Y-%m-%d %H:%M')} UTC")
    print("=" * 72)

    # Load data
    print("\nLoading training data...")
    train_df = pd.read_csv(TRAINING_DATA)
    train_df["date"] = train_df["date"].astype(str)
    print(f"  Loaded {len(train_df)} rows across {train_df['station'].nunique()} stations")

    print("\nLoading ECMWF archives...")
    ecmwf_dfs = load_ecmwf_data()
    print(f"  Loaded for {len(ecmwf_dfs)} cities")

    market_maes = load_market_maes()
    print(f"  Market MAEs loaded for {len(market_maes)} cities")

    # Load existing safe coefficients to merge with
    existing = {}
    if EXISTING_SAFE.exists():
        with open(EXISTING_SAFE) as f:
            existing = json.load(f)

    results = dict(existing)  # start with existing coefficients

    for station in NEW_CITIES:
        print(f"\n{'=' * 72}")
        result = train_city(station, train_df, ecmwf_dfs, market_maes)
        if result:
            results[station] = result
            print(f"  ✓ {station} trained successfully")
        else:
            print(f"  ✗ {station} FAILED to train")

    # Save
    OUTPUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    with open(OUTPUT_PATH, "w") as f:
        json.dump(results, f, indent=2)

    print(f"\n{'=' * 72}")
    print(f"  SAVED: {OUTPUT_PATH}")
    print(f"  Cities in output: {', '.join(sorted(results.keys()))}")

    # Summary
    print(f"\n{'=' * 72}")
    print(f"  NEW CITIES SUMMARY")
    print(f"{'=' * 72}")
    print(f"  {'City':6s} {'Feature Set':16s} {'Test MAE':9s} {'Market MAE':9s} {'Advantage':9s} {'N':5s}")
    print(f"  {'─'*6} {'─'*16} {'─'*9} {'─'*9} {'─'*9} {'─'*5}")
    for station in NEW_CITIES:
        r = results.get(station)
        if r:
            print(f"  {station:6s} {r['feature_set']:16s} "
                  f"{r['test_mae_f']:>7.3f}F {r['market_mae_f']:>7.3f}F "
                  f"{r['advantage_vs_market']:>+7.3f}F {r['n_test']:>4d}")

    print(f"\nNOTE: These coefficients include OM (Open-Meteo) hourly features.")
    print(f"The EV pipeline must fetch hourly forecast data to compute these features.")


if __name__ == "__main__":
    main()
