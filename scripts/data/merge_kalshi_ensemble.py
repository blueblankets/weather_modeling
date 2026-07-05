"""
merge_kalshi_ensemble.py
========================
Merge 1-minute Kalshi market data with hourly ensemble weather data
for all 19 cities. Output: one file per city in data/processed/merged_1min/.

Merge key: candle_ts_utc (Kalshi) floored to hour -> datetime (ensemble).

Output columns:
  - All Kalshi 1min columns (prefixed with k_)
  - Ensemble weather columns: temp_gfs_seamless_f, temp_icon_global_f,
    temp_gem_global_f, ensemble_mean_f, ensemble_spread_f,
    ensemble_min_f, ensemble_max_f, n_models
"""

import pandas as pd, numpy as np, os, time
from pathlib import Path

ROOT = Path(r"E:\Projects\kalshi_weather_agent_loops")
KALSHI_DIR = ROOT / "data" / "raw" / "kalshi_1min"
ENSEMBLE_DIR = ROOT / "data" / "external" / "ensemble_hourly"
OUT_DIR = ROOT / "data" / "processed" / "merged_1min"
OUT_DIR.mkdir(parents=True, exist_ok=True)

# Series -> ensemble station mapping
SERIES_MAP = {
    'KXHIGHAUS':  'KAUS', 'KXHIGHCHI':  'KMDW', 'KXHIGHDEN':  'KDEN',
    'KXHIGHLAX':  'KLAX', 'KXHIGHMIA':  'KMIA', 'KXHIGHNY':   'KNYC',
    'KXHIGHPHIL': 'KPHL', 'KXHIGHTATL': 'KATL', 'KXHIGHTBOS': 'KBOS',
    'KXHIGHTDAL': 'KDFW', 'KXHIGHTDC':  'KDCA', 'KXHIGHTHOU': 'KHOU',
    'KXHIGHTLV':  'KLAS', 'KXHIGHTMIN': 'KMSP', 'KXHIGHTNOLA':'KMSY',
    'KXHIGHTOKC': 'KOKC', 'KXHIGHTPHX': 'KPHX', 'KXHIGHTSEA': 'KSEA',
    'KXHIGHTSFO': 'KSFO',
}

ENSEMBLE_COLS = ['temp_gfs_seamless_f','temp_icon_global_f','temp_gem_global_f',
                 'ensemble_mean_f','ensemble_spread_f','ensemble_min_f','ensemble_max_f','n_models']

def log(msg):
    print(f"[{time.strftime('%H:%M:%S')}] {msg}", flush=True)

# Pre-load all ensemble data into a dict {station: dataframe}
log("Loading ensemble data...")
ensemble_cache = {}
for station in set(SERIES_MAP.values()):
    path = ENSEMBLE_DIR / f"ensemble_{station}_hourly.csv"
    if not path.exists():
        log(f"  WARNING: {path} not found, skipping {station}")
        continue
    df = pd.read_csv(path, usecols=['datetime'] + ENSEMBLE_COLS)
    df['datetime'] = pd.to_datetime(df['datetime'])
    ensemble_cache[station] = df
    log(f"  Loaded {station}: {len(df)} rows")

log(f"  Loaded {len(ensemble_cache)}/{len(set(SERIES_MAP.values()))} ensemble files")

# Merge each city
total_rows = 0
for series, station in sorted(SERIES_MAP.items()):
    k_path = KALSHI_DIR / f"{series}_1min_2026.csv"
    if not k_path.exists():
        log(f"  SKIP {series}: Kalshi file not found")
        continue
    if station not in ensemble_cache:
        log(f"  SKIP {series}: ensemble for {station} not loaded")
        continue
    
    log(f"  Merging {series} -> {station}...")
    
    # Read Kalshi data in chunks to avoid memory issues (some files are 200MB+)
    # Use dtypes to avoid mixed type warnings
    dtype_map = {
        'floor_strike': 'float64', 'cap_strike': 'float64',
        'yes_bid_open': 'float64', 'yes_bid_high': 'float64',
        'yes_bid_low': 'float64', 'yes_bid_close': 'float64',
        'yes_ask_open': 'float64', 'yes_ask_high': 'float64',
        'yes_ask_low': 'float64', 'yes_ask_close': 'float64',
        'midpoint': 'float64', 'trade_open': 'float64',
        'trade_high': 'float64', 'trade_low': 'float64',
        'trade_close': 'float64', 'trade_volume': 'float64',
        'actual_temp': 'float64', 'end_period_ts': 'int64',
    }
    
    kalshi = pd.read_csv(k_path, dtype=dtype_map, low_memory=False)
    kalshi['datetime'] = pd.to_datetime(kalshi['candle_ts_utc'])
    kalshi['hour_floor'] = kalshi['datetime'].dt.floor('h')
    
    # Merge with ensemble
    ensemble = ensemble_cache[station]
    merged = kalshi.merge(ensemble, left_on='hour_floor', right_on='datetime', 
                          how='left', suffixes=('', '_ens'))
    
    # Drop the extra datetime_ens column from the merge
    if 'datetime_ens' in merged.columns:
        merged = merged.drop(columns=['datetime_ens'])
    
    # Save
    out_path = OUT_DIR / f"{series}_merged.csv"
    merged.to_csv(out_path, index=False)
    
    n = len(merged)
    total_rows += n
    null_pct = (merged['ensemble_mean_f'].isna().sum() / n * 100)
    log(f"    -> {n:>8,} rows, {null_pct:.1f}% null ensemble, saved to {out_path.name}")

log(f"\n{'=' * 50}")
log(f"MERGE COMPLETE")
log(f"  Files: {len(OUT_DIR)} in {OUT_DIR}")
log(f"  Total rows: {total_rows:,}")
log(f"{'=' * 50}")
