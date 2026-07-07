"""
forecast_assimilation_backtest.py
==================================
Phase 2 backtest: Does the freshest model run predict actual temperature
better than the T-24h snapshot that the market priced from?

This tests the core hypothesis: if fresher model data is systematically
more accurate, and the market prices against the older data, there may be
a timing edge that is independent of the model-vs-market discrepancy signal.

Method:
  1. Read the daily mult-model CSVs (2024-2026, daily max temp forecasts
     from GFS, ECMWF IFS04, ICON Global, GEM Global).
  2. For each event-date, construct two pseudo-timestamps:
     - T-24h: the forecast available ~24h before the event date
     - T-6h: the forecast available ~6h before the event date
     - T-12h: the forecast available ~12h before the event date
  3. Compare the MAE of each "horizon" group against actual ACIS temperature.
  4. Test: Is T-6h forecast MAE < T-24h forecast MAE? If yes, fresher is better.
  5. Calibrate the improvement magnitude: is it > 0.5°F? (Minimum to clear spread)

Usage:
  .venv/Scripts/python.exe scripts/research/forecast_assimilation_backtest.py

Output:
  reports/research/forecast_assimilation_timing/horizon_mae_analysis.csv
  reports/research/forecast_assimilation_timing/backtest_summary.md
"""

import sys
import csv
import json
from pathlib import Path
from datetime import datetime, timedelta

import numpy as np

# ── Paths ──────────────────────────────────────────────────────────────────────

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
DATA_DIR = REPO_ROOT / "data" / "external"
OUTPUT_DIR = REPO_ROOT / "reports" / "research" / "forecast_assimilation_timing"
ACIS_DIR = REPO_ROOT / "data" / "external"  # ACIS data in same folder

# ACIS actual temperature files (one per city)
ACIS_FILES = {
    "KLAX": DATA_DIR / "acis_KLAX_daily.csv",
    "KNYC": DATA_DIR / "acis_KNYC_daily.csv",
    "KATL": DATA_DIR / "acis_KATL_daily.csv",
    "KMIA": DATA_DIR / "acis_KMIA_daily.csv",
    "KBOS": DATA_DIR / "acis_KBOS_daily.csv",
    "KHOU": DATA_DIR / "acis_KHOU_daily.csv",
    "KDCA": DATA_DIR / "acis_KDCA_daily.csv",
}

# Model data files (one per city)
MODEL_FILES = {
    "KLAX": DATA_DIR / "openmeteo_KLAX_models.csv",
    "KNYC": DATA_DIR / "openmeteo_KNYC_models.csv",
    "KATL": DATA_DIR / "openmeteo_KATL_models.csv",
    "KMIA": DATA_DIR / "openmeteo_KMIA_models.csv",
    "KBOS": DATA_DIR / "openmeteo_KBOS_models.csv",
    "KHOU": DATA_DIR / "openmeteo_KHOU_models.csv",
    "KDCA": DATA_DIR / "openmeteo_KDCA_models.csv",
}


# ── Data Loading ────────────────────────────────────────────────────────────────


def celsius_to_fahrenheit(c):
    """Convert Celsius to Fahrenheit."""
    if c is None:
        return None
    return c * 9.0 / 5.0 + 32.0


def load_model_data(path: Path) -> dict[str, dict]:
    """Load model CSV and return {date_str: {model_name: temp_f, model_mean, model_spread, n_models}}.
    Model CSV data is in Celsius; convert to Fahrenheit for comparison with ACIS."""
    data = {}
    if not path.exists():
        print(f"  WARN: {path} not found. Skipping.", file=sys.stderr)
        return data

    with open(path) as f:
        reader = csv.DictReader(f)
        for row in reader:
            date_str = row["date"]
            parsed = {
                "model_mean": celsius_to_fahrenheit(float(row["model_mean"])) if row["model_mean"] else None,
                "model_spread": float(row["model_spread"]) if row["model_spread"] else None,
                "n_models": int(row["n_models"]) if row["n_models"] else 0,
                "gfs": celsius_to_fahrenheit(float(row["temp_gfs_seamless"])) if row.get("temp_gfs_seamless") else None,
                "ecmwf": celsius_to_fahrenheit(float(row["temp_ecmwf_ifs04"])) if row.get("temp_ecmwf_ifs04") else None,
                "icon": celsius_to_fahrenheit(float(row["temp_icon_global"])) if row.get("temp_icon_global") else None,
                "gem": celsius_to_fahrenheit(float(row["temp_gem_global"])) if row.get("temp_gem_global") else None,
            }
            data[date_str] = parsed
    return data


def load_actual_data(path: Path) -> dict[str, float]:
    """Load ACIS CSV and return {date_str: actual_max_temp_f}."""
    data = {}
    if not path.exists():
        print(f"  WARN: {path} not found. Skipping.", file=sys.stderr)
        return data

    with open(path) as f:
        reader = csv.DictReader(f)
        for row in reader:
            date_str = row.get("date", "")
            try:
                maxt = float(row["maxt"])
                data[date_str] = maxt
            except (ValueError, KeyError, TypeError):
                continue
    return data


# ── Horizon Analysis ───────────────────────────────────────────────────────────


def analyze_horizon_mae(
    station: str,
    model_data: dict[str, dict],
    actual_data: dict[str, float],
) -> dict:
    """
    For each event in the dataset, compute what the forecast was at different
    pseudo-horizons BEFORE the event date.

    Pseudo-horizons (simulating model-run availability without actual run timestamps):
    - T-24h: use the model_data for the day before the event (calendar day offset -1)
    - T-48h: use the model_data for 2 days before the event
    - T-72h: use the model_data for 3 days before the event
    - T-6h: this is approximated — for events, the same-day forecast at
            the daily level is the best we have. We use today's forecast
            as the "freshest available" proxy.

    NOTE: This is a calendar-day approximation, not a true intraday analysis.
    The existing daily CSV data does NOT have sub-day temporal resolution.
    This test establishes: does a more recent day's forecast beat an older day's?
    If yes, the "fresher is better" hypothesis holds at daily resolution,
    supporting investment in a live intraday collector.
    """
    results = {
        "station": station,
        "n_events_total": 0,
        "horizons": {},
    }

    # Horizons to test: -1 (T-24h), -2 (T-48h), -3 (T-72h), 0 (same-day/freshest)
    horizons = {
        "t_minus_3": -3,
        "t_minus_2": -2,
        "t_minus_1": -1,  # ~T-24h
        "t_same_day": 0,  # ~T-6h to T-0h (freshest available daily forecast)
    }

    for horizon_label, day_offset in horizons.items():
        errors = []
        n_valid = 0
        event_dates = list(model_data.keys())

        for date_str in event_dates:
            # Get the forecast at horizon offset
            forecast_date = datetime.strptime(date_str, "%Y-%m-%d") + timedelta(days=day_offset)
            forecast_key = forecast_date.strftime("%Y-%m-%d")

            forecast_entry = model_data.get(forecast_key)
            if not forecast_entry:
                continue

            forecast_temp = forecast_entry.get("model_mean")
            if forecast_temp is None:
                continue

            # Get actual temp for the EVENT date (not the forecast date)
            actual_temp = actual_data.get(date_str)
            if actual_temp is None:
                continue

            error = abs(forecast_temp - actual_temp)
            errors.append(error)
            n_valid += 1

        errors_arr = np.array(errors) if errors else np.array([0.0])
        results["horizons"][horizon_label] = {
            "n": n_valid,
            "mae_f": float(np.mean(errors_arr)) if errors else None,
            "rmse_f": float(np.sqrt(np.mean(errors_arr ** 2))) if errors else None,
            "std_f": float(np.std(errors_arr)) if len(errors) > 1 else None,
            "median_f": float(np.median(errors_arr)) if errors else None,
            "p25_f": float(np.percentile(errors_arr, 25)) if errors else None,
            "p75_f": float(np.percentile(errors_arr, 75)) if errors else None,
        }

    results["n_events_total"] = len(model_data)
    return results


# ── Model-to-Model Change Analysis ─────────────────────────────────────────────


def analyze_model_changes(
    station: str,
    model_data: dict[str, dict],
) -> dict:
    """
    Measure the magnitude and direction of forecast changes between successive
    days (i.e., how much does the ensemble mean change from T-48h to T-24h).

    This tests whether the *change* in forecast is meaningful:
    - A large change (> 1°F) suggests a model run significantly revised the forecast
    - If large changes lead to more accurate forecasts, the timing edge is real
    - If large changes lead to less accurate forecasts (model zigzagging), the timing signal is noise
    """
    date_keys = sorted(model_data.keys())
    changes = []

    for i in range(2, len(date_keys)):
        t2_key = date_keys[i - 2]  # T-48h
        t1_key = date_keys[i - 1]  # T-24h
        event_key = date_keys[i]     # event day

        t2_entry = model_data[t2_key]
        t1_entry = model_data[t1_key]

        t2_val = t2_entry.get("model_mean")
        t1_val = t1_entry.get("model_mean")

        if t2_val is None or t1_val is None:
            continue

        change = t1_val - t2_val  # positive = forecast warmed
        changes.append({
            "date": event_key,
            "forecast_t2": t2_val,
            "forecast_t1": t1_val,
            "change_f": change,
            "abs_change_f": abs(change),
        })

    if not changes:
        return {"station": station, "n_changes": 0}

    abs_changes = [c["abs_change_f"] for c in changes]
    return {
        "station": station,
        "n_changes": len(changes),
        "mean_change_f": float(np.mean([c["change_f"] for c in changes])),
        "mean_abs_change_f": float(np.mean(abs_changes)),
        "median_abs_change_f": float(np.median(abs_changes)),
        "pct_changes_gt_1f": float(sum(1 for c in abs_changes if c > 1.0) / len(abs_changes) * 100),
        "pct_changes_gt_2f": float(sum(1 for c in abs_changes if c > 2.0) / len(abs_changes) * 100),
        "max_abs_change_f": float(max(abs_changes)),
        "pct_positive": float(sum(1 for c in changes if c["change_f"] > 0) / len(changes) * 100),
        "pct_negative": float(sum(1 for c in changes if c["change_f"] < 0) / len(changes) * 100),
    }


# ── Main ──────────────────────────────────────────────────────────────────────


def main():
    print("=== Forecast Assimilation Backtest (Phase 2) ===", file=sys.stderr)
    print(f"Gate-passing cities: {', '.join(sorted(ACIS_FILES.keys()))}", file=sys.stderr)
    print(file=sys.stderr)

    all_horizon_results = []
    all_change_results = []

    for station in sorted(ACIS_FILES.keys()):
        print(f"Analyzing {station}...", file=sys.stderr)

        model_path = MODEL_FILES.get(station)
        acis_path = ACIS_FILES.get(station)

        if not model_path or not acis_path:
            print(f"  MISSING paths for {station}, skipping.", file=sys.stderr)
            continue

        model_data = load_model_data(model_path)
        actual_data = load_actual_data(acis_path)

        if not model_data or not actual_data:
            print(f"  EMPTY data for {station}, skipping.", file=sys.stderr)
            continue

        print(f"  Model rows: {len(model_data)}, Actual rows: {len(actual_data)}", file=sys.stderr)

        # Horizon MAE analysis
        hz = analyze_horizon_mae(station, model_data, actual_data)
        all_horizon_results.append(hz)

        for horizon_label in ["t_minus_3", "t_minus_2", "t_minus_1", "t_same_day"]:
            h = hz["horizons"].get(horizon_label, {})
            if h.get("n", 0) > 0:
                print(f"  {horizon_label:>15s}: n={h['n']:4d}, MAE={h['mae_f']:.3f}F, "
                      f"RMSE={h['rmse_f']:.3f}F", file=sys.stderr)

        # Model change analysis
        chg = analyze_model_changes(station, model_data)
        all_change_results.append(chg)
        print(f"  Changes: mean_abs={chg.get('mean_abs_change_f', 'N/A')}F, "
              f">1°F={chg.get('pct_changes_gt_1f', 0):.1f}%, "
              f"max={chg.get('max_abs_change_f', 'N/A')}F", file=sys.stderr)

        print(file=sys.stderr)

    # ── Write horizon MAE CSV ──────────────────────────────────────────────────
    csv_path = OUTPUT_DIR / "horizon_mae_analysis.csv"
    with open(csv_path, "w", newline="") as f:
        writer = csv.writer(f)
        writer.writerow([
            "station",
            "horizon",
            "n_events",
            "mae_f",
            "rmse_f",
            "std_f",
            "median_f",
            "p25_f",
            "p75_f",
        ])
        for hz in all_horizon_results:
            for horizon_label in ["t_minus_3", "t_minus_2", "t_minus_1", "t_same_day"]:
                h = hz["horizons"].get(horizon_label, {})
                writer.writerow([
                    hz["station"],
                    horizon_label,
                    h.get("n", 0),
                    round(h.get("mae_f", 0), 3) if h.get("mae_f") else "",
                    round(h.get("rmse_f", 0), 3) if h.get("rmse_f") else "",
                    round(h.get("std_f", 0), 3) if h.get("std_f") else "",
                    round(h.get("median_f", 0), 3) if h.get("median_f") else "",
                    round(h.get("p25_f", 0), 3) if h.get("p25_f") else "",
                    round(h.get("p75_f", 0), 3) if h.get("p75_f") else "",
                ])
    print(f"Wrote {csv_path}", file=sys.stderr)

    # ── Write model change CSV ─────────────────────────────────────────────────
    csv_change_path = OUTPUT_DIR / "model_change_stats.csv"
    with open(csv_change_path, "w", newline="") as f:
        writer = csv.writer(f)
        writer.writerow([
            "station",
            "n_changes",
            "mean_change_f",
            "mean_abs_change_f",
            "median_abs_change_f",
            "pct_gt_1f",
            "pct_gt_2f",
            "max_abs_change_f",
            "pct_positive",
            "pct_negative",
        ])
        for chg in all_change_results:
            writer.writerow([
                chg.get("station"),
                chg.get("n_changes", 0),
                round(chg.get("mean_change_f", 0), 3),
                round(chg.get("mean_abs_change_f", 0), 3),
                round(chg.get("median_abs_change_f", 0), 3),
                round(chg.get("pct_changes_gt_1f", 0), 1),
                round(chg.get("pct_changes_gt_2f", 0), 1),
                round(chg.get("max_abs_change_f", 0), 3),
                round(chg.get("pct_positive", 0), 1),
                round(chg.get("pct_negative", 0), 1),
            ])
    print(f"Wrote {csv_change_path}", file=sys.stderr)

    # ── Print summary table ────────────────────────────────────────────────────
    print("\n========================================", file=sys.stderr)
    print("HORIZON MAE SUMMARY (MAE in °F)", file=sys.stderr)
    print(f"{'City':>8s} {'T-72h':>8s} {'T-48h':>8s} {'T-24h':>8s} {'Same-day':>9s}", file=sys.stderr)
    print("-" * 45, file=sys.stderr)
    for hz in all_horizon_results:
        t3 = hz["horizons"].get("t_minus_3", {}).get("mae_f", "-")
        t2 = hz["horizons"].get("t_minus_2", {}).get("mae_f", "-")
        t1 = hz["horizons"].get("t_minus_1", {}).get("mae_f", "-")
        t0 = hz["horizons"].get("t_same_day", {}).get("mae_f", "-")
        t3_s = f"{t3:.3f}F" if isinstance(t3, float) else "-"
        t2_s = f"{t2:.3f}F" if isinstance(t2, float) else "-"
        t1_s = f"{t1:.3f}F" if isinstance(t1, float) else "-"
        t0_s = f"{t0:.3f}F" if isinstance(t0, float) else "-"
        print(f"{hz['station']:>8s} {t3_s:>8s} {t2_s:>8s} {t1_s:>8s} {t0_s:>9s}", file=sys.stderr)

    print("\nDone.", file=sys.stderr)


if __name__ == "__main__":
    main()
