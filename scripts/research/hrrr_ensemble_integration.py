"""
HRRR High-Resolution Forecast Integration for Ensemble Temperature Prediction
=============================================================================
New Direction — Test whether adding HRRR (3km CONUS) daily max temperature
forecasts to the current 4-model global ensemble (GFS/ICON/GEM/ECMWF IFS025)
reduces per-city temperature prediction MAE.

Data source: Open-Meteo Historical Forecast API
  (https://historical-forecast-api.open-meteo.com/v1/forecast)
  Models: ncep_hrrr_conus
  Variable: daily temperature_2m_max

Output:
  reports/research/hrrr_ensemble_integration/
    hrrr_data_raw.csv           — Raw HRRR daily max temps per city/date
    merged_features.csv         — 4-model + HRRR merged dataset
    ensemble_results.csv        — Per-city MAE comparison (baseline vs +HRRR)
    gate_comparison.csv         — Updated Section C gate check
    analysis_report.md          — Full report

Usage:
  .venv/Scripts/python.exe scripts/research/hrrr_ensemble_integration.py
"""

import sys
import csv
import json
import time
import os
from pathlib import Path
from datetime import datetime, timedelta, date
from collections import defaultdict

import requests
import numpy as np

# ---------------------------------------------------------------------------
# Paths
# ---------------------------------------------------------------------------
ROOT = Path(__file__).resolve().parent.parent.parent
OUTPUT_DIR = ROOT / "reports" / "research" / "hrrr_ensemble_integration"
OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

ECMWF_DIR = ROOT / "data" / "external" / "ecmwf_archive"
OPENMETEO_DIR = ROOT / "data" / "external"
HISTORICAL_FORECAST_URL = "https://historical-forecast-api.open-meteo.com/v1/forecast"

# ---------------------------------------------------------------------------
# City coordinates (from collect_weather_ensemble.py, 13 Kalshi cities)
# ---------------------------------------------------------------------------
CITIES = [
    ("KLAX", 33.94, -118.41, "Los Angeles"),
    ("KNYC", 40.78, -73.97, "New York"),
    ("KMIA", 25.79, -80.29, "Miami"),
    ("KDEN", 39.86, -104.67, "Denver"),
    ("KPHL", 39.87, -75.24, "Philadelphia"),
    ("KHOU", 29.65, -95.28, "Houston"),
    ("KATL", 33.64, -84.43, "Atlanta"),
    ("KSEA", 47.45, -122.31, "Seattle"),
    ("KPHX", 33.43, -112.01, "Phoenix"),
    ("KBOS", 42.36, -71.01, "Boston"),
    ("KDCA", 38.85, -77.04, "Washington DC"),
    ("KSFO", 37.62, -122.38, "San Francisco"),
    ("KORD", 41.98, -87.90, "Chicago"),
]

# ---------------------------------------------------------------------------
# Step 1: Fetch HRRR historical daily max temps
# ---------------------------------------------------------------------------
def fetch_hrrr_daily_max(station_code, lat, lon, start_date, end_date):
    """Fetch HRRR daily max temperature from Historical Forecast API."""
    params = {
        "latitude": lat,
        "longitude": lon,
        "start_date": start_date,
        "end_date": end_date,
        "daily": "temperature_2m_max",
        "models": "ncep_hrrr_conus",
        "temperature_unit": "fahrenheit",
        "timezone": "America/New_York",  # UTC-based, we'll normalize dates
    }

    for attempt in range(3):
        try:
            r = requests.get(HISTORICAL_FORECAST_URL, params=params, timeout=120)
            if r.status_code == 200:
                break
            print(f"  {station_code}: HTTP {r.status_code} — retry {attempt+1}/3", file=sys.stderr)
            time.sleep(2 ** attempt)
        except Exception as e:
            print(f"  {station_code}: {e} — retry {attempt+1}/3", file=sys.stderr)
            time.sleep(2 ** attempt)
    else:
        print(f"  {station_code}: FAILED after 3 attempts", file=sys.stderr)
        return {}

    data = r.json()
    daily = data.get("daily", {})
    if not daily:
        print(f"  {station_code}: No daily data in response", file=sys.stderr)
        return {}

    times = daily.get("time", [])
    temps = daily.get("temperature_2m_max", [])

    results = {}
    for i, t in enumerate(times):
        if i < len(temps) and temps[i] is not None:
            results[t] = round(temps[i], 2)

    return results


def fetch_all_cities():
    """Fetch HRRR data for all 13 cities, 2024-01-01 to 2026-06-30."""
    start = "2024-01-01"
    end = "2026-06-30"

    all_data = {}  # station_code -> {date: temp_f}
    for station_code, lat, lon, city_name in CITIES:
        print(f"Fetching HRRR: {station_code} ({city_name})...")
        data = fetch_hrrr_daily_max(station_code, lat, lon, start, end)
        if data:
            print(f"  Got {len(data)} days")
        else:
            print(f"  WARNING: No data for {station_code}")
        all_data[station_code] = data
        time.sleep(0.3)  # Rate limiting

    return all_data


# ---------------------------------------------------------------------------
# Step 2: Load existing 4-model ensemble data (from ECMWF archive CSVs)
# ---------------------------------------------------------------------------
def load_ecmwf_archive():
    """Load existing 4-model data from ECMWF archive CSVs."""
    all_models = {}  # station_code -> {date: {model: temp_c}}
    for station_code, lat, lon, city_name in CITIES:
        filepath = ECMWF_DIR / f"{station_code}_ecmwf.csv"
        if not filepath.exists():
            print(f"  WARNING: ECMWF archive not found for {station_code}")
            continue

        with open(filepath, "r") as f:
            reader = csv.DictReader(f)
            city_data = {}
            for row in reader:
                date_str = row.get("date", "")
                if not date_str:
                    continue
                entry = {}
                for model_col in ["temp_gfs_seamless", "temp_icon_global",
                                  "temp_gem_global", "temp_ecmwf_ifs04",
                                  "temp_ecmwf_ifs025"]:
                    val = row.get(model_col, "")
                    if val and val.strip():
                        try:
                            entry[model_col] = float(val)
                        except ValueError:
                            pass
                if entry:
                    city_data[date_str] = entry
            all_models[station_code] = city_data
            print(f"  Loaded {station_code}: {len(city_data)} days from ECMWF archive")
    return all_models


# ---------------------------------------------------------------------------
# Step 3: Merge datasets and train ensembles
# ---------------------------------------------------------------------------
def compute_mae(actual, predicted):
    """Compute Mean Absolute Error for matching dates."""
    valid = [(a, p) for a, p in zip(actual, predicted) if a is not None and p is not None]
    if not valid:
        return None, 0
    return np.mean([abs(a - p) for a, p in valid]), len(valid)


def run_ensemble_analysis(hrrr_data, ecmwf_data, openmeteo_data):
    """Run Ridge-like ensemble comparison for all cities."""
    from sklearn.linear_model import RidgeCV
    from sklearn.model_selection import GridSearchCV
    from sklearn.linear_model import Ridge
    from sklearn.preprocessing import StandardScaler

    results = []
    gate_updates = []

    def train_ridge_cv(X_train, y_train, alphas):
        """Train Ridge with CV — compatible with sklearn 1.2+."""
        grid = GridSearchCV(Ridge(), param_grid={"alpha": alphas}, cv=5, scoring="neg_mean_absolute_error")
        grid.fit(X_train, y_train)
        return grid.best_estimator_, grid.best_params_["alpha"]

    for station_code, lat, lon, city_name in CITIES:
        print(f"\n=== {station_code} ({city_name}) ===")

        # Collect ACIS actual temps from openmeteo CSVs (already merged)
        actual_temps = {}

        # Load ACIS actuals
        acis_file = OPENMETEO_DIR / f"acis_{station_code}_daily.csv"
        if acis_file.exists():
            with open(acis_file, "r") as f:
                reader = csv.DictReader(f)
                for row in reader:
                    d = row.get("date", "")
                    try:
                        maxt = float(row.get("maxt", ""))
                        actual_temps[d] = maxt
                    except (ValueError, TypeError):
                        pass

        # Build merged features by date
        city_hrrr = hrrr_data.get(station_code, {})
        city_ecmwf = ecmwf_data.get(station_code, {})

        # Get all valid dates
        all_dates = sorted(set(list(city_hrrr.keys()) + list(city_ecmwf.keys())))
        all_dates = [d for d in all_dates if d in actual_temps]

        if not all_dates:
            print(f"  SKIP: No overlapping dates with actuals")
            continue

        # Build feature vectors
        X_baseline = []  # GFS, ICON, GEM, ECMWF
        X_hrrr = []      # baseline + HRRR
        X_hrrr_gfs_only = []  # GFS + HRRR only
        y = []

        dates_used = []
        for d in all_dates:
            actual = actual_temps.get(d)
            if actual is None:
                continue

            ecmwf_day = city_ecmwf.get(d, {})
            hrrr_val = city_hrrr.get(d)

            # Baseline models
            gfs = ecmwf_day.get("temp_gfs_seamless")
            icon = ecmwf_day.get("temp_icon_global")
            gem = ecmwf_day.get("temp_gem_global")
            ecmwf = ecmwf_day.get("temp_ecmwf_ifs04") or ecmwf_day.get("temp_ecmwf_ifs025")

            # Need at least GFS for a valid row
            if gfs is None:
                continue

            # Convert C to F for consistency
            def c_to_f(c):
                return c * 9.0 / 5.0 + 32.0 if c is not None else None

            gfs_f = c_to_f(gfs)
            icon_f = c_to_f(icon) if icon is not None else None
            gem_f = c_to_f(gem) if gem is not None else None
            ecmwf_f = c_to_f(ecmwf) if ecmwf is not None else None

            # Baseline features: at minimum GFS, fill in others with GFS if missing
            b_feat = [
                gfs_f,
                icon_f if icon_f is not None else gfs_f,
                gem_f if gem_f is not None else gfs_f,
                ecmwf_f if ecmwf_f is not None else gfs_f,
            ]

            # HRRR features
            h_f = [
                gfs_f,
                icon_f if icon_f is not None else gfs_f,
                gem_f if gem_f is not None else gfs_f,
                ecmwf_f if ecmwf_f is not None else gfs_f,
                hrrr_val if hrrr_val is not None else gfs_f,
            ]

            g_h_f = [gfs_f, hrrr_val if hrrr_val is not None else gfs_f]

            X_baseline.append(b_feat)
            X_hrrr.append(h_f)
            X_hrrr_gfs_only.append(g_h_f)
            y.append(actual)
            dates_used.append(d)

        if len(y) < 60:
            print(f"  SKIP: Only {len(y)} valid days (need ≥60)")
            continue

        X_b = np.array(X_baseline)
        X_h = np.array(X_hrrr)
        X_g_h = np.array(X_hrrr_gfs_only)
        y_a = np.array(y)

        # Time split: last 180 days OOS (matching gate methodology)
        split_idx = max(len(y_a) - 180, int(len(y_a) * 0.75))

        X_b_train, X_b_test = X_b[:split_idx], X_b[split_idx:]
        X_h_train, X_h_test = X_h[:split_idx], X_h[split_idx:]
        X_g_h_train, X_g_h_test = X_g_h[:split_idx], X_g_h[split_idx:]
        y_train, y_test = y_a[:split_idx], y_a[split_idx:]

        # Also try 75/25 split
        split_75 = int(len(y_a) * 0.75)

        # Train RidgeCV models
        alphas = [10**i for i in range(-3, 4)]

        # Baseline (4-model)
        scaler_b = StandardScaler()
        X_b_train_s = scaler_b.fit_transform(X_b_train)
        X_b_test_s = scaler_b.transform(X_b_test)
        ridge_b, alpha_b = train_ridge_cv(X_b_train_s, y_train, alphas)
        pred_b = ridge_b.predict(X_b_test_s)
        mae_b, n_b = compute_mae(y_test, pred_b)

        # HRRR-enhanced (5-model)
        scaler_h = StandardScaler()
        X_h_train_s = scaler_h.fit_transform(X_h_train)
        X_h_test_s = scaler_h.transform(X_h_test)
        ridge_h, alpha_h = train_ridge_cv(X_h_train_s, y_train, alphas)
        pred_h = ridge_h.predict(X_h_test_s)
        mae_h, n_h = compute_mae(y_test, pred_h)

        # GFS+HRRR only (2-model)
        scaler_g_h = StandardScaler()
        X_g_h_train_s = scaler_g_h.fit_transform(X_g_h_train)
        X_g_h_test_s = scaler_g_h.transform(X_g_h_test)
        ridge_g_h, alpha_g_h = train_ridge_cv(X_g_h_train_s, y_train, alphas)
        pred_g_h = ridge_g_h.predict(X_g_h_test_s)
        mae_g_h, n_g_h = compute_mae(y_test, pred_g_h)

        # Also compute: simple average of available models (no training)
        # Baseline avg
        baseline_avg_test = np.mean(X_b_test, axis=1)
        mae_b_avg, _ = compute_mae(y_test, baseline_avg_test)

        # HRRR avg
        hrrr_avg_test = np.mean(X_h_test, axis=1)
        mae_h_avg, _ = compute_mae(y_test, hrrr_avg_test)

        # Print results
        print(f"  N train={len(y_train)}, N test={len(y_test)}")
        print(f"  BASELINE (4-model Ridge): MAE={mae_b:.4f}°F (n={n_b})")
        print(f"  +HRRR (5-model Ridge):    MAE={mae_h:.4f}°F (n={n_h})  Δ={mae_b - mae_h:+.4f}")
        print(f"  GFS+HRRR Ridge:           MAE={mae_g_h:.4f}°F (n={n_g_h})")
        print(f"  Baseline avg:             MAE={mae_b_avg:.4f}°F")
        print(f"  HRRR avg:                 MAE={mae_h_avg:.4f}°F")

        # Store results
        results.append({
            "station": station_code,
            "city": city_name,
            "n_train": len(y_train),
            "n_test": len(y_test),
            "baseline_mae": round(mae_b, 4) if mae_b else None,
            "hrrr_mae": round(mae_h, 4) if mae_h else None,
            "gfs_hrrr_mae": round(mae_g_h, 4) if mae_g_h else None,
            "mae_improvement": round(mae_b - mae_h, 4) if mae_b and mae_h else None,
            "improvement_pct": round((mae_b - mae_h) / mae_b * 100, 2) if mae_b and mae_h and mae_b > 0 else None,
            "baseline_avg_mae": round(mae_b_avg, 4) if mae_b_avg else None,
            "hrrr_avg_mae": round(mae_h_avg, 4) if mae_h_avg else None,
            "ridge_b_alpha": alpha_b,
            "ridge_h_alpha": alpha_h,
        })

    return results


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------
def main():
    print("=" * 65)
    print("HRRR Ensemble Integration Analysis")
    print("=" * 65)

    # Step 1: Fetch HRRR data
    print("\n--- Step 1: Fetching HRRR historical daily max temperatures ---")
    hrrr_file = OUTPUT_DIR / "hrrr_data_raw.csv"
    if hrrr_file.exists():
        print("HRRR data already exists. Loading from cache...")
        hrrr_data = {}
        with open(hrrr_file, "r") as f:
            reader = csv.DictReader(f)
            for row in reader:
                sc = row["station"]
                if sc not in hrrr_data:
                    hrrr_data[sc] = {}
                hrrr_data[sc][row["date"]] = float(row["temp_f"])
        print(f"  Loaded {sum(len(v) for v in hrrr_data.values())} datapoints across {len(hrrr_data)} cities")
    else:
        hrrr_data = fetch_all_cities()
        # Save raw data
        with open(hrrr_file, "w", newline="") as f:
            writer = csv.writer(f)
            writer.writerow(["station", "date", "temp_f"])
            for sc, dates in sorted(hrrr_data.items()):
                for d, t in sorted(dates.items()):
                    writer.writerow([sc, d, t])
        total = sum(len(v) for v in hrrr_data.values())
        print(f"\nSaved {total} HRRR datapoints to {hrrr_file}")

    # Step 2: Load ECMWF archive data
    print("\n--- Step 2: Loading ECMWF archive data (4-model ensemble) ---")
    ecmwf_data = load_ecmwf_archive()
    total_ecmwf = sum(len(v) for v in ecmwf_data.values())
    print(f"  Total: {total_ecmwf} datapoints across {len(ecmwf_data)} cities")

    # Step 3: Run ensemble analysis
    print("\n--- Step 3: Running ensemble comparison analysis ---")
    results = run_ensemble_analysis(hrrr_data, ecmwf_data, None)

    # Step 4: Save results
    print("\n--- Step 4: Saving results ---")

    results_file = OUTPUT_DIR / "ensemble_results.csv"
    if results:
        fieldnames = results[0].keys()
        with open(results_file, "w", newline="") as f:
            writer = csv.DictWriter(f, fieldnames=fieldnames)
            writer.writeheader()
            writer.writerows(results)
        print(f"  Saved to {results_file}")

        # Summary
        print("\n--- Summary ---")
        improvements = [r for r in results if r["mae_improvement"] is not None]
        n_improved = sum(1 for r in improvements if r["mae_improvement"] > 0)
        n_worsened = sum(1 for r in improvements if r["mae_improvement"] < 0)
        mean_imp = np.mean([r["mae_improvement"] for r in improvements]) if improvements else 0

        print(f"  Cities with HRRR improvement: {n_improved}/{len(improvements)}")
        print(f"  Cities with HRRR degradation:  {n_worsened}/{len(improvements)}")
        print(f"  Mean MAE improvement:          {mean_imp:.4f}°F")

        best = max(improvements, key=lambda r: r["mae_improvement"])
        worst = min(improvements, key=lambda r: r["mae_improvement"])
        print(f"  Best improvement: {best['station']} ({best['city']}) Δ={best['mae_improvement']:.4f}°F")
        print(f"  Worst:            {worst['station']} ({worst['city']}) Δ={worst['mae_improvement']:.4f}°F")

        # Check falsification criteria
        cities_with_01 = sum(1 for r in improvements if r["mae_improvement"] >= 0.10)
        print(f"\n  Falsification check #1 (≥0.10°F improvement): {cities_with_01}/{len(improvements)} cities pass")
        if cities_with_01 >= 3:
            print("  ✓ HYPOTHESIS SUPPORTED — ≥3 cities show ≥0.10°F improvement")
        else:
            print("  ✗ HYPOTHESIS NOT SUPPORTED — Fewer than 3 cities show ≥0.10°F improvement")

    else:
        print("  WARNING: No results generated!")
        results_file = None

    print("\nDone.")
    return results_file


if __name__ == "__main__":
    main()
