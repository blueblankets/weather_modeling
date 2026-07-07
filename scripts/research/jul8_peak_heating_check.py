"""
jul8_peak_heating_check.py
==========================
Automated Jul 8 peak heating check — checks NWS actuals for our portfolio
positions during Jul 8 peak heating hours (12-18Z / 05:00-11:00 PDT).

This script can be:
  - Run manually when you want a quick check
  - Scheduled via cron/terminal background for automated checks

Usage:
  .venv/Scripts/python.exe scripts/research/jul8_peak_heating_check.py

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

# Jul 8 positions — filled from paper_trade_log/open_orders.json
# If positions change, update this dict or make it dynamic
POSITIONS = {}  # Will be populated dynamically below

def load_positions():
    """Load current open positions from paper trade log."""
    orders_path = ROOT / "scripts" / "execution" / "paper_trade_log" / "open_orders.json"
    if not orders_path.exists():
        print(f"WARNING: No open_orders.json found at {orders_path}")
        return POSITIONS
    
    with open(orders_path) as f:
        data = json.load(f)
    
    positions = {}
    for o in data.get("orders", []):
        if o.get("status") == "filled":
            city = o.get("city")
            ev_date = o.get("event_date", "")
            # Only Jul 8 positions
            if "2026-07-08" in ev_date or "26JUL08" in (o.get("event_ticker", "")):
                ticker = o.get("event_ticker", "")
                bracket_ticker = o.get("bracket_ticker", "")
                # Parse bracket value from ticker like KXHIGHTATL-26JUL08-B95.5
                import re
                m = re.search(r'-B([\d.]+)', bracket_ticker)
                if m:
                    bracket = float(m.group(1))
                else:
                    continue
                
                positions[city] = {
                    "ticker": ticker,
                    "bracket": bracket,
                    "type": "B",
                    "cost": o.get("fill_price", 0),
                }
                print(f"  Loaded position: {city} B{bracket} @ ${o.get('fill_price', 0):.2f}")
    
    return positions


STATION_COORDS = {
    "KATL": (33.64, -84.43),
    "KDCA": (38.85, -77.04),
    "KSFO": (37.77, -122.42),
    "KMIA": (25.79, -80.29),
    "KBOS": (42.36, -71.01),
    "KLAX": (33.94, -118.41),
    "KNYC": (40.71, -74.01),
    "KCHI": (41.88, -87.63),
    "KPHX": (33.45, -112.07),
    "KDEN": (39.74, -104.99),
    "KSEA": (47.61, -122.33),
    "KORD": (41.98, -87.90),
    "KPHL": (39.95, -75.17),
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


def fetch_daily_max(station):
    """Fetch all today's observations to find the daily max so far."""
    headers = {
        "User-Agent": "(KalshiWeatherResearch, foodgao500@gmail.com)",
        "Accept": "application/geo+json",
    }
    today_str = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    try:
        r = requests.get(
            f"https://api.weather.gov/stations/{station}/observations",
            headers=headers,
            params={"limit": 50},
            timeout=15,
        )
        if r.status_code == 200:
            features = r.json().get("features", [])
            temps = []
            for ob in features:
                props = ob.get("properties", {})
                tc = props.get("temperature", {}).get("value")
                ts = props.get("timestamp", "")
                if tc is not None and today_str in ts:
                    temps.append((ts, tc * 9.0 / 5.0 + 32.0))
            if temps:
                max_temp = max(t[1] for t in temps)
                max_time = [t[0] for t in temps if t[1] == max_temp][0]
                return {"daily_max_f": round(max_temp, 1), "at_time": max_time, "readings": len(temps)}
    except Exception:
        pass
    return None


def check_positions():
    """Check current actual temps vs our bracket positions."""
    global POSITIONS
    POSITIONS = load_positions()
    
    now_utc = datetime.now(timezone.utc)
    utc_hour = now_utc.hour

    print(f"=== Jul 8 Peak Heating Check ===")
    print(f"Time: {now_utc.strftime('%Y-%m-%d %H:%M:%S')} UTC (hour {utc_hour}Z)")
    print()

    if not POSITIONS:
        print("  No Jul 8 open positions found in paper trade log.")
        print("  Checking portfolio cities for reference...")
        # Check all our usual cities anyway
        for code in STATION_COORDS:
            POSITIONS[code] = {
                "ticker": f"KXHIGH{code[1:]}",
                "bracket": 0,
                "type": "B",
                "cost": 0,
                "note": "reference only"
            }

    results = {}

    for code, pos in POSITIONS.items():
        if code not in STATION_COORDS:
            continue
        
        obs = fetch_nws_obs(code)
        daily_max = fetch_daily_max(code)
        results[code] = {"position": pos, "observation": obs, "daily_max": daily_max}

        bracket = pos["bracket"]
        outcome = "?"
        label = f"{code} ({pos['ticker']})"

        if pos.get("note") == "reference only":
            print(f"  {label} (no position — reference check)")
        else:
            label += f" B{bracket} @ ${pos['cost']:.2f}"

        if obs.get("temp_f") is not None:
            temp_f = obs["temp_f"]
            diff = temp_f - bracket
            is_below = temp_f < bracket
            buffer = abs(diff)

            if pos["type"] == "B" and not pos.get("note"):
                if is_below:
                    outcome = f"WINNING (actual {temp_f:.1f}F < {bracket}F, buffer={buffer:.1f}F)"
                else:
                    outcome = f"LOSING (actual {temp_f:.1f}F >= {bracket}F, overshoot={diff:.1f}F)"

            print(f"  {label}")
            print(f"    NWS: {temp_f:.1f}F at {obs.get('timestamp', '?')}")
            if daily_max:
                print(f"    Daily max so far: {daily_max['daily_max_f']}F at {daily_max['at_time']} ({daily_max['readings']} readings)")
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
    report_path = REPORT_DIR / f"jul8_peak_heating_{ts}.json"
    with open(report_path, "w") as f:
        json.dump(report, f, indent=2, default=str)
    print(f"\nReport saved: {report_path}")

    return results


if __name__ == "__main__":
    check_positions()
