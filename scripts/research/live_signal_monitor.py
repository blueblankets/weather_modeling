"""
live_signal_monitor.py
======================
Daily actionable signal dashboard for combined GFS vs market disagreement
AND Ridge ensemble discrepancy strategies.

Fetches today's multi-model forecasts (GFS, ICON, GEM, ECMWF from Open-Meteo)
and current Kalshi market data for the 4 strong cities (KLAX, KBOS, KDCA, KATL)
and produces a clean signal table with both signals:

  Signal A: GFS vs mu_k (market-implied temp) — proven via walk-forward validation
  Signal B: Ridge ensemble vs mu_k    — independent ensemble edge

Usage:
  python scripts/research/live_signal_monitor.py

Options:
  --threshold T      Signal threshold in F (default: 2.0)
  --forecast-days N  Forecast horizon in days (default: 5)
  --ridge-threshold T  Ridge signal threshold in F (default: 1.5)
"""

import sys
import json
import re
from pathlib import Path
from datetime import datetime, timezone, date

try:
    import requests
except ImportError:
    print("ERROR: requests required. pip install requests", file=sys.stderr)
    sys.exit(1)

ROOT = Path(__file__).resolve().parent.parent.parent

# === Configuration ===
THRESHOLD = 2.0          # GFS signal threshold (F), optimal from walk-forward
RIDGE_THRESHOLD = 1.5    # Ridge signal threshold (F), from ensemble analysis
FORECAST_DAYS = 5

CITIES = {
    "KLAX": ("KXHIGHLAX", 33.94, -118.41),
    "KBOS": ("KXHIGHTBOS", 42.36, -71.01),
    "KDCA": ("KXHIGHTDC", 38.85, -77.04),
    "KATL": ("KXHIGHTATL", 33.64, -84.43),
}

# Station -> series map for ridge coefficient lookup
STATION_TO_SERIES = {v[0]: k for k, v in CITIES.items()}

API_BASE = "https://api.elections.kalshi.com/trade-api/v2"
USER_AGENT = "KalshiWeatherMonitor/1.0"

# Ridge coefficients path (4-model: GFS/ICON/GEM/ECMWF)
RIDGE_COEF_PATH = ROOT / "strategies" / "weather_modeling" / "ridge_coefficients_4model.json"

# ---- Helpers ----

RIDGE_COEFS_CACHE = None


def load_ridge_coefficients():
    """Load per-city ridge ensemble coefficients."""
    global RIDGE_COEFS_CACHE
    if RIDGE_COEFS_CACHE is not None:
        return RIDGE_COEFS_CACHE
    if not RIDGE_COEF_PATH.exists():
        print("  WARNING: Ridge coefficients not found. Ridge signal disabled.")
        RIDGE_COEFS_CACHE = {}
        return {}
    with open(RIDGE_COEF_PATH) as f:
        RIDGE_COEFS_CACHE = json.load(f)
    return RIDGE_COEFS_CACHE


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
            print(f"  \u26a0 GFS API returned {r.status_code}, retrying...")
        except Exception as e:
            print(f"  \u26a0 GFS API error: {e}, retrying...")
    return {}


def fetch_multi_model_forecast(lat, lon, days=5):
    """Fetch GFS, ICON, GEM, and ECMWF forecasts for ridge ensemble.

    Returns dict of {date_str: {model_name: temp_f}} or empty dict.
    """
    url = "https://api.open-meteo.com/v1/forecast"
    params = {
        "latitude": lat,
        "longitude": lon,
        "daily": "temperature_2m_max",
        "forecast_days": days,
        "models": "gfs_seamless,icon_global,gem_global,ecmwf_ifs025",
        "timezone": "UTC",
        "temperature_unit": "fahrenheit",
    }
    for attempt in range(3):
        try:
            r = requests.get(url, params=params, timeout=15)
            if r.status_code == 200:
                data = r.json()
                if "daily" not in data:
                    return {}
                times = data["daily"].get("time", [])
                if not times:
                    return {}
                model_suffixes = {
                    "gfs": "gfs_seamless",
                    "icon": "icon_global",
                    "gem": "gem_global",
                    "ecmwf": "ecmwf_ifs025",
                }
                result = {}
                for i, dt_str in enumerate(times):
                    models = {}
                    for name, suffix in model_suffixes.items():
                        col = f"temperature_2m_max_{suffix}"
                        temps = data["daily"].get(col, [None] * len(times))
                        if i < len(temps) and temps[i] is not None:
                            models[name] = temps[i]
                    if models:
                        result[dt_str] = models
                return result
            print(f"  \u26a0 Multi-model API returned {r.status_code}, retrying...")
        except Exception as e:
            print(f"  \u26a0 Multi-model API error: {e}, retrying...")
    return {}


def compute_ridge_pred(model_temps_f, station):
    """Apply per-city ridge coefficients to model temperatures.

    model_temps_f: dict of {model_name: temp_f}
    returns: (ridge_pred_f, n_models) or (None, 0)
    """
    coefs = load_ridge_coefficients()
    if station not in coefs:
        return None, 0
    coef = coefs[station]

    required = ["gfs", "icon", "gem", "ecmwf"]
    values = []
    for m in required:
        v = model_temps_f.get(m)
        if v is None:
            return None, 0
        values.append(v)

    pred = (values[0] * coef.get("gfs", 0)
            + values[1] * coef.get("icon", 0)
            + values[2] * coef.get("gem", 0)
            + values[3] * coef.get("ecmwf", 0)
            + coef.get("intercept", 0))
    return pred, 4


def fetch_open_events(series_ticker):
    """Fetch all events for a series."""
    url = f"{API_BASE}/events"
    all_events = []
    cursor = None
    for _ in range(5):
        params = {"series_ticker": series_ticker, "limit": 100}
        if cursor:
            params["cursor"] = cursor
        try:
            r = requests.get(url, params=params, timeout=15,
                            headers={"User-Agent": USER_AGENT})
            if r.status_code != 200:
                print(f"  \u26a0 Events API: {r.status_code}")
                break
            data = r.json()
            events = data.get("events", [])
            all_events.extend(events)
            cursor = data.get("cursor")
            if not cursor:
                break
        except Exception as e:
            print(f"  \u26a0 Events API error: {e}")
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
        print(f"  \u26a0 Markets API error: {e}")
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
        warm = [b for b in brackets if b["center"] >= mu_k]
        if not warm:
            return None
        return min(warm, key=lambda b: abs(b["center"] - mu_k))
    else:
        cool = [b for b in brackets if b["center"] <= mu_k]
        if not cool:
            return None
        return max(cool, key=lambda b: abs(b["center"] - mu_k))


def format_action(bracket, bet_warm, disc):
    if bracket is None:
        return "No suitable bracket"
    side = "warm" if bet_warm else "cool"
    return f"Buy YES {bracket['floor']:.0f}-{bracket['cap']:.0f}F ({side})"


def main():
    print("=" * 72)
    print("  Combined Signal Monitor: GFS + Ridge Ensemble vs Market")
    print(f"  {datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M UTC')}")
    print(f"  GFS threshold: {THRESHOLD}F  |  Ridge threshold: {RIDGE_THRESHOLD}F")
    print(f"  Forecast horizon: {FORECAST_DAYS}d")
    print("=" * 72)

    all_signals = []
    total_scanned = 0

    for city_code, (series, lat, lon) in sorted(CITIES.items()):
        station = city_code  # station == city_code for these 4 cities
        print(f"\n{'─' * 72}")
        print(f"  {city_code} ({series})")
        print(f"{'─' * 72}")

        # Step 1: GFS forecast + multi-model forecast
        print("  [1/3] Fetching forecasts...")
        gfs_by_date = fetch_gfs_forecast(lat, lon)
        if not gfs_by_date:
            print("  \u26a0 No GFS data available")
            continue

        multi_by_date = fetch_multi_model_forecast(lat, lon)

        dates_str = ", ".join(f"{d}: {t:.1f}F" for d, t in sorted(gfs_by_date.items()))
        print(f"  GFS: {dates_str}")
        if multi_by_date:
            sample_date = sorted(multi_by_date.keys())[0]
            n_models = len(multi_by_date[sample_date])
            print(f"  Multi-model: {len(multi_by_date)} dates, {n_models} models available")

        # Step 2: Open events
        print("  [2/3] Fetching Kalshi events...")
        events = fetch_open_events(series)
        if not events:
            print("  \u26a0 No events returned")
            continue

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

        # Step 3: Fetch markets, compute mu_k, compare with GFS AND Ridge
        print("  [3/3] Analyzing bracket prices...")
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

            # -- Signal A: GFS vs mu_k --
            gfs_disc = gfs_temp - mu_k
            gfs_actionable = abs(gfs_disc) >= THRESHOLD

            # -- Signal B: Ridge ensemble vs mu_k --
            ridge_disc = None
            ridge_pred = None
            ridge_actionable = False

            if multi_by_date and date_str in multi_by_date:
                model_temps = multi_by_date[date_str]
                ridge_pred, n_models = compute_ridge_pred(model_temps, station)
                if ridge_pred is not None:
                    ridge_disc = ridge_pred - mu_k
                    ridge_actionable = abs(ridge_disc) >= RIDGE_THRESHOLD

            # -- Combined confidence --
            both_agree = (gfs_disc > 0 and ridge_disc is not None and ridge_disc > 0) or \
                         (gfs_disc < 0 and ridge_disc is not None and ridge_disc < 0)
            combined_actionable = gfs_actionable and ridge_actionable and both_agree

            # Find bracket for combined signal (use GFS direction as primary)
            if combined_actionable or gfs_actionable:
                bet_warm = gfs_disc > 0
                target_bracket = find_signal_bracket(brackets, mu_k, bet_warm)
                action = format_action(target_bracket, bet_warm, gfs_disc)
            else:
                action = "No actionable signal"

            record = {
                "city": city_code,
                "series": series,
                "event_date": date_str,
                "event_ticker": ticker,
                "title": title,
                # Signal A: GFS vs market
                "gfs_temp_F": round(gfs_temp, 1),
                "mu_k_F": round(mu_k, 1),
                "gfs_disc_F": round(gfs_disc, 2),
                "gfs_actionable": gfs_actionable,
                # Signal B: Ridge vs market
                "ridge_pred_F": round(ridge_pred, 2) if ridge_pred is not None else None,
                "ridge_disc_F": round(ridge_disc, 2) if ridge_disc is not None else None,
                "ridge_actionable": ridge_actionable,
                "ridge_n_models": n_models if ridge_pred is not None else 0,
                # Combined
                "both_agree": both_agree if ridge_disc is not None else None,
                "combined_actionable": combined_actionable,
                "action": action,
                "n_brackets": len(brackets),
            }
            all_signals.append(record)

            # Print inline
            parts = [f"  {date_str}: GFS={gfs_temp:.1f}F  mu_k={mu_k:.1f}F  GFS_disc={gfs_disc:+.2f}F"]
            if gfs_actionable:
                parts[0] += " [GFS!]"
            if ridge_disc is not None:
                parts[0] += f"  Ridge_disc={ridge_disc:+.2f}F"
                if ridge_actionable:
                    parts[0] += " [Ridge!]"
            if combined_actionable:
                parts[0] += " [COMBINED!]"

            print(parts[0])
            if gfs_actionable or ridge_actionable:
                print(f"       \u2192 {action}")

    # === Results table ===
    print(f"\n\n{'=' * 72}")
    print("  COMBINED SIGNAL TABLE")
    print(f"  GFS threshold: |disc| >= {THRESHOLD}F  |  Ridge threshold: |disc| >= {RIDGE_THRESHOLD}F")
    print(f"{'=' * 72}")

    actionable_gfs = [s for s in all_signals if s["gfs_actionable"]]
    actionable_ridge = [s for s in all_signals if s.get("ridge_actionable")]
    actionable_combined = [s for s in all_signals if s.get("combined_actionable")]
    weak = [s for s in all_signals if not s["gfs_actionable"] and not s.get("ridge_actionable")]

    # Combined (both signals agree)
    if actionable_combined:
        print("\n  === COMBINED SIGNAL (GFS + Ridge agree) ===")
        print(f"  {'City':6s} {'Date':12s} {'GFS(F)':8s} {'mu_k(F)':8s} {'GFS d':7s} {'Ridge d':8s} {'Action'}")
        print(f"  {'-' * 72}")
        for s in sorted(actionable_combined, key=lambda x: (x["city"], x["event_date"])):
            gd = s["gfs_disc_F"]
            rd = s["ridge_disc_F"]
            rd_str = f"{rd:+.2f}F" if rd is not None else "N/A"
            print(f"  {s['city']:6s} {s['event_date']:12s} "
                  f"{s['gfs_temp_F']:>6.1f}F {s['mu_k_F']:>6.1f}F "
                  f"{gd:>+6.2f}F {rd_str:>8s} {s['action']}")

    # GFS-only actionable
    gfs_only = [s for s in actionable_gfs if not s.get("ridge_actionable")]
    if gfs_only:
        print("\n  === GFS-ONLY SIGNALS ===")
        print(f"  {'City':6s} {'Date':12s} {'GFS(F)':8s} {'mu_k(F)':8s} {'GFS d':7s} {'Action'}")
        print(f"  {'-' * 72}")
        for s in sorted(gfs_only, key=lambda x: (x["city"], x["event_date"])):
            gd = s["gfs_disc_F"]
            print(f"  {s['city']:6s} {s['event_date']:12s} "
                  f"{s['gfs_temp_F']:>6.1f}F {s['mu_k_F']:>6.1f}F "
                  f"{gd:>+6.2f}F {s['action']}")

    if weak:
        print("\n  Sub-threshold signals:")
        for s in sorted(weak, key=lambda x: abs(x["gfs_disc_F"]), reverse=True)[:10]:
            rd = s.get("ridge_disc_F")
            rd_str = f"ridge_disc={rd:+.2f}F" if rd is not None else ""
            print(f"  {s['city']:6s} {s['event_date']:12s} "
                  f"GFS={s['gfs_temp_F']:.1f}F mu_k={s['mu_k_F']:.1f}F "
                  f"gfs_disc={s['gfs_disc_F']:+.2f}F {rd_str}")

    # === Summary ===
    gfs_count = len(actionable_gfs)
    ridge_count = len(actionable_ridge)
    combined_count = len(actionable_combined)
    total = len(all_signals)

    print(f"\n{'─' * 72}")
    print(f"  Summary: {total_scanned} events scanned, {total} signal pairs computed")
    print(f"  GFS actionable:    {gfs_count:3d} ({gfs_count/total*100:.0f}% of aligned)" if total > 0 else "  No signals")
    print(f"  Ridge actionable:  {ridge_count:3d} ({ridge_count/total*100:.0f}% of aligned)" if total > 0 else "")
    print(f"  Combined:          {combined_count:3d} ({combined_count/total*100:.0f}% of aligned)" if total > 0 else "")
    print("  City breakdown:")
    for city_code in sorted(CITIES):
        city_tot = len([s for s in all_signals if s["city"] == city_code])
        city_gfs = len([s for s in actionable_gfs if s["city"] == city_code])
        city_comb = len([s for s in actionable_combined if s["city"] == city_code])
        gfs_rate = city_gfs / city_tot * 100 if city_tot > 0 else 0
        comb_rate = city_comb / city_tot * 100 if city_tot > 0 else 0
        print(f"    {city_code:6s}: GFS={city_gfs:2d}/{city_tot:2d} ({gfs_rate:.0f}%)  "
              f"Combined={city_comb:2d}/{city_tot:2d} ({comb_rate:.0f}%)")

    # === Save JSON ===
    out_dir = ROOT / "reports" / "research" / "live_signal_monitor"
    out_dir.mkdir(parents=True, exist_ok=True)
    timestamp = datetime.now().strftime("%Y%m%d_%H%M")

    output = {
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "gfs_threshold_F": THRESHOLD,
        "ridge_threshold_F": RIDGE_THRESHOLD,
        "forecast_days": FORECAST_DAYS,
        "signals": all_signals,
        "summary": {
            "events_scanned": total_scanned,
            "signal_pairs": total,
            "gfs_actionable": gfs_count,
            "ridge_actionable": ridge_count,
            "combined_actionable": combined_count,
            "weak": len(weak),
        },
    }
    out_path = out_dir / f"signal_{timestamp}.json"
    with open(out_path, "w") as f:
        json.dump(output, f, indent=2, default=str)
    print(f"\n  Saved to {out_path}")

    return all_signals


if __name__ == "__main__":
    main()
