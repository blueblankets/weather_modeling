"""
collect_open_meteo.py — Collect multi-model forecasts for all ACIS stations.
Uses only free models: GFS, ICON, GEM (ECMWF requires paid plan).
"""
import requests, csv, time, sys
from pathlib import Path
from datetime import datetime

OUTPUT = Path(__file__).parent.parent.parent / "data" / "external"
OUTPUT.mkdir(parents=True, exist_ok=True)
DELAY = 0.5
BASE = "https://historical-forecast-api.open-meteo.com/v1/forecast"

CITIES = {
    "KLAX": (33.9425, -118.4081, "Los Angeles"),
    "KNYC": (40.7789, -73.9692, "New York City"),
    "KORD": (41.9786, -87.9048, "Chicago"),
    "KSFO": (37.6213, -122.3790, "San Francisco"),
    "KPHX": (33.4484, -112.0740, "Phoenix"),
    "KDCA": (38.8521, -77.0377, "Washington DC"),
    "KATL": (33.6407, -84.4277, "Atlanta"),
    "KDEN": (39.7392, -104.9903, "Denver"),
    "KHOU": (29.7604, -95.3698, "Houston"),
    "KMIA": (25.7617, -80.1918, "Miami"),
    "KSEA": (47.6062, -122.3321, "Seattle"),
    "KBOS": (42.3601, -71.0589, "Boston"),
    "KPHL": (39.9526, -75.1652, "Philadelphia"),
}

FIELDS = ["station", "date", "model_mean", "model_spread", "n_models",
          "temp_gfs_seamless", "temp_icon_global", "temp_gem_global"]

end_date = datetime.now().strftime("%Y-%m-%d")
start_date = "2025-01-01"

for code, (lat, lon, name) in CITIES.items():
    print(f"{code} ({name}): {start_date} to {end_date}", flush=True)
    
    params = {
        "latitude": lat, "longitude": lon,
        "start_date": start_date, "end_date": end_date,
        "daily": "temperature_2m_max",
        "models": "gfs_seamless,icon_global,gem_global",
    }
    
    r = requests.get(BASE, params=params, timeout=30)
    time.sleep(DELAY)
    
    if r.status_code != 200:
        print(f"  FAILED: {r.status_code}", flush=True)
        continue
    
    data = r.json()
    daily = data.get("daily", {})
    dates = daily.get("time", [])
    
    if not dates:
        print(f"  No data", flush=True)
        continue
    
    models = ["gfs_seamless", "icon_global", "gem_global"]
    rows = []
    for i, d in enumerate(dates):
        temps = []
        temp_vals = {}
        for m in models:
            key = f"temperature_2m_max_{m}"
            vals = daily.get(key, [])
            v = vals[i] if i < len(vals) else None
            if v is not None:
                temps.append(v)
                temp_vals[m] = v
            else:
                temp_vals[m] = None
        
        if len(temps) >= 2:
            mean = sum(temps) / len(temps)
            spread = max(temps) - min(temps)
        elif len(temps) == 1:
            mean = temps[0]
            spread = 0
        else:
            mean, spread = None, None
        
        rows.append({
            "station": code, "date": d,
            "model_mean": f"{mean:.2f}" if mean is not None else "",
            "model_spread": f"{spread:.2f}" if spread is not None else "",
            "n_models": len(temps),
            "temp_gfs_seamless": f"{temp_vals.get('gfs_seamless'):.1f}" if temp_vals.get('gfs_seamless') is not None else "",
            "temp_icon_global": f"{temp_vals.get('icon_global'):.1f}" if temp_vals.get('icon_global') is not None else "",
            "temp_gem_global": f"{temp_vals.get('gem_global'):.1f}" if temp_vals.get('gem_global') is not None else "",
        })
    
    csv_path = OUTPUT / f"openmeteo_{code}_models.csv"
    with open(csv_path, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=FIELDS)
        w.writeheader()
        w.writerows(rows)
    print(f"  {len(rows)} rows -> {csv_path}", flush=True)

print("\nDone", flush=True)
