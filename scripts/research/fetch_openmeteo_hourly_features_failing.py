"""
fetch_openmeteo_hourly_features_failing.py
============================================
Fetch Open-Meteo hourly features for the 3 failing Section C gate cities
(KPHL, KORD, KDEN) to enable enhanced Ridge model training.

Output: data/openmeteo/<station>_hourly_features.csv
"""

import sys
import csv
import json
import time
from pathlib import Path
from datetime import datetime

import requests
import numpy as np

OUTPUT_DIR = Path(__file__).resolve().parent.parent.parent / "data" / "openmeteo"
OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

TARGET_CITIES = {
    "KPHL": {"lat": 39.87, "lon": -75.24, "name": "Philadelphia"},
    "KORD": {"lat": 41.98, "lon": -87.90, "name": "Chicago"},
    "KDEN": {"lat": 39.85, "lon": -104.66, "name": "Denver"},
}

ARCHIVE_URL = "https://archive-api.open-meteo.com/v1/archive"
HOURLY_VARS = [
    "temperature_2m", "relative_humidity_2m", "dewpoint_2m",
    "precipitation", "windspeed_10m", "winddirection_10m",
    "cloud_cover", "pressure_msl", "shortwave_radiation",
]


def fetch_hourly(station, lat, lon, start_date, end_date):
    params = {
        "latitude": lat,
        "longitude": lon,
        "start_date": start_date,
        "end_date": end_date,
        "hourly": ",".join(HOURLY_VARS),
        "timezone": "America/New_York",
        "temperature_unit": "fahrenheit",
        "windspeed_unit": "mph",
    }
    for attempt in range(3):
        try:
            r = requests.get(ARCHIVE_URL, params=params, timeout=60)
            if r.status_code == 200:
                break
            print(f"  {station}: HTTP {r.status_code} — retrying ({attempt+1}/3)", file=sys.stderr)
            time.sleep(2 ** attempt)
        except Exception as e:
            print(f"  {station}: {e} — retrying ({attempt+1}/3)", file=sys.stderr)
            time.sleep(2 ** attempt)
    else:
        print(f"  {station}: Failed after 3 attempts", file=sys.stderr)
        return None
    data = r.json()
    hourly = data.get("hourly", {})
    if not hourly:
        print(f"  {station}: No hourly data in response", file=sys.stderr)
        return None
    return hourly


def hourly_avg(hrs, var, g):
    vals = [g[var][h] for h in hrs if h < len(g[var]) and g[var][h] is not None]
    return np.mean(vals) if vals else None


def aggregate_daily_features(hourly):
    times = hourly.get("time", [])
    if not times:
        return []
    daily_groups = {}
    for i, t in enumerate(times):
        d = t[:10]
        if d not in daily_groups:
            daily_groups[d] = {var: [] for var in HOURLY_VARS}
        for var in HOURLY_VARS:
            vals = hourly.get(var, [])
            v = vals[i] if i < len(vals) and vals[i] is not None else None
            daily_groups[d][var].append(v)

    rows = []
    morning_hours = list(range(6, 13))
    afternoon_hours = list(range(12, 19))
    night_hours = list(range(0, 6)) + list(range(19, 24))

    for d in sorted(daily_groups.keys()):
        g = daily_groups[d]
        valid_temp = [x for x in g["temperature_2m"] if x is not None]
        valid_rh = [x for x in g["relative_humidity_2m"] if x is not None]
        valid_ws = [x for x in g["windspeed_10m"] if x is not None]
        valid_wd = [x for x in g["winddirection_10m"] if x is not None]
        valid_cc = [x for x in g["cloud_cover"] if x is not None]
        if not valid_temp:
            continue

        temp_min = min(valid_temp)
        temp_max = max(valid_temp)
        temp_mean = np.mean(valid_temp)
        temp_range = temp_max - temp_min
        morning_temp = hourly_avg(morning_hours, "temperature_2m", g)
        afternoon_temp = hourly_avg(afternoon_hours, "temperature_2m", g)
        morning_rh_avg = hourly_avg(morning_hours, "relative_humidity_2m", g)
        afternoon_rh_avg = hourly_avg(afternoon_hours, "relative_humidity_2m", g)
        morning_wind = hourly_avg(morning_hours, "windspeed_10m", g)
        afternoon_wind = hourly_avg(afternoon_hours, "windspeed_10m", g)
        wind_speed_mean = np.mean(valid_ws) if valid_ws else None
        wind_speed_max = max(valid_ws) if valid_ws else None
        if valid_wd:
            wd_rad = np.radians(valid_wd)
            u_mean = np.mean(np.sin(wd_rad))
            v_mean = np.mean(np.cos(wd_rad))
            wind_dir_mean = np.degrees(np.arctan2(u_mean, v_mean)) % 360
        else:
            wind_dir_mean = None
        cloud_mean = np.mean(valid_cc) if valid_cc else None
        morning_cloud = hourly_avg(morning_hours, "cloud_cover", g)
        afternoon_cloud = hourly_avg(afternoon_hours, "cloud_cover", g)
        night_cloud = hourly_avg(night_hours, "cloud_cover", g)
        rh_mean = np.mean(valid_rh) if valid_rh else None
        rh_range = (max(valid_rh) - min(valid_rh)) if valid_rh and len(valid_rh) > 1 else None
        valid_p = [x for x in g["pressure_msl"] if x is not None]
        pressure_mean = np.mean(valid_p) if valid_p else None
        valid_sr = [x for x in g["shortwave_radiation"] if x is not None and x > 0]
        radiation_sum = sum(valid_sr) if valid_sr else None
        radiation_max = max(valid_sr) if valid_sr else None

        row = {
            "date": d,
            "temp_min_f": round(temp_min, 2),
            "temp_max_f": round(temp_max, 2),
            "temp_mean_f": round(temp_mean, 2),
            "temp_diurnal_range": round(temp_range, 2),
            "morning_temp_f": round(morning_temp, 2) if morning_temp is not None else None,
            "afternoon_temp_f": round(afternoon_temp, 2) if afternoon_temp is not None else None,
            "rh_mean": round(rh_mean, 2) if rh_mean is not None else None,
            "rh_range": round(rh_range, 2) if rh_range is not None else None,
            "morning_rh": round(morning_rh_avg, 2) if morning_rh_avg is not None else None,
            "afternoon_rh": round(afternoon_rh_avg, 2) if afternoon_rh_avg is not None else None,
            "wind_speed_mean_mph": round(wind_speed_mean, 2) if wind_speed_mean is not None else None,
            "wind_speed_max_mph": round(wind_speed_max, 2) if wind_speed_max is not None else None,
            "wind_dir_mean_deg": round(wind_dir_mean, 1) if wind_dir_mean is not None else None,
            "morning_wind_mph": round(morning_wind, 2) if morning_wind is not None else None,
            "afternoon_wind_mph": round(afternoon_wind, 2) if afternoon_wind is not None else None,
            "cloud_mean_pct": round(cloud_mean, 1) if cloud_mean is not None else None,
            "morning_cloud_pct": round(morning_cloud, 1) if morning_cloud is not None else None,
            "afternoon_cloud_pct": round(afternoon_cloud, 1) if afternoon_cloud is not None else None,
            "night_cloud_pct": round(night_cloud, 1) if night_cloud is not None else None,
            "marine_suppression": round(
                temp_mean - morning_temp, 2
            ) if morning_temp is not None and temp_mean is not None else None,
            "cloud_humidity_interaction": round(
                (morning_cloud if morning_cloud else 0) * (morning_rh_avg if morning_rh_avg else 0) / 100.0, 1
            ) if morning_cloud is not None and morning_rh_avg is not None else None,
            "pressure_mean_hpa": round(pressure_mean, 1) if pressure_mean is not None else None,
            "radiation_sum_wm2": round(radiation_sum, 1) if radiation_sum is not None else None,
            "radiation_max_wm2": round(radiation_max, 1) if radiation_max is not None else None,
        }
        rows.append(row)
    return rows


def main():
    start_year = 2024
    end_year = 2026

    print("=" * 70)
    print("OPEN-METEO HOURLY FEATURE FETCHER (Failing Cities)")
    print(f"Target: {', '.join(TARGET_CITIES.keys())}")
    print(f"Period: {start_year}-{end_year}")
    print("=" * 70)

    fieldnames = [
        "date", "temp_min_f", "temp_max_f", "temp_mean_f", "temp_diurnal_range",
        "morning_temp_f", "afternoon_temp_f",
        "rh_mean", "rh_range", "morning_rh", "afternoon_rh",
        "wind_speed_mean_mph", "wind_speed_max_mph", "wind_dir_mean_deg",
        "morning_wind_mph", "afternoon_wind_mph",
        "cloud_mean_pct", "morning_cloud_pct", "afternoon_cloud_pct", "night_cloud_pct",
        "marine_suppression", "cloud_humidity_interaction",
        "pressure_mean_hpa", "radiation_sum_wm2", "radiation_max_wm2",
    ]

    for station, info in TARGET_CITIES.items():
        print(f"\n--- {station} ({info['name']}) ---")
        all_rows = []
        for year in range(start_year, end_year + 1):
            start_date = f"{year}-01-01"
            end_date = f"{year}-12-31"
            if year == datetime.now().year:
                end_date = datetime.now().strftime("%Y-%m-%d")
            print(f"  Fetching {year}...", end=" ")
            sys.stdout.flush()
            hourly = fetch_hourly(station, info["lat"], info["lon"], start_date, end_date)
            if hourly:
                rows = aggregate_daily_features(hourly)
                print(f"{len(rows)} days")
                all_rows.extend(rows)
                time.sleep(0.3)
            else:
                print("FAILED")

        if all_rows:
            all_rows.sort(key=lambda r: r["date"])
            output_path = OUTPUT_DIR / f"{station}_hourly_features.csv"
            with open(output_path, "w", newline="", encoding="utf-8") as f:
                writer = csv.DictWriter(f, fieldnames=fieldnames, extrasaction="ignore")
                writer.writeheader()
                writer.writerows(all_rows)
            print(f"  Wrote {len(all_rows)} rows -> {output_path}")

    print("\n=== DONE ===")


if __name__ == "__main__":
    main()
