"""
build_features.py
=================
Phase 3: Merge all data sources, engineer features, run integrity checks.

Input:  data/ml_dataset_base.csv
        data/acis_lax_daily.csv
        data/open_meteo_pressure_daily.csv
        data/open_meteo_sst.csv
        data/open_meteo_multimodel.csv
        data/ndbc_46025_sst.csv
        data/iem_klax_daily.csv

Output: data/ml_dataset.csv  (final ML-ready dataset)
"""

import pandas as pd
import numpy as np
from pathlib import Path

DATA = Path(__file__).parent.parent / "data" / "processed"


def load_base():
    """Load the base dataset with mu_k, sigma_k, delta_mu already computed."""
    df = pd.read_csv(DATA / "ml_dataset_base.csv")
    print(f"Base dataset: {len(df)} rows")
    return df


def add_rain_features(df):
    """
    Feature 1: Post-Rain LSM Bias
    Source: ACIS precip (already in base dataset via build_master_dataset.py)
    
    LOOK-AHEAD SAFETY:
      - precip column = forecast_date's precipitation (known AFTER market close)
      - shift(1) = yesterday's precip â†’ known at T-24h âœ“
      - days_since_rain uses shifted precip â†’ look-ahead safe âœ“
    """
    print("\n--- Feature 1: Post-Rain LSM Bias ---")
    acis = pd.read_csv(DATA / "acis_lax_daily.csv")
    acis["precip"] = pd.to_numeric(acis["precip"], errors="coerce")
    
    # Merge precip into our dataset
    df = df.merge(acis[["event_date", "precip"]], on="event_date", how="left",
                  suffixes=("", "_acis"))
    if "precip_acis" in df.columns:
        df["precip"] = df["precip"].fillna(df["precip_acis"])
        df.drop(columns=["precip_acis"], inplace=True)
    
    df = df.sort_values("event_date").reset_index(drop=True)
    
    # Shift precip by 1 day: this gives us YESTERDAY's precip (known at T-24h)
    df["precip_yesterday"] = df["precip"].shift(1)
    
    # 3-day rolling total of precip (ending yesterday)
    df["rain_3d_total"] = df["precip"].shift(1).rolling(3, min_periods=1).sum()
    
    # Days since last measurable rain (>= 0.01 inches)
    days_since = []
    count = 99  # default for start of dataset
    for p in df["precip_yesterday"]:
        if pd.isna(p):
            days_since.append(np.nan)
        elif p >= 0.01:
            count = 0
            days_since.append(count)
        else:
            count += 1
            days_since.append(count)
    df["days_since_rain"] = days_since
    
    valid = df["days_since_rain"].notna()
    print(f"  days_since_rain: {valid.sum()} valid, "
          f"mean={df.loc[valid,'days_since_rain'].mean():.1f}, "
          f"max={df.loc[valid,'days_since_rain'].max():.0f}")
    
    return df


def add_sst_features(df):
    """
    Feature 2: SST Initialization Error
    SST anomaly = buoy_observed - model_predicted
    
    LOOK-AHEAD SAFETY:
      - Buoy SST and model SST are both from forecast_date - 1 (shift applied)
      - Buoy readings are continuous observations â†’ no forecast involved
      - Model SST is the model's initialization value (not a forecast)
    """
    print("\n--- Feature 2: SST Initialization Error ---")
    
    buoy = pd.read_csv(DATA / "ndbc_46025_sst.csv")
    model_sst = pd.read_csv(DATA / "open_meteo_sst.csv")
    
    # Rename to align on "event_date"
    buoy = buoy.rename(columns={"date": "event_date"})
    model_sst = model_sst.rename(columns={"date": "event_date"})
    
    # Merge buoy SST
    df = df.merge(buoy[["event_date", "buoy_sst_f_mean", "buoy_reliable"]],
                  on="event_date", how="left")
    
    # Merge model SST
    df = df.merge(model_sst[["event_date", "model_sst_f_mean"]],
                  on="event_date", how="left")
    
    # Shift both by 1 day (use yesterday's values, known at T-24h)
    df["buoy_sst_yd"] = df["buoy_sst_f_mean"].shift(1)
    df["model_sst_yd"] = df["model_sst_f_mean"].shift(1)
    
    # SST anomaly = buoy - model
    # Positive = ocean is warmer than model thinks
    df["sst_anomaly"] = df["buoy_sst_yd"] - df["model_sst_yd"]
    
    # Mark unreliable buoy days as NaN
    df.loc[df["buoy_reliable"].shift(1) == False, "sst_anomaly"] = np.nan
    
    valid = df["sst_anomaly"].notna()
    print(f"  sst_anomaly: {valid.sum()} valid, "
          f"mean={df.loc[valid,'sst_anomaly'].mean():.2f}F, "
          f"std={df.loc[valid,'sst_anomaly'].std():.2f}F")
    
    # Drop intermediate columns
    df.drop(columns=["buoy_sst_f_mean", "buoy_reliable", "model_sst_f_mean",
                      "buoy_sst_yd", "model_sst_yd"], inplace=True, errors="ignore")
    
    return df


def add_inversion_features(df):
    """
    Feature 3: Marine Inversion Proxy (Lower Tropospheric Stability)
    LTS = theta_700 - theta_surface
    
    LOOK-AHEAD SAFETY:
      - Uses 12Z model data which is the initialization, not a forecast
      - shift(1) ensures we use forecast_date - 1's 12Z values
      - The GFS 12Z run is available by ~5 PM UTC â†’ well before T-24h cutoff
    """
    print("\n--- Feature 3: Marine Inversion Proxy ---")
    
    pressure = pd.read_csv(DATA / "open_meteo_pressure_daily.csv")
    pressure = pressure.rename(columns={"date": "event_date"})
    
    # Compute Lower Tropospheric Stability (LTS)
    # LTS = potential_temp_700 - potential_temp_surface
    def potential_temp(T_celsius, P_hPa):
        T_kelvin = T_celsius + 273.15
        return T_kelvin * (1000 / P_hPa) ** 0.286
    
    pressure["theta_700"] = potential_temp(pressure["t700_12z"], 700)
    pressure["theta_sfc"] = potential_temp(pressure["t2m_12z"],
                                            pressure["sfc_pressure_12z"])
    pressure["lts_raw"] = pressure["theta_700"] - pressure["theta_sfc"]
    
    # Merge into main dataset
    df = df.merge(pressure[["event_date", "lts_raw"]], on="event_date", how="left")
    
    # Shift by 1: use yesterday's LTS (known at T-24h)
    df["lts_yesterday"] = df["lts_raw"].shift(1)
    
    # Compute anomaly from 30-day rolling mean
    df["lts_rolling_30"] = df["lts_yesterday"].rolling(30, min_periods=15).mean()
    df["lts_anomaly"] = df["lts_yesterday"] - df["lts_rolling_30"]
    
    valid = df["lts_anomaly"].notna()
    print(f"  lts_anomaly: {valid.sum()} valid, "
          f"mean={df.loc[valid,'lts_anomaly'].mean():.2f}K, "
          f"std={df.loc[valid,'lts_anomaly'].std():.2f}K")
    
    # Drop intermediate
    df.drop(columns=["lts_raw", "lts_rolling_30"], inplace=True, errors="ignore")
    
    return df


def add_eddy_features(df):
    """
    Feature 4: Catalina Eddy Detection
    
    LOOK-AHEAD SAFETY:
      - METAR observations from evening of forecast_date - 1
      - Already computed in collect_iem_metar.py with correct UTC windows
      - shift(1) ensures we use yesterday's eddy state
    """
    print("\n--- Feature 4: Catalina Eddy Detection ---")
    
    metar = pd.read_csv(DATA / "iem_klax_daily.csv")
    metar = metar.rename(columns={"date": "event_date"})
    
    df = df.merge(metar[["event_date", "eddy_flag", "eddy_fraction",
                          "marine_layer_evening"]],
                  on="event_date", how="left")
    
    # The METAR daily features are already computed from the evening of each date.
    # For forecast_date's prediction, we want the state on forecast_date - 1's evening.
    # The IEM data's "date" field corresponds to the UTC date of the observation,
    # which maps to the PST evening of the prior day or same day depending on hour.
    # Since we used UTC 02-08 (6 PM - midnight PST), the "date" in IEM data
    # is actually the UTC date = forecast_date for a PST evening observation.
    # So we need shift(1) to get forecast_date - 1's evening.
    df["eddy_flag"] = df["eddy_flag"].shift(1)
    df["eddy_fraction"] = df["eddy_fraction"].shift(1)
    df["marine_layer_evening"] = df["marine_layer_evening"].shift(1)
    
    valid = df["eddy_flag"].notna()
    print(f"  eddy_flag: {valid.sum()} valid, "
          f"{df.loc[valid,'eddy_flag'].sum():.0f} eddy days "
          f"({df.loc[valid,'eddy_flag'].mean()*100:.1f}%)")
    
    return df


def add_model_spread(df):
    """
    Feature 5: Inter-Model Forecast Spread
    
    LOOK-AHEAD SAFETY:
      - Multi-model forecasts are the models' predictions for forecast_date
      - These forecasts are ISSUED before market open, so they are known at T-24h
      - No shift needed because these are T-24h forecasts, not observations
    """
    print("\n--- Feature 5: Inter-Model Forecast Spread ---")
    
    models = pd.read_csv(DATA / "open_meteo_multimodel.csv")
    models = models.rename(columns={"date": "event_date"})
    
    df = df.merge(models[["event_date", "model_spread", "model_mean"]],
                  on="event_date", how="left")
    
    df = df.rename(columns={"model_spread": "model_spread_24h",
                             "model_mean": "model_mean_24h"})
    
    valid = df["model_spread_24h"].notna()
    print(f"  model_spread_24h: {valid.sum()} valid, "
          f"mean={df.loc[valid,'model_spread_24h'].mean():.2f}F, "
          f"range=[{df.loc[valid,'model_spread_24h'].min():.2f}, "
          f"{df.loc[valid,'model_spread_24h'].max():.2f}]F")
    
    return df


def run_integrity_checks(df):
    """Phase 3.2 + 3.3: Look-ahead safety and sanity checks."""
    print("\n" + "="*60)
    print("INTEGRITY CHECKS")
    print("="*60)
    
    issues = []
    feature_cols = ["days_since_rain", "rain_3d_total", "sst_anomaly",
                    "lts_anomaly", "eddy_flag", "model_spread_24h"]
    
    # 1. Null rates
    print("\nFeature null rates:")
    for col in feature_cols:
        null_pct = df[col].isnull().mean() * 100
        flag = "WARNING" if null_pct > 30 else "OK"
        print(f"  [{flag}] {col}: {null_pct:.1f}% missing")
        if null_pct > 30:
            issues.append(f"HIGH NULLS: {col} is {null_pct:.1f}% missing")
    
    # 2. Look-ahead correlation check
    # Each feature should NOT correlate more with today's delta_mu than yesterday's
    print("\nLook-ahead correlation check (|corr with delta_mu|):")
    valid = df.dropna(subset=["delta_mu"])
    for col in feature_cols:
        if col in valid.columns and valid[col].notna().sum() > 30:
            corr_t0 = valid[col].corr(valid["delta_mu"])
            corr_lead = valid[col].corr(valid["delta_mu"].shift(-1))
            flag = ""
            if abs(corr_lead) > abs(corr_t0) + 0.1:
                flag = " <-- SUSPICIOUS: stronger with future delta_mu"
                issues.append(f"POSSIBLE LOOKAHEAD: {col}")
            print(f"  {col:25s}: current={corr_t0:+.3f}  next_day={corr_lead:+.3f}{flag}")
    
    # 3. Feature ranges
    print("\nFeature value ranges:")
    for col in feature_cols:
        if col in df.columns:
            v = df[col].dropna()
            print(f"  {col:25s}: [{v.min():.2f}, {v.max():.2f}]  "
                  f"mean={v.mean():.3f}  std={v.std():.3f}")
    
    # 4. Dataset completeness
    complete = df.dropna(subset=["delta_mu"] + feature_cols)
    print(f"\nComplete rows (all features present): {len(complete)} / {len(df)} "
          f"({len(complete)/len(df)*100:.1f}%)")
    
    # 5. Train/holdout split check
    train = df[df["event_date"] <= "2025-12-31"]
    holdout = df[df["event_date"] >= "2026-01-01"]
    train_complete = train.dropna(subset=["delta_mu"] + feature_cols)
    holdout_complete = holdout.dropna(subset=["delta_mu"] + feature_cols)
    print(f"\nTrain set (2025):   {len(train_complete)} complete rows")
    print(f"Holdout set (2026): {len(holdout_complete)} complete rows")
    
    if issues:
        print(f"\nWARNING: {len(issues)} issues found:")
        for iss in issues:
            print(f"   * {iss}")
    else:
        print("\nOK: All integrity checks passed.")
    
    return len(issues) == 0


def main():
    print("="*60)
    print("Feature Engineering Pipeline")
    print("="*60)
    
    df = load_base()
    
    df = add_rain_features(df)
    df = add_sst_features(df)
    df = add_inversion_features(df)
    df = add_eddy_features(df)
    df = add_model_spread(df)
    
    # Run all integrity checks
    passed = run_integrity_checks(df)
    
    # Save final dataset
    out = DATA / "ml_dataset.csv"
    df.to_csv(out, index=False)
    print(f"\nSaved final ML dataset: {out} ({len(df)} rows)")
    
    # Show sample
    feature_cols = ["days_since_rain", "rain_3d_total", "sst_anomaly",
                    "lts_anomaly", "eddy_flag", "model_spread_24h"]
    print("\n--- Sample rows ---")
    cols = ["event_date", "delta_mu"] + feature_cols
    existing = [c for c in cols if c in df.columns]
    print(df[existing].dropna().tail(10).to_string(index=False))


if __name__ == "__main__":
    main()



