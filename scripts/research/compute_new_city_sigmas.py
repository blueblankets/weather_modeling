"""
compute_new_city_sigmas.py
==========================
Compute sigma estimates for the 10 new candidate cities.

For each city, we:
1. Fetch 92 days of observations (actual max temps) from Open-Meteo forecast API
2. Fetch 92 days of ECMWF IFS forecasts (model predictions) for the same dates
3. Compute error = forecast - actual, then sigma = std(error)

This gives the ensemble error standard deviation similar to the existing estimates
which were computed from ECMWF archive data vs ACIS ground truth.

Usage:
  uv run python scripts/research/compute_new_city_sigmas.py
"""

import json
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

import numpy as np

try:
    import requests
except ImportError:
    requests = None

ROOT = Path(__file__).resolve().parent.parent.parent
SIGMA_PATH = ROOT / "strategies" / "weather_modeling" / "section_c_sigma_estimates.json"

NEW_CITIES = {
    "KPHX": (33.45, -112.07),
    "KSAT": (29.42, -98.49),
    "KDAL": (32.78, -96.80),
    "KAUS": (30.30, -97.70),
    "KLV":  (36.17, -115.14),
    "KDEN": (39.74, -104.99),
    "KPHL": (39.95, -75.17),
    "KCHI": (41.88, -87.63),
    "KSEA": (47.61, -122.33),
    "KSFO": (37.77, -122.42),
}

PAST_DAYS = 92


def fetch_pair(lat, lon):
    """
    Fetch actual temps (no model) and ECMWF IFS forecasts for same dates.
    Returns list of (date_str, actual_f, forecast_f) tuples.
    """
    if requests is None:
        return None

    base_params = {
        "latitude": lat,
        "longitude": lon,
        "daily": "temperature_2m_max",
        "past_days": PAST_DAYS,
        "forecast_days": 0,
        "temperature_unit": "fahrenheit",
        "timezone": "UTC",
    }

    for attempt in range(3):
        try:
            # Call 1: actuals (no model specified)
            r1 = requests.get("https://api.open-meteo.com/v1/forecast",
                            params=base_params, timeout=30)
            if r1.status_code != 200:
                print(f"  Actuals API returned {r1.status_code}, retrying...")
                time.sleep(2)
                continue
            d1 = r1.json().get("daily", {})

            # Call 2: ECMWF IFS forecasts
            params2 = dict(base_params)
            params2["models"] = "ecmwf_ifs025"
            r2 = requests.get("https://api.open-meteo.com/v1/forecast",
                            params=params2, timeout=30)
            if r2.status_code != 200:
                print(f"  Forecast API returned {r2.status_code}, retrying...")
                time.sleep(2)
                continue
            d2 = r2.json().get("daily", {})

            dates1 = d1.get("time", [])
            actuals = d1.get("temperature_2m_max", [])
            dates2 = d2.get("time", [])
            forecasts = d2.get("temperature_2m_max", [])

            # Merge on date
            date_to_actual = dict(zip(dates1, actuals))
            date_to_fcst = dict(zip(dates2, forecasts))

            pairs = []
            for dt in sorted(set(dates1) & set(dates2)):
                act = date_to_actual.get(dt)
                fct = date_to_fcst.get(dt)
                if act is not None and fct is not None:
                    pairs.append((dt, act, fct))

            if pairs:
                return pairs

            print(f"  No matching pairs found, retrying...")
            time.sleep(2)
        except Exception as e:
            print(f"  Error: {e}, retrying...")
            time.sleep(2)
    return None


def compute_sigma(pairs):
    """Compute sigma = std(forecast - actual) from paired records."""
    if not pairs or len(pairs) < 5:
        return None

    errors = [fct - act for _, act, fct in pairs]
    actuals = [act for _, act, _ in pairs]
    forecasts = [fct for _, _, fct in pairs]

    errors_arr = np.array(errors)
    sigma = float(np.std(errors_arr, ddof=1))
    mae = float(np.mean(np.abs(errors_arr)))
    bias = float(np.mean(errors_arr))
    n = len(pairs)

    # Monthly breakdown
    monthly = {}
    for dt_str, act, fct in pairs:
        if len(dt_str) >= 10:
            month = int(dt_str[5:7])
            if month not in monthly:
                monthly[month] = {"errors": [], "n": 0}
            monthly[month]["errors"].append(fct - act)
            monthly[month]["n"] += 1

    monthly_sigma = {}
    for month_int, data in sorted(monthly.items()):
        if data["n"] >= 3:
            month_errors = np.array(data["errors"])
            monthly_sigma[str(month_int)] = {
                "sigma_f": round(float(np.std(month_errors, ddof=1)), 3),
                "bias_f": round(float(np.mean(month_errors)), 3),
                "n": data["n"],
            }

    return {
        "sigma_all_f": round(sigma, 3),
        "mae_all_f": round(mae, 3),
        "bias_all_f": round(bias, 3),
        "n_all": n,
        "monthly_sigma": monthly_sigma,
    }


def main():
    print("=" * 72)
    print("  NEW CITY SIGMA ESTIMATION")
    print(f"  {datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M UTC')}")
    print(f"  Using {PAST_DAYS} days of ECMWF IFS forecasts vs actuals")
    print("=" * 72)

    if SIGMA_PATH.exists():
        with open(SIGMA_PATH) as f:
            sigma_estimates = json.load(f)
    else:
        sigma_estimates = {}

    existing = set(sigma_estimates.keys())
    print(f"\nExisting cities: {len(existing)} — {', '.join(sorted(existing))}")

    new_estimated = 0
    for station, (lat, lon) in sorted(NEW_CITIES.items()):
        print(f"\n{'─' * 72}")
        print(f"  {station} (lat={lat}, lon={lon})")

        if station in sigma_estimates:
            print(f"  Already have sigma: {sigma_estimates[station]['sigma_all_f']}F (n={sigma_estimates[station]['n_all']})")
            continue

        print(f"  Fetching actuals + ECMWF IFS forecasts ({PAST_DAYS} days)...")
        pairs = fetch_pair(lat, lon)

        if not pairs or len(pairs) < 5:
            print(f"  WARNING: Only {len(pairs) if pairs else 0} valid pairs, can't estimate")
            continue

        print(f"  Got {len(pairs)} valid date pairs")
        print(f"    Range: {pairs[0][0]} to {pairs[-1][0]}")

        # Show sample
        for dt, act, fct in pairs[:3]:
            print(f"      {dt}: actual={act}F, ecmwf={fct}F (error={fct-act:+.1f}F)")

        sigma_info = compute_sigma(pairs)
        if sigma_info is None:
            print(f"  WARNING: Could not compute sigma")
            continue

        sigma_estimates[station] = sigma_info
        new_estimated += 1

        monthly = sigma_info.get("monthly_sigma", {})
        print(f"  → sigma_all={sigma_info['sigma_all_f']}F, mae={sigma_info['mae_all_f']}F, bias={sigma_info['bias_all_f']:+.2f}F, n={sigma_info['n_all']}")
        if monthly:
            print(f"  Monthly (months with ≥3 data points):")
            for m, d in sorted(monthly.items()):
                print(f"    month {int(m):2d}: σ={d['sigma_f']:.3f}F, bias={d['bias_f']:+.3f}F, n={d['n']}")

    # Save
    with open(SIGMA_PATH, "w") as f:
        json.dump(sigma_estimates, f, indent=2)

    print(f"\n{'=' * 72}")
    print(f"  SUMMARY")
    print(f"  New cities estimated: {new_estimated}")
    print(f"  Total cities: {len(sigma_estimates)}")
    print(f"  Saved to: {SIGMA_PATH}")
    missing = set(NEW_CITIES) - set(sigma_estimates)
    if missing:
        print(f"  Still missing: {', '.join(sorted(missing))}")
    print(f"{'=' * 72}")


if __name__ == "__main__":
    main()
