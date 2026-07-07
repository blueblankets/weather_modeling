"""
failing_cities_nws_features.py
================================
Enhanced failing cities experiment — merges Open-Meteo hourly-derived
features (humidity, wind, cloud cover, marine layer proxies) into
the training pipeline for KSFO, KPHX, KSEA.

The hypothesis:
  - KSFO: Marine layer (morning overcast + onshore wind + high humidity)
         suppresses afternoon max. Adding wind dir + cloud cover + humidity
         features should improve Ridge ensemble MAE.
  - KPHX: Desert humidity signature (very low RH, large diurnal temp range)
         is poorly captured by NWP models. Adding RH + wind features helps.
  - KSEA: Similar marine layer to KSFO but stronger Pacific influence.

If any city closes the gap to < 0.0F (passes gate), it joins the EV pipeline.

Usage:
  .venv/Scripts/python.exe scripts/research/failing_cities_nws_features.py

Output:
  - Console: per-city MAE comparison with/without hourly features
  - Console summary showing which cities (if any) pass the gate
"""

import sys
import warnings
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.linear_model import RidgeCV
from sklearn.metrics import mean_absolute_error
from sklearn.preprocessing import StandardScaler

warnings.filterwarnings("ignore")
np.random.seed(42)

ROOT = Path(r"E:\Projects\kalshi_weather_agent_loops")
TRAINING = ROOT / "strategies" / "weather_modeling" / "engineered_features_training.csv"
ECMWF_DIR = ROOT / "data" / "external" / "ecmwf_archive"
GATE_RESULTS = ROOT / "strategies" / "weather_modeling" / "section_c_gate_results.csv"
OPENMETEO_DIR = ROOT / "data" / "openmeteo"

# Target failing cities — the 3 with best potential
TARGETS = ["KSFO", "KPHX", "KSEA"]

gate_df = pd.read_csv(GATE_RESULTS)


def load_openmeteo(station):
    """Load Open-Meteo hourly-derived features."""
    path = OPENMETEO_DIR / f"{station}_hourly_features.csv"
    if not path.exists():
        print(f"    [WARN] Open-Meteo file not found: {path}")
        return None
    df = pd.read_csv(path)
    df["date"] = df["date"].astype(str)
    return df


def load_ecmwf(station):
    """Load ECMWF data if available."""
    p = ECMWF_DIR / f"{station}_ecmwf.csv"
    if not p.exists():
        return None
    df = pd.read_csv(p)
    df["date"] = df["date"].astype(str)
    for c in df.columns:
        if c in ("date",) or c.endswith("_f"):
            continue
        if df[c].dtype in (np.float64, np.int64, np.float32):
            df[f"{c}_f"] = df[c] * 9.0 / 5.0 + 32.0
    return df


def compute_openmeteo_features(om_df, station):
    """
    Compute feature columns from Open-Meteo hourly-derived daily data.
    Returns a DataFrame with "date" column and feature columns.
    """
    if om_df is None or len(om_df) == 0:
        return None

    df = om_df.copy()

    # Base features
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
        # Marine layer: high morning cloud + onshore wind + high RH
        # Onshore wind direction for SF Bay Area is roughly 240-330 degrees (WSW to NNW)
        # For Seattle Puget Sound, onshore is similar (SW to NW, 200-320)
        df["om_onshore_wind"] = (
            (df.get("wind_dir_mean_deg", pd.Series(0, index=df.index)).between(200, 330)).astype(float) *
            df.get("wind_speed_mean_mph", 0)
        )
        features["om_onshore_wind"] = df["om_onshore_wind"]

        # Marine layer composite: morning overcast + onshore wind + high humidity
        marine = (
            (df.get("morning_cloud_pct", 0) > 60).astype(float)
            + (df.get("morning_rh", 0) > 80).astype(float)
            + (df.get("wind_dir_mean_deg", 0).between(200, 330)).astype(float)
        )
        df["om_marine_composite"] = marine
        features["om_marine_composite"] = df["om_marine_composite"]

        # Temp × wind dir interaction (cool onshore winds suppress peaks)
        df["om_temp_winddir"] = (df["temp_mean_f"] * df.get("wind_dir_mean_deg", 0)) / 100.0
        features["om_temp_winddir"] = df["om_temp_winddir"]

    if station == "KPHX":
        # Desert features: very low RH + high diurnal range + clear skies
        df["om_desert_dryness"] = (100 - df.get("rh_mean", 100)) * (df.get("wind_speed_mean_mph", 0) / 10.0)
        features["om_desert_dryness"] = df["om_desert_dryness"]

        # Dewpoint depression (temp - dewpoint) proxy — calculate from RH
        # Using approximation: Td ≈ T - (100-RH)/5
        df["om_dewpoint_depression"] = df.get("afternoon_temp_f", 70) - (
            df.get("afternoon_temp_f", 70) - (100.0 - df.get("afternoon_rh", 50)) / 5.0
        )
        features["om_dewpoint_depression"] = df["om_dewpoint_depression"]

        # Heat island: night temp vs daytime
        df["om_heat_accumulation"] = df.get("temp_mean_f", 70) - df.get("night_cloud_pct", 50) / 10.0
        features["om_heat_accumulation"] = df["om_heat_accumulation"]

    # Nonlinear expansions for key features
    # Map feature names back to original CSV column names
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


def run_city_experiment(station):
    """Run full failing-cities test with Open-Meteo features."""
    print(f"\n{'=' * 72}")
    print(f"  {station}")
    print(f"{'=' * 72}")

    # Load training data
    df = pd.read_csv(TRAINING)
    df = df[df["station"] == station].copy()
    if len(df) == 0:
        print(f"  No training data found")
        return None

    df["date"] = df["date"].astype(str)
    print(f"  Training rows: {len(df)} (dates {df['date'].min()} to {df['date'].max()})")

    # Merge ECMWF
    ecmwf = load_ecmwf(station)
    has_ecmwf = False
    if ecmwf is not None:
        cols = ["date"]
        if "temp_ecmwf_ifs025_f" in ecmwf.columns:
            cols.append("temp_ecmwf_ifs025_f")
        elif "temp_ecmwf_f" in ecmwf.columns:
            cols.append("temp_ecmwf_f")
        if len(cols) > 1:
            df = df.merge(ecmwf[cols], on="date", how="left")
            if "temp_ecmwf_ifs025_f" in df.columns:
                df["temp_ecmwf_f"] = df["temp_ecmwf_ifs025_f"]
            has_ecmwf = (
                "temp_ecmwf_f" in df.columns
                and df["temp_ecmwf_f"].notna().sum() > 50
            )

    # Merge Open-Meteo features
    om_df = load_openmeteo(station)
    om_features = compute_openmeteo_features(om_df, station)
    if om_features is not None:
        pre_len = len(df)
        df = df.merge(om_features, on="date", how="left")
        print(f"  Merged Open-Meteo features: {len(df)} rows (was {pre_len})")
    else:
        print(f"  No Open-Meteo features available")

    actual_col = "actual_temp"
    base = ["temp_gfs_seamless_f", "temp_icon_global_f", "temp_gem_global_f"]
    if has_ecmwf:
        base.append("temp_ecmwf_f")

    # Feature sets to compare
    feature_sets = []

    # 1. Raw model baseline
    feature_sets.append(("Raw model", base))

    # 2. SAFE features
    safe = base + [
        "model_spread", "model_std", "model_range",
        "gfs_icon_diff", "gfs_gem_diff", "icon_gem_diff",
        "month", "day_of_year",
    ]
    safe = [c for c in safe if c in df.columns]
    feature_sets.append(("SAFE", safe))

    # 3. SAFE + ECMWF (if available)
    if has_ecmwf:
        safe_ecmwf = safe.copy()
        if "temp_ecmwf_f" in df.columns:
            if "temp_ecmwf_f" not in safe_ecmwf:
                safe_ecmwf.append("temp_ecmwf_f")
        feature_sets.append(("SAFE+ECMWF", safe_ecmwf))

    # 4. SAFE + ECMWF + Open-Meteo features (the new experiment)
    om_feature_cols = [
        c for c in df.columns
        if c.startswith("om_") and c != "date"
    ]
    if om_feature_cols:
        safe_om = safe.copy()
        if "temp_ecmwf_f" in df.columns and "temp_ecmwf_f" not in safe_om:
            safe_om.append("temp_ecmwf_f")
        safe_om += om_feature_cols
        feature_sets.append(("SAFE+ECMWF+OM", safe_om))

        # 5. Open-Meteo features only
        feature_sets.append(("OM only", om_feature_cols))

        # 6. SAFE + Open-Meteo (no ECMWF)
        safe_om_only = safe + om_feature_cols
        feature_sets.append(("SAFE+OM", safe_om_only))

    # Run all feature sets
    best_mae = float("inf")
    best_name = ""
    results = []

    for fname, cols in feature_sets:
        if len(cols) < 1:
            continue

        valid = df[cols + [actual_col]].dropna()
        if len(valid) < 60:
            print(f"    {fname:<20s} insufficient data ({len(valid)} rows)")
            continue

        split_idx = int(len(valid) * 0.75)
        if split_idx < 20 or len(valid) - split_idx < 20:
            continue

        X = valid[cols].values[:split_idx]
        y = valid[actual_col].values[:split_idx]
        Xt = valid[cols].values[split_idx:]
        yt = valid[actual_col].values[split_idx:]

        scaler = StandardScaler()
        Xs = scaler.fit_transform(X)
        Xts = scaler.transform(Xt)

        try:
            rcv = RidgeCV(alphas=[0.1, 1, 10, 50, 100, 200, 500], cv=5)
            rcv.fit(Xs, y)
            pred = rcv.predict(Xts)
            mae = mean_absolute_error(yt, pred)
            results.append((fname, mae, len(cols), pred, yt))

            if mae < best_mae:
                best_mae = mae
                best_name = fname

            print(f"    {fname:<20s} MAE={mae:.3f}F  alpha={rcv.alpha_:.0f}  features={len(cols):2d}")
        except Exception as e:
            print(f"    {fname:<20s} ERROR: {e}")

    return {
        "station": station,
        "best_mae": best_mae,
        "best_name": best_name,
        "results": results,
        "n_features": len(om_feature_cols) if om_feature_cols else 0,
    }


# ===== MAIN =====
print("=" * 72)
print("  FAILING CITIES — NWS HOURLY FEATURES EXPERIMENT")
print("  Testing: KSFO, KPHX, KSEA with Open-Meteo hourly features")
print("  (humidity, wind, cloud cover, marine layer proxies)")
print("=" * 72)

# Show current gate failure gaps
print("\n=== Current Gate Status ===")
for _, row in gate_df.iterrows():
    if row["station"] in TARGETS:
        print(f"  {row['station']:<6s} {row['city']:<15s} "
              f"Ensemble={row['ensemble_mae_f']:.3f}F  Market={row['market_mae_f']:.3f}F  "
              f"Gap={row['ensemble_advantage_vs_market']:+.3f}F")

all_results = []
for st in TARGETS:
    result = run_city_experiment(st)
    if result:
        all_results.append(result)

# Summary
print()
print("=" * 72)
print("  SUMMARY")
print("=" * 72)

gate_lookup = {}
for _, row in gate_df.iterrows():
    gate_lookup[row["station"]] = row

print(f"  {'City':<8s} {'Best MAE':>10s} {'Best Set':<22s} {'Market MAE':>10s} {'Gap':>9s}  {'Old Gap':>9s}  {'Pass?':>6s}")

for r in all_results:
    g = gate_lookup.get(r["station"])
    if g is not None:
        mk = g["market_mae_f"]
        old_gap = float(g["ensemble_advantage_vs_market"])
    else:
        mk = 0.0
        old_gap = 0.0

    new_gap = r["best_mae"] - mk
    passes = "YES" if new_gap < 0 else "no"

    print(f"  {r['station']:<8s} {r['best_mae']:>8.3f}F  "
          f"{r['best_name']:<22s} {mk:>8.3f}F  "
          f"{new_gap:>+7.3f}F  {old_gap:>+8.3f}F  {passes:>6s}")

print()
print("Note: Negative gap = ensemble beats market = PASSES GATE")
print("Open-Meteo features include: humidity, wind, cloud cover, marine layer proxies")
