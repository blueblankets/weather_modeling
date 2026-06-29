"""
collect_open_meteo.py
=====================
Fetches historical forecast data from Open-Meteo for:
  - Model SST at buoy 46025 coords (Feature 2: SST init error)
  - Pressure-level temps at LAX (Feature 3: inversion proxy)
  - Multi-model daily max forecasts at LAX (Feature 5: model spread)

Output: data/open_meteo_lax.csv
        data/open_meteo_sst.csv
"""

import requests
import pandas as pd
import numpy as np
import time
from pathlib import Path
from datetime import datetime, timedelta

DATA = Path(__file__).parent.parent / "data" / "processed"
DATA.mkdir(parents=True, exist_ok=True)

LAX_LAT, LAX_LON = 33.94, -118.41
BUOY_LAT, BUOY_LON = 33.749, -119.053  # NDBC 46025

SDATE = "2025-01-15"   # Start slightly before our Kalshi data for rolling features
EDATE = "2026-04-10"

BASE_HIST = "https://historical-forecast-api.open-meteo.com/v1/forecast"
BASE_FORECAST = "https://api.open-meteo.com/v1/forecast"


def fetch_chunk(url, params, label=""):
    """Fetch with retries and rate limiting."""
    for attempt in range(3):
        try:
            r = requests.get(url, params=params, timeout=60)
            if r.status_code == 200:
                return r.json()
            elif r.status_code == 429:
                wait = 30 * (attempt + 1)
                print(f"  Rate limited on {label}, waiting {wait}s...")
                time.sleep(wait)
            else:
                print(f"  HTTP {r.status_code} for {label}: {r.text[:200]}")
                time.sleep(2)
        except Exception as e:
            print(f"  Error on {label}: {e}")
            time.sleep(5)
    return None


def fetch_in_chunks(url, params, label, chunk_months=3):
    """Split a long date range into chunks to avoid API limits."""
    start = datetime.strptime(params["start_date"], "%Y-%m-%d")
    end = datetime.strptime(params["end_date"], "%Y-%m-%d")
    
    all_times = []
    all_daily_times = []
    all_hourly = {}
    all_daily = {}
    
    curr = start
    chunk_num = 0
    while curr < end:
        chunk_end = min(curr + timedelta(days=chunk_months * 30), end)
        chunk_params = {**params, 
                        "start_date": curr.strftime("%Y-%m-%d"),
                        "end_date": chunk_end.strftime("%Y-%m-%d")}
        
        chunk_num += 1
        print(f"  {label} chunk {chunk_num}: {chunk_params['start_date']} to {chunk_params['end_date']}")
        
        data = fetch_chunk(url, chunk_params, f"{label}-chunk{chunk_num}")
        if data:
            if "hourly" in data:
                times = data["hourly"].get("time", [])
                all_times.extend(times)
                for key, values in data["hourly"].items():
                    if key != "time":
                        all_hourly.setdefault(key, []).extend(values)
            if "daily" in data:
                times = data["daily"].get("time", [])
                all_daily_times.extend(times)
                for key, values in data["daily"].items():
                    if key != "time":
                        all_daily.setdefault(key, []).extend(values)
        
        time.sleep(1)  # Rate limit
        curr = chunk_end + timedelta(days=1)
    
    # For daily-only requests, use daily_times as the primary times list
    if not all_times and all_daily_times:
        all_times = all_daily_times
    
    return all_times, all_hourly, all_daily, all_daily_times


def collect_pressure_level_data():
    """Feature 3: Inversion proxy - pressure level temps at LAX."""
    print("\n=== Collecting pressure-level data at LAX ===")
    
    params = {
        "latitude": LAX_LAT,
        "longitude": LAX_LON,
        "start_date": SDATE,
        "end_date": EDATE,
        "hourly": "temperature_2m,temperature_700hPa,temperature_850hPa,temperature_925hPa,surface_pressure",
        "timezone": "UTC",
    }
    
    times, hourly, _, _ = fetch_in_chunks(BASE_HIST, params, "LAX-pressure")
    
    if not times:
        print("  ERROR: No pressure-level data returned")
        return pd.DataFrame()
    
    df = pd.DataFrame({"datetime_utc": times})
    for key, values in hourly.items():
        df[key] = values
    
    # Convert to numeric
    for col in df.columns:
        if col != "datetime_utc":
            df[col] = pd.to_numeric(df[col], errors="coerce")
    
    df["datetime_utc"] = pd.to_datetime(df["datetime_utc"])
    df["date"] = df["datetime_utc"].dt.date.astype(str)
    
    print(f"  Got {len(df)} hourly rows, {df['date'].nunique()} unique dates")
    return df


def collect_model_sst():
    """Feature 2: Model SST at buoy coordinates."""
    print("\n=== Collecting model SST at buoy 46025 coords ===")
    
    params = {
        "latitude": BUOY_LAT,
        "longitude": BUOY_LON,
        "start_date": SDATE,
        "end_date": EDATE,
        "hourly": "temperature_2m",  # Over ocean, 2m temp approximates SST
        "timezone": "UTC",
    }
    
    times, hourly, _, _ = fetch_in_chunks(BASE_HIST, params, "buoy-SST")
    
    if not times:
        print("  ERROR: No model SST data returned")
        return pd.DataFrame()
    
    df = pd.DataFrame({"datetime_utc": times})
    for key, values in hourly.items():
        df[key] = values
    
    df["datetime_utc"] = pd.to_datetime(df["datetime_utc"])
    df["model_sst_c"] = pd.to_numeric(df["temperature_2m"], errors="coerce")
    df["model_sst_f"] = df["model_sst_c"] * 9/5 + 32
    df["date"] = df["datetime_utc"].dt.date.astype(str)
    
    print(f"  Got {len(df)} hourly rows")
    return df


def collect_multimodel_forecasts():
    """Feature 5: Inter-model spread from multiple weather models."""
    print("\n=== Collecting multi-model daily max forecasts at LAX ===")
    
    models = ["gfs_seamless", "ecmwf_ifs025", "icon_seamless"]
    results = {}
    
    for model in models:
        print(f"\n  Model: {model}")
        params = {
            "latitude": LAX_LAT,
            "longitude": LAX_LON,
            "start_date": SDATE,
            "end_date": EDATE,
            "daily": "temperature_2m_max",
            "timezone": "America/Los_Angeles",
            "models": model,
            "temperature_unit": "fahrenheit",
        }
        
        times, _, daily, daily_times = fetch_in_chunks(BASE_HIST, params, f"model-{model}")
        
        if daily_times and daily.get("temperature_2m_max"):
            results[model] = pd.DataFrame({
                "date": daily_times[:len(daily["temperature_2m_max"])],
                f"tmax_{model}": daily["temperature_2m_max"],
            })
            print(f"  Got {len(results[model])} daily rows for {model}")
        else:
            print(f"  WARNING: No data for {model}")
    
    if not results:
        return pd.DataFrame()
    
    # Merge all models on date
    df = None
    for model, model_df in results.items():
        if df is None:
            df = model_df
        else:
            df = df.merge(model_df, on="date", how="outer")
    
    # Compute spread
    tmax_cols = [c for c in df.columns if c.startswith("tmax_")]
    df["model_spread"] = df[tmax_cols].std(axis=1)
    df["model_mean"] = df[tmax_cols].mean(axis=1)
    
    print(f"\n  Multi-model dataset: {len(df)} days, {len(tmax_cols)} models")
    return df


def main():
    print("="*60)
    print("Open-Meteo Historical Data Collection")
    print("="*60)
    
    # 1. Pressure-level data at LAX (for inversion proxy)
    df_pressure = collect_pressure_level_data()
    
    if not df_pressure.empty:
        # Aggregate to daily: use 12Z (4 AM PST) values for pre-dawn inversion
        # 12Z = midnight + 12 hours UTC. For forecast_date, the relevant 12Z
        # is at forecast_date 12:00 UTC (but we want forecast_date - 1's 12Z
        # to be look-ahead safe)
        daily_pressure = df_pressure[df_pressure["datetime_utc"].dt.hour == 12].copy()
        daily_pressure = daily_pressure.rename(columns={
            "temperature_2m": "t2m_12z",
            "temperature_700hPa": "t700_12z",
            "temperature_850hPa": "t850_12z", 
            "temperature_925hPa": "t925_12z",
            "surface_pressure": "sfc_pressure_12z",
        })
        out = DATA / "open_meteo_pressure_daily.csv"
        daily_pressure[["date","t2m_12z","t700_12z","t850_12z","t925_12z","sfc_pressure_12z"]].to_csv(out, index=False)
        print(f"\nSaved pressure data: {out} ({len(daily_pressure)} rows)")
    
    # 2. Model SST at buoy location
    df_sst = collect_model_sst()
    
    if not df_sst.empty:
        # Aggregate to daily mean SST
        daily_sst = df_sst.groupby("date").agg(
            model_sst_f_mean=("model_sst_f", "mean"),
            model_sst_f_12z=("model_sst_f", lambda x: x.iloc[12] if len(x) > 12 else x.mean()),
        ).reset_index()
        out = DATA / "open_meteo_sst.csv"
        daily_sst.to_csv(out, index=False)
        print(f"Saved model SST: {out} ({len(daily_sst)} rows)")
    
    # 3. Multi-model forecasts for spread
    df_models = collect_multimodel_forecasts()
    
    if not df_models.empty:
        out = DATA / "open_meteo_multimodel.csv"
        df_models.to_csv(out, index=False)
        print(f"Saved multi-model: {out} ({len(df_models)} rows)")
    
    # ---- Sanity checks ----
    print("\n=== SANITY CHECKS ===")
    if not df_pressure.empty:
        dp = daily_pressure
        print(f"Pressure data date range: {dp['date'].min()} to {dp['date'].max()}")
        print(f"  t2m_12z mean: {dp['t2m_12z'].mean():.1f}C")
        print(f"  t700_12z mean: {dp['t700_12z'].mean():.1f}C")
    
    if not df_sst.empty:
        print(f"Model SST (F) mean: {daily_sst['model_sst_f_mean'].mean():.1f}F")
    
    if not df_models.empty:
        print(f"Model spread mean: {df_models['model_spread'].mean():.2f}F")
        print(f"Model spread range: {df_models['model_spread'].min():.2f} - {df_models['model_spread'].max():.2f}F")


if __name__ == "__main__":
    main()




