#!/usr/bin/env python3
"""
v123 research cycle: KORD Lake Michigan SST Lake-Breeze Ensemble Error Correction
============================================================================
Test whether Lake Michigan surface temperature + wind-direction features
reduce KORD's 5-model rolling Ridge ensemble MAE for daily max temperature.
"""

import json
import warnings
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import numpy as np
import pandas as pd
import requests
from sklearn.linear_model import Ridge

warnings.filterwarnings("ignore")

ROOT = Path(__file__).resolve().parent.parent.parent
DATA_DIR = ROOT / "data" / "external"
OUT_DIR = ROOT / "reports" / "research" / "kord_lake_breeze_correction"
OUT_DIR.mkdir(parents=True, exist_ok=True)

KORD_LAT = 41.9786
KORD_LON = -87.9048


def log(msg):
    print(f"[{datetime.now().strftime('%H:%M:%S')}] {msg}", flush=True)


def fetch_openmeteo_hourly(start_date, end_date, lat, lon):
    url = "https://archive-api.open-meteo.com/v1/archive"
    params = {
        "latitude": lat,
        "longitude": lon,
        "start_date": start_date,
        "end_date": end_date,
        "hourly": "temperature_2m,wind_speed_10m,wind_direction_10m",
        "timezone": "America/Chicago",
    }
    resp = requests.get(url, params=params, timeout=60)
    resp.raise_for_status()
    data = resp.json()
    hourly = pd.DataFrame({
        "datetime": pd.to_datetime(data["hourly"]["time"]),
        "temp_2m_c": data["hourly"]["temperature_2m"],
        "wind_speed_10m_kmh": data["hourly"]["wind_speed_10m"],
        "wind_direction_10m": data["hourly"]["wind_direction_10m"],
    })
    return hourly


def compute_lake_breeze_features(hourly, sst_df, target_date):
    target = pd.to_datetime(target_date)
    afternoon_start = target.replace(hour=13, minute=0)
    afternoon_end = target.replace(hour=23, minute=0)
    afternoon = hourly[
        (hourly["datetime"] >= afternoon_start) & (hourly["datetime"] <= afternoon_end)]
    if len(afternoon) == 0:
        return None
    mean_wind_speed = afternoon["wind_speed_10m_kmh"].mean()
    mean_wind_dir = afternoon["wind_direction_10m"].mean()
    # Prior-day SST (lag-1 to avoid lookahead)
    prior_date = target_date - timedelta(days=1)
    if isinstance(prior_date, date):
        pass  # already a date object
    elif hasattr(prior_date, 'date'):
        prior_date = prior_date.date()
    else:
        prior_date = pd.to_datetime(prior_date).date()
    sst_lag = sst_df[sst_df["date"] == prior_date]
    sst_f = sst_lag["lake_sst_f_mean"].values[0] if len(sst_lag) > 0 else np.nan
    land_temp_c = afternoon["temp_2m_c"].mean()
    land_temp_f = land_temp_c * 9 / 5 + 32 if not pd.isna(land_temp_c) else np.nan
    delta_t = land_temp_f - sst_f if not (pd.isna(land_temp_f) or pd.isna(sst_f)) else np.nan
    # Lake breeze: delta_t > 7F (4C), wind 30-150 deg (ENE-ESE onshore), wind < 25 km/h
    # Also compute continuous delta_t as a separate feature
    is_lake_breeze = False
    if not any(pd.isna(x) for x in [delta_t, mean_wind_dir, mean_wind_speed]):
        is_lake_breeze = (delta_t > 7) and (30 <= mean_wind_dir <= 150) and (mean_wind_speed < 25)
    date_str = target_date.strftime("%Y-%m-%d") if hasattr(target_date, 'strftime') else str(target_date)
    return {
        "date": date_str,
        "sst_lag1_f": sst_f if not pd.isna(sst_f) else np.nan,
        "land_temp_afternoon_f": land_temp_f if not pd.isna(land_temp_f) else np.nan,
        "delta_t_lag1_f": delta_t if not pd.isna(delta_t) else np.nan,
        "wind_speed_afternoon_kmh": mean_wind_speed if not pd.isna(mean_wind_speed) else np.nan,
        "wind_dir_afternoon": mean_wind_dir if not pd.isna(mean_wind_dir) else np.nan,
        "lake_breeze_flag": is_lake_breeze,
    }


def main():
    log("=== v123 KORD Lake Breeze Ensemble Error Correction ===")
    
    # 1. Load ACIS ground truth
    acis = pd.read_csv(DATA_DIR / "acis_KORD_daily.csv")
    acis["date"] = pd.to_datetime(acis["date"]).dt.date
    # maxt is in Fahrenheit
    acis = acis[["date", "maxt"]].rename(columns={"maxt": "actual_max_f"})
    log(f"ACIS KORD: {len(acis)} rows")

    # 2. Load ECMWF archive (4 NWP models in Celsius)
    ecmwf = pd.read_csv(DATA_DIR / "ecmwf_archive" / "KORD_ecmwf.csv")
    ecmwf["date"] = pd.to_datetime(ecmwf["date"]).dt.date
    # Convert model temps to Fahrenheit
    for col in ["temp_ecmwf_ifs04", "temp_ecmwf_ifs025", "temp_gfs_seamless", "temp_icon_global", "temp_gem_global"]:
        ecmwf[f"{col}_f"] = ecmwf[col] * 9 / 5 + 32 if col in ecmwf.columns else np.nan
    model_cols = [c for c in ecmwf.columns if c.endswith("_f")]
    log(f"ECMWF KORD: {len(ecmwf)} rows, models: {model_cols}")

    # 3. Load Open-Meteo data (has GFS, GEM, ICON daily in Celsius)
    om = pd.read_csv(DATA_DIR / "openmeteo_KORD_models.csv")
    om["date"] = pd.to_datetime(om["date"]).dt.date
    om_cols = [c for c in om.columns if c.endswith("_f")]  # already in F?
    if not om_cols:
        # Convert from C
        for c in ["temp_gfs_seamless", "temp_ecmwf_ifs04", "temp_icon_global", "temp_gem_global"]:
            if c in om.columns:
                om[f"{c}_f"] = om[c] * 9 / 5 + 32
        om_cols = [c for c in om.columns if c.endswith("_f")]
    log(f"Open-Meteo KORD: {len(om)} rows")

    # 4. Use ECMWF data as primary (has all 4-5 models)
    # Drop rows with too many NaN model values
    ecmwf_model_cols = [c for c in ecmwf.columns if c.endswith("_f") and "temp_" in c]
    merged = ecmwf[["date"] + ecmwf_model_cols].copy()
    merged["n_valid_models"] = merged[ecmwf_model_cols].notna().sum(axis=1)
    merged = merged[merged["n_valid_models"] >= 2].copy()
    log(f"Merged KORD valid rows: {len(merged)}")

    # 5. Load SST data
    sst = pd.read_csv(DATA_DIR / "kord_lake_michigan_sst_daily.csv")
    sst["date"] = pd.to_datetime(sst["date"]).dt.date
    log(f"SST: {len(sst)} rows, range {sst['date'].min()} to {sst['date'].max()}, SST range {sst['lake_sst_f_mean'].min():.1f}F-{sst['lake_sst_f_mean'].max():.1f}F")

    # 6. Fetch or load Open-Meteo hourly wind data
    hourly_cache = OUT_DIR / "kord_hourly_wind_data.csv"
    if hourly_cache.exists():
        hourly = pd.read_csv(hourly_cache)
        hourly["datetime"] = pd.to_datetime(hourly["datetime"])
        log(f"Loaded cached hourly wind: {len(hourly)} rows")
    else:
        log("Fetching Open-Meteo hourly archive for KORD...")
        hourly = fetch_openmeteo_hourly("2024-01-01", "2026-07-08", KORD_LAT, KORD_LON)
        hourly.to_csv(hourly_cache, index=False)
        log(f"Fetched {len(hourly)} hourly rows")

    # 7. Compute lake-breeze features
    features = [compute_lake_breeze_features(hourly, sst, d) for d in merged["date"]]
    features = [f for f in features if f is not None]
    lb_df = pd.DataFrame(features)
    # Ensure date types match for merge
    if lb_df["date"].dtype == object:
        lb_df["date"] = pd.to_datetime(lb_df["date"]).dt.date
    elif lb_df["date"].dtype.kind in ("M",):
        lb_df["date"] = lb_df["date"].dt.date
    log(f"Lake-breeze features computed: {len(lb_df)} dates, "
        f"breeze days: {lb_df['lake_breeze_flag'].sum()}")
    log(f"  lb_df date dtype: {lb_df['date'].dtype}, merged date dtype: {merged['date'].dtype}")
    # Convert boolean flag to int for Ridge
    if "lake_breeze_flag" in lb_df.columns and lb_df["lake_breeze_flag"].dtype == bool:
        lb_df["lake_breeze_flag"] = lb_df["lake_breeze_flag"].astype(int)

    # 8. Merge all
    combined = merged.merge(acis, on="date", how="inner")
    combined = combined.merge(lb_df, on="date", how="left")
    combined = combined.sort_values("date").reset_index(drop=True)
    log(f"Combined: {len(combined)} rows, {combined['date'].min()} to {combined['date'].max()}")

    # 9. Rolling Ridge (120d)
    train_days = 120
    base_model_cols = [c for c in ecmwf_model_cols if c in combined.columns]
    lb_feature_cols = ["delta_t_lag1_f", "lake_breeze_flag"]
    
    results_base, results_lb = [], []
    
    for i in range(train_days, len(combined)):
        train = combined.iloc[i - train_days:i]
        test = combined.iloc[i:i+1]
        y_train = train["actual_max_f"].values.astype(float)
        y_test = test["actual_max_f"].values.astype(float)
        
        # --- Baseline ---
        Xb = train[base_model_cols].values.astype(float)
        Xb_test = test[base_model_cols].values.astype(float)
        valid = ~np.isnan(y_train) & ~np.isnan(Xb).any(axis=1)
        if valid.sum() < 10:
            continue
        try:
            m = Ridge(alpha=1.0).fit(Xb[valid], y_train[valid])
            pb = m.predict(Xb_test)[0]
        except Exception:
            continue
        results_base.append({"date": test["date"].values[0], "pred": pb, "actual": y_test[0],
                              "abs_err": abs(pb - y_test[0])})
        
        # --- Lake-breeze augmented ---
        cols_avail = [c for c in lb_feature_cols if c in combined.columns and c in train.columns]
        if not cols_avail:
            continue
        extra = np.column_stack([train[c].values.astype(float) for c in cols_avail])
        extra_test = np.column_stack([test[c].values.astype(float) for c in cols_avail])
        Xlb = np.column_stack([Xb, extra])
        Xlb_test = np.column_stack([Xb_test, extra_test])
        valid_lb = ~np.isnan(y_train) & ~np.isnan(Xlb).any(axis=1)
        if valid_lb.sum() < 10:
            continue
        try:
            mlb = Ridge(alpha=1.0).fit(Xlb[valid_lb], y_train[valid_lb])
            plb = mlb.predict(Xlb_test)[0]
        except Exception:
            continue
        results_lb.append({"date": test["date"].values[0], "pred": plb, "actual": y_test[0],
                           "abs_err": abs(plb - y_test[0]),
                           "base_abs_err": results_base[-1]["abs_err"]})

    df_base = pd.DataFrame(results_base)
    df_lb = pd.DataFrame(results_lb)

    log(f"\n=== RESULTS ===")
    log(f"Baseline Ridge (N={len(df_base)}): MAE={df_base['abs_err'].mean():.4f}F")
    
    if len(df_lb) > 0:
        base_mae_same = df_lb["base_abs_err"].mean()
        lb_mae = df_lb["abs_err"].mean()
        imp = base_mae_same - lb_mae
        log(f"Lake-breeze Ridge (N={len(df_lb)}): MAE={lb_mae:.4f}F")
        log(f"Baseline on same days: MAE={base_mae_same:.4f}F")
        log(f"Improvement: {imp:.4f}F ({imp/base_mae_same*100:.2f}%)")
        
        # Correlation
        df_lb_merge = df_lb.merge(combined[["date", "delta_t_lag1_f", "lake_breeze_flag"]], on="date", how="left")
        corr = df_lb_merge[["delta_t_lag1_f", "abs_err"]].dropna().corr().iloc[0, 1]
        log(f"Corr delta_t vs abs_err: {corr:.4f}")
        
        # Breeze day breakdown
        breeze = df_lb_merge[df_lb_merge["lake_breeze_flag"] == True]
        if len(breeze) > 0:
            log(f"\nLake-breeze days ({len(breeze)}):")
            log(f"  Base MAE={breeze['base_abs_err'].mean():.4f}F, LB MAE={breeze['abs_err'].mean():.4f}F")
            b_imp = breeze["base_abs_err"].mean() - breeze["abs_err"].mean()
            log(f"  Improvement: {b_imp:.4f}F")
            non_b = df_lb_merge[df_lb_merge["lake_breeze_flag"] != True]
            log(f"Non-breeze days ({len(non_b)}):")
            log(f"  Base MAE={non_b['base_abs_err'].mean():.4f}F, LB MAE={non_b['abs_err'].mean():.4f}F")
        
        # Season breakdown
        df_lb_merge["month"] = pd.to_datetime(df_lb_merge["date"]).dt.month
        warm = df_lb_merge[df_lb_merge["month"].isin([4,5,6,7,8,9])]
        cool = df_lb_merge[~df_lb_merge["month"].isin([4,5,6,7,8,9])]
        for name, grp in [("Warm", warm), ("Cool", cool)]:
            if len(grp) > 0:
                log(f"{name} season (N={len(grp)}): Base MAE={grp['base_abs_err'].mean():.4f}F, LB MAE={grp['abs_err'].mean():.4f}F")

    # Save
    df_base.to_csv(OUT_DIR / "kord_baseline_results.csv", index=False)
    if len(df_lb) > 0:
        df_lb.to_csv(OUT_DIR / "kord_lake_breeze_results.csv", index=False)

    summary = {
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "n_baseline": len(df_base),
        "baseline_mae": round(float(df_base["abs_err"].mean()), 4),
        "n_lb": len(df_lb) if len(df_lb) > 0 else 0,
        "lb_mae": round(float(lb_mae), 4) if len(df_lb) > 0 else None,
        "baseline_mae_same": round(float(base_mae_same), 4) if len(df_lb) > 0 else None,
        "improvement_f": round(float(imp), 4) if len(df_lb) > 0 else None,
        "improvement_pct": round(float(imp / base_mae_same * 100), 2) if len(df_lb) > 0 and base_mae_same > 0 else None,
        "f1_delta_t_corr": round(float(corr), 4) if len(df_lb) > 0 else None,
        "n_breeze_days": int(breeze["date"].nunique()) if len(df_lb) > 0 and len(breeze) > 0 else 0,
    }
    with open(OUT_DIR / "summary_results.json", "w") as f:
        json.dump(summary, f, indent=2)
    log(f"\nResults saved to {OUT_DIR}")
    log(f"Summary: {json.dumps(summary, indent=2)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
