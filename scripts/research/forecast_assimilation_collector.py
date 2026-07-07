"""
forecast_assimilation_collector.py
===================================
Collect intraday forecast snapshots from Open-Meteo and market prices from Kalshi
to study how forecast model updates propagate into Kalshi weather market pricing.

Design:
  - Polls Open-Meteo Forecast API at the best-match endpoint every N minutes
  - Records the current GFS-based temperature forecast for each target city
  - Polls Kalshi API for live bid/ask prices on target brackets
  - Stores everything as timestamped CSV rows
  - Detects model update events by comparing current GFS temp to prior value
  - Designed to run as a cron job (no interactive IO)

Usage:
  .venv/Scripts/python.exe scripts/research/forecast_assimilation_collector.py [--poll-interval 60] [--cities KLAX,KNYC,KATL]

Dependencies:
  requests, csv, json, time, datetime, pathlib

Output:
  reports/research/forecast_assimilation_timing/data/collector_YYYYMMDD.csv
  (one file per day, appended to within each run)
"""

import sys
import csv
import json
import os
import time
import hashlib
from pathlib import Path
from datetime import datetime, timezone, timedelta

import requests

# ── Configuration ──────────────────────────────────────────────────────────────

# Target gate-passing cities only (where ensemble beats market)
TARGET_CITIES = {
    "KLAX": {"lat": 33.9425, "lon": -118.4081, "name": "Los Angeles"},
    "KNYC": {"lat": 40.7789, "lon": -73.9692, "name": "New York City"},
    "KATL": {"lat": 33.6407, "lon": -84.4277, "name": "Atlanta"},
    "KMIA": {"lat": 25.7932, "lon": -80.2906, "name": "Miami"},
    "KBOS": {"lat": 42.3656, "lon": -71.0096, "name": "Boston"},
    "KHOU": {"lat": 29.6453, "lon": -95.2789, "name": "Houston"},
    "KDCA": {"lat": 38.8521, "lon": -77.0377, "name": "Washington DC"},
}

# Kalshi series ticker prefixes (for building bracket tickers)
TICKER_PREFIX = {
    "KLAX": "KXHIGHLAX",
    "KNYC": "KXHIGHNY",
    "KATL": "KXHIGHTATL",
    "KMIA": "KXHIGHMIA",
    "KBOS": "KXHIGHTBOS",
    "KHOU": "KXHIGHTKHOU",
    "KDCA": "KXHIGHTDC",
}

# Output directory — one file per day in the timing report folder
OUTPUT_DIR = (
    Path(__file__).resolve().parent.parent.parent
    / "reports" / "research" / "forecast_assimilation_timing" / "data"
)
OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

# Open-Meteo endpoints
FORECAST_URL = "https://api.open-meteo.com/v1/forecast"
METADATA_API_URL = "https://open-meteo.com/en/docs/model-updates/api"

# Kalshi API (market data — no auth needed for public quotes)
KALSHI_MARKET_URL = "https://api.elections.kalshi.com/trade-api/v2/market"

# ── Helpers ─────────────────────────────────────────────────────────────────────


def fetch_openmeteo_forecast(station: str, lat: float, lon: float) -> dict | None:
    """
    Fetch the current GFS best-match temperature forecast from Open-Meteo.
    Returns a dict with 'station', 'ts_utc', 'temp_gfs_today', 'temp_gfs_t1', 'temp_gfs_t2'.
    temp_gfs_today = high for today's date (the first full day in the forecast)
    temp_gfs_t1 = high for +1 day out
    temp_gfs_t2 = high for +2 days out
    """
    try:
        # Use the best_match endpoint — returns the freshest available GFS-based forecast
        params = {
            "latitude": lat,
            "longitude": lon,
            "daily": "temperature_2m_max",
            "timezone": "UTC",
            "temperature_unit": "fahrenheit",
            "forecast_days": 4,  # today + 3 future days
        }
        r = requests.get(FORECAST_URL, params=params, timeout=30)
        if r.status_code != 200:
            return None

        data = r.json()
        daily = data.get("daily", {})
        dates = daily.get("time", [])
        temps = daily.get("temperature_2m_max", [])

        if not dates or not temps:
            return None

        # Map dates to named fields: today = index 0, t1 = index 1, t2 = index 2
        forecast_dates = {}
        for i in range(min(len(dates), 4)):
            label = "today" if i == 0 else f"t{i}"
            forecast_dates[label] = {
                "date": dates[i],
                "temp_f": temps[i] if i < len(temps) else None,
            }

        return {
            "station": station,
            "ts_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "temp_today": forecast_dates.get("today", {}).get("temp_f"),
            "temp_t1": forecast_dates.get("t1", {}).get("temp_f"),
            "temp_t2": forecast_dates.get("t2", {}).get("temp_f"),
            "temp_t3": forecast_dates.get("t3", {}).get("temp_f"),
        }
    except Exception as e:
        print(f"  [{station}] Open-Meteo error: {e}", file=sys.stderr)
        return None


def fetch_kalshi_prices(station: str, n_days_out: int = 3) -> list[dict]:
    """
    Fetch current Kalshi market prices for the target station's future-day events.
    Returns a list of bracket price snapshots.

    We query the Kalshi API by constructing the series ticker and getting event tickers.
    For simplicity, we hit the /market endpoint for known bracket tickers.

    n_days_out controls how many future event-days to check (t+1, t+2, t+3).
    """
    prefix = TICKER_PREFIX.get(station)
    if not prefix:
        return []

    results = []
    today = datetime.now(timezone.utc)

    for day_offset in range(1, n_days_out + 1):
        event_date = (today + timedelta(days=day_offset)).strftime("%Y%m%d")
        # The event ticker follows the pattern: KXHIGHLAX-26JUL09 (2-digit year + 3-letter month + 2-digit day)
        # Build from actual date
        event_dt = today + timedelta(days=day_offset)
        year_short = event_dt.strftime("%y").upper()
        month_short = event_dt.strftime("%b").upper()
        day_str = event_dt.strftime("%d")
        event_ticker = f"{prefix}-{year_short}{month_short}{day_str}"

        # We can't enumerate all brackets without the Kalshi API's event listing.
        # Instead, try a representative bracket near the ensemble's predicted temp.
        # For the collector, just get the event info to check availability.
        try:
            url = f"{KALSHI_MARKET_URL}/{event_ticker}"
            r = requests.get(url, timeout=15)
            if r.status_code == 200:
                results.append({
                    "station": station,
                    "ts_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
                    "event_ticker": event_ticker,
                    "event_date": event_date,
                    "available": True,
                    "status_code": r.status_code,
                })
            else:
                results.append({
                    "station": station,
                    "ts_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
                    "event_ticker": event_ticker,
                    "event_date": event_date,
                    "available": False,
                    "status_code": r.status_code,
                })
        except Exception as e:
            print(f"  [{station}] Kalshi error ({event_ticker}): {e}", file=sys.stderr)

    return results


def check_openmeteo_model_metadata() -> dict | None:
    """
    Query Open-Meteo's metadata endpoint for GFS model update time.
    Returns info about the latest run if available.
    """
    try:
        # The metadata API returns per-model timestamps
        # GFS_0.25 is the model name used by Open-Meteo
        url = f"{METADATA_API_URL}?model=gfs_seamless&type=forecast"
        r = requests.get(url, timeout=15)
        if r.status_code == 200:
            return r.json()
        return None
    except Exception as e:
        print(f"  [metadata] Open-Meteo metadata error: {e}", file=sys.stderr)
        return None


def detect_model_update(prev_forecasts: dict, curr_forecast: dict, threshold_f: float = 0.5) -> bool:
    """
    Detect whether a new model run has changed the forecast.
    Returns True if ANY city's today/t1/t2 temp changed by > threshold_f.
    """
    if not prev_forecasts:
        return False

    station = curr_forecast.get("station")
    if not station or station not in prev_forecasts:
        return False

    prev = prev_forecasts[station]
    for key in ["temp_today", "temp_t1", "temp_t2", "temp_t3"]:
        old_val = prev.get(key)
        new_val = curr_forecast.get(key)
        if old_val is not None and new_val is not None:
            if abs(old_val - new_val) >= threshold_f:
                return True
    return False


def write_snapshot_row(forecast: dict, prices: list[dict], metadata: dict | None, model_update: bool, output_file: Path):
    """Append a row to today's CSV collector file."""
    file_exists = output_file.exists()

    with open(output_file, "a", newline="") as f:
        writer = csv.writer(f)

        if not file_exists:
            writer.writerow([
                "ts_utc",
                "station",
                "temp_today",
                "temp_t1",
                "temp_t2",
                "temp_t3",
                "kalshi_events_available",
                "kalshi_event_tickers",
                "model_update_detected",
                "gfs_last_run_ts",
            ])

        # Count available Kalshi events
        available_tickers = [p["event_ticker"] for p in prices if p.get("available")]
        n_available = len(available_tickers)

        gfs_run_ts = None
        if metadata and isinstance(metadata, dict):
            gfs_run_ts = metadata.get("last_run_initialisation_time")

        writer.writerow([
            forecast.get("ts_utc") if forecast else datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            forecast.get("station") if forecast else "N/A",
            forecast.get("temp_today") if forecast else None,
            forecast.get("temp_t1") if forecast else None,
            forecast.get("temp_t2") if forecast else None,
            forecast.get("temp_t3") if forecast else None,
            n_available,
            ";".join(available_tickers[:5]) if available_tickers else "",
            1 if model_update else 0,
            gfs_run_ts,
        ])


def main():
    # Parse CLI args
    poll_interval_min = int(sys.argv[sys.argv.index("--poll-interval") + 1]) if "--poll-interval" in sys.argv else 60
    cities_filter = sys.argv[sys.argv.index("--cities") + 1].split(",") if "--cities" in sys.argv else list(TARGET_CITIES.keys())

    print(f"=== Forecast Assimilation Collector ===", file=sys.stderr)
    print(f"Poll interval: {poll_interval_min} min", file=sys.stderr)
    print(f"Cities: {', '.join(cities_filter)}", file=sys.stderr)
    print(f"Output: {OUTPUT_DIR}", file=sys.stderr)
    print(f"PID: {os.getpid()}", file=sys.stderr)

    today_file = OUTPUT_DIR / f"collector_{datetime.now(timezone.utc).strftime('%Y%m%d')}.csv"
    prev_forecasts: dict[str, dict] = {}

    while True:
        poll_start = datetime.now(timezone.utc)
        print(f"\n--- Poll at {poll_start.strftime('%Y-%m-%dT%H:%M:%SZ')} ---", file=sys.stderr)

        # Check model metadata once per poll
        metadata = check_openmeteo_model_metadata()
        if metadata:
            print(f"  GFS last run: {metadata.get('last_run_initialisation_time')}", file=sys.stderr)

        # Fetch forecasts for all cities
        for station_code in cities_filter:
            info = TARGET_CITIES[station_code]
            forecast = fetch_openmeteo_forecast(station_code, info["lat"], info["lon"])

            if forecast:
                update_detected = detect_model_update(prev_forecasts, forecast)
                if update_detected:
                    print(f"  ⚡ {station_code}: FORECAST CHANGED!", file=sys.stderr)
                    print(f"     prev today={prev_forecasts.get(station_code, {}).get('temp_today')}, "
                          f"new={forecast.get('temp_today')}", file=sys.stderr)

                # Fetch Kalshi prices
                prices = fetch_kalshi_prices(station_code, n_days_out=2)
                n_avail = sum(1 for p in prices if p.get("available"))
                print(f"  {station_code}: temp_today={forecast.get('temp_today')}F, "
                      f"t1={forecast.get('temp_t1')}F, t2={forecast.get('temp_t2')}F, "
                      f"Kalshi events={n_avail}, update={update_detected}", file=sys.stderr)

                # Write to CSV
                write_snapshot_row(forecast, prices, metadata, update_detected, today_file)

                # Store for next comparison
                prev_forecasts[station_code] = forecast
            else:
                print(f"  {station_code}: ❌ forecast fetch failed", file=sys.stderr)

            # Brief delay between cities to avoid rate limiting
            time.sleep(2)

        # Check if we crossed midnight (new CSV file needed for next poll)
        now = datetime.now(timezone.utc)
        new_today_file = OUTPUT_DIR / f"collector_{now.strftime('%Y%m%d')}.csv"
        if new_today_file != today_file:
            today_file = new_today_file
            print(f"  Day rollover: new file = {today_file}", file=sys.stderr)

        # Check for day rollover during sleep (re-check at top of loop)
        # If run as a cron job, don't loop — just do one poll and exit
        if "--once" in sys.argv:
            print("  --once mode: single poll complete.", file=sys.stderr)
            break

        # Wait until next poll interval
        elapsed = (datetime.now(timezone.utc) - poll_start).total_seconds()
        sleep_seconds = max(0, poll_interval_min * 60 - elapsed)
        print(f"  Sleeping {sleep_seconds:.0f}s until next poll...", file=sys.stderr)
        time.sleep(sleep_seconds)


if __name__ == "__main__":
    main()
