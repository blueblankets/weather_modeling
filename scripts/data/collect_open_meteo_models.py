"""
collect_open_meteo_models.py
============================
Collect multi-model forecast data from Open-Meteo for all target cities.

Provides model_spread_24h (how much different models disagree on the daily high)
and model_mean_24h (average forecast across models).

Open-Meteo Historical Forecast API: https://open-meteo.com/
Free for non-commercial use.

Output: One CSV per city in data/external/
"""
import requests, csv, time, json
from pathlib import Path
import datetime

OUTPUT_DIR = Path(__file__).parent.parent.parent / "data" / "external"
DELAY = 1.0  # Open-Meteo likes rate limiting

# City coordinates for model data
CITIES = {
    "KLAX": {"lat": 33.9425, "lon": -118.4081, "name": "Los Angeles"},
    "KNYC": {"lat": 40.7789, "lon": -73.9692, "name": "New York City"},
    "KORD": {"lat": 41.9786, "lon": -87.9048, "name": "Chicago"},
    "KSFO": {"lat": 37.6213, "lon": -122.3790, "name": "San Francisco"},
    "KPHX": {"lat": 33.4484, "lon": -112.0740, "name": "Phoenix"},
    "KDCA": {"lat": 38.8521, "lon": -77.0377, "name": "Washington DC"},
}


def collect_models(station_code, info, start_date, end_date):
    """Collect multi-model temperature forecasts."""
    lat = info["lat"]
    lon = info["lon"]
    
    BASE = "https://historical-forecast-api.open-meteo.com/v1/forecast"
    
    # Models available in Open-Meteo Historical Forecast API
    # best_match = GFS (default), but we want individual models
    models = ["gfs_seamless", "ecmwf_ifs04", "icon_global", "gem_global"]
    
    params = {
        "latitude": lat,
        "longitude": lon,
        "start_date": start_date,
        "end_date": end_date,
        "daily": "temperature_2m_max",
        "models": ",".join(models),
    }
    
    for attempt in range(3):
        try:
            r = requests.get(BASE, params=params, timeout=30)
            if r.status_code == 200:
                break
            time.sleep(3)
        except Exception:
            time.sleep(3)
    else:
        print(f"  {station_code}: Failed after 3 attempts")
        return []
    
    data = r.json()
    daily = data.get("daily", {})
    
    dates = daily.get("time", [])
    model_data = {}
    for model in models:
        key = f"temperature_2m_max_{model}"
        if key in daily:
            model_data[model] = daily[key]
    
    if not dates:
        return []
    
    rows = []
    for i, date_str in enumerate(dates):
        temps = []
        for model in models:
            if model in model_data and i < len(model_data[model]):
                v = model_data[model][i]
                if v is not None:
                    temps.append(v)
        
        if len(temps) >= 2:
            mean_temp = sum(temps) / len(temps)
            spread = max(temps) - min(temps)
        elif len(temps) == 1:
            mean_temp = temps[0]
            spread = 0
        else:
            mean_temp = None
            spread = None
        
        rows.append({
            "station": station_code,
            "date": date_str,
            "model_mean": f"{mean_temp:.2f}" if mean_temp is not None else "",
            "model_spread": f"{spread:.2f}" if spread is not None else "",
            "n_models": len(temps),
            **{f"temp_{m}": f"{model_data[m][i]:.1f}" if m in model_data and i < len(model_data[m]) and model_data[m][i] is not None else "" 
               for m in models},
        })
        
        time.sleep(DELAY)
    
    return rows


def main():
    print("=" * 60)
    print("OPEN-METEO MULTI-MODEL FORECAST COLLECTOR")
    print("=" * 60)
    
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    
    end_date = datetime.datetime.now().strftime("%Y-%m-%d")
    start_date = "2024-01-01"
    
    fields = ["station", "date", "model_mean", "model_spread", "n_models",
              "temp_gfs_seamless", "temp_ecmwf_ifs04", "temp_icon_global", "temp_gem_global"]
    
    total_rows = 0
    
    for station_code, info in CITIES.items():
        print(f"\n--- {station_code} ({info['name']}) ---")
        rows = collect_models(station_code, info, start_date, end_date)
        
        if rows:
            output_path = OUTPUT_DIR / f"openmeteo_{station_code}_models.csv"
            with open(output_path, "w", newline="", encoding="utf-8") as f:
                w = csv.DictWriter(f, fieldnames=fields)
                w.writeheader()
                w.writerows(rows)
            print(f"  Wrote {len(rows)} rows to {output_path}")
            total_rows += len(rows)
    
    print(f"\nTotal: {total_rows} rows across {len(CITIES)} cities")


if __name__ == "__main__":
    main()
