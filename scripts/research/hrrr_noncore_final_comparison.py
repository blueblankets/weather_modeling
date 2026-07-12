"""
Save ridge coefficients and compare 2-model vs 3-model predictions on 2026 OOS.
"""

import json
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.linear_model import Ridge

ROOT = Path(__file__).resolve().parent.parent.parent
OUTPUT_DIR = ROOT / "reports" / "research" / "hrrr_noncore_integration"

NON_CORE_CITIES = ["KAUS", "KDFW", "KLAS", "KMSP", "KMSY", "KOKC", "KSAT"]

# Load merged data
merged = pd.read_csv(OUTPUT_DIR / "merged_features.csv")
merged["date"] = pd.to_datetime(merged["date"])

# Train coefficients on 2024-2025, evaluate on 2026
coeffs = {}
oos_results = []

for icao in NON_CORE_CITIES:
    city = merged[merged["station"] == icao].copy()
    train = city[(city["date"] >= "2024-01-01") & (city["date"] <= "2025-12-31")]
    test = city[city["date"] >= "2026-01-01"]

    # 2-model Ridge (GFS+ICON)
    X2_train = train[["gfs_daily_max", "icon_daily_max"]].values
    y_train = train["actual_f"].values
    X2_test = test[["gfs_daily_max", "icon_daily_max"]].values
    y_test = test["actual_f"].values

    r2 = Ridge(alpha=1.0)
    r2.fit(X2_train, y_train)

    # 3-model Ridge (GFS+ICON+HRRR)
    X3_train = train[["gfs_daily_max", "icon_daily_max", "hrrr_daily_max"]].values
    X3_test = test[["gfs_daily_max", "icon_daily_max", "hrrr_daily_max"]].values

    r3 = Ridge(alpha=1.0)
    r3.fit(X3_train, y_train)

    # Predictions
    pred2 = r2.predict(X2_test)
    pred3 = r3.predict(X3_test)

    mae2 = np.abs(pred2 - y_test).mean()
    mae3 = np.abs(pred3 - y_test).mean()
    delta = mae2 - mae3
    delta_pct = delta / mae2 * 100

    coeffs[icao] = {
        "2model": {
            "gfs_w": round(float(r2.coef_[0]), 4),
            "icon_w": round(float(r2.coef_[1]), 4),
            "intercept": round(float(r2.intercept_), 4),
        },
        "3model": {
            "gfs_w": round(float(r3.coef_[0]), 4),
            "icon_w": round(float(r3.coef_[1]), 4),
            "hrrr_w": round(float(r3.coef_[2]), 4),
            "intercept": round(float(r3.intercept_), 4),
        },
        "train_n": int(len(train)),
        "test_n": int(len(test)),
        "mae_2model": round(float(mae2), 4),
        "mae_3model": round(float(mae3), 4),
        "delta": round(float(delta), 4),
        "delta_pct": round(float(delta_pct), 2),
        "improved": bool(mae3 < mae2),
    }
    oos_results.append({
        "station": icao,
        "n_train": len(train),
        "n_test": len(test),
        "mae_2model": round(mae2, 4),
        "mae_3model": round(mae3, 4),
        "delta": round(delta, 4),
        "delta_pct": round(delta_pct, 2),
        "improved": mae3 < mae2,
    })

    print(f"\n{icao}:")
    print(f"  2-model: {mae2:.4f}°F (GFS={r2.coef_[0]:.4f}, ICON={r2.coef_[1]:.4f}, int={r2.intercept_:.4f})")
    print(f"  3-model: {mae3:.4f}°F (GFS={r3.coef_[0]:.4f}, ICON={r3.coef_[1]:.4f}, HRRR={r3.coef_[2]:.4f}, int={r3.intercept_:.4f})")
    print(f"  Δ: {delta:+.4f}°F ({delta_pct:+.1f}%) {'✓' if mae3 < mae2 else '✗'}")

# Save coefficients
coeff_path = OUTPUT_DIR / "ridge_coefficients_noncore.json"
with open(coeff_path, "w") as f:
    json.dump(coeffs, f, indent=2)
print(f"\nSaved coefficients to {coeff_path}")

# Summary
improved = sum(1 for r in oos_results if r["improved"])
print(f"\nSummary: {improved}/{len(oos_results)} cities improved")
print("\nPer-city:")
print(f"{'City':<6} {'2-model':>10} {'3-model':>10} {'Δ':>10} {'Δ%':>8} {'✓/✗':>4}")
print("-" * 48)
for r in oos_results:
    imp = "✓" if r["improved"] else "✗"
    print(f"{r['station']:<6} {r['mae_2model']:>10.4f} {r['mae_3model']:>10.4f} {r['delta']:>+10.4f} {r['delta_pct']:>+7.1f}% {imp:>4}")

# Also compute sigma from residuals for each city
print("\n\nSigma estimates (from 2024-2025 training residuals):")
for icao in NON_CORE_CITIES:
    city = merged[merged["station"] == icao].copy()
    train = city[(city["date"] >= "2024-01-01") & (city["date"] <= "2025-12-31")]

    X2_train = train[["gfs_daily_max", "icon_daily_max"]].values
    y_train = train["actual_f"].values
    X3_train = train[["gfs_daily_max", "icon_daily_max", "hrrr_daily_max"]].values

    r2 = Ridge(alpha=1.0).fit(X2_train, y_train)
    r3 = Ridge(alpha=1.0).fit(X3_train, y_train)

    resid2 = y_train - r2.predict(X2_train)
    resid3 = y_train - r3.predict(X3_train)

    sigma2 = float(np.std(resid2))
    sigma3 = float(np.std(resid3))
    print(f"  {icao}: 2-model σ={sigma2:.4f}°F, 3-model σ={sigma3:.4f}°F")
