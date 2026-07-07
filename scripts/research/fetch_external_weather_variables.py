"""
fetch_external_weather_variables.py
====================================
Fetch additional weather variables from ACIS (Applied Climate Information System)
for the 6 failing cities to unlock gate passage.

Targets:
  - KPHX (Phoenix): Humidity/heat metrics for desert microclimate
  - KPHL (Philly): Additional variables may help (limited data)
  - KSFO (San Francisco): Wind speed/direction for marine layer proxy
  - KORD (Chicago): Lake effect variables (wind, humidity)
  - KSEA (Seattle): Marine layer + precipitation features
  - KDEN (Denver): Complex terrain — wind, humidity, pressure

ACIS API: https://data.rcc-acis.org/StnData
Free, no auth needed.

Variables requested:
  - maxt (max temp) — already have, for reference
  - mint (min temp) — already have
  - avgt (avg temp) — for diurnal range
  - pcpn (precipitation) — already have
  - wspd (avg wind speed)
  - wdir (avg wind direction)
  - rh (avg relative humidity) — key for desert/coastal
  - hmax (hourly max temp — for humidity calc context)

Usage:
  .venv/Scripts/python.exe scripts/research/fetch_external_weather_variables.py
"""

import sys
import csv
import json
import time
import datetime
from pathlib import Path

import requests

OUTPUT_DIR = Path(__file__).parent.parent.parent / "data" / "external"
DELAY = 0.2

# Only the 6 failing cities — we have gate-passing cities already working
FAILING_STATIONS = {
    "KPHX": {"sid": "KPHX icao", "city": "phoenix", "name": "Phoenix Airport"},
    "KPHL": {"sid": "KPHL icao", "city": "philadelphia", "name": "Philly Airport"},
    "KSFO": {"sid": "KSFO icao", "city": "san_francisco", "name": "SFO Airport"},
    "KORD": {"sid": "KORD icao", "city": "chicago", "name": "O'Hare Airport"},
    "KSEA": {"sid": "KSEA icao", "city": "seattle", "name": "Seattle Airport"},
    "KDEN": {"sid": "KDEN icao", "city": "denver", "name": "Denver Airport"},
}

# Additional variables beyond standard maxt/mint/pcpn
# ACIS element reference: https://www.rcc-acis.org/docs_webservices.html
EXTRA_ELEMS = [
    {"name": "avgt", "interval": "dly"},       # avg temp
    {"name": "wspd", "interval": "dly"},       # avg wind speed
    {"name": "wdir", "interval": "dly"},       # avg wind direction
    {"name": "rh",   "interval": "dly"},       # avg relative humidity
]


def collect_station(station_code, info, start_date="2024-01-01", end_date=None):
    """Fetch ACIS data with extra elements for one station."""
    if end_date is None:
        end_date = datetime.datetime.now().strftime("%Y-%m-%d")

    # Core elements plus extra
    elems = [
        {"name": "maxt", "interval": "dly"},
        {"name": "mint", "interval": "dly"},
        {"name": "pcpn", "interval": "dly"},
    ] + EXTRA_ELEMS

    payload = {
        "sid": info["sid"],
        "sdate": start_date,
        "edate": end_date,
        "elems": elems,
        "output": "json",
    }

    url = "https://data.rcc-acis.org/StnData"

    for attempt in range(3):
        try:
            r = requests.post(url, json=payload, timeout=30)
            if r.status_code == 200:
                break
            print(f"  Attempt {attempt+1}: HTTP {r.status_code}", file=sys.stderr)
            time.sleep(2 ** attempt)
        except Exception as e:
            print(f"  Attempt {attempt+1}: {e}", file=sys.stderr)
            time.sleep(2 ** attempt)
    else:
        print(f"  {station_code}: Failed after 3 attempts")
        return []

    data = r.json()
    meta = data.get("meta", {})
    print(f"  {station_code} ({info['name']}): {meta.get('name','?')}")

    # Map ACIS data positions to field names
    # Positions: 0=date, 1=maxt, 2=mint, 3=pcpn, 4=avgt, 5=wspd, 6=wdir, 7=rh
    field_names = ["station", "date", "maxt", "mint", "pcpn", "avgt", "wspd", "wdir", "rh"]
    rows = []
    for entry in data.get("data", []):
        if len(entry) >= 8:
            row = {"station": station_code, "date": entry[0]}
            for i, name in enumerate(["maxt", "mint", "pcpn", "avgt", "wspd", "wdir", "rh"], 1):
                val = entry[i] if i < len(entry) and entry[i] not in ("M", "T", "S") else ""
                row[name] = val
            rows.append(row)

    return rows, field_names


def main():
    print("=" * 60)
    print("EXTERNAL WEATHER VARIABLES COLLECTOR (ACIS)")
    print(f"Target: {len(FAILING_STATIONS)} failing cities")
    print("=" * 60)

    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    total_rows = 0

    for station_code, info in FAILING_STATIONS.items():
        print(f"\n--- {station_code} ({info['city']}) ---")
        rows, field_names = collect_station(station_code, info)

        if rows:
            output_path = OUTPUT_DIR / f"acis_extra_{station_code}_daily.csv"
            with open(output_path, "w", newline="", encoding="utf-8") as f:
                w = csv.DictWriter(f, fieldnames=field_names)
                w.writeheader()
                w.writerows(rows)
            print(f"    Wrote {len(rows)} rows → {output_path.name}")
            total_rows += len(rows)
            time.sleep(DELAY)
        else:
            print(f"    No data returned")

    print(f"\nTotal: {total_rows} rows across {len(FAILING_STATIONS)} stations")

    # Summary of variables available
    print("\n=== Variable Summary ===")
    print("  maxt — Max temp (F)")
    print("  mint — Min temp (F)")
    print("  pcpn — Precipitation (inches)")
    print("  avgt — Avg temp (F)")
    print("  wspd — Avg wind speed (knots)")
    print("  wdir — Avg wind direction (degrees)")
    print("  rh   — Avg relative humidity (%)")
    print("\nNext: Integrate these into failing_cities_expanded_features.py")


if __name__ == "__main__":
    main()
