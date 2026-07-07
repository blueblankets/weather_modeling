"""
train_safe_ridge_coefficients.py
=================================
Train per-city SAFE feature Ridge models for the 7 gate-passing cities and
save production coefficients. The coefficients file is loaded by the EV
pipeline to compute ensemble predictions.

Per-city optimal feature sets (from section_c_gate_results.csv):
  - KLAX: RAW_4MODEL (no SAFE, no ECMWF) — already in ridge_coefficients_4model.json
  - KMIA: SAFE+ECMWF
  - KATL: SAFE+ECMWF
  - KBOS: SAFE+ECMWF
  - KHOU: SAFE+ECMWF
  - KNYC: SAFE (without ECMWF)
  - KDCA: SAFE (without ECMWF)

Output: strategies/weather_modeling/ridge_coefficients_safe.json
  Per-city dict with:
    {
      "features": [...],       # feature names in order
      "coefs": [...],          # Ridge coefficients (unscaled)
      "intercept": float,
      "alpha": float,
      "feature_set": str,      # "RAW_4MODEL" | "SAFE" | "SAFE+ECMWF"
      "train_mae_f": float,
      "test_mae_f": float,
      "n_train": int,
      "n_test": int,
      "advantage_vs_market": float,
    }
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

# Paths
TRAINING_DATA = ROOT / "strategies" / "weather_modeling" / "engineered_features_training.csv"
ECMWF_DIR = ROOT / "data" / "external" / "ecmwf_archive"
GATE_RESULTS = ROOT / "strategies" / "weather_modeling" / "section_c_gate_results.csv"
EXISTING_RIDGE = ROOT / "strategies" / "weather_modeling" / "ridge_coefficients_4model.json"
OUTPUT_PATH = ROOT / "strategies" / "weather_modeling" / "ridge_coefficients_safe.json"

GATE_CITIES = ["KLAX", "KMIA", "KATL", "KBOS", "KHOU", "KNYC", "KDCA"]

# SAFE features that can be computed at forecast time
SAFE_FEATURES = [
    "temp_gfs_seamless_f",
    "temp_icon_global_f",
    "temp_gem_global_f",
    "model_spread",
    "model_std",
    "model_range",
    "gfs_icon_diff",
    "gfs_gem_diff",
    "icon_gem_diff",
    "month",
    "day_of_year",
]

# Per-city optimal feature sets
BEST_FEATURE_SETS = {
    "KLAX": "RAW_4MODEL",
    "KMIA": "SAFE+ECMWF",
    "KATL": "SAFE+ECMWF",
    "KBOS": "SAFE+ECMWF",
    "KHOU": "SAFE+ECMWF",
    "KNYC": "SAFE",
    "KDCA": "SAFE",
}


def load_market_maes():
    """Load market MAE from gate results for comparison."""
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


def load_training_data():
    """Load and prepare the engineered features training dataset per city."""
    train = pd.read_csv(TRAINING_DATA)
    train["date"] = train["date"].astype(str)
    return train


def load_ecmwf_data():
    """Load ECMWF IFS025 data for each city."""
    ecmwf = {}
    for station in GATE_CITIES:
        path = ECMWF_DIR / f"{station}_ecmwf.csv"
        if path.exists():
            df = pd.read_csv(path)
            df["date"] = df["date"].astype(str)
            # Prefer IFS025, fallback to IFS04
            if "temp_ecmwf_ifs025" in df.columns:
                df["temp_ecmwf_f"] = df["temp_ecmwf_ifs025"] * 9/5 + 32
            elif "temp_ecmwf_ifs04" in df.columns:
                df["temp_ecmwf_f"] = df["temp_ecmwf_ifs04"] * 9/5 + 32
            ecmwf[station] = df[["date", "temp_ecmwf_f"]]
    return ecmwf


def get_market_mae_from_ensemble_csv(station):
    """Try to get market MAE from the ensemble comparison data."""
    path = ROOT / "strategies" / "weather_modeling" / "market_vs_ensemble_4model_results.json"
    if path.exists():
        with open(path) as f:
            data = json.load(f)
        if station in data:
            return data[station].get("market_mae_f")
    return None


def train_safe_ridge(station, train_df, ecmwf_dfs, feature_set, market_maes):
    """Train Ridge for a single city with its optimal feature set."""
    # Filter to this station
    df = train_df[train_df["station"] == station].copy()
    df = df.sort_values("date").reset_index(drop=True)

    if len(df) < 60:
        print(f"    ERROR: Only {len(df)} rows for {station}, need at least 60")
        return None

    # Merge ECMWF if needed
    if feature_set == "SAFE+ECMWF":
        ecmwf = ecmwf_dfs.get(station)
        if ecmwf is not None:
            df = df.merge(ecmwf, on="date", how="left")
            has_ecmwf = df["temp_ecmwf_f"].notna().sum()
            print(f"    ECMWF rows available: {has_ecmwf}/{len(df)}")
        else:
            print(f"    WARNING: ECMWF requested but not available, falling back to SAFE")
            feature_set = "SAFE"

    # Build feature list
    if feature_set == "RAW_4MODEL":
        feature_cols = ["temp_gfs_seamless_f", "temp_icon_global_f", "temp_gem_global_f"]
    else:
        # SAFE or SAFE+ECMWF
        feature_cols = [c for c in SAFE_FEATURES if c in df.columns]
        if feature_set == "SAFE+ECMWF" and "temp_ecmwf_f" in df.columns:
            feature_cols.append("temp_ecmwf_f")

    if len(feature_cols) < 3:
        print(f"    ERROR: Only {len(feature_cols)} features available: {feature_cols}")
        return None

    # Target
    target = "actual_temp"

    # Drop rows with missing target or features
    valid = df[target].notna()
    for c in feature_cols:
        valid = valid & df[c].notna()
    df = df[valid].reset_index(drop=True)

    if len(df) < 30:
        print(f"    ERROR: Only {len(df)} valid rows (after NaN removal)")
        return None

    # Time split: last 180 days OOS (matching gate methodology)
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

    # RidgeCV for best alpha
    alphas = np.logspace(-1, 3, 20)
    ridge = RidgeCV(alphas=alphas, scoring="neg_mean_absolute_error", fit_intercept=True)
    ridge.fit(X_train_sc, y_train)

    train_pred = ridge.predict(X_train_sc)
    test_pred = ridge.predict(X_test_sc)
    train_mae = mean_absolute_error(y_train, train_pred)
    test_mae = mean_absolute_error(y_test, test_pred)

    # Un-scale coefficients to produce raw-feature prediction:
    #   pred = sum(f_i * coef_raw_i) + intercept_raw
    std = scaler.scale_
    mean = scaler.mean_
    coefs_scaled = ridge.coef_
    intercept_scaled = ridge.intercept_

    coef_raw = coefs_scaled / std
    intercept_raw = intercept_scaled - np.sum(mean * coefs_scaled / std)

    # Market comparison
    market_mae = market_maes.get(station)
    if market_mae is None:
        market_mae = get_market_mae_from_ensemble_csv(station)
    advantage = (market_mae - test_mae) if market_mae else None

    print(f"    Alpha: {ridge.alpha_:.2f}")
    print(f"    Features ({len(feature_cols)}): {feature_cols}")
    print(f"    Train MAE: {train_mae:.3f}F")
    print(f"    Test MAE:  {test_mae:.3f}F")
    print(f"    N train: {len(y_train)}, N test: {len(y_test)}")
    if market_mae:
        print(f"    Market MAE: {market_mae:.3f}F")
        print(f"    Advantage:  {advantage:+.3f}F")
    for i, feat in enumerate(feature_cols):
        print(f"      {feat}: raw={coef_raw[i]:+.6f}  scaled={coefs_scaled[i]:+.6f}")
    print(f"      intercept: raw={intercept_raw:.6f}  scaled={intercept_scaled:.6f}")

    return {
        "features": feature_cols,
        "coefs": [round(float(c), 6) for c in coef_raw],
        "intercept": round(float(intercept_raw), 6),
        "alpha": float(ridge.alpha_),
        "feature_set": feature_set,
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
    }


def main():
    print("=" * 72)
    print("  TRAIN SAFE FEATURE RIDGE COEFFICIENTS — Production Models")
    print(f"  {datetime.now().strftime('%Y-%m-%d %H:%M')}")
    print("=" * 72)

    # Load data
    print("\nLoading training data...")
    train_df = load_training_data()
    print(f"  Loaded {len(train_df)} rows across {train_df['station'].nunique()} stations")

    print("\nLoading ECMWF archives...")
    ecmwf_dfs = load_ecmwf_data()
    print(f"  Loaded for {len(ecmwf_dfs)} cities")

    market_maes = load_market_maes()
    print(f"  Market MAEs loaded for {len(market_maes)} cities")

    # Copy existing RAW_4MODEL coefficients for KLAX
    results = {}
    print("\n\n--- KLAX [RAW_4MODEL — copying from existing ridge_coefficients_4model.json] ---")
    with open(EXISTING_RIDGE) as f:
        existing = json.load(f)
    if "KLAX" in existing:
        c = existing["KLAX"]
        results["KLAX"] = {
            "features": ["gfs", "icon", "gem", "ecmwf"],
            "coefs": [c["gfs"], c["icon"], c["gem"], c["ecmwf"]],
            "intercept": c["intercept"],
            "feature_set": "RAW_4MODEL",
            "_source": "ridge_coefficients_4model.json (existing)",
        }
        print(f"    Copied KLAX: gfs={c['gfs']:.4f}, icon={c['icon']:.4f}, "
              f"gem={c['gem']:.4f}, ecmwf={c['ecmwf']:.4f}, intercept={c['intercept']:.4f}")

    # Train SAFE/SAFE+ECMWF for remaining 6 cities
    for station in sorted(GATE_CITIES):
        if station == "KLAX":
            continue

        feature_set = BEST_FEATURE_SETS[station]
        print(f"\n\n--- {station} [{feature_set}] ---")

        result = train_safe_ridge(station, train_df, ecmwf_dfs, feature_set, market_maes)
        if result:
            results[station] = result
        else:
            print(f"    FAILED — falling back to raw 4-model coefficients")
            if station in existing:
                c = existing[station]
                results[f"{station}_fallback"] = {
                    "features": ["gfs", "icon", "gem", "ecmwf"],
                    "coefs": [c["gfs"], c["icon"], c["gem"], c["ecmwf"]],
                    "intercept": c["intercept"],
                    "feature_set": "RAW_4MODEL_FALLBACK",
                    "_source": "ridge_coefficients_4model.json (fallback after training failure)",
                }

    # Save
    OUTPUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    with open(OUTPUT_PATH, "w") as f:
        json.dump(results, f, indent=2)

    print(f"\n\n{'=' * 72}")
    print(f"  SAVED: {OUTPUT_PATH}")
    print(f"  Cities in output: {', '.join(sorted(results.keys()))}")

    # Summary table
    print(f"\n{'=' * 72}")
    print(f"  PRODUCTION COEFFICIENTS SUMMARY")
    print(f"{'=' * 72}")
    print(f"  {'City':6s} {'Feature Set':14s} {'Test MAE':9s} {'Market':8s} {'Advantage':9s} {'N':5s}")
    print(f"  {'─'*6} {'─'*14} {'─'*9} {'─'*8} {'─'*9} {'─'*5}")
    for station in sorted(GATE_CITIES):
        r = results.get(station)
        if r:
            test_str = f"{r['test_mae_f']:>7.3f}F" if r.get('test_mae_f') else 'existing'
            adv = r.get('advantage_vs_market')
            adv_str = f'{adv:+.3f}F' if adv is not None else 'N/A'
            mkt = r.get('market_mae_f')
            mkt_str = f'{mkt:.3f}F' if mkt else 'N/A'
            n_test = r.get('n_test', 0) or 0
            print(f"  {station:6s} {r['feature_set']:14s} "
                  f"{test_str} {mkt_str:>7s} {adv_str:>8s} {n_test:>4d}")
        else:
            fb = results.get(f"{station}_fallback")
            if fb:
                print(f"  {station:6s} {'FALLBACK':14s} {'N/A':>9s} {'N/A':>8s} {'N/A':>9s} {'—':>4s}")
            else:
                print(f"  {station:6s} {'—':14s} {'—':>9s} {'—':>8s} {'—':>9s} {'—':>5s}")


if __name__ == "__main__":
    main()
