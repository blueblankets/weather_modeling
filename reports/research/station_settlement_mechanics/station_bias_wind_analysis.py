"""station_bias_wind_analysis.py
================================
Phase 2: Wind-Direction-Partitioned Bias Analysis for All 13 Cities.

Computes the 4-model Ridge ensemble prediction for each city, compares
against ACIS ground truth, fetches hourly wind direction from Open-Meteo
Archive API, partitions residuals by wind quadrant, and produces
station_bias_corrections.json.

Run: python station_bias_wind_analysis.py
"""
import csv
import json
import math
import os
import sys
import time
from collections import defaultdict
from pathlib import Path
from datetime import datetime, date

import numpy as np
import requests

# === Paths ===
ROOT = Path(__file__).resolve().parent.parent.parent.parent  # reports/research/station_settlement_mechanics/ -> repo root
ECMWF_DIR = ROOT / "data" / "external" / "ecmwf_archive"
ACIS_DIR = ROOT / "data" / "external"
COEF_PATH = ROOT / "strategies" / "weather_modeling" / "ridge_coefficients_4model.json"
OUTPUT_DIR = ROOT / "reports" / "research" / "station_settlement_mechanics"
OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

ARCHIVE_URL = "https://archive-api.open-meteo.com/v1/archive"

# 13 cities with lat/lon for Open-Meteo API
CITIES = {
    "KLAX": {"lat": 33.94, "lon": -118.41, "name": "Los Angeles"},
    "KNYC": {"lat": 40.78, "lon": -73.97, "name": "New York Central Park"},
    "KORD": {"lat": 41.98, "lon": -87.90, "name": "Chicago O'Hare"},
    "KDCA": {"lat": 38.85, "lon": -77.04, "name": "Washington DC"},
    "KBOS": {"lat": 42.36, "lon": -71.01, "name": "Boston"},
    "KDEN": {"lat": 39.74, "lon": -104.99, "name": "Denver"},
    "KPHX": {"lat": 33.45, "lon": -112.07, "name": "Phoenix"},
    "KMIA": {"lat": 25.76, "lon": -80.19, "name": "Miami"},
    "KSFO": {"lat": 37.62, "lon": -122.38, "name": "San Francisco"},
    "KSEA": {"lat": 47.45, "lon": -122.31, "name": "Seattle"},
    "KATL": {"lat": 33.64, "lon": -84.43, "name": "Atlanta"},
    "KHOU": {"lat": 29.99, "lon": -95.34, "name": "Houston"},
    "KPHL": {"lat": 39.95, "lon": -75.17, "name": "Philadelphia"},
}

QUADRANTS = [
    ("N", 337.5, 360.0, 0.0, 22.5),
    ("NE", 22.5, 67.5),
    ("E", 67.5, 112.5),
    ("SE", 112.5, 157.5),
    ("S", 157.5, 202.5),
    ("SW", 202.5, 247.5),
    ("W", 247.5, 292.5),
    ("NW", 292.5, 337.5),
]

def quadrant_label(deg):
    for label, *bounds in QUADRANTS:
        if len(bounds) == 2:
            lo, hi = bounds
            if lo <= deg < hi:
                return label
        else:
            # N spans 337.5-360 and 0-22.5
            if deg >= bounds[0] or deg < bounds[-1]:
                return label
    return None

def circular_mean(degrees):
    if not degrees:
        return None
    rad = np.radians(degrees)
    x = np.mean(np.sin(rad))
    y = np.mean(np.cos(rad))
    return np.degrees(np.arctan2(x, y)) % 360

def circular_variance(degrees):
    if not degrees or len(degrees) < 2:
        return 1.0
    rad = np.radians(degrees)
    x = np.mean(np.sin(rad))
    y = np.mean(np.cos(rad))
    r = np.sqrt(x**2 + y**2)
    return 1.0 - r

def fetch_hourly_wind(station, lat, lon, start_date, end_date):
    params = {
        "latitude": lat,
        "longitude": lon,
        "start_date": start_date,
        "end_date": end_date,
        "hourly": "winddirection_10m,windspeed_10m",
        "timezone": "UTC",
        "windspeed_unit": "mph",
    }
    for attempt in range(3):
        try:
            r = requests.get(ARCHIVE_URL, params=params, timeout=60)
            if r.status_code == 200:
                return r.json()
            print(f"  {station}: HTTP {r.status_code} — retry ({attempt+1}/3)", file=sys.stderr)
        except Exception as e:
            print(f"  {station}: {e} — retry ({attempt+1}/3)", file=sys.stderr)
        time.sleep(2 ** attempt)
    return None

def load_models_data(station):
    path = ECMWF_DIR / f"{station}_ecmwf.csv"
    if not path.exists():
        print(f"  WARNING: {path} not found", file=sys.stderr)
        return {}
    data = {}
    with open(path, encoding="utf-8") as f:
        reader = csv.DictReader(f)
        for row in reader:
            data[row["date"]] = row
    return data

def load_acis_data(station):
    path = ACIS_DIR / f"acis_{station}_daily.csv"
    if not path.exists():
        print(f"  WARNING: {path} not found", file=sys.stderr)
        return {}
    data = {}
    with open(path, encoding="utf-8") as f:
        reader = csv.DictReader(f)
        for row in reader:
            try:
                data[row["date"]] = float(row["maxt"])
            except (ValueError, KeyError):
                continue
    return data

def load_coefficients():
    if not COEF_PATH.exists():
        print(f"  ERROR: {COEF_PATH} not found", file=sys.stderr)
        return {}
    with open(COEF_PATH) as f:
        return json.load(f)

def ridge_predict_c(row, coefs):
    """Compute Ridge ensemble prediction in F from available model temperatures.
    The model data in the CSV is in °C but the coefficients were trained on °F data.
    Converts model temps to °F before applying coefficients."""
    model_keys = {"gfs": "temp_gfs_seamless", "icon": "temp_icon_global",
                  "gem": "temp_gem_global", "ecmwf": "temp_ecmwf_ifs025"}
    values = []
    for key, col in model_keys.items():
        w = coefs.get(key, 0)
        v_str = row.get(col, "")
        if v_str is None or v_str.strip() == "":
            continue  # skip missing models
        v_c = float(v_str)
        v_f = v_c * 9.0 / 5.0 + 32.0  # convert °C to °F
        values.append(v_f * w)
    if not values:
        return None
    values.append(coefs.get("intercept", 0))
    return sum(values)  # returns prediction in °F

def c_to_f(c):
    return c * 9.0 / 5.0 + 32.0


def main():
    print("=" * 70)
    print("STATION-SPECIFIC SETTLEMENT MECHANICS — PHASE 2")
    print("Wind-Direction-Partitioned Bias Analysis")
    print(f"Date: {datetime.now().strftime('%Y-%m-%d %H:%M')}")
    print(f"Cities: {', '.join(sorted(CITIES.keys()))}")
    print("=" * 70)

    coefs_all = load_coefficients()
    if not coefs_all:
        print("ERROR: No coefficients loaded. Aborting.")
        return

    all_results = {}
    all_corrections = {}

    for station in sorted(CITIES.keys()):
        info = CITIES[station]
        print(f"\n{'─' * 70}")
        print(f"  {station} ({info['name']})")

        models_data = load_models_data(station)
        acis_data = load_acis_data(station)
        print(f"  Models: {len(models_data)} days  |  ACIS: {len(acis_data)} days")

        coefs = coefs_all.get(station)
        if not coefs:
            print(f"  WARNING: No coefficients for {station}")
            coefs = {"gfs": 1.0, "icon": 0, "gem": 0, "ecmwf": 0, "intercept": 0}

        residuals_daily = {}
        for date_str, row in models_data.items():
            if date_str not in acis_data:
                continue
            pred_f = ridge_predict_c(row, coefs)
            if pred_f is None:
                continue
            acis_f = acis_data[date_str]
            residual_f = acis_f - pred_f
            residuals_daily[date_str] = {
                "pred_c": None,
                "pred_f": round(pred_f, 2),
                "acis_f": acis_f,
                "residual_f": round(residual_f, 2),
            }

        print(f"  Matched dates: {len(residuals_daily)}")

        if not residuals_daily:
            print(f"  SKIP: No matched data for {station}")
            continue

        dates_list = sorted(residuals_daily.keys())
        start = dates_list[0]
        end = dates_list[-1]

        print(f"  Fetching hourly wind ({start} to {end})...")
        wind_json = fetch_hourly_wind(station, info["lat"], info["lon"], start, end)
        if not wind_json or "hourly" not in wind_json:
            print(f"  FAILED: No wind data for {station}")
            continue

        hourly = wind_json["hourly"]
        times = hourly.get("time", [])
        wd_vals = hourly.get("winddirection_10m", [])
        ws_vals = hourly.get("windspeed_10m", [])

        wind_by_date = {}
        for i, t in enumerate(times):
            d = t[:10]
            if d >= start and d <= end:
                if d not in wind_by_date:
                    wind_by_date[d] = {"dirs": [], "speeds": []}
                if i < len(wd_vals) and wd_vals[i] is not None:
                    wind_by_date[d]["dirs"].append(float(wd_vals[i]))
                if i < len(ws_vals) and ws_vals[i] is not None:
                    wind_by_date[d]["speeds"].append(float(ws_vals[i]))

        quadrant_residuals = defaultdict(list)
        calm_residuals = []
        high_var_residuals = []
        quadrant_days = defaultdict(int)

        aligned = 0
        skipped_calm = 0
        skipped_var = 0

        for date_str in dates_list:
            if date_str not in wind_by_date:
                continue
            wd = wind_by_date[date_str]
            resid = residuals_daily[date_str]["residual_f"]

            if len(wd["dirs"]) < 6 or len(wd["speeds"]) < 6:
                continue

            mean_speed = np.mean(wd["speeds"])
            if mean_speed < 3.0:
                calm_residuals.append(resid)
                skipped_calm += 1
                continue

            mean_dir = circular_mean(wd["dirs"])
            if mean_dir is None:
                continue

            cvar = circular_variance(wd["dirs"])
            if cvar > 0.5:
                high_var_residuals.append(resid)
                skipped_var += 1
                continue

            qlabel = quadrant_label(mean_dir)
            if qlabel:
                quadrant_residuals[qlabel].append(resid)
                quadrant_days[qlabel] += 1
                aligned += 1

        print(f"  Aligned: {aligned}d  |  Calm(<3mph): {skipped_calm}d  |  High-var: {skipped_var}d")

        quadrant_stats = {}
        for qlabel in ["N", "NE", "E", "SE", "S", "SW", "W", "NW"]:
            resids = quadrant_residuals.get(qlabel, [])
            if len(resids) < 5:
                quadrant_stats[qlabel] = {"n": len(resids), "mean_bias_F": None, "std_bias_F": None, "reliable": False}
                continue
            mean_b = np.mean(resids)
            std_b = np.std(resids)
            t_stat = mean_b / (std_b / math.sqrt(len(resids))) if std_b > 0 else 0
            quadrant_stats[qlabel] = {
                "n": len(resids),
                "mean_bias_F": round(mean_b, 3),
                "std_bias_F": round(std_b, 3),
                "t_stat": round(float(t_stat), 2),
                "reliable": bool(abs(t_stat) > 1.96 and len(resids) >= 10),
            }

        all_resids = [residuals_daily[d]["residual_f"] for d in residuals_daily]
        overall_mean_bias = float(np.mean(all_resids)) if all_resids else 0
        overall_mae = float(np.mean([abs(r) for r in all_resids])) if all_resids else 0
        overall_rmse = float(math.sqrt(np.mean([r**2 for r in all_resids]))) if all_resids else 0

        calm_mean = float(np.mean(calm_residuals)) if calm_residuals else None
        highvar_mean = float(np.mean(high_var_residuals)) if high_var_residuals else None

        # R²: fraction of residual variance explained by quadrant
        valid_quads = {q: s for q, s in quadrant_stats.items() if s["mean_bias_F"] is not None}
        if len(valid_quads) >= 3 and aligned > 30:
            grand_mean = np.mean([s["mean_bias_F"] for s in valid_quads.values()])
            ss_between = sum(s["n"] * (s["mean_bias_F"] - grand_mean)**2 for s in valid_quads.values())
            ss_total = sum((r - grand_mean)**2 for r in all_resids) if all_resids else 0
            r_squared = ss_between / ss_total if ss_total > 0 else 0
        else:
            r_squared = None

        print(f"  Overall: bias={overall_mean_bias:+.3f}F  MAE={overall_mae:.3f}F  RMSE={overall_rmse:.3f}F")
        if r_squared is not None:
            print(f"  R²(quadrant): {r_squared:.4f}")
        for ql in ["N", "NE", "E", "SE", "S", "SW", "W", "NW"]:
            s = quadrant_stats[ql]
            if s["mean_bias_F"] is not None:
                flag = " [SIG]" if s["reliable"] else ""
                print(f"    {ql:4s}: bias={s['mean_bias_F']:+.3f}F  n={s['n']:3d}  std={s['std_bias_F']:.3f}F{flag}")
        if calm_mean is not None:
            print(f"    Calm: bias={calm_mean:+.3f}F  n={len(calm_residuals)}")
        if highvar_mean is not None:
            print(f"    Hi-Var: bias={highvar_mean:+.3f}F  n={len(high_var_residuals)}")

        # Temporal consistency: 2024 vs 2025-2026
        dates_2024 = [d for d in residuals_daily if d.startswith("2024")]
        dates_2025 = [d for d in residuals_daily if d.startswith("2025") or d.startswith("2026")]
        consistency = {}
        for ql in ["N", "NE", "E", "SE", "S", "SW", "W", "NW"]:
            resids_2024 = []
            resids_2025 = []
            for d in dates_2024:
                if d in wind_by_date:
                    wd = wind_by_date[d]
                    if len(wd["dirs"]) >= 6 and len(wd["speeds"]) >= 6:
                        ms = np.mean(wd["speeds"])
                        md = circular_mean(wd["dirs"])
                        if ms >= 3 and md is not None and circular_variance(wd["dirs"]) <= 0.5 and quadrant_label(md) == ql:
                            resids_2024.append(residuals_daily[d]["residual_f"])
            for d in dates_2025:
                if d in wind_by_date:
                    wd = wind_by_date[d]
                    if len(wd["dirs"]) >= 6 and len(wd["speeds"]) >= 6:
                        ms = np.mean(wd["speeds"])
                        md = circular_mean(wd["dirs"])
                        if ms >= 3 and md is not None and circular_variance(wd["dirs"]) <= 0.5 and quadrant_label(md) == ql:
                            resids_2025.append(residuals_daily[d]["residual_f"])
            if len(resids_2024) >= 5 and len(resids_2025) >= 5:
                b24 = np.mean(resids_2024)
                b25 = np.mean(resids_2025)
                consistency[ql] = {"2024_bias": round(float(b24), 3), "2025_bias": round(float(b25), 3), "same_sign": bool((b24 > 0) == (b25 > 0))}
            else:
                consistency[ql] = {"2024_bias": None, "2025_bias": None, "same_sign": None}

        consistent_pairs = sum(1 for v in consistency.values() if v.get("same_sign") is True)
        total_pairs = sum(1 for v in consistency.values() if v.get("same_sign") is not None)
        print(f"  Temporal consistency: {consistent_pairs}/{total_pairs} quadrants same-sign 2024→2025")

        # Build corrections from 2024 data only
        corrections_2024 = {}
        for ql in ["N", "NE", "E", "SE", "S", "SW", "W", "NW"]:
            s = quadrant_stats[ql]
            if s["reliable"] and abs(s["mean_bias_F"]) >= 0.3:
                corrections_2024[ql] = s["mean_bias_F"]
            else:
                corrections_2024[ql] = 0.0

        # OOS test on 2025-2026
        oos_uncorrected = []
        oos_corrected = []
        for d in dates_2025:
            if d not in residuals_daily or d not in wind_by_date:
                continue
            wd = wind_by_date[d]
            resid = residuals_daily[d]["residual_f"]
            if len(wd["dirs"]) < 6 or len(wd["speeds"]) < 6:
                continue
            ms = np.mean(wd["speeds"])
            if ms < 3.0:
                continue
            md = circular_mean(wd["dirs"])
            if md is None or circular_variance(wd["dirs"]) > 0.5:
                continue
            ql = quadrant_label(md)
            if ql is None:
                continue
            correction = corrections_2024.get(ql, 0.0)
            oos_uncorrected.append(abs(resid))
            oos_corrected.append(abs(resid - correction))

        if oos_uncorrected:
            mae_before = float(np.mean(oos_uncorrected))
            mae_after = float(np.mean(oos_corrected))
            improvement = mae_before - mae_after
            pct_improvement = (improvement / mae_before) * 100 if mae_before > 0 else 0
            print(f"  OOS MAE (2025-2026): {mae_before:.3f}F → {mae_after:.3f}F  Δ={improvement:+.3f}F ({pct_improvement:+.1f}%)")
        else:
            mae_before = mae_after = improvement = pct_improvement = None
            print(f"  OOS: insufficient data")

        all_results[station] = {
            "overall": {
                "mean_bias_F": round(overall_mean_bias, 3),
                "mae_F": round(overall_mae, 3),
                "rmse_F": round(overall_rmse, 3),
                "n_days": len(all_resids),
                "n_wind_aligned": aligned,
            },
            "quadrants": quadrant_stats,
            "r_squared_quadrant": round(float(r_squared), 4) if r_squared is not None else None,
            "temporal_consistency": {"consistent_pairs": consistent_pairs, "total_pairs": total_pairs},
            "calm_bias_F": round(float(calm_mean), 3) if calm_mean is not None else None,
            "high_var_bias_F": round(float(highvar_mean), 3) if highvar_mean is not None else None,
            "oos_mae_uncorrected": round(float(mae_before), 3) if mae_before is not None else None,
            "oos_mae_corrected": round(float(mae_after), 3) if mae_after is not None else None,
            "oos_improvement_F": round(float(improvement), 3) if improvement is not None else None,
            "oos_improvement_pct": round(float(pct_improvement), 1) if pct_improvement is not None else None,
        }

        useful_corrections = {q: v for q, v in corrections_2024.items() if v != 0.0}
        all_corrections[station] = {
            "quadrant_bias_corrections_F": corrections_2024,
            "overall_mean_bias_F": round(overall_mean_bias, 3),
            "calm_bias_F": round(float(calm_mean), 3) if calm_mean is not None else None,
            "interpretation": {},
        }
        strong_quad = [(q, s) for q, s in quadrant_stats.items()
                       if s.get("reliable") and abs(s.get("mean_bias_F", 0) or 0) >= 0.5]
        if strong_quad:
            signs = ", ".join(f"{q}={s['mean_bias_F']:+.1f}F" for q, s in strong_quad)
            all_corrections[station]["interpretation"]["strong_bias_quadrants"] = signs

    # === Summary ===
    print(f"\n\n{'=' * 70}")
    print("SUMMARY: WIND-DIRECTION-PARTITIONED BIAS RESULTS")
    print(f"{'=' * 70}")
    print(f"\n{'City':6s} {'MAE(F)':8s} {'Bias(F)':8s} {'MaxQ(F)':8s} {'R²':6s} {'OOSΔ(F)':8s} {'SigQ':5s}")
    print(f"{'-' * 70}")
    for station in sorted(CITIES.keys()):
        r = all_results.get(station)
        if not r:
            print(f"{station:6s} {'N/A':>8s}")
            continue
        max_q = max([abs(s.get("mean_bias_F", 0) or 0) for s in r["quadrants"].values()], default=0)
        n_sig = sum(1 for s in r["quadrants"].values() if s.get("reliable"))
        oos_str = f"{r['oos_improvement_F']:+.3f}" if r['oos_improvement_F'] is not None else "N/A"
        r2_str = f"{r['r_squared_quadrant']:.4f}" if r.get('r_squared_quadrant') is not None else "N/A"
        print(f"{station:6s} {r['overall']['mae_F']:>7.3f} {r['overall']['mean_bias_F']:>+7.3f} {max_q:>+7.3f} {r2_str:>6s} {oos_str:>8s} {n_sig:>3d}")

    improved = [(s, r) for s, r in all_results.items() if r.get("oos_improvement_F") is not None and r["oos_improvement_F"] > 0]
    improved.sort(key=lambda x: x[1]["oos_improvement_F"], reverse=True)
    print(f"\nCities improved by wind-direction corrections (OOS):")
    for s, r in improved:
        print(f"  {s}: {r['oos_improvement_F']:+.3f}F ({r['oos_improvement_pct']:+.1f}%) — MAE {r['oos_mae_uncorrected']:.3f}→{r['oos_mae_corrected']:.3f}")

    # === Save outputs ===
    output_path = OUTPUT_DIR / "station_bias_analysis_full.json"
    with open(output_path, "w") as f:
        json.dump(all_results, f, indent=2)
    print(f"\nFull results: {output_path}")

    corrections_path = OUTPUT_DIR / "station_bias_corrections.json"
    with open(corrections_path, "w") as f:
        json.dump(all_corrections, f, indent=2)
    print(f"Bias corrections: {corrections_path}")

    summary_path = OUTPUT_DIR / "wind_bias_summary.csv"
    with open(summary_path, "w", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(["city", "overall_mae_F", "overall_bias_F", "r_squared", "n_sig_quadrants", "oos_improvement_F", "oos_pct"])
        for s in sorted(CITIES.keys()):
            r = all_results.get(s)
            if not r:
                continue
            writer.writerow([
                s, r["overall"]["mae_F"], r["overall"]["mean_bias_F"],
                r.get("r_squared_quadrant", ""),
                sum(1 for q in r["quadrants"].values() if q.get("reliable")),
                r.get("oos_improvement_F", ""),
                r.get("oos_improvement_pct", ""),
            ])
    print(f"Summary CSV: {summary_path}")

    print(f"\n{'=' * 70}")
    print("DONE")
    print(f"{'=' * 70}")

if __name__ == "__main__":
    main()
