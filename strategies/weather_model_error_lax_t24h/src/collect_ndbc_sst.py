"""
collect_ndbc_sst.py
===================
Fetches historical sea surface temperature from NDBC buoy 46025
(Santa Monica Basin) for SST initialization error analysis.

Output: data/ndbc_46025_sst.csv
"""

import requests
import pandas as pd
import numpy as np
from pathlib import Path
from io import StringIO

DATA = Path(__file__).parent.parent / "data" / "processed"
DATA.mkdir(parents=True, exist_ok=True)

STATION = "46025"
YEARS = [2025, 2026]


def fetch_year(year):
    """Fetch one year of standard meteorological data from NDBC."""
    # Try historical archive first (for completed years)
    url_hist = f"https://www.ndbc.noaa.gov/view_text_file.php?filename={STATION}h{year}.txt.gz&dir=data/historical/stdmet/"
    # For current year, use realtime data
    url_rt = f"https://www.ndbc.noaa.gov/data/stdmet/{STATION}.txt"
    
    for url, label in [(url_hist, "historical"), (url_rt, "realtime")]:
        try:
            print(f"  Trying {label} for {year}...")
            r = requests.get(url, timeout=30)
            if r.status_code == 200 and len(r.text) > 500:
                print(f"  OK: got {len(r.text)} bytes from {label}")
                return r.text
        except Exception as e:
            print(f"  Failed {label}: {e}")
    
    return None


def parse_ndbc(text, year):
    """Parse NDBC fixed-width standard meteorological data."""
    lines = text.strip().split("\n")
    
    # Skip header lines (start with # or contain 'YY')
    header_line = None
    data_start = 0
    for i, line in enumerate(lines):
        if line.startswith("#") or "YY" in line[:5]:
            data_start = i + 1
            if "YY" in line[:5]:
                header_line = line
        else:
            break
    
    records = []
    for line in lines[data_start:]:
        parts = line.split()
        if len(parts) < 14:
            continue
        
        try:
            yr = int(parts[0])
            mo = int(parts[1])
            dy = int(parts[2])
            hr = int(parts[3])
            mn = int(parts[4]) if len(parts) > 14 else 0
            
            # WTMP is typically at index 14 (0-indexed)
            # Format: YY MM DD hh mm WDIR WSPD GST WVHT DPD APD MWD PRES ATMP WTMP
            wtmp_idx = 14
            if len(parts) <= wtmp_idx:
                continue
            
            wtmp = float(parts[wtmp_idx])
            
            # 99.0 and 999.0 are missing value codes
            if wtmp >= 99.0:
                wtmp = np.nan
            
            records.append({
                "datetime_utc": f"{yr:04d}-{mo:02d}-{dy:02d} {hr:02d}:{mn:02d}",
                "wtmp_c": wtmp,
            })
        except (ValueError, IndexError):
            continue
    
    return pd.DataFrame(records)


def main():
    print("="*60)
    print(f"NDBC Buoy {STATION} SST Collection")
    print("="*60)
    
    all_frames = []
    
    for year in YEARS:
        print(f"\nYear {year}:")
        text = fetch_year(year)
        if text:
            df = parse_ndbc(text, year)
            if not df.empty:
                all_frames.append(df)
                print(f"  Parsed {len(df)} records, {df['wtmp_c'].notna().sum()} valid SSTs")
    
    if not all_frames:
        print("ERROR: No buoy data collected!")
        return
    
    df = pd.concat(all_frames, ignore_index=True)
    df["datetime_utc"] = pd.to_datetime(df["datetime_utc"])
    df = df.sort_values("datetime_utc").drop_duplicates(subset="datetime_utc")
    
    # Convert to Fahrenheit
    df["wtmp_f"] = df["wtmp_c"] * 9/5 + 32
    df["date"] = df["datetime_utc"].dt.date.astype(str)
    
    # Aggregate to daily
    daily = df.groupby("date").agg(
        buoy_sst_f_mean=("wtmp_f", "mean"),
        buoy_sst_f_count=("wtmp_f", "count"),
        buoy_sst_f_std=("wtmp_f", "std"),
    ).reset_index()
    
    # Flag days with too few observations (likely gaps)
    daily["buoy_reliable"] = daily["buoy_sst_f_count"] >= 12  # at least 12 of 24 hours
    
    out = DATA / "ndbc_46025_sst.csv"
    daily.to_csv(out, index=False)
    print(f"\nSaved: {out} ({len(daily)} daily rows)")
    
    # Sanity checks
    print("\n=== SANITY CHECKS ===")
    reliable = daily[daily["buoy_reliable"]]
    print(f"Total days: {len(daily)}")
    print(f"Reliable days (>=12 obs): {len(reliable)} ({len(reliable)/len(daily)*100:.0f}%)")
    print(f"SST range (F): {reliable['buoy_sst_f_mean'].min():.1f} - {reliable['buoy_sst_f_mean'].max():.1f}")
    print(f"SST mean (F): {reliable['buoy_sst_f_mean'].mean():.1f}")
    
    # Check for large gaps
    dates = pd.to_datetime(daily["date"])
    gaps = dates.diff().dt.days
    big_gaps = gaps[gaps > 3]
    if len(big_gaps):
        print(f"\nWARNING: {len(big_gaps)} gaps > 3 days:")
        for idx in big_gaps.index[:5]:
            print(f"  {daily.iloc[idx-1]['date']} -> {daily.iloc[idx]['date']} ({int(gaps.iloc[idx])} days)")
    else:
        print("OK: No gaps > 3 days")


if __name__ == "__main__":
    main()




