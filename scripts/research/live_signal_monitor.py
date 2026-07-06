"""
live_signal_monitor.py
======================
Daily actionable signal dashboard for the GFS vs market disagreement strategy.

Fetches today's GFS forecast and current Kalshi market data for the 4 strong
cities (KLAX, KBOS, KDCA, KATL) and produces a clean signal table.

Usage:
  python scripts/research/live_signal_monitor.py

Options:
  --threshold T   Signal threshold in F (default: 2.0)
  --forecast-days N  Forecast horizon in days (default: 5)
"""

import sys
import json
import re
from pathlib import Path
from datetime import datetime, timezone, date, timedelta

try:
    import requests
except ImportError:
    print("ERROR: requests required. pip install requests", file=sys.stderr)
    sys.exit(1)

ROOT = Path(__file__).resolve().parent.parent.parent

# === Configuration ===
THRESHOLD = 2.0  # F, optimal from walk-forward validation
FORECAST_DAYS = 5

CITIES = {
    "KLAX": ("KXHIGHLAX", 33.94, -118.41),
    "KBOS": ("KXHIGHTBOS", 42.36, -71.01),
    "KDCA": ("KXHIGHTDC", 38.85, -77.04),
    "KATL": ("KXHIGHTATL", 33.64, -84.43),
}

API_BASE = "https://api.elections.kalshi.com/trade-api/v2"
USER_AGENT = "KalshiWeatherMonitor/1.0"


def parse_event_date(event_ticker):
    """Parse date from ticker like 'KXHIGHLAX-26JUL06' -> 2026-07-06"""
    m = re.search(r'(\d{2})([A-Z]{3})(\d{2})$', event_ticker)
    if not m:
        return None
    year = 2000 + int(m.group(1))
    month_str = m.group(2)
    day = int(m.group(3))
    months = {"JAN": 1, "FEB": 2, "MAR": 3, "APR": 4, "MAY": 5, "JUN": 6,
              "JUL": 7, "AUG": 8, "SEP": 9, "OCT": 10, "NOV": 11, "DEC": 12}
    month = months.get(month_str.upper())
    if month is None:
        return None
    return date(year, month, day)


def fetch_gfs_forecast(lat, lon, days=FORECAST_DAYS):
    """Fetch GFS seamless forecast from Open-Meteo API."""
    url = "https://api.open-meteo.com/v1/forecast"
    params = {
        "latitude": lat,
        "longitude": lon,
        "daily": "temperature_2m_max",
        "forecast_days": days,
        "models": "gfs_seamless",
        "timezone": "UTC",
        "temperature_unit": "fahrenheit",
    }
    for attempt in range(3):
        try:
            r = requests.get(url, params=params, timeout=15)
            if r.status_code == 200:
                data = r.json()
                if "daily" in data:
                    dates = data["daily"]["time"]
                    temps = data["daily"]["temperature_2m_max"]
                    return {d: t for d, t in zip(dates, temps) if t is not None}
            print(f"  ⚠ GFS API returned {r.status_code}, retrying...")
        except Exception as e:
            print(f"  ⚠ GFS API error: {e}, retrying...")
    return {}


def fetch_open_events(series_ticker):
    """Fetch all events for a series."""
    url = f"{API_BASE}/events"
    all_events = []
    cursor = None
    for _ in range(5):  # Max 5 pages
        params = {"series_ticker": series_ticker, "limit": 100}
        if cursor:
            params["cursor"] = cursor
        try:
            r = requests.get(url, params=params, timeout=15,
                            headers={"User-Agent": USER_AGENT})
            if r.status_code != 200:
                print(f"  ⚠ Events API: {r.status_code}")
                break
            data = r.json()
            events = data.get("events", [])
            all_events.extend(events)
            cursor = data.get("cursor")
            if not cursor:
                break
        except Exception as e:
            print(f"  ⚠ Events API error: {e}")
            break
    return all_events


def fetch_markets(event_ticker):
    """Fetch markets (brackets) for a specific event."""
    url = f"{API_BASE}/markets"
    params = {"event_ticker": event_ticker, "limit": 100}
    try:
        r = requests.get(url, params=params, timeout=15,
                        headers={"User-Agent": USER_AGENT})
        if r.status_code == 200:
            return r.json().get("markets", [])
    except Exception as e:
        print(f"  ⚠ Markets API error: {e}")
    return []


def estimate_mu_k(markets):
    """Weighted average of bracket centers from market data.

    Market object has: floor_strike, cap_strike, strike_type,
    yes_bid_dollars, yes_ask_dollars (string values in dollars).
    """
    between = []
    for m in markets:
        stype = m.get("strike_type", "")
        if stype != "between":
            continue
        floor = m.get("floor_strike")
        cap = m.get("cap_strike")
        if floor is None or cap is None:
            continue

        # Midpoint from bid/ask
        yes_bid = float(m.get("yes_bid_dollars", "0") or "0")
        yes_ask = float(m.get("yes_ask_dollars", "0") or "0")
        if yes_bid > 0 and yes_ask > 0:
            midpoint = (yes_bid + yes_ask) / 2
        elif yes_bid > 0:
            midpoint = yes_bid
        elif yes_ask > 0:
            midpoint = yes_ask
        else:
            midpoint = 0

        if midpoint <= 0:
            continue

        between.append({
            "floor": float(floor),
            "cap": float(cap),
            "center": (float(floor) + float(cap)) / 2,
            "midpoint": midpoint,
            "ticker": m.get("ticker", ""),
        })

    if not between:
        return None, []

    total_weight = sum(b["midpoint"] for b in between)
    if total_weight <= 0:
        return None, between

    mu_k = sum(b["center"] * b["midpoint"] for b in between) / total_weight
    return mu_k, between


def find_signal_bracket(brackets, mu_k, bet_warm):
    """Find the best bracket to trade given the directional signal."""
    if bet_warm:
        # GFS says warmer -> buy warm-side bracket (center >= mu_k)
        warm = [b for b in brackets if b["center"] >= mu_k]
        if not warm:
            return None
        return min(warm, key=lambda b: abs(b["center"] - mu_k))
    else:
        # GFS says cooler -> buy cool-side bracket (center <= mu_k)
        cool = [b for b in brackets if b["center"] <= mu_k]
        if not cool:
            return None
        return max(cool, key=lambda b: abs(b["center"] - mu_k))


def format_action(bracket, bet_warm, disc):
    if bracket is None:
        return "No suitable bracket"
    if bet_warm:
        return f"Buy YES {bracket['floor']:.0f}-{bracket['cap']:.0f}F (warm)"
    else:
        return f"Buy YES {bracket['floor']:.0f}-{bracket['cap']:.0f}F (cool)"


def main():
    print("=" * 72)
    print("  GFS vs Market Disagreement — Live Signal Monitor")
    print(f"  {datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M UTC')}")
    print(f"  Threshold: {THRESHOLD}F  |  Forecast horizon: {FORECAST_DAYS}d")
    print("=" * 72)

    all_signals = []
    total_scanned = 0

    for city_code, (series, lat, lon) in sorted(CITIES.items()):
        print(f"\n{'─' * 72}")
        print(f"  {city_code} ({series})")
        print(f"{'─' * 72}")

        # Step 1: GFS forecast
        print(f"  [1/3] Fetching GFS forecast...")
        gfs_by_date = fetch_gfs_forecast(lat, lon)
        if not gfs_by_date:
            print(f"  ⚠ No GFS data available")
            continue

        dates_str = ", ".join(f"{d}: {t:.1f}F" for d, t in sorted(gfs_by_date.items()))
        print(f"  GFS: {dates_str}")

        # Step 2: Open events
        print(f"  [2/3] Fetching Kalshi events...")
        events = fetch_open_events(series)
        if not events:
            print(f"  ⚠ No events returned")
            continue

        # Filter events: only those with dates matching GFS forecast
        matched = []
        for ev in events:
            ticker = ev.get("event_ticker", "")
            ev_date = parse_event_date(ticker)
            if ev_date is None:
                continue
            date_str = ev_date.isoformat()
            if date_str in gfs_by_date:
                matched.append((ev, ev_date))

        total_scanned += len(matched)
        print(f"  Events in forecast range: {len(matched)} / {len(events)} total")

        # Step 3: Fetch markets, compute mu_k, compare with GFS
        print(f"  [3/3] Analyzing bracket prices...")
        for ev, ev_date in sorted(matched, key=lambda x: x[1]):
            ticker = ev.get("event_ticker", "")
            title = ev.get("title", "")

            markets = fetch_markets(ticker)
            if not markets:
                continue

            result = estimate_mu_k(markets)
            if result[0] is None:
                continue

            mu_k, brackets = result
            date_str = ev_date.isoformat()
            gfs_temp = gfs_by_date.get(date_str)

            if gfs_temp is None:
                continue

            disc = gfs_temp - mu_k
            is_actionable = abs(disc) >= THRESHOLD

            if is_actionable:
                signal_str = "STRONG 💥"
            else:
                signal_str = "sub-threshold"

            # Find the target bracket
            bet_warm = disc > 0
            target_bracket = find_signal_bracket(brackets, mu_k, bet_warm)
            action = format_action(target_bracket, bet_warm, disc)

            all_signals.append({
                "city": city_code,
                "series": series,
                "event_date": date_str,
                "event_ticker": ticker,
                "gfs_temp_F": round(gfs_temp, 1),
                "mu_k_F": round(mu_k, 1),
                "disc_F": round(disc, 2),
                "actionable": is_actionable,
                "action": action,
                "n_brackets": len(brackets),
                "title": title,
            })

            # Print inline
            marker = ">>" if is_actionable else "  "
            print(f"  {marker} {date_str}: GFS={gfs_temp:.1f}F  mu_k={mu_k:.1f}F  "
                  f"disc={disc:+.2f}F  {signal_str}")
            if is_actionable:
                print(f"       → {action}")

    # === Results table ===
    print(f"\n\n{'=' * 72}")
    print("  SIGNAL TABLE")
    print(f"  Threshold: |disc| >= {THRESHOLD}F")
    print(f"{'=' * 72}")

    actionable = [s for s in all_signals if s["actionable"]]
    weak = [s for s in all_signals if not s["actionable"]]

    if actionable:
        print(f"\n  {'City':6s} {'Date':12s} {'GFS(F)':8s} {'mu_k(F)':8s} "
              f"{'Disc(F)':8s} {'Action'}")
        print(f"  {'-' * 72}")
        for s in sorted(actionable, key=lambda x: (x["city"], x["event_date"])):
            print(f"  {s['city']:6s} {s['event_date']:12s} "
                  f"{s['gfs_temp_F']:>6.1f}F {s['mu_k_F']:>6.1f}F "
                  f"{s['disc_F']:>+6.2f}F {s['action']}")
    else:
        print(f"\n  No actionable trades at {THRESHOLD}F threshold.")

    if weak:
        print(f"\n  Sub-threshold signals (|disc| < {THRESHOLD}F):")
        for s in sorted(weak, key=lambda x: abs(x["disc_F"]), reverse=True)[:10]:
            print(f"  {s['city']:6s} {s['event_date']:12s} "
                  f"{s['gfs_temp_F']:>6.1f}F {s['mu_k_F']:>6.1f}F "
                  f"{s['disc_F']:>+6.2f}F")

    # === Summary ===
    strong_count = len(actionable)
    weak_count = len(weak)
    total = strong_count + weak_count

    print(f"\n{'─' * 72}")
    print(f"  Summary: {total_scanned} events scanned, "
          f"{strong_count} actionable ({strong_count/total*100:.0f}% of GFS-aligned)")
    print(f"  City breakdown:")
    for city_code in sorted(CITIES):
        city_tot = len([s for s in all_signals if s["city"] == city_code])
        city_str = len([s for s in actionable if s["city"] == city_code])
        rate = city_str / city_tot * 100 if city_tot > 0 else 0
        print(f"    {city_code:6s}: {city_str:2d}/{city_tot:2d} actionable ({rate:.0f}%)")

    # === Save JSON ===
    out_dir = ROOT / "reports" / "research" / "live_signal_monitor"
    out_dir.mkdir(parents=True, exist_ok=True)
    timestamp = datetime.now().strftime("%Y%m%d_%H%M")

    output = {
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "threshold_F": THRESHOLD,
        "forecast_days": FORECAST_DAYS,
        "signals": all_signals,
        "summary": {
            "events_scanned": total_scanned,
            "gfs_aligned": total,
            "actionable": strong_count,
            "weak": weak_count,
        },
    }
    out_path = out_dir / f"signal_{timestamp}.json"
    with open(out_path, "w") as f:
        json.dump(output, f, indent=2, default=str)
    print(f"\n  Saved to {out_path}")

    return actionable, all_signals


if __name__ == "__main__":
    main()
