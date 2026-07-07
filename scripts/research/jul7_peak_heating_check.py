"""
jul7_peak_heating_check.py
==========================
Automated Jul 7 peak heating check — checks NWS actuals for our 5 open positions
(KATL, KDCA, KSFO, KMIA, KBOS) during peak heating hours (12-18Z / 05:00-11:00 PDT).

This script can be:
  - Run manually when you want a quick check
  - Scheduled via cron/terminal background for automated checks

Usage:
  .venv/Scripts/python.exe scripts/research/jul7_peak_heating_check.py

Output:
  - Console summary of current vs bracket temps for each city
  - Saves a JSON report to reports/peak_heating/
"""

import json
import sys
from pathlib import Path
from datetime import datetime, timezone

import requests

ROOT = Path(__file__).parent.parent.parent
REPORT_DIR = ROOT / "reports" / "peak_heating"
REPORT_DIR.mkdir(parents=True, exist_ok=True)

# Our open Jul 7 positions
POSITIONS = {
    "KATL": {"ticker": "KXHIGHTATL", "bracket": 95.5, "type": "B", "cost": 0.04},
    "KDCA": {"ticker": "KXHIGHTDC",  "bracket": 87.5, "type": "B", "cost": 0.115},
    "KSFO": {"ticker": "KXHIGHTSFO", "bracket": 62.5, "type": "B", "cost": 0.15},
    "KBOS": {"ticker": "KXHIGHTBOS", "bracket": 65.5, "type": "B", "cost": 0.10},
    "KMIA": {"ticker": "KXHIGHMIA",  "bracket": 88.5, "type": "B", "cost": 0.04},
}

# Station IDs for NWS API
# NWS API: https://api.weather.gov/points/{lat},{lon} → forecast grid
STATION_COORDS = {
    "KATL": (33.64, -84.43),
    "KDCA": (38.85, -77.04),
    "KSFO": (37.77, -122.42),
    "KMIA": (25.79, -80.29),
    "KBOS": (42.36, -71.01),
}

def fetch_nws_obs(station):
    """Fetch latest NWS observation for a station ICAO code."""
    url = f"https://api.weather.gov/stations/{station}/observations/latest"
    headers = {
        "User-Agent": "(KalshiWeatherResearch, foodgao500@gmail.com)",
        "Accept": "application/geo+json",
    }
    try:
        r = requests.get(url, headers=headers, timeout=15)
        if r.status_code == 200:
            data = r.json()
            props = data.get("properties", {})
            temp_c = props.get("temperature", {}).get("value")
            timestamp = props.get("timestamp", "")
            if temp_c is not None:
                temp_f = temp_c * 9.0 / 5.0 + 32.0
                return {"temp_f": round(temp_f, 1), "temp_c": round(temp_c, 1), "timestamp": timestamp, "station": station}
            return {"temp_f": None, "temp_c": None, "timestamp": timestamp, "station": station, "note": "No temperature value"}
        else:
            return {"temp_f": None, "station": station, "error": f"HTTP {r.status_code}"}
    except Exception as e:
        return {"temp_f": None, "station": station, "error": str(e)}

def check_positions():
    """Check current actual temps vs our bracket positions."""
    now_utc = datetime.now(timezone.utc)
    utc_hour = now_utc.hour

    print(f"=== Jul 7 Peak Heating Check ===")
    print(f"Time: {now_utc.strftime('%Y-%m-%d %H:%M:%S')} UTC (hour {utc_hour}Z)")
    print()

    results = {}

    for code, pos in POSITIONS.items():
        obs = fetch_nws_obs(code)
        results[code] = {"position": pos, "observation": obs}

        bracket = pos["bracket"]
        outcome = "?"

        label = f"{code} ({pos['ticker']}) B{bracket} @ ${pos['cost']:.2f}"

        if obs.get("temp_f") is not None:
            temp_f = obs["temp_f"]
            diff = temp_f - bracket
            is_below = temp_f < bracket
            buffer = abs(diff)

            if pos["type"] == "B":
                # Below bracket — we bet actual < bracket
                if is_below:
                    outcome = f"WINNING (actual {temp_f:.1f}F < {bracket}F, buffer={buffer:.1f}F)"
                else:
                    outcome = f"LOSING (actual {temp_f:.1f}F >= {bracket}F, overshoot={diff:.1f}F)"

            print(f"  {label}")
            print(f"    NWS: {temp_f:.1f}F at {obs.get('timestamp', '?')}")
            print(f"    {outcome}")
        elif "error" in obs:
            print(f"  {label}")
            print(f"    ERROR: {obs['error']}")
        else:
            print(f"  {label}")
            print(f"    No NWS observation available")

        print()

    # Timing assessment
    peak_window = 12 <= utc_hour <= 18
    if utc_hour < 12:
        print(f"  [NOTE] Peak heating (~12-18Z) hasn't started yet ({utc_hour}Z). Current readings are pre-peak.")
    elif utc_hour > 18:
        print(f"  [NOTE] Peak heating window (~12-18Z) has passed ({utc_hour}Z). Current readings are post-peak.")
    else:
        print(f"  [NOTE] In peak heating window ({utc_hour}Z)! These readings are meaningful for daily max.")

    # Save report
    report = {
        "timestamp_utc": now_utc.isoformat(),
        "utc_hour": utc_hour,
        "in_peak_window": peak_window,
        "results": results,
    }
    ts = now_utc.strftime("%Y%m%d_%H%M%S")
    report_path = REPORT_DIR / f"jul7_peak_heating_{ts}.json"
    with open(report_path, "w") as f:
        json.dump(report, f, indent=2, default=str)
    print(f"\nReport saved: {report_path}")

    return results


if __name__ == "__main__":
    check_positions()
