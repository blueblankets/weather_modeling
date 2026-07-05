"""
collect_weather_ensemble.py
============================
Collect high-resolution weather model forecast data from Open-Meteo
for the ensemble models used in our trading strategy.

This is designed to pair with minute-by-minute Kalshi market data
for market making research.

Models collected:
  - GFS Seamless (gfs_seamless)
  - ECMWF IFS 0.25 (ecmwf_ifs025) - if available
  - ICON Global (icon_global or icon_seamless)
  - GEM Global (gem_global)

Output: hourly forecast data per station, including:
  - Each model's temperature_2m forecast
  - Aggregated ensemble statistics (mean, spread, min, max)
  - Per model: the specific forecast for each hour

Stations: 20 Kalshi daily high cities + those with existing ACIS data

Usage: run in stages with --test flag first
"""

import requests
import pandas as pd
import numpy as np
import time, json, os, sys
from pathlib import Path
from datetime import datetime, timedelta

# ============================================================
# Configuration
# ============================================================
ROOT = Path(r"E:\Projects\kalshi_weather_agent_loops")
RAW = ROOT / "data" / "raw"
EXTERNAL = ROOT / "data" / "external"
SCRIPTS = ROOT / "scripts" / "data"
SCRIPTS.mkdir(parents=True, exist_ok=True)

API_BASE = "https://historical-forecast-api.open-meteo.com/v1/forecast"

# All 20 Kalshi weather market cities with their NWS stations
ALL_STATIONS = {
    # (city_name, nws_station, lat, lon, timezone)
    "Los Angeles":   ("KLAX", 33.94, -118.41, "America/Los_Angeles"),
    "New York City": ("KNYC", 40.78, -73.97, "America/New_York"),
    "Chicago":       ("KMDW", 41.79, -87.75, "America/Chicago"),
    "Miami":         ("KMIA", 25.79, -80.29, "America/New_York"),
    "Denver":        ("KDEN", 39.86, -104.67, "America/Denver"),
    "Philadelphia":  ("KPHL", 39.87, -75.24, "America/New_York"),
    "Austin":        ("KAUS", 30.19, -97.67, "America/Chicago"),
    "Houston":       ("KHOU", 29.65, -95.28, "America/Chicago"),
    "Dallas":        ("KDFW", 32.90, -97.04, "America/Chicago"),
    "Atlanta":       ("KATL", 33.64, -84.43, "America/New_York"),
    "Seattle":       ("KSEA", 47.45, -122.31, "America/Los_Angeles"),
    "Phoenix":       ("KPHX", 33.43, -112.01, "America/Phoenix"),
    "Boston":        ("KBOS", 42.36, -71.01, "America/New_York"),
    "Washington DC": ("KDCA", 38.85, -77.04, "America/New_York"),
    "San Francisco": ("KSFO", 37.62, -122.38, "America/Los_Angeles"),
    "Oklahoma City": ("KOKC", 35.39, -97.60, "America/Chicago"),
    "New Orleans":   ("KMSY", 29.99, -90.26, "America/Chicago"),
    "Las Vegas":     ("KLAS", 36.08, -115.16, "America/Los_Angeles"),
    "Minneapolis":   ("KMSP", 44.88, -93.22, "America/Chicago"),
    "San Antonio":   ("KSAT", 29.53, -98.47, "America/Chicago"),
}

# Models to collect (Open-Meteo model identifiers)
ENSEMBLE_MODELS = [
    "gfs_seamless",
    "icon_global",
    "gem_global",
    # "ecmwf_ifs025",  # ECMWF costs money for historical - skip unless confirmed
]

# Date range defaults
DEFAULT_START = "2024-01-01"
DEFAULT_END = "2026-06-30"

def fetch_url(url, params, label="", max_retries=3):
    """Fetch with retries and exponential backoff."""
    for attempt in range(max_retries):
        try:
            r = requests.get(url, params=params, timeout=120)
            if r.status_code == 200:
                return r.json()
            elif r.status_code == 429:
                wait = 30 * (2 ** attempt)
                print(f"  [429] {label}: rate limited, waiting {wait}s...", flush=True)
                time.sleep(wait)
            elif r.status_code == 400:
                print(f"  [400] {label}: {r.text[:300]}", flush=True)
                return None  # Don't retry bad requests
            else:
                print(f"  [{r.status_code}] {label}: {r.text[:200]}", flush=True)
                time.sleep(5 * (attempt + 1))
        except requests.exceptions.Timeout:
            print(f"  [timeout] {label}: attempt {attempt+1}/{max_retries}", flush=True)
            time.sleep(10 * (attempt + 1))
        except Exception as e:
            print(f"  [error] {label}: {e}", flush=True)
            time.sleep(5)
    return None

def collect_hourly_forecasts(station_code, lat, lon, tz, start_date, end_date, test_mode=False):
    """
    Collect hourly 2m temperature forecasts from all ensemble models.
    
    The Open-Meteo historical forecast API returns what each model 
    predicted for each hour, at various forecast lead times.
    We request the 'best_match' which gives the most recent forecast
    run for each timestamp.
    """
    chunk_months = 2 if not test_mode else 0  # 0 = test single chunk
    if test_mode:
        end_date = (datetime.strptime(start_date, "%Y-%m-%d") + timedelta(days=7)).strftime("%Y-%m-%d")
    
    start = datetime.strptime(start_date, "%Y-%m-%d")
    end = datetime.strptime(end_date, "%Y-%m-%d")
    
    all_data = {}  # {datetime_str: {model: temp, ...}}
    
    for model in ENSEMBLE_MODELS:
        print(f"\n  [{station_code}] Collecting {model}...", flush=True)
        
        curr = start
        chunk_num = 0
        model_data = {}
        
        while curr < end:
            chunk_end = min(curr + timedelta(days=chunk_months * 30), end)
            if test_mode:
                chunk_end = min(curr + timedelta(days=7), end)
            
            params = {
                "latitude": lat,
                "longitude": lon,
                "start_date": curr.strftime("%Y-%m-%d"),
                "end_date": chunk_end.strftime("%Y-%m-%d"),
                "hourly": "temperature_2m",
                "timezone": tz,
                "models": model,
            }
            
            chunk_num += 1
            label = f"{station_code}-{model}-chunk{chunk_num}"
            
            if not test_mode:
                print(f"    Chunk {chunk_num}: {curr.date()} to {chunk_end.date()}", flush=True)
            
            data = fetch_url(API_BASE, params, label)
            
            if data and "hourly" in data:
                times = data["hourly"].get("time", [])
                temps = data["hourly"].get("temperature_2m", [])
                
                for t_str, temp in zip(times, temps):
                    temp_f = temp * 9/5 + 32 if temp is not None else None
                    if t_str not in model_data:
                        model_data[t_str] = {}
                    model_data[t_str][model] = temp_f
            
            time.sleep(1.1)  # Rate limiting: ~1 req/second
            curr = chunk_end + timedelta(days=1)
        
        # Merge into all_data
        for t_str, model_temps in model_data.items():
            if t_str not in all_data:
                all_data[t_str] = {}
            all_data[t_str].update(model_temps)
        
        print(f"    Got {len(model_data)} hourly records for {model}")
    
    if not all_data:
        print(f"  WARNING: No data collected for {station_code}")
        return pd.DataFrame()
    
    # Build DataFrame
    records = []
    for dt_str, model_temps in sorted(all_data.items()):
        temps = [v for v in model_temps.values() if v is not None]
        record = {
            "station": station_code,
            "datetime": dt_str,
        }
        for model in ENSEMBLE_MODELS:
            record[f"temp_{model}_f"] = model_temps.get(model, None)
        
        if temps:
            record["ensemble_mean_f"] = np.mean(temps)
            record["ensemble_spread_f"] = np.std(temps)
            record["ensemble_min_f"] = min(temps)
            record["ensemble_max_f"] = max(temps)
            record["n_models"] = len(temps)
        else:
            record["ensemble_mean_f"] = None
            record["ensemble_spread_f"] = None
            record["ensemble_min_f"] = None
            record["ensemble_max_f"] = None
            record["n_models"] = 0
        
        records.append(record)
    
    df = pd.DataFrame(records)
    df["datetime"] = pd.to_datetime(df["datetime"])
    df["date"] = df["datetime"].dt.date.astype(str)
    df["hour"] = df["datetime"].dt.hour
    
    print(f"  [{station_code}] Total: {len(df)} hourly records, "
          f"{df['date'].nunique()} days, {df['datetime'].nunique()} timestamps")
    
    return df


def validate_against_acis(df, station_code):
    """Validate collected data against ACIS ground truth."""
    acis_path = EXTERNAL / f"acis_{station_code}_daily.csv"
    if not acis_path.exists():
        print(f"  [{station_code}] No ACIS data for validation")
        return None
    
    acis = pd.read_csv(acis_path)
    acis["date"] = acis["date"].astype(str)
    acis["acis_maxt_f"] = acis["maxt"]
    
    # Get daily max of ensemble mean from our hourly data
    daily = df.groupby("date").agg(
        collected_max=("ensemble_mean_f", "max"),
        collected_hourly_count=("datetime", "count"),
    ).reset_index()
    
    # Filter to forecast hours that represent the "daily max forecast"
    # Typically the model's max predicted temp for the day
    # This is what we compare to actual daily max
    daily_models = df.groupby("date").agg({
        **{f"temp_{m}_f": "max" for m in ENSEMBLE_MODELS}
    }).reset_index()
    
    merged = daily.merge(daily_models, on="date", how="inner")
    merged = merged.merge(acis[["date", "acis_maxt_f"]], on="date", how="inner")
    
    errors = {}
    for model in ENSEMBLE_MODELS:
        col = f"temp_{model}_f"
        if col in merged.columns:
            err = merged["acis_maxt_f"] - merged[col]
            errors[model] = {
                "mae": round(np.abs(err).mean(), 3),
                "bias": round(err.mean(), 3),
                "rmse": round(np.sqrt((err**2).mean()), 3),
                "n": int(err.notna().sum()),
            }
    
    # Ensemble mean error
    if "ensemble_mean_f" in merged.columns:
        # Daily max of ensemble mean
        err = merged["acis_maxt_f"] - merged["collected_max"]
        errors["ensemble_daily_max"] = {
            "mae": round(np.abs(err).mean(), 3),
            "bias": round(err.mean(), 3), 
            "rmse": round(np.sqrt((err**2).mean()), 3),
            "n": int(err.notna().sum()),
        }
    
    print(f"\n  [{station_code}] Validation against ACIS:")
    for model, stats in errors.items():
        print(f"    {model:25s}: MAE={stats['mae']:.2f}F  bias={stats['bias']:+.2f}F  "
              f"RMSE={stats['rmse']:.2f}F  N={stats['n']}")
    
    return errors


def run_test():
    """Test batch: collect 1 week of data for 2 stations, validate."""
    print("=" * 60)
    print("TEST MODE: 1 week, 2 stations")
    print("=" * 60)
    
    test_stations = ["KLAX", "KNYC"]  # LA and NYC
    test_start = "2026-06-01"
    
    all_dfs = []
    all_errors = {}
    
    for name, (code, lat, lon, tz) in ALL_STATIONS.items():
        if code not in test_stations:
            continue
        
        print(f"\n--- {name} ({code}) ---")
        df = collect_hourly_forecasts(code, lat, lon, tz, test_start, None, test_mode=True)
        
        if not df.empty:
            all_dfs.append(df)
            # Save test output
            test_path = SCRIPTS / f"test_ensemble_{code}.csv"
            df.to_csv(test_path, index=False)
            print(f"  Saved test data to {test_path}")
            
            # Validate
            errors = validate_against_acis(df, code)
            if errors:
                all_errors[code] = errors
    
    # Print summary
    print("\n" + "=" * 60)
    print("TEST SUMMARY")
    print("=" * 60)
    for code, errors in all_errors.items():
        print(f"\n  {code}:")
        for model, stats in errors.items():
            print(f"    {model:25s}: MAE={stats['mae']:.2f}F, bias={stats['bias']:+.2f}F, N={stats['n']}")
    
    return all_dfs, all_errors


def run_full():
    """Full collection: all stations, full date range."""
    import sys
    log_path = SCRIPTS / "ensemble_collection_log.txt"
    log_file = open(log_path, "w", buffering=1)
    
    # Redirect prints to both stdout and log file
    original_stdout = sys.stdout
    class TeeOutput:
        def write(self, text):
            original_stdout.write(text)
            original_stdout.flush()
            log_file.write(text)
            log_file.flush()
        def flush(self):
            original_stdout.flush()
            log_file.flush()
    
    sys.stdout = TeeOutput()
    
    print("=" * 60)
    print("FULL COLLECTION: All stations, 2024-01 to 2026-06")
    print("=" * 60)
    
    # Create output directory
    out_dir = EXTERNAL / "ensemble_hourly"
    out_dir.mkdir(parents=True, exist_ok=True)
    
    all_errors = {}
    total_rows = 0
    
    for name, (code, lat, lon, tz) in sorted(ALL_STATIONS.items()):
        print(f"\n{'=' * 50}")
        print(f"  {name} ({code})")
        print(f"{'=' * 50}")
        
        df = collect_hourly_forecasts(code, lat, lon, tz, DEFAULT_START, DEFAULT_END, test_mode=False)
        
        if df.empty:
            print(f"  WARNING: No data for {code}, skipping")
            continue
        
        # Save per-station
        out_path = out_dir / f"ensemble_{code}_hourly.csv"
        df.to_csv(out_path, index=False)
        print(f"  Saved {len(df)} rows to {out_path}")
        total_rows += len(df)
        
        # Validate
        errors = validate_against_acis(df, code)
        if errors:
            all_errors[code] = errors
    
    # Save validation summary
    summary_path = out_dir / "validation_summary.json"
    with open(summary_path, "w") as f:
        json.dump(all_errors, f, indent=2)
    print(f"\nValidation summary saved to {summary_path}")
    
    print(f"\n{'=' * 60}")
    print(f"FULL COLLECTION COMPLETE")
    print(f"  Stations: {len(all_errors)}")
    print(f"  Total rows: {total_rows}")
    print(f"  Output: {out_dir}")
    print(f"{'=' * 60}")
    
    # Restore original stdout
    sys.stdout = original_stdout
    log_file.close()


def main():
    import sys
    
    mode = "test" if "--test" in sys.argv else "full" if "--full" in sys.argv else "test"
    
    print(f"Mode: {mode}")
    
    if mode == "test":
        run_test()
    else:
        run_full()

if __name__ == "__main__":
    main()
