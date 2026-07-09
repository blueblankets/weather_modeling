#!/usr/bin/env python3
"""
v123b research cycle: KORD Lake Michigan SST + 5-Model Ensemble Error Correction
================================================================================
Test whether Lake Michigan SST + wind-direction features reduce KORD's
HRRR-enhanced 5-model rolling Ridge ensemble MAE.
"""

import json
import warnings
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.linear_model import Ridge

warnings.filterwarnings("ignore")

ROOT = Path(__file__).resolve().parent.parent.parent
DATA_DIR = ROOT / "data" / "external"
OUT_DIR = ROOT / "reports" / "research" / "kord_lake_breeze_correction"
OUT_DIR.mkdir(parents=True, exist_ok=True)


def log(msg):
    print(f"[{datetime.now().strftime('%H:%M:%S')}] {msg}", flush=True)


def compute_lake_breeze_features(hourly_df, sst_df, target_date):
    """Compute ΔT (land - SST lag1) and lake-breeze flag for target_date."""
    target = pd.to_datetime(target_date)
    afternoon = hourly_df[
        (hourly_df["datetime"] >= target.replace(hour=13))
        & (hourly_df["datetime"] <= target.replace(hour=23))
    ]
    if len(afternoon) == 0:
        return None

    mean_wind_speed = afternoon["wind_speed_10m_kmh"].mean()
    mean_wind_dir = afternoon["wind_direction_10m"].mean()

    # Prior-day SST
    prior_date = target_date - timedelta(days=1)
    if hasattr(prior_date, "date"):
        prior_date = prior_date.date()
    sst_lag = sst_df[sst_df["date"] == prior_date]
    sst_f = sst_lag["lake_sst_f_mean"].values[0] if len(sst_lag) > 0 else np.nan

    land_temp_c = afternoon["temp_2m_c"].mean()
    land_temp_f = land_temp_c * 9 / 5 + 32 if not pd.isna(land_temp_c) else np.nan
    delta_t = land_temp_f - sst_f if not (pd.isna(land_temp_f) or pd.isna(sst_f)) else np.nan

    # Lake breeze: ΔT > 7°F, wind 30-150° (ENE-ESE onshore), wind < 25 km/h
    is_breeze = False
    if not any(pd.isna(x) for x in [delta_t, mean_wind_dir, mean_wind_speed]):
        is_breeze = (delta_t > 7) and (30 <= mean_wind_dir <= 150) and (mean_wind_speed < 25)

    date_str = target_date.strftime("%Y-%m-%d") if hasattr(target_date, "strftime") else str(target_date)
    return {
        "date": date_str,
        "delta_t_lag1_f": delta_t if not pd.isna(delta_t) else np.nan,
        "wind_speed_afternoon_kmh": mean_wind_speed if not pd.isna(mean_wind_speed) else np.nan,
        "wind_dir_afternoon": mean_wind_dir if not pd.isna(mean_wind_dir) else np.nan,
        "lake_breeze_flag": int(is_breeze),
    }


def main():
    log("=== v123b KORD 5-Model + Lake Michigan SST Error Correction ===")

    # 1. Load ACIS ground truth
    acis = pd.read_csv(DATA_DIR / "acis_KORD_daily.csv")
    acis["date"] = pd.to_datetime(acis["date"]).dt.date
    log(f"ACIS: {len(acis)} rows")

    # 2. Load ECMWF archive models (Celsius -> Fahrenheit)
    ecmwf = pd.read_csv(DATA_DIR / "ecmwf_archive" / "KORD_ecmwf.csv")
    ecmwf["date"] = pd.to_datetime(ecmwf["date"]).dt.date
    for col in ["temp_gfs_seamless", "temp_icon_global", "temp_gem_global",
                "temp_ecmwf_ifs04", "temp_ecmwf_ifs025"]:
        if col in ecmwf.columns:
            ecmwf[f"{col}_f"] = ecmwf[col] * 9 / 5 + 32
    log(f"ECMWF: {len(ecmwf)} rows")

    # 3. Load HRRR data
    hrrr = pd.read_csv(ROOT / "reports" / "research" / "hrrr_ensemble_integration" / "hrrr_data_raw.csv")
    hrrr["date"] = pd.to_datetime(hrrr["date"]).dt.date
    hrrr = hrrr[hrrr["station"] == "KORD"].copy()
    hrrr = hrrr.rename(columns={"temp_f": "hrrr_max_f"})
    log(f"HRRR KORD: {len(hrrr)} rows")

    # 4. Merge ECMWF + HRRR + ACIS
    model_cols = ["temp_gfs_seamless_f", "temp_icon_global_f", "temp_gem_global_f",
                  "temp_ecmwf_ifs04_f", "temp_ecmwf_ifs025_f", "hrrr_max_f"]
    data = ecmwf[["date"] + [c for c in model_cols if c in ecmwf.columns]].merge(
        hrrr[["date", "hrrr_max_f"]], on="date", how="left")
    data = data.merge(acis[["date", "maxt"]].rename(columns={"maxt": "actual_max_f"}), on="date", how="inner")
    data = data.sort_values("date").reset_index(drop=True)
    
    # Count valid models per row
    avail = [c for c in model_cols if c in data.columns]
    data["n_valid"] = data[avail].notna().sum(axis=1)
    data = data[data["n_valid"] >= 3].copy()  # need at least 3 models
    log(f"Merged 5-model KORD: {len(data)} rows, {data['date'].min()} to {data['date'].max()}")
    log(f"Models available: {avail}")

    # 5. Load SST
    sst = pd.read_csv(DATA_DIR / "kord_lake_michigan_sst_daily.csv")
    sst["date"] = pd.to_datetime(sst["date"]).dt.date
    log(f"SST: {len(sst)} rows")

    # 6. Load hourly wind data
    hourly_cache = OUT_DIR / "kord_hourly_wind_data.csv"
    if hourly_cache.exists():
        hourly = pd.read_csv(hourly_cache)
        hourly["datetime"] = pd.to_datetime(hourly["datetime"])
    else:
        log("ERROR: No hourly wind cache. Run the previous script first.")
        return 1

    # 7. Compute lake-breeze features
    features = [compute_lake_breeze_features(hourly, sst, d) for d in data["date"]]
    features = [f for f in features if f is not None]
    lb = pd.DataFrame(features)
    lb["date"] = pd.to_datetime(lb["date"]).dt.date

    data = data.merge(lb, on="date", how="left")
    log(f"Breeze days: {data['lake_breeze_flag'].sum()} / {len(data)}")
    log(f"NaN delta_t: {data['delta_t_lag1_f'].isna().sum()}")

    # 8. Rolling Ridge (120d window, no lookahead)
    train_days = 120
    base_cols = [c for c in avail if c in data.columns]
    breeze_cols = ["delta_t_lat1_f", "lake_breeze_flag"]

    results_base, results_aug = [], []

    for i in range(train_days, len(data)):
        train = data.iloc[i - train_days:i]
        test = data.iloc[i:i+1]
        if len(test) == 0:
            continue

        y_train = train["actual_max_f"].values.astype(float)
        y_test = test["actual_max_f"].values[0]

        # --- Baseline ---
        Xb = train[base_cols].values.astype(float)
        Xb_test = test[base_cols].values.astype(float).reshape(1, -1)
        valid = ~np.isnan(y_train) & ~np.isnan(Xb).any(axis=1)
        if valid.sum() < 10:
            continue
        try:
            m_base = Ridge(alpha=1.0).fit(Xb[valid], y_train[valid])
            pb = float(m_base.predict(Xb_test)[0])
        except Exception:
            continue
        ab = abs(pb - y_test)
        results_base.append({"date": test["date"].values[0], "pred": pb, "actual": y_test, "abs_err": ab})

        # --- Lake-breeze augmented ---
        dt_val = test["delta_t_lag1_f"].values[0]
        bz_val = test["lake_breeze_flag"].values[0]
        if pd.isna(dt_val):
            continue

        Xa = np.column_stack([Xb, train["delta_t_lag1_f"].values.astype(float), train["lake_breeze_flag"].values.astype(float)])
        Xa_test = np.column_stack([Xb_test, [[dt_val, bz_val]]])
        valid_a = ~np.isnan(y_train) & ~np.isnan(Xa).any(axis=1)
        if valid_a.sum() < 10:
            continue
        try:
            m_aug = Ridge(alpha=1.0).fit(Xa[valid_a], y_train[valid_a])
            pa = float(m_aug.predict(Xa_test)[0])
        except Exception:
            continue
        results_aug.append({"date": test["date"].values[0], "pred": pa, "actual": y_test,
                            "abs_err": abs(pa - y_test), "base_abs_err": ab})

    # 9. Results
    df_base = pd.DataFrame(results_base)
    df_aug = pd.DataFrame(results_aug)

    log(f"\n=== RESULTS ===")
    log(f"Baseline (5-model Ridge): N={len(df_base)}, MAE={df_base['abs_err'].mean():.4f}F")

    if len(df_aug) > 0:
        base_same = df_aug["base_abs_err"].mean()
        aug_mae = df_aug["abs_err"].mean()
        imp = base_same - aug_mae
        log(f"Lake-breeze augmented: N={len(df_aug)}, MAE={aug_mae:.4f}F")
        log(f"Baseline on same days: {base_same:.4f}F")
        log(f"Improvement: {imp:.4f}F ({imp/base_same*100:.2f}%)")

        # Merge for breakdown
        r = df_aug.merge(data[["date", "delta_t_lag1_f", "lake_breeze_flag"]], on="date", how="left")
        corr = r[["delta_t_lag1_f", "abs_err"]].dropna().corr().iloc[0, 1]
        log(f"Corr delta_t vs abs_err: {corr:.4f}")

        for label, mask in [("Lake-breeze days", r["lake_breeze_flag"] == True),
                             ("Non-breeze days", r["lake_breeze_flag"] != True)]:
            grp = r[mask]
            if len(grp) > 0:
                imp_g = grp["base_abs_err"].mean() - grp["abs_err"].mean()
                log(f"  {label} (N={len(grp)}): baseMAE={grp['base_abs_err'].mean():.4f}, augMAE={grp['abs_err'].mean():.4f}, imp={imp_g:.4f}F")

        # Season
        r["month"] = pd.to_datetime(r["date"]).dt.month
        for label, mask in [("Warm (Apr-Sep)", r["month"].isin([4,5,6,7,8,9])),
                             ("Cool (Oct-Mar)", ~r["month"].isin([4,5,6,7,8,9]))]:
            grp = r[mask]
            if len(grp) > 0:
                imp_g = grp["base_abs_err"].mean() - grp["abs_err"].mean()
                log(f"  {label} (N={len(grp)}): baseMAE={grp['base_abs_err'].mean():.4f}, augMAE={grp['abs_err'].mean():.4f}, imp={imp_g:.4f}F")

    # Save
    df_base.to_csv(OUT_DIR / "kord_5model_baseline.csv", index=False)
    if len(df_aug) > 0:
        df_aug.to_csv(OUT_DIR / "kord_5model_augmented.csv", index=False)

    summary = {
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "n_baseline": len(df_base),
        "baseline_mae": round(float(df_base["abs_err"].mean()), 4),
        "n_aug": len(df_aug),
        "aug_mae": round(float(aug_mae), 4) if len(df_aug) > 0 else None,
        "base_on_same": round(float(base_same), 4) if len(df_aug) > 0 else None,
        "improvement_f": round(float(imp), 4) if len(df_aug) > 0 else None,
        "improvement_pct": round(float(imp / base_same * 100), 2) if len(df_aug) > 0 and base_same > 0 else None,
        "corr_delta_t_vs_abs_err": round(float(corr), 4) if len(df_aug) > 0 else None,
        "n_breeze_days": int(r["lake_breeze_flag"].sum()) if len(df_aug) > 0 else 0,
    }
    with open(OUT_DIR / "summary_5model.json", "w") as f:
        json.dump(summary, f, indent=2)
    log(f"\nResults saved to {OUT_DIR}")
    log(f"Summary: {json.dumps(summary, indent=2)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
