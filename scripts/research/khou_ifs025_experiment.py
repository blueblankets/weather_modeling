"""
khou_ifs025_experiment.py
=========================
Test whether using ECMWF IFS025 (instead of IFS04 fallback) improves
the Ridge ensemble prediction for KHOU (Houston).
"""
import json
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.linear_model import Ridge
from sklearn.metrics import mean_absolute_error

ROOT = Path(__file__).resolve().parent.parent.parent

ECMWF_DIR = ROOT / "data" / "external" / "ecmwf_archive"
ACIS_DIR = ROOT / "data" / "external"

station = "KHOU"

# 1. Load data
ecmwf = pd.read_csv(ECMWF_DIR / f"{station}_ecmwf.csv")
ecmwf["date"] = ecmwf["date"].astype(str)

acis = pd.read_csv(ACIS_DIR / f"acis_{station}_daily.csv")
acis["date"] = acis["date"].astype(str)
acis["maxt_f"] = acis["maxt"]

merged = ecmwf.merge(acis[["date", "maxt_f"]], on="date", how="inner")

# Convert to Fahrenheit
for col in ["temp_gfs_seamless", "temp_icon_global", "temp_gem_global"]:
    merged[f"{col}_f"] = merged[col] * 9.0/5.0 + 32.0

# IFS025 only (no IFS04 fallback)
merged["temp_ecmwf_ifs025_f"] = merged["temp_ecmwf_ifs025"] * 9.0/5.0 + 32.0
# IFS04 only
merged["temp_ecmwf_ifs04_f"] = merged["temp_ecmwf_ifs04"] * 9.0/5.0 + 32.0
# Original: IFS025 with IFS04 fill
merged["temp_ecmwf_f"] = merged["temp_ecmwf_ifs025_f"].fillna(merged["temp_ecmwf_ifs04_f"])

# 2. Split: 2024-2025 train, 2026 test
merged["year"] = pd.to_datetime(merged["date"]).dt.year
train = merged[merged["year"].isin([2024, 2025])].copy()
test = merged[merged["year"] == 2026].copy()

print(f"KHOU data: train={len(train)}, test={len(test)}")

# Clean for each model variant
common_cols = ["temp_gfs_seamless_f", "temp_icon_global_f", "temp_gem_global_f"]

variants = [
    ("3-model (GFS+ICON+GEM)", common_cols, common_cols),
    ("4-model (GFS+ICON+GEM+ECMWF_IFS025)", common_cols + ["temp_ecmwf_ifs025_f"],
     common_cols + ["temp_ecmwf_ifs025_f"]),
    ("4-model (GFS+ICON+GEM+ECMWF_IFS04)", common_cols + ["temp_ecmwf_ifs04_f"],
     common_cols + ["temp_ecmwf_ifs04_f"]),
    ("4-model (GFS+ICON+GEM+ECMWF_fill)", common_cols + ["temp_ecmwf_f"],
     common_cols + ["temp_ecmwf_f"]),
]

for name, train_cols, test_cols in variants:
    tr = train.dropna(subset=train_cols + ["maxt_f"])
    te = test.dropna(subset=test_cols + ["maxt_f"])
    
    if len(tr) < 30 or len(te) < 5:
        print(f"\n  {name}: insufficient data (train={len(tr)}, test={len(te)})")
        continue
    
    # Ridge
    ridge = Ridge(alpha=1.0)
    ridge.fit(tr[train_cols].values, tr["maxt_f"].values)
    preds = ridge.predict(te[test_cols].values)
    mae = mean_absolute_error(te["maxt_f"].values, preds)
    bias = np.mean(preds - te["maxt_f"].values)
    sigma = np.std(te["maxt_f"].values - preds, ddof=1)
    
    # GFS baseline
    tr_gfs = tr.dropna(subset=["temp_gfs_seamless_f", "maxt_f"])
    te_gfs = te.dropna(subset=["temp_gfs_seamless_f", "maxt_f"])
    gfs_mae = mean_absolute_error(te_gfs["maxt_f"].values, te_gfs["temp_gfs_seamless_f"].values)
    
    # Get coefs
    coefs = dict(zip(test_cols, [round(c, 4) for c in ridge.coef_]))
    intercept = round(ridge.intercept_, 4)
    
    print(f"\n  {name}:")
    print(f"    n_train={len(tr)}, n_test={len(te)}")
    print(f"    MAE={mae:.3f}F  (GFS baseline={gfs_mae:.3f}F)")
    print(f"    σ={sigma:.3f}F  bias={bias:+.3f}F")
    print(f"    Coefficients: {coefs}")
    print(f"    Intercept: {intercept}")

# 3. Market MAE comparison
print(f"\n{'='*60}")
print("  Market MAE for KHOU from gate results")
print("  Market MAE ≈ 1.299F")
print(f"  Current best Ridge variant needs to beat 1.299F")
print(f"  Gap to close: best Ridge MAE must be < 1.299F")
print(f"{'='*60}")
