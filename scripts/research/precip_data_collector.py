"""
precip_data_collector.py
=========================
Collects Open-Meteo precipitation forecast data and Kalshi rain market prices
for all available rain market cities. Validates data availability and station mapping.

Usage:
  python scripts/research/precip_data_collector.py
"""

import sys
import json
from datetime import datetime, timezone
from pathlib import Path

try:
    import requests
except ImportError:
    print("ERROR: 'requests' required. pip install requests")
    sys.exit(1)

# Station mapping: Kalshi CLIXYZ -> actual coordinates for Open-Meteo
# CLI stations from NCEI Climate Reference Network
STATION_MAP = {
    "KXRAINNYC":  {"name": "NYC", "station": "Central Park", "lat": 40.78, "lon": -73.97, "type": "daily"},
    "KXRAINNYCM": {"name": "NYC Monthly", "station": "Central Park", "lat": 40.78, "lon": -73.97, "type": "monthly"},
    "KXRAINLAXM": {"name": "LA Monthly", "station": "CLILAX", "lat": 33.94, "lon": -118.41, "type": "monthly"},
    "KXRAINCHIM": {"name": "Chicago Monthly", "station": "CLIMDW", "lat": 41.88, "lon": -87.63, "type": "monthly"},
    "KXRAINSEAM": {"name": "Seattle Monthly", "station": "CLISEA", "lat": 47.61, "lon": -122.33, "type": "monthly"},
    "KXRAINDENM": {"name": "Denver Monthly", "station": "CLIDEN", "lat": 39.74, "lon": -104.99, "type": "monthly"},
    "KXRAINDALM": {"name": "Dallas Monthly", "station": "CLIDFW", "lat": 32.90, "lon": -97.04, "type": "monthly"},
    "KXRAINHOUM": {"name": "Houston Monthly", "station": "CLIHOU", "lat": 29.76, "lon": -95.37, "type": "monthly"},
    "KXRAINMIAM": {"name": "Miami Monthly", "station": "CLIMIA", "lat": 25.79, "lon": -80.29, "type": "monthly"},
    "KXRAINSFOM": {"name": "SF Monthly", "station": "CLISFO", "lat": 37.62, "lon": -122.38, "type": "monthly"},
    "KXRAINSTPM": {"name": "St Pete Monthly", "station": "CLISPG", "lat": 27.77, "lon": -82.63, "type": "monthly"},
    "KXRAINAUSM": {"name": "Austin Monthly", "station": "CLIAUS", "lat": 30.19, "lon": -97.67, "type": "monthly"},
}

API_BASE = "https://api.elections.kalshi.com/trade-api/v2"
OM_ARCHIVE = "https://archive-api.open-meteo.com/v1/archive"
OM_FORECAST = "https://api.open-meteo.com/v1/forecast"

def fetch_kalshi_market(ticker):
    """Fetch market details from Kalshi API."""
    r = requests.get(f"{API_BASE}/markets/{ticker}", timeout=15)
    if r.status_code == 200:
        return r.json().get("market", {})
    return None

def fetch_kalshi_series(series_ticker):
    """Fetch all markets for a series."""
    r = requests.get(f"{API_BASE}/markets", params={
        "series_ticker": series_ticker, "limit": 20, "status": "open"
    }, timeout=15)
    if r.status_code == 200:
        return r.json().get("markets", [])
    return []

def fetch_openmeteo_forecast(lat, lon):
    """Fetch 7-day precipitation forecast from Open-Meteo."""
    r = requests.get(OM_FORECAST, params={
        "latitude": lat, "longitude": lon,
        "daily": "precipitation_sum,precipitation_probability_max,precipitation_probability_min",
        "precipitation_unit": "inch",
        "timezone": "America/New_York",
        "forecast_days": 7
    }, timeout=15)
    if r.status_code == 200:
        return r.json().get("daily", {})
    return {}

def fetch_openmeteo_archive(lat, lon, start_date, end_date):
    """Fetch historical daily precipitation from Open-Meteo Archive."""
    r = requests.get(OM_ARCHIVE, params={
        "latitude": lat, "longitude": lon,
        "start_date": start_date, "end_date": end_date,
        "daily": "precipitation_sum,rain_sum,snowfall_sum",
        "timezone": "America/New_York"
    }, timeout=15)
    if r.status_code == 200:
        return r.json().get("daily", {})
    return {}

def main():
    results = []
    print("=" * 80)
    print(f"Precipitation Market Data Collection — {datetime.now(timezone.utc).isoformat()}")
    print("=" * 80)

    # 1. Collect Kalshi market data for each series
    print("\n--- Kalshi Rain Market Data ---")
    for series_ticker, info in sorted(STATION_MAP.items()):
        markets = fetch_kalshi_series(series_ticker)
        if not markets:
            print(f"{series_ticker} ({info['name']}): No open markets")
            continue

        # Sort by volume descending, take top 3
        markets_sorted = sorted(markets, key=lambda m: float(m.get("volume_fp", 0) or 0), reverse=True)
        top_markets = markets_sorted[:3]

        row = {
            "series": series_ticker,
            "name": info["name"],
            "station": info["station"],
            "n_markets": len(markets),
            "top_markets": []
        }

        for m in top_markets:
            market_info = {
                "ticker": m.get("ticker"),
                "title": m.get("title"),
                "last_price": m.get("last_price_dollars"),
                "yes_bid": m.get("yes_bid_dollars"),
                "yes_ask": m.get("yes_ask_dollars"),
                "volume": m.get("volume_fp"),
                "open_interest": m.get("open_interest_fp"),
                "rules": m.get("rules_primary", "")[:200],
                "close_time": m.get("close_time"),
            }
            row["top_markets"].append(market_info)

            print(f"\n  {series_ticker} — {info['name']} ({info['station']})")
            print(f"    {m.get('ticker')}: last={m.get('last_price_dollars')} "
                  f"bid/ask={m.get('yes_bid_dollars')}/{m.get('yes_ask_dollars')} "
                  f"vol={m.get('volume_fp')} oi={m.get('open_interest_fp')}")

        # 2. Fetch Open-Meteo forecast for this city
        forecast = fetch_openmeteo_forecast(info["lat"], info["lon"])
        if forecast and "time" in forecast:
            print(f"\n  Open-Meteo Forecast for {info['name']}:")
            row["forecast"] = []
            for i in range(min(7, len(forecast.get("time", [])))):
                date = forecast["time"][i]
                precip = forecast.get("precipitation_sum", [None])[i]
                prob_max = forecast.get("precipitation_probability_max", [None])[i]
                row["forecast"].append({"date": date, "precip_sum": precip, "prob_max": prob_max})
                print(f"    {date}: {precip}in P_max={prob_max}%")

        results.append(row)

    # 3. Archive check for 2025-2026 historical data
    print("\n\n--- Historical Data Availability Check ---")
    city_checked = set()
    for series_ticker, info in sorted(STATION_MAP.items()):
        if info["name"] in city_checked:
            continue
        city_checked.add(info["name"])
        archive = fetch_openmeteo_archive(info["lat"], info["lon"], "2025-01-01", "2025-01-10")
        if archive and "time" in archive:
            precip_vals = [v for v in archive.get("precipitation_sum", []) if v is not None]
            print(f"  {info['name']} ({info['station']}): {len(precip_vals)}/10 days have precip data")

    # Summary
    print("\n\n--- Summary ---")
    total_markets = sum(r["n_markets"] for r in results)
    cities_with_data = sum(1 for r in results if r["n_markets"] > 0)
    print(f"Cities with active markets: {cities_with_data}/{len(STATION_MAP)}")
    print(f"Total open markets found: {total_markets}")
    print(f"Stations checked: {len( [s for s in STATION_MAP if STATION_MAP[s]['type']=='monthly'] )} unique monthly stations")

    # Save output
    out_dir = Path(__file__).resolve().parent.parent.parent / "data" / "precipitation"
    out_dir.mkdir(parents=True, exist_ok=True)
    out_path = out_dir / f"precip_market_survey_{datetime.now().strftime('%Y%m%d_%H%M%S')}.json"
    with open(out_path, "w") as f:
        json.dump({"collected_at": datetime.now(timezone.utc).isoformat(), "scan": results}, f, indent=2)
    print(f"\nSaved to: {out_path}")

if __name__ == "__main__":
    main()
