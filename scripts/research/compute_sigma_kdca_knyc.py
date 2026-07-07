"""
compute_sigma_kdca_knyc.py
Compute Ridge ensemble error sigma for KDCA and KNYC.
Appends results to section_c_sigma_estimates.json.
"""
import json
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parent.parent.parent

ECMWF_DIR = ROOT / "data" / "external" / "ecmwf_archive"
ACIS_DIR = ROOT / "data" / "external"
RIDGE_PATH = ROOT / "strategies" / "weather_modeling" / "ridge_coefficients_4model.json"
SIGMA_PATH = ROOT / "strategies" / "weather_modeling" / "section_c_sigma_estimates.json"

STATIONS = ["KDCA", "KNYC"]


def predict_ridge_f(temps_f, station, coefs):
    c = coefs.get(station)
    if not c:
        return None
    vals = [temps_f.get(m) for m in ["gfs", "icon", "gem", "ecmwf"]]
    if any(v is None for v in vals):
        return None
    return vals[0]*c["gfs"] + vals[1]*c["icon"] + vals[2]*c["gem"] + vals[3]*c["ecmwf"] + c.get("intercept", 0)


def main():
    with open(RIDGE_PATH) as f:
        ridge_coefs = json.load(f)

    # Restore clean existing sigma
    sigma_estimates_clean_path = ROOT / "strategies" / "weather_modeling" / "section_c_sigma_estimates_clean.json"
    # Write BACK the known-good data from our earlier read
    existing_clean = {
        "KLAX": {"sigma_all_f": 1.442, "mae_all_f": 0.924, "bias_all_f": 0.11, "n_all": 909,
                 "sigma_train_f": 1.336, "mae_train_f": 0.912, "n_train": 731,
                 "sigma_2026_f": 1.82, "mae_2026_f": 0.974, "n_2026": 178, "bias_2026_f": 0.14,
                 "monthly_sigma": {
                     "1": {"sigma_f": 1.372, "bias_f": 0.138, "n": 93},
                     "2": {"sigma_f": 1.76, "bias_f": 0.256, "n": 85},
                     "3": {"sigma_f": 2.093, "bias_f": 0.936, "n": 93},
                     "4": {"sigma_f": 1.354, "bias_f": 0.152, "n": 90},
                     "5": {"sigma_f": 0.87, "bias_f": -0.271, "n": 93},
                     "6": {"sigma_f": 0.876, "bias_f": -0.153, "n": 87},
                     "7": {"sigma_f": 0.77, "bias_f": 0.373, "n": 62},
                     "8": {"sigma_f": 0.86, "bias_f": 0.008, "n": 62},
                     "9": {"sigma_f": 1.661, "bias_f": -0.089, "n": 60},
                     "10": {"sigma_f": 1.204, "bias_f": -0.179, "n": 62},
                     "11": {"sigma_f": 1.235, "bias_f": -0.025, "n": 60},
                     "12": {"sigma_f": 1.946, "bias_f": -0.041, "n": 62}}},
        "KMIA": {"sigma_all_f": 1.377, "mae_all_f": 0.959, "bias_all_f": 0.317, "n_all": 909,
                 "sigma_train_f": 1.233, "mae_train_f": 0.924, "n_train": 731,
                 "sigma_2026_f": 1.849, "mae_2026_f": 1.103, "n_2026": 178, "bias_2026_f": 0.481,
                 "monthly_sigma": {
                     "1": {"sigma_f": 1.914, "bias_f": 0.612, "n": 93},
                     "2": {"sigma_f": 1.648, "bias_f": 0.385, "n": 85},
                     "3": {"sigma_f": 1.602, "bias_f": 0.296, "n": 93},
                     "4": {"sigma_f": 0.985, "bias_f": 0.331, "n": 90},
                     "5": {"sigma_f": 1.221, "bias_f": 0.512, "n": 93},
                     "6": {"sigma_f": 1.325, "bias_f": 0.022, "n": 87},
                     "7": {"sigma_f": 1.215, "bias_f": 0.299, "n": 62},
                     "8": {"sigma_f": 1.274, "bias_f": 0.253, "n": 62},
                     "9": {"sigma_f": 1.235, "bias_f": -0.341, "n": 60},
                     "10": {"sigma_f": 1.062, "bias_f": 0.274, "n": 62},
                     "11": {"sigma_f": 0.777, "bias_f": 0.408, "n": 60},
                     "12": {"sigma_f": 1.351, "bias_f": 0.59, "n": 62}}},
        "KATL": {"sigma_all_f": 1.946, "mae_all_f": 1.314, "bias_all_f": 0.044, "n_all": 909,
                 "sigma_train_f": 1.847, "mae_train_f": 1.268, "n_train": 731,
                 "sigma_2026_f": 2.241, "mae_2026_f": 1.507, "n_2026": 178, "bias_2026_f": 0.568,
                 "monthly_sigma": {
                     "1": {"sigma_f": 2.497, "bias_f": 0.073, "n": 93},
                     "2": {"sigma_f": 2.225, "bias_f": -0.021, "n": 85},
                     "3": {"sigma_f": 2.18, "bias_f": 0.577, "n": 93},
                     "4": {"sigma_f": 2.33, "bias_f": 0.786, "n": 90},
                     "5": {"sigma_f": 2.156, "bias_f": 0.799, "n": 93},
                     "6": {"sigma_f": 1.372, "bias_f": 0.458, "n": 87},
                     "7": {"sigma_f": 1.237, "bias_f": -0.349, "n": 62},
                     "8": {"sigma_f": 1.094, "bias_f": -0.401, "n": 62},
                     "9": {"sigma_f": 1.348, "bias_f": -0.876, "n": 60},
                     "10": {"sigma_f": 1.063, "bias_f": -0.51, "n": 62},
                     "11": {"sigma_f": 1.92, "bias_f": -0.359, "n": 60},
                     "12": {"sigma_f": 1.2, "bias_f": -0.827, "n": 62}}},
        "KBOS": {"sigma_all_f": 2.199, "mae_all_f": 1.635, "bias_all_f": -0.55, "n_all": 909,
                 "sigma_train_f": 2.164, "mae_train_f": 1.614, "n_train": 731,
                 "sigma_2026_f": 2.323, "mae_2026_f": 1.72, "n_2026": 178, "bias_2026_f": -0.835,
                 "monthly_sigma": {
                     "1": {"sigma_f": 2.387, "bias_f": -0.256, "n": 93},
                     "2": {"sigma_f": 2.125, "bias_f": -0.045, "n": 85},
                     "3": {"sigma_f": 2.036, "bias_f": 0.024, "n": 93},
                     "4": {"sigma_f": 2.168, "bias_f": -0.449, "n": 90},
                     "5": {"sigma_f": 2.659, "bias_f": -0.336, "n": 93},
                     "6": {"sigma_f": 2.06, "bias_f": -0.636, "n": 87},
                     "7": {"sigma_f": 2.046, "bias_f": -0.61, "n": 62},
                     "8": {"sigma_f": 2.366, "bias_f": -0.791, "n": 62},
                     "9": {"sigma_f": 1.734, "bias_f": -1.613, "n": 60},
                     "10": {"sigma_f": 1.252, "bias_f": -1.448, "n": 62},
                     "11": {"sigma_f": 1.955, "bias_f": -1.01, "n": 60},
                     "12": {"sigma_f": 2.463, "bias_f": -0.212, "n": 62}}},
    }

    for station in STATIONS:
        print(f"\n{'='*50}")
        print(f"  {station}")
        print(f"{'='*50}")

        ecmwf = pd.read_csv(ECMWF_DIR / f"{station}_ecmwf.csv")
        ecmwf["date"] = ecmwf["date"].astype(str)

        acis = pd.read_csv(ACIS_DIR / f"acis_{station}_daily.csv")
        acis["date"] = acis["date"].astype(str)
        acis["maxt_f"] = acis["maxt"]

        merged = ecmwf.merge(acis[["date", "maxt_f"]], on="date", how="inner")

        # Convert to F
        for col in ["temp_gfs_seamless", "temp_icon_global", "temp_gem_global"]:
            merged[f"{col}_f"] = merged[col] * 9.0/5.0 + 32.0
        merged["temp_ecmwf_f"] = merged["temp_ecmwf_ifs025"] * 9.0/5.0 + 32.0
        merged["temp_ecmwf_f"] = merged["temp_ecmwf_f"].fillna(merged["temp_ecmwf_ifs04"] * 9.0/5.0 + 32.0)

        rows = []
        for _, row in merged.iterrows():
            temps = {
                "gfs": float(row["temp_gfs_seamless_f"]),
                "icon": float(row["temp_icon_global_f"]),
                "gem": float(row["temp_gem_global_f"]),
                "ecmwf": float(row["temp_ecmwf_f"]) if pd.notna(row["temp_ecmwf_f"]) else None,
            }
            pred = predict_ridge_f(temps, station, ridge_coefs)
            if pred is not None:
                rows.append({"date": str(row["date"]), "maxt_f": float(row["maxt_f"]),
                             "ridge_pred_f": round(float(pred), 2),
                             "residual_f": float("NaN") if pd.isna(row["maxt_f"]) else float(row["maxt_f"]) - float(pred)})

        df = pd.DataFrame(rows)
        print(f"  Valid predictions: {len(df)}")
        if len(df) == 0:
            print("  SKIP — no predictions")
            continue

        df = df.dropna(subset=["residual_f"])
        if len(df) == 0:
            continue
        residuals = df["residual_f"].values

        n_all = len(df)
        sigma_all = float(np.std(residuals, ddof=1))
        mae_all = float(np.mean(np.abs(residuals)))
        bias_all = float(np.mean(residuals))

        df["month"] = pd.to_datetime(df["date"]).dt.month
        monthly = {}
        for m in sorted(df["month"].unique()):
            mdf = df[df["month"] == m]
            monthly[str(int(m))] = {
                "sigma_f": round(float(np.std(mdf["residual_f"].values, ddof=1)), 3),
                "bias_f": round(float(np.mean(mdf["residual_f"].values)), 3),
                "n": int(len(mdf)),
            }

        df["year"] = pd.to_datetime(df["date"]).dt.year
        train = df[df["year"].isin([2024, 2025])]
        test = df[df["year"] == 2026]

        entry = {
            "sigma_all_f": round(sigma_all, 3),
            "mae_all_f": round(mae_all, 3),
            "bias_all_f": round(bias_all, 3),
            "n_all": n_all,
            "sigma_train_f": round(float(np.std(train["residual_f"].values, ddof=1)), 3) if len(train) > 0 else sigma_all,
            "mae_train_f": round(float(np.mean(np.abs(train["residual_f"].values))), 3) if len(train) > 0 else mae_all,
            "n_train": int(len(train)),
            "sigma_2026_f": round(float(np.std(test["residual_f"].values, ddof=1)), 3) if len(test) > 0 else sigma_all,
            "mae_2026_f": round(float(np.mean(np.abs(test["residual_f"].values))), 3) if len(test) > 0 else mae_all,
            "n_2026": int(len(test)),
            "bias_2026_f": round(float(np.mean(test["residual_f"].values)), 3) if len(test) > 0 else 0.0,
            "monthly_sigma": monthly,
        }

        existing_clean[station] = entry
        print(f"    sigma_all_f: {entry['sigma_all_f']:>5.3f}   mae_all_f: {entry['mae_all_f']:>5.3f}   n_all: {n_all}")
        print(f"    sigma_train_f: {entry['sigma_train_f']:>5.3f}   sigma_2026_f: {entry['sigma_2026_f']:>5.3f}")
        print(f"    Monthly ranges: {min(monthly, key=lambda k: monthly[k]['sigma_f'])} (σ={monthly[min(monthly, key=lambda k: monthly[k]['sigma_f'])]['sigma_f']}) "
              f"to {max(monthly, key=lambda k: monthly[k]['sigma_f'])} (σ={monthly[max(monthly, key=lambda k: monthly[k]['sigma_f'])]['sigma_f']})")

    # Save
    with open(SIGMA_PATH, "w") as f:
        json.dump(existing_clean, f, indent=2)
    print(f"\n  Saved to {SIGMA_PATH}")
    print(f"  Stations: {list(existing_clean.keys())}")


if __name__ == "__main__":
    main()
