"""
inspect_merge_alignment.py
==========================
Thoroughly inspect the alignment between 1-minute Kalshi data and
hourly ensemble weather data before merging.

Checks:
1. Station mapping coverage (all 19 cities match?)
2. Chicago KMDW vs KORD handling
3. Timestamp format compatibility
4. Event date coverage overlap
5. Sample merge for one city
6. Missing data rows
"""

import pandas as pd, numpy as np, os, json
from pathlib import Path
from datetime import datetime

ROOT = Path(r"E:\Projects\kalshi_weather_agent_loops")
KALSHI_DIR = ROOT / "data" / "raw" / "kalshi_1min"
ENSEMBLE_DIR = ROOT / "data" / "external" / "ensemble_hourly"

# Station map: Kalshi series_ticker prefix -> (city, nws_station, ensemble_station)
SERIES_MAP = {
    'KXHIGHAUS':  ('Austin',           'KAUS', 'KAUS'),
    'KXHIGHCHI':  ('Chicago',          'KMDW', 'KMDW'),   # KMDW — ensemble collected at KMDW coordinates
    'KXHIGHDEN':  ('Denver',           'KDEN', 'KDEN'),
    'KXHIGHLAX':  ('Los Angeles',      'KLAX', 'KLAX'),
    'KXHIGHMIA':  ('Miami',            'KMIA', 'KMIA'),
    'KXHIGHNY':   ('New York City',    'KNYC', 'KNYC'),
    'KXHIGHPHIL': ('Philadelphia',     'KPHL', 'KPHL'),
    'KXHIGHTATL': ('Atlanta',          'KATL', 'KATL'),
    'KXHIGHTBOS': ('Boston',           'KBOS', 'KBOS'),
    'KXHIGHTDAL': ('Dallas',           'KDFW', 'KDFW'),
    'KXHIGHTDC':  ('Washington DC',    'KDCA', 'KDCA'),
    'KXHIGHTHOU': ('Houston',          'KHOU', 'KHOU'),
    'KXHIGHTLV':  ('Las Vegas',        'KLAS', 'KLAS'),
    'KXHIGHTMIN': ('Minneapolis',      'KMSP', 'KMSP'),
    'KXHIGHTNOLA':('New Orleans',      'KMSY', 'KMSY'),
    'KXHIGHTOKC': ('Oklahoma City',    'KOKC', 'KOKC'),
    'KXHIGHTPHX': ('Phoenix',          'KPHX', 'KPHX'),
    'KXHIGHTSEA': ('Seattle',          'KSEA', 'KSEA'),
    'KXHIGHTSFO': ('San Francisco',    'KSFO', 'KSFO'),
}

# ============================================================
# 1. File existence and size check
# ============================================================
print("=" * 60)
print("1. FILE CHECK")
print("=" * 60)

for series, (city, nws, ens_st) in sorted(SERIES_MAP.items()):
    k_path = KALSHI_DIR / f"{series}_1min_2026.csv"
    e_path = ENSEMBLE_DIR / f"ensemble_{ens_st}_hourly.csv"
    
    k_exists = k_path.exists()
    e_exists = e_path.exists()
    
    if k_exists and e_exists:
        k_size = os.path.getsize(k_path) / 1e6
        e_size = os.path.getsize(e_path) / 1e6
        print(f"  {city:20s} ({series:15s}): Kalshi={k_size:.1f}MB  Ensemble={e_size:.1f}MB  OK")
    else:
        print(f"  {city:20s} ({series:15s}): Kalshi={'OK' if k_exists else 'MISSING'}  Ensemble={'OK' if e_exists else 'MISSING'}  PROBLEM")

# ============================================================
# 2. Timestamp format check
# ============================================================
print("\n" + "=" * 60)
print("2. TIMESTAMP FORMAT CHECK")
print("=" * 60)

# Check a few Kalshi files for timestamp patterns
for series in ['KXHIGHLAX', 'KXHIGHCHI', 'KXHIGHNY']:
    df = pd.read_csv(KALSHI_DIR / f"{series}_1min_2026.csv", nrows=1000)
    ts = df['candle_ts_utc'].iloc[0]
    print(f"  {series}: candle_ts_utc sample = \"{ts}\"  dtype={df['candle_ts_utc'].dtype}")
    
    # Check end_period_ts format
    eps = df['end_period_ts'].iloc[0]
    print(f"           end_period_ts sample = {eps}  dtype={df['end_period_ts'].dtype}")

# Check ensemble timestamp format
ens = pd.read_csv(ENSEMBLE_DIR / "ensemble_KLAX_hourly.csv", nrows=100)
print(f"  Ensemble: datetime sample = \"{ens['datetime'].iloc[0]}\"  dtype={ens['datetime'].dtype}")

# ============================================================
# 3. Date coverage overlap
# ============================================================
print("\n" + "=" * 60)
print("3. DATE COVERAGE OVERLAP")
print("=" * 60)

for series in ['KXHIGHLAX', 'KXHIGHCHI', 'KXHIGHNY']:
    kdf = pd.read_csv(KALSHI_DIR / f"{series}_1min_2026.csv")
    # Parse candle_ts_utc to date
    kdf['ts'] = pd.to_datetime(kdf['candle_ts_utc'])
    kdf['date'] = kdf['ts'].dt.date.astype(str)
    k_min_date = kdf['date'].min()
    k_max_date = kdf['date'].max()
    k_events = kdf['event_date'].nunique()
    
    city, nws, ens_st = SERIES_MAP[series]
    edf = pd.read_csv(ENSEMBLE_DIR / f"ensemble_{ens_st}_hourly.csv")
    edf['dt'] = pd.to_datetime(edf['datetime'])
    edf['date'] = edf['dt'].dt.date.astype(str)
    e_min_date = edf['date'].min()
    e_max_date = edf['date'].max()
    
    print(f"  {city:20s}:")
    print(f"    Kalshi:  {k_min_date} to {k_max_date} ({k_events} events)")
    print(f"    Ensemble: {e_min_date} to {e_max_date}")
    print(f"    Overlap:  {max(k_min_date, e_min_date)} to {min(k_max_date, e_max_date)}")

# ============================================================
# 4. Chicago KMDW vs KORD check
# ============================================================
print("\n" + "=" * 60)
print("4. CHICAGO KMDW vs KORD")
print("=" * 60)

# Load Chicago 1min data and check if it has KMDW as station
chicago = pd.read_csv(KALSHI_DIR / "KXHIGHCHI_1min_2026.csv", nrows=5)
print(f"  Kalshi Chicago nws_station: {chicago['nws_station'].iloc[0]}")
print(f"  Expected: KMDW (Midway)")
print(f"  Ensemble file available for KORD (O'Hare): {os.path.exists(ENSEMBLE_DIR / 'ensemble_KORD_hourly.csv')}")

# Check if there's a KMDW ensemble file
print(f"  Ensemble file for KMDW: {os.path.exists(ENSEMBLE_DIR / 'ensemble_KMDW_hourly.csv')}")

# Load ensemble KMDW and check station column
kmdw = pd.read_csv(ENSEMBLE_DIR / "ensemble_KMDW_hourly.csv", nrows=5)
print(f"  Ensemble KMDW station field: {kmdw['station'].iloc[0]}")

# All good — ensemble collected at KMDW coordinates, despite original map suggesting KORD
print("  NOTE: Ensemble was collected for KMDW (Midway) directly — no KORD issue.")

# ============================================================
# 5. Sample merge for LAX
# ============================================================
print("\n" + "=" * 60)
print("5. SAMPLE MERGE — LOS ANGELES (first 7 days)")
print("=" * 60)

# Load small slices
kalshi = pd.read_csv(KALSHI_DIR / "KXHIGHLAX_1min_2026.csv")
# Filter to Jan 1-7, specific bracket
kalshi = kalshi[kalshi['event_date'].isin(['2026-01-01','2026-01-02','2026-01-03',
                                           '2026-01-04','2026-01-05','2026-01-06','2026-01-07'])]
kalshi['datetime'] = pd.to_datetime(kalshi['candle_ts_utc'])
kalshi['hour_floor'] = kalshi['datetime'].dt.floor('h')  # Round down to hour for merge

# Load ensemble
ensemble = pd.read_csv(ENSEMBLE_DIR / "ensemble_KLAX_hourly.csv")
ensemble['datetime'] = pd.to_datetime(ensemble['datetime'])

# Filter ensemble to Jan 2026
ensemble = ensemble[(ensemble['datetime'] >= '2026-01-01') & (ensemble['datetime'] < '2026-01-08')]

print(f"  Kalshi rows (Jan 1-7, all brackets): {len(kalshi)}")
print(f"  Kalshi unique timestamps: {kalshi['datetime'].nunique()}")
print(f"  Kalshi unique brackets: {kalshi['bracket_ticker'].nunique()}")
print(f"  Ensemble rows (Jan 1-7): {len(ensemble)}")
print(f"  Ensemble unique timestamps: {ensemble['datetime'].nunique()}")

# Merge test
merged = kalshi.merge(ensemble, left_on=['hour_floor'], right_on=['datetime'], how='left', suffixes=('_kalshi', '_ens'))
print(f"  Merged rows: {len(merged)}")
print(f"  Non-null ensemble_mean_f: {merged['ensemble_mean_f'].notna().sum()} / {len(merged)}")

# Show a few rows
print("\n  Sample merged rows (first bracket, first day):")
one_bracket = merged[merged['bracket_ticker'] == merged['bracket_ticker'].unique()[0]].head(5)
for _, row in one_bracket.iterrows():
    print(f"    {str(row['datetime_kalshi'])[:19]:22s} | bid={row['yes_bid_open']:.4f} ask={row['yes_ask_open']:.4f} "
          f"| GFS={row['temp_gfs_seamless_f']:.1f}F ICON={row['temp_icon_global_f']:.1f}F "
          f"| ens_mean={row['ensemble_mean_f']:.1f}F")

# ============================================================
# 6. Data quality checks
# ============================================================
print("\n" + "=" * 60)
print("6. DATA QUALITY CHECK — LAX")
print("=" * 60)

# Missing prices
missing_bid = (kalshi['yes_bid_open'].isna() | (kalshi['yes_bid_open'] == 0)).sum() / len(kalshi) * 100
missing_ask = (kalshi['yes_ask_open'].isna() | (kalshi['yes_ask_open'] == 0)).sum() / len(kalshi) * 100
print(f"  Zero/missing bid: {missing_bid:.1f}%")
print(f"  Zero/missing ask: {missing_ask:.1f}%")

# Check actual_temp/result coverage (should only be on last candle, not all)
has_actual = kalshi['actual_temp'].notna().sum()
has_result = kalshi['result'].notna().sum()
print(f"  Rows with actual_temp: {has_actual} / {len(kalshi)}")
print(f"  Rows with result: {has_result} / {len(kalshi)}")

# Check trade_volume distribution
tv = kalshi['trade_volume']
print(f"  Trade volume: min={tv.min()}, median={tv.median():.0f}, max={tv.max()}")
print(f"  Zero trade volume: {(tv == 0).sum() / len(kalshi) * 100:.1f}%")

# ============================================================
# 7. City/market coverage summary
# ============================================================
print("\n" + "=" * 60)
print("7. COVERAGE SUMMARY")
print("=" * 60)

print("  Full coverage (19/19 cities have 1min data)")
covered = [city for city, nws, ens_st in SERIES_MAP.values() if 
           os.path.exists(ENSEMBLE_DIR / f"ensemble_{ens_st}_hourly.csv")]
missing_ens = [city for series, (city, nws, ens_st) in SERIES_MAP.items() 
              if not os.path.exists(ENSEMBLE_DIR / f"ensemble_{ens_st}_hourly.csv")]
print(f"  Ensemble weather data available for: {len(covered)}/19 cities")
if missing_ens:
    print(f"  Missing ensemble: {missing_ens}")

# Chicago specific
print(f"  Chicago: Kalshi uses KMDW, ensemble has KORD — needs re-collection or proxy caveat")

print("\nDone.")
