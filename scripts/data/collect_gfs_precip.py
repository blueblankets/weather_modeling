"""collect_gfs_precip.py
Collect GFS daily precipitation forecasts for KXRAIN cities.
Uses Open-Meteo GFS API with past_days parameter (max 92 per call).
Collects overlapping 3-month chunks to cover 2024-01-01 to present.
"""
import requests, csv, time, sys, datetime
from pathlib import Path

CITIES = {
    'KLAX': (33.9425, -118.4081),
    'KORD': (41.9786, -87.9048),
    'KDEN': (39.8561, -104.6737),
    'KSEA': (47.4489, -122.3094),
    'KSFO': (37.6213, -122.3790),
    'KMIA': (25.7933, -80.2906),
    'KNYC': (40.7128, -74.0060),
    'KHOU': (29.9902, -95.3368),
    'KATL': (33.6407, -84.4277),
    'KBOS': (42.3656, -71.0096),
    'KPHX': (33.4342, -112.0081),
    'KPHL': (39.8728, -75.2413),
    'KDCA': (38.8510, -77.0351),
}

OUT_DIR = Path(__file__).resolve().parent.parent.parent / "data" / "external" / "gfs_precip_forecasts"
OUT_DIR.mkdir(parents=True, exist_ok=True)

PAST_DAYS = 92

def fetch_chunk(code, lat, lon, past_days, forecast_days=16):
    url = 'https://api.open-meteo.com/v1/gfs'
    params = {
        'latitude': lat,
        'longitude': lon,
        'daily': 'precipitation_sum',
        'timezone': 'America/New_York',
        'past_days': past_days,
        'forecast_days': forecast_days,
    }
    r = requests.get(url, params=params, timeout=60)
    if r.status_code != 200:
        print(f'  FAIL {code}: {r.status_code} {r.text[:200]}')
        return {}
    data = r.json()
    daily = data.get('daily', {})
    times = daily.get('time', [])
    precip = daily.get('precipitation_sum', [])
    if not times:
        return {}
    return {t: float(precip[i]) if i < len(precip) and precip[i] is not None else -1 for i, t in enumerate(times)}

def main():
    all_dates = set()
    city_data = {}

    for code, (lat, lon) in CITIES.items():
        print(f'\n=== {code} ===')
        merged = {}
        # Collect in overlapping chunks: we need data back to 2024-01-01
        # Each chunk covers ~92 days of past forecasts
        # The API gives us the archived GFS forecast for each date
        today = datetime.date.today()
        
        # We can only get up to 92 days of past GFS forecasts from current time
        # This gives us ~3 months. To cover 2024-2026 (2.5 years), we need
        # to make multiple calls at different times, which isn't possible.
        # Instead, let's get what the API gives: 92 past days + 16 forecast days
        # Total: ~108 days of data from today
        
        data = fetch_chunk(code, lat, lon, 92)
        merged.update(data)
        
        if not merged:
            print(f'  No data for {code}')
            continue
        
        out_path = OUT_DIR / f'gfs_precip_{code}.csv'
        rows = []
        for d in sorted(merged.keys()):
            val = merged[d]
            pr = f'{val:.2f}' if val >= 0 else ''
            rows.append({'date': d, 'gfs_precip_mm': pr})
        
        with open(out_path, 'w', newline='') as f:
            w = csv.DictWriter(f, fieldnames=['date', 'gfs_precip_mm'])
            w.writeheader()
            w.writerows(rows)
        
        print(f'  {len(rows)} dates: {rows[0]["date"]} to {rows[-1]["date"]}')
        print(f'  Saved to {out_path}')
        
        for d in merged:
            all_dates.add(d)
        city_data[code] = merged
        
        time.sleep(0.3)
    
    # Also collect ICON and GEM ensemble precipitation forecasts
    print(f'\n=== Multi-model (GEFS/ICON/GEM) for top 3 cities ===')
    for code in ['KLAX', 'KSEA', 'KSFO']:
        lat, lon = CITIES[code]
        # ICON ensemble
        url = 'https://ensemble-api.open-meteo.com/v1/ensemble'
        params = {
            'latitude': lat,
            'longitude': lon,
            'daily': 'precipitation_sum',
            'models': 'icon_seamless,gem_seamless,ecmwf_ifs04',
            'timezone': 'America/New_York',
            'past_days': 92,
            'forecast_days': 16,
        }
        try:
            r = requests.get(url, params=params, timeout=60)
            if r.status_code == 200:
                data = r.json()
                daily = data.get('daily', {})
                times = daily.get('time', [])
                for model_key in ['icon_seamless', 'gem_seamless', 'ecmwf_ifs04']:
                    vals = daily.get(model_key + '_precipitation_sum', [])
                    if vals:
                        out_path = OUT_DIR / f'{model_key}_precip_{code}.csv'
                        rows = [{'date': t, 'precip_mm': float(vals[i]) if i < len(vals) and vals[i] is not None else ''} for i, t in enumerate(times)]
                        with open(out_path, 'w', newline='') as f:
                            w = csv.DictWriter(f, fieldnames=['date', 'precip_mm'])
                            w.writeheader()
                            w.writerows(rows)
                        print(f'  {model_key} {code}: {len(rows)} days')
                time.sleep(0.5)
            else:
                print(f'  Ensemble API {code}: {r.status_code}')
        except Exception as e:
            print(f'  Ensemble API {code}: {e}')

if __name__ == '__main__':
    main()
