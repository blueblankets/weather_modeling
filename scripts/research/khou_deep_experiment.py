"""
khou_deep_experiment.py
========================
Deep KHOU ensemble improvement experiment:
Test whether IFS025 + more features (like the gate test) closes the gap.

Replicates the methodology from ensemble_improvement_gbm.py but 
tries both IFS04 and IFS025, and tests city-specific hyperparameter tuning.
"""
import json
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.linear_model import Ridge, RidgeCV
from sklearn.metrics import mean_absolute_error
from sklearn.preprocessing import StandardScaler

ROOT = Path(__file__).resolve().parent.parent.parent

station = "KHOU"

ECMWF_DIR = ROOT / "data" / "external" / "ecmwf_archive"
TRAINING = ROOT / "strategies" / "weather_modeling" / "engineered_features_training.csv"

# Load training features
train_full = pd.read_csv(TRAINING)
train_st = train_full[train_full["station"] == station].copy()
train_st["date"] = train_st["date"].astype(str)

# Load ECMWF
ecmwf = pd.read_csv(ECMWF_DIR / f"{station}_ecmwf.csv")
ecmwf["date"] = ecmwf["date"].astype(str)

# Merge
df = train_st.merge(ecmwf, on="date", how="left", suffixes=("", "_ecmwf"))
print(f"KHOU merged data: {len(df)} rows")

# Convert ECMWF temps to F
for col in ["temp_gfs_seamless", "temp_icon_global", "temp_gem_global"]:
    df[f"{col}_f"] = df[col] * 9/5 + 32

# ECMWF columns
df["temp_ecmwf_ifs04_f"] = df["temp_ecmwf_ifs04"] * 9/5 + 32
df["temp_ecmwf_ifs025_f"] = df["temp_ecmwf_ifs025"] * 9/5 + 32
# Combined (IFS025 first, fallback to IFS04)
df["temp_ecmwf_f"] = df["temp_ecmwf_ifs025_f"].fillna(df["temp_ecmwf_ifs04_f"])

# Feature sets to test
feature_sets = {}

# Set 1: Raw 4-model (GFS+ICON+GEM+FILL)
feature_sets["Raw 4-model (fill)"] = [
    "temp_gfs_seamless_f", "temp_icon_global_f", "temp_gem_global_f", "temp_ecmwf_f"
]

# Set 2: Raw 4-model with IFS025
feature_sets["Raw 4-model (IFS025)"] = [
    "temp_gfs_seamless_f", "temp_icon_global_f", "temp_gem_global_f", "temp_ecmwf_ifs025_f"
]

# Set 3: Like ensemble_improvement_gbm SAFE features
feature_sets["SAFE + ECMWF]"] = [
    "temp_gfs_seamless_f", "temp_icon_global_f", "temp_gem_global_f",
    "model_spread", "model_range", "model_std",
    "month", "day_of_year",
    "gfs_error_lag1", "gfs_error_lag2", "gfs_error_lag3",
    "gfs_bias_3d", "gfs_bias_7d", "gfs_mae_3d",
    "temp_trend_3d", "temp_trend_sign",
    "gfs_icon_diff", "gfs_gem_diff", "icon_gem_diff",
    "temp_ecmwf_f"
]

# Set 4: SAFE + IFS025
feature_sets["SAFE + IFS025"] = [
    "temp_gfs_seamless_f", "temp_icon_global_f", "temp_gem_global_f",
    "model_spread", "model_range", "model_std",
    "month", "day_of_year",
    "gfs_error_lag1", "gfs_error_lag2", "gfs_error_lag3",
    "gfs_bias_3d", "gfs_bias_7d", "gfs_mae_3d",
    "temp_trend_3d", "temp_trend_sign",
    "gfs_icon_diff", "gfs_gem_diff", "icon_gem_diff",
    "temp_ecmwf_ifs025_f"
]

# Set 5: Just GFS+ECMWF bias models (might be best for Gulf Coast)
feature_sets["GFS+ECMWF"] = [
    "temp_gfs_seamless_f", "temp_ecmwf_f",
    "model_spread", "model_std",
    "gfs_bias_7d", "gfs_mae_3d",
]

# Set 6: GFS-only with bias features
feature_sets["GFS+Bias"] = [
    "temp_gfs_seamless_f",
    "gfs_bias_3d", "gfs_bias_7d", "gfs_mae_3d",
    "gfs_error_lag1", "gfs_error_lag2",
    "model_spread",
]

# Time split: last 180 days for test (2026)
df = df.sort_values("date").reset_index(drop=True)
n_oos = min(180, len(df) // 4)
split = len(df) - n_oos
train_df = df.iloc[:split].copy()
test_df = df.iloc[split:].copy()

# Market MAE from the gate
market_mae = 1.299

print(f"\nTrain: {len(train_df)}, Test: {len(test_df)}")
print(f"Market MAE: {market_mae}")
print(f"\n{'='*60}")
print(f"  KHOU Ensemble Improvement — All Variants")
print(f"{'='*60}")

results = []
for name, feats in feature_sets.items():
    avail = [f for f in feats if f in df.columns]
    
    tr = train_df[avail + ["actual_temp"]].dropna()
    te = test_df[avail + ["actual_temp"]].dropna()
    
    if len(tr) < 30 or len(te) < 5:
        print(f"\n  {name}: insufficient data ({len(tr)}/{len(te)})")
        continue
    
    # Ridge with default alpha
    ridge = Ridge(alpha=1.0)
    ridge.fit(tr[avail].values, tr["actual_temp"].values)
    preds = ridge.predict(te[avail].values)
    mae = mean_absolute_error(te["actual_temp"].values, preds)
    sigma = float(np.std(te["actual_temp"].values - preds, ddof=1))
    bias = float(np.mean(preds - te["actual_temp"].values))
    
    # Find best alpha via CV
    ridge_cv = RidgeCV(alphas=[0.01, 0.1, 0.5, 1.0, 2.0, 5.0, 10.0, 50.0, 100.0],
                       scoring="neg_mean_absolute_error")
    ridge_cv.fit(tr[avail].values, tr["actual_temp"].values)
    cv_preds = ridge_cv.predict(te[avail].values)
    cv_mae = mean_absolute_error(te["actual_temp"].values, cv_preds)
    best_alpha = ridge_cv.alpha_
    
    # GFS baseline
    gfs_tr = train_df.dropna(subset=["temp_gfs_seamless_f", "actual_temp"])
    gfs_te = test_df.dropna(subset=["temp_gfs_seamless_f", "actual_temp"])
    gfs_mae = mean_absolute_error(gfs_te["actual_temp"].values,
                                    gfs_te["temp_gfs_seamless_f"].values)
    
    gate_pass = "PASS" if mae < market_mae else "FAIL"
    gap = mae - market_mae
    
    results.append({
        "name": name,
        "mae": mae,
        "cv_mae": cv_mae,
        "best_alpha": best_alpha,
        "sigma": sigma,
        "bias": bias,
        "n_train": len(tr),
        "n_test": len(te),
        "n_features": len(avail),
        "gfs_mae": gfs_mae,
        "gate": gate_pass,
        "gap": gap,
    })
    
    print(f"\n  [{gate_pass}] {name}")
    print(f"    MAE={mae:.3f}F  vs market={market_mae:.3f}F  (gap={gap:+.3f}F)")
    print(f"    CV-MAE={cv_mae:.3f}F  best_α={best_alpha}")
    print(f"    σ={sigma:.3f}F  bias={bias:+.3f}F")

print(f"\n{'='*60}")
print(f"  RESULT SUMMARY")
print(f"{'='*60}")
results.sort(key=lambda r: r["mae"])
for r in results:
    gap_str = f"{r['gap']:+.3f}F"
    print(f"  [{r['gate']:4s}] MAE={r['mae']:.3f}F  (gap={gap_str:>8s})  α={r['best_alpha']:>6.2f}  "
          f"σ={r['sigma']:.3f}F  {r['name']}")
print(f"  Market:     MAE={market_mae:.3f}F")
