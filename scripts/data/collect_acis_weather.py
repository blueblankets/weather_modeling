"""
collect_acis_weather.py
=======================
Collect ACIS daily weather data for all target cities/stations.

ACIS API: https://data.rcc-acis.org/StnData
Free, no auth needed.

Output: One CSV per station in data/external/
"""
import requests, csv, json, time, sys
from pathlib import Path

OUTPUT_DIR = Path(__file__).parent.parent.parent / "data" / "external"
DELAY = 0.1

# Station to ACIS station ID mapping
STATIONS = {
    "KLAX": {"sid": "KLAX icao", "city": "los_angeles", "name": "LAX Airport"},
    "KNYC": {"sid": "KNYC icao", "city": "new_york", "name": "Central Park NYC"},
    "KORD": {"sid": "KORD icao", "city": "chicago", "name": "O'Hare Airport"},
    "KSFO": {"sid": "KSFO icao", "city": "san_francisco", "name": "SFO Airport"},
    "KPHX": {"sid": "KPHX icao", "city": "phoenix", "name": "Phoenix Airport"},
    "KDCA": {"sid": "KDCA icao", "city": "washington_dc", "name": "Reagan National"},
    "KATL": {"sid": "KATL icao", "city": "atlanta", "name": "Atlanta Airport"},
    "KDEN": {"sid": "KDEN icao", "city": "denver", "name": "Denver Airport"},
    "KHOU": {"sid": "KHOU icao", "city": "houston", "name": "Houston Airport"},
    "KMIA": {"sid": "KMIA icao", "city": "miami", "name": "Miami Airport"},
    "KSEA": {"sid": "KSEA icao", "city": "seattle", "name": "Seattle Airport"},
    "KBOS": {"sid": "KBOS icao", "city": "boston", "name": "Boston Airport"},
    "KPHL": {"sid": "KPHL icao", "city": "philadelphia", "name": "Philly Airport"},
    # Non-core KXHIGH cities
    "KAUS": {"sid": "KAUS icao", "city": "austin", "name": "Austin-Bergstrom Intl"},
    "KDFW": {"sid": "KDFW icao", "city": "dallas", "name": "DFW Airport"},
    "KLAS": {"sid": "KLAS icao", "city": "las_vegas", "name": "Harry Reid Intl (McCarran)"},
    "KMSP": {"sid": "KMSP icao", "city": "minneapolis", "name": "Minneapolis-St Paul"},
    "KMSY": {"sid": "KMSY icao", "city": "new_orleans", "name": "Louis Armstrong Intl"},
    "KOKC": {"sid": "KOKC icao", "city": "oklahoma_city", "name": "Will Rogers World"},
    "KSAT": {"sid": "KSAT icao", "city": "san_antonio", "name": "San Antonio Intl"},
    "KMDW": {"sid": "KMDW icao", "city": "chicago_midway", "name": "Chicago Midway"},
}


def collect_station(station_code, info, start_date="2024-01-01", end_date=None):
    """Collect ACIS daily data for one station."""
    import datetime
    if end_date is None:
        end_date = datetime.datetime.now().strftime("%Y-%m-%d")
    
    # Request daily max temp, min temp, precipitation
    payload = {
        "sid": info["sid"],
        "sdate": start_date,
        "edate": end_date,
        "elems": [
            {"name": "maxt", "interval": "dly"},
            {"name": "mint", "interval": "dly"},
            {"name": "pcpn", "interval": "dly"},
        ],
        "output": "json",
    }
    
    url = "https://data.rcc-acis.org/StnData"
    
    for attempt in range(3):
        try:
            r = requests.post(url, json=payload, timeout=30)
            if r.status_code == 200:
                break
            time.sleep(2 ** attempt)
        except Exception:
            time.sleep(2 ** attempt)
    else:
        print(f"  {station_code}: Failed to get data after 3 attempts")
        return []
    
    data = r.json()
    meta = data.get("meta", {})
    print(f"  {station_code} ({info['name']}): {meta.get('name','?')} / {meta.get('sid','?')}")
    print(f"    Elevation: {meta.get('elevation','?')}  State: {meta.get('state','?')}")
    
    rows = []
    for entry in data.get("data", []):
        if len(entry) >= 4:
            date_str = entry[0]
            maxt = entry[1] if entry[1] != "M" else ""
            mint = entry[2] if entry[2] != "M" else ""
            pcpn = entry[3] if entry[3] not in ("M", "T", "S") else ("0.0" if entry[3] == "T" else "")
            rows.append({
                "station": station_code,
                "date": date_str,
                "maxt": maxt,
                "mint": mint,
                "pcpn": pcpn,
            })
    
    return rows


def main():
    print("=" * 60)
    print("ACIS WEATHER DATA COLLECTOR")
    print("=" * 60)
    
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    
    total_rows = 0
    
    for station_code, info in STATIONS.items():
        print(f"\n--- {station_code} ({info['city']}) ---")
        rows = collect_station(station_code, info)
        
        if rows:
            output_path = OUTPUT_DIR / f"acis_{station_code}_daily.csv"
            fields = ["station", "date", "maxt", "mint", "pcpn"]
            with open(output_path, "w", newline="", encoding="utf-8") as f:
                w = csv.DictWriter(f, fieldnames=fields)
                w.writeheader()
                w.writerows(rows)
            print(f"    Wrote {len(rows)} rows to {output_path}")
            total_rows += len(rows)
            time.sleep(DELAY)
        else:
            print(f"    No data")
    
    print(f"\nTotal: {total_rows} rows across {len(STATIONS)} stations")


if __name__ == "__main__":
    main()
