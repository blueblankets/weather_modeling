"""
Collect HRRR daily max temperature forecasts for 7 non-core KXHIGH cities.

Data source: Open-Meteo Historical Forecast API
  (https://historical-forecast-api.open-meteo.com/v1/forecast)
  Model: ncep_hrrr_conus
  Variable: daily temperature_2m_max

Date range: 2024-01-01 to 2026-07-11 (matching ACIS ground truth coverage)

Usage:
  .venv/Scripts/python.exe scripts/research/hrrr_noncore_collect.py

Output:
  reports/research/hrrr_noncore_integration/hrrr_data_raw.csv
    — Raw HRRR daily max temps per city/date
"""

import csv
import json
import sys
import time
from datetime import datetime, timedelta, date
from pathlib import Path

import requests

ROOT = Path(__file__).resolve().parent.parent.parent
OUTPUT_DIR = ROOT / "reports" / "research" / "hrrr_noncore_integration"
OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

HISTORICAL_FORECAST_URL = "https://historical-forecast-api.open-meteo.com/v1/forecast"

# 7 non-core KXHIGH cities with coordinates
NON_CORE_CITIES = [
    ("KAUS", 30.1945, -97.6699, "Austin"),
    ("KDFW", 32.8968, -97.0380, "Dallas-Fort Worth"),
    ("KLAS", 36.0801, -115.1522, "Las Vegas"),
    ("KMSP", 44.8806, -93.2168, "Minneapolis-St Paul"),
    ("KMSY", 29.9930, -90.2580, "New Orleans"),
    ("KOKC", 35.3931, -97.6007, "Oklahoma City"),
    ("KSAT", 29.5337, -98.4698, "San Antonio"),
]

START_DATE = "2024-01-01"
END_DATE = "2026-07-11"


def fetch_hrrr_daily_max(station_code, lat, lon, start_date, end_date):
    """Fetch HRRR daily max temperature from Historical Forecast API."""
    params = {
        "latitude": lat,
        "longitude": lon,
        "start_date": start_date,
        "end_date": end_date,
        "daily": "temperature_2m_max",
        "models": "ncep_hrrr_conus",
        "temperature_unit": "fahrenheit",
        "timezone": "America/New_York",
    }

    for attempt in range(3):
        try:
            r = requests.get(HISTORICAL_FORECAST_URL, params=params, timeout=120)
            if r.status_code == 200:
                break
            print(f"  {station_code}: HTTP {r.status_code} — retry {attempt+1}/3", file=sys.stderr)
            time.sleep(2 ** attempt)
        except Exception as e:
            print(f"  {station_code}: {e} — retry {attempt+1}/3", file=sys.stderr)
            time.sleep(2 ** attempt)
    else:
        print(f"  {station_code}: FAILED after 3 attempts", file=sys.stderr)
        return {}

    data = r.json()
    daily = data.get("daily", {})
    if not daily:
        print(f"  {station_code}: No daily data in response", file=sys.stderr)
        return {}

    dates = daily.get("time", [])
    temps = daily.get("temperature_2m_max", [])
    result = {}
    for d, t in zip(dates, temps):
        if t is not None:
            result[d] = t
    return result


def collect_all_cities():
    """Collect HRRR data for all 7 non-core cities."""
    all_rows = []
    for station_code, lat, lon, name in NON_CORE_CITIES:
        print(f"\nCollecting {station_code} ({name})...")
        data = fetch_hrrr_daily_max(station_code, lat, lon, START_DATE, END_DATE)
        print(f"  Got {len(data)} daily records for {station_code}")
        for d, temp in sorted(data.items()):
            all_rows.append({"station": station_code, "date": d, "temp_f": temp})
        # Rate-limit to avoid Open-Meteo throttling
        if len(data) > 0:
            time.sleep(1.5)

    # Write raw CSV
    output_path = OUTPUT_DIR / "hrrr_data_raw.csv"
    with open(output_path, "w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=["station", "date", "temp_f"])
        writer.writeheader()
        writer.writerows(all_rows)
    print(f"\nWrote {len(all_rows)} rows to {output_path}")

    # Stats per city
    from collections import Counter
    city_counts = Counter(r["station"] for r in all_rows)
    print("\nPer-city counts:")
    for code in ["KAUS", "KDFW", "KLAS", "KMSP", "KMSY", "KOKC", "KSAT"]:
        print(f"  {code}: {city_counts.get(code, 0)} days")

    return all_rows


if __name__ == "__main__":
    print("=" * 60)
    print("HRRR Daily Max Collection — 7 Non-Core KXHIGH Cities")
    print(f"Period: {START_DATE} to {END_DATE}")
    print("=" * 60)
    collect_all_cities()
    print("\nDone.")
