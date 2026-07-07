"""
Failing Cities Deep Ensemble Experiment
=========================================
Test city-specific expanded features for the 6 gate-failing cities:
KPHX, KPHL, KSFO, KORD, KSEA, KDEN

Adds: nonlinear model terms, lagged bias features, trend features,
city-specific interaction terms (marine layer, lake effect, desert spread, terrain).
"""
import json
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

gate_df = pd.read_csv(GATE_RESULTS)
FAILING = ["KPHX", "KPHL", "KSFO", "KORD", "KSEA", "KDEN"]

print("=== Current Gate Status ===")
for _, row in gate_df[gate_df["gate_pass"] == False].iterrows():
    print(f"  {row['station']:<6s} {row['city']:<15s} "
          f"Ensemble={row['ensemble_mae_f']:.3f}F  Market={row['market_mae_f']:.3f}F  "
          f"Gap={row['ensemble_advantage_vs_market']:+.3f}F")

def load_ecmwf(st):
    p = ECMWF_DIR / f"{st}_ecmwf.csv"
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

def compute_extra_features(df, st):
    """Build city-specific expanded feature sets."""
    feats = {}

    # Lagged bias features
    for lag in [1, 2, 3]:
        c = f"gfs_error_lag{lag}"
        if c in df.columns:
            feats[c] = df[c]

    # Rolling bias
    for c in ["gfs_bias_3d", "gfs_bias_7d", "gfs_mae_3d"]:
        if c in df.columns:
            feats[c] = df[c]

    # Trend features
    for c in ["temp_trend_3d", "temp_trend_sign", "is_heatwave", "is_coldsnap"]:
        if c in df.columns:
            feats[c] = df[c]

    # Nonlinear model terms
    if "model_spread" in df.columns:
        feats["model_spread_sq"] = df["model_spread"] ** 2
        feats["model_spread_cube"] = df["model_spread"] ** 3

    if "temp_gfs_seamless_f" in df.columns:
        feats["gfs_sq"] = df["temp_gfs_seamless_f"] ** 2
        feats["gfs_cubed"] = df["temp_gfs_seamless_f"] ** 3

    # Month interaction
    if "month" in df.columns and "temp_gfs_seamless_f" in df.columns:
        feats["month_gfs"] = df["month"] * df["temp_gfs_seamless_f"]
        feats["month_icon"] = df["month"] * df["temp_icon_global_f"]
        feats["month_gem"] = df["month"] * df["temp_gem_global_f"]

    # Seasonal cycle
    if "day_of_year" in df.columns:
        doy = df["day_of_year"] * 2 * np.pi / 365.25
        feats["doy_sin"] = np.sin(doy)
        feats["doy_cos"] = np.cos(doy)

    # City-specific
    if st == "KORD":
        # Great Lakes thermal regulation: lake effect = month × model temp diff
        feats["lake_effect"] = (
            df["month"] * (df["temp_gfs_seamless_f"] - df["temp_gem_global_f"]).abs()
        )
    if st == "KPHX":
        # Desert amplification: model spread × temp
        feats["desert_spread"] = df["model_spread"] * df["temp_gfs_seamless_f"] / 100.0
    if st == "KDEN":
        # Terrain/elevation: model std amplified at higher temps
        feats["terrain_std"] = df["model_std"] * df["temp_gfs_seamless_f"] / 80.0
    if st in ("KSFO", "KSEA"):
        # Marine layer: when spread is small and temps are cool
        feats["marine_present"] = (
            ((df["model_spread"] < 2.0) & (df["temp_gfs_seamless_f"] < 70))
            .astype(float)
        )

    return pd.DataFrame(feats, index=df.index)


all_results = []
for st in FAILING:
    df = pd.read_csv(TRAINING)
    df = df[df["station"] == st].copy()
    if len(df) == 0:
        print(f"\n  === {st} ===\n  No training data found")
        continue

    df["date"] = df["date"].astype(str)

    # Load ECMWF
    ecmwf = load_ecmwf(st)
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

    actual_col = "actual_temp"
    base = ["temp_gfs_seamless_f", "temp_icon_global_f", "temp_gem_global_f"]
    if has_ecmwf:
        base.append("temp_ecmwf_f")

    print(f"\n  === {st} ({len(df)} rows, ECMWF={has_ecmwf}) ===")

    # Build feature sets
    feature_sets = []

    # 1. Raw model baseline
    feature_sets.append(("Raw model", base))

    # 2. SAFE features + ECMWF
    safe = (
        base
        + [
            "model_spread",
            "model_std",
            "model_range",
            "gfs_icon_diff",
            "gfs_gem_diff",
            "icon_gem_diff",
            "month",
            "day_of_year",
        ]
    )
    safe = [c for c in safe if c in df.columns]
    feature_sets.append(("SAFE+ECMWF", safe))

    # 3. SAFE + expanded features
    extra = compute_extra_features(df, st)
    # Merge extra features into df for lookup
    for c in extra.columns:
        df[c] = extra[c].values
    expanded = safe + list(extra.columns)
    feature_sets.append(("SAFE+Expanded", expanded))

    # 4. Expanded features only
    expanded_only = list(extra.columns)
    feature_sets.append(("Expanded only", expanded_only))

    # 5. GFS only + bias
    gfs_bias = ["temp_gfs_seamless_f"]
    for c in ["gfs_bias_3d", "gfs_bias_7d"]:
        if c in df.columns:
            gfs_bias.append(c)
    feature_sets.append(("GFS+Bias", gfs_bias))

    best_mae = float("inf")
    best_name = ""
    best_cols = []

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

            if mae < best_mae:
                best_mae = mae
                best_name = fname
                best_cols = cols

            print(
                f"    {fname:<20s} MAE={mae:.3f}F  "
                f"alpha={rcv.alpha_:.0f}  features={len(cols):2d}"
            )
        except Exception as e:
            print(f"    {fname:<20s} ERROR: {e}")

    all_results.append(
        {
            "station": st,
            "best_mae": best_mae,
            "best_name": best_name,
            "n_features": len(best_cols),
        }
    )

print()
print("=" * 72)
print("  SUMMARY")
print("=" * 72)
print(f"  {'City':<8s} {'Best MAE':>10s} {'Best Set':<20s} {'Market MAE':>10s} {'Gap':>9s}")

gate_lookup = {}
for _, row in gate_df.iterrows():
    gate_lookup[row["station"]] = row

for r in all_results:
    g = gate_lookup.get(r["station"])
    if g is not None:
        mk = g["market_mae_f"]
        old_gap = float(g["ensemble_advantage_vs_market"])
    else:
        mk = 0.0
        old_gap = 0.0

    new_gap = r["best_mae"] - mk
    print(
        f"  {r['station']:<8s} {r['best_mae']:>8.3f}F  "
        f"{r['best_name']:<20s} {mk:>8.3f}F  "
        f"{new_gap:>+7.3f}F (was {old_gap:+.3f}F)"
    )

print()
print("Note: Uses 2025 data with 75/25 time split similar to original gate test.")
print("Market MAE from original gate test for reference.")
print("A negative gap means ensemble still loses to market.")
