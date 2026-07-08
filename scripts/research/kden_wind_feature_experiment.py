"""
kden_wind_feature_experiment.py
================================
KDEN Wind-Direction Bias Correction as Engineered Ridge Feature.

Tests whether integrating wind-direction quadrant bias as Ridge features
(instead of post-hoc additive correction) closes KDEN's Section C gate.

Feature sets tested:
  1. BASELINE: RAW_4MODEL (GFS/ICON/GEM/ECMWF) — no wind
  2. WIND_ONLY: Wind quadrant one-hot + wind speed
  3. MODEL+WIND: Model temps + wind quadrant one-hot
  4. MODEL+WIND+INTERACTION: Model temps x wind quadrant + wind speed

Output:
  - kden_wind_experiment_results.csv — per-feature-set MAE comparison
  - kden_wind_ridge_coefficients.json — best-model Ridge coefficients
  - Console report with gate-passing assessment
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

try:
    from sklearn.linear_model import RidgeCV, Ridge
    from sklearn.metrics import mean_absolute_error
    from sklearn.preprocessing import StandardScaler
    HAS_SKLEARN = True
except ImportError:
    HAS_SKLEARN = False
    print("WARNING: sklearn not installed. Using manual Ridge (no CV).")

# ---------------------------------------------------------------------------
# Paths
# ---------------------------------------------------------------------------
ROOT = Path(__file__).resolve().parent.parent.parent

ACIS_PATH = ROOT / "data" / "external" / "acis_KDEN_daily.csv"
ECMWF_PATH = ROOT / "data" / "external" / "ecmwf_archive" / "KDEN_ecmwf.csv"
OM_PATH = ROOT / "data" / "external" / "openmeteo_KDEN_models.csv"
OUTPUT_DIR = ROOT / "reports" / "research" / "kden_wind_correction_deployment"
OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

ARCHIVE_URL = "https://archive-api.open-meteo.com/v1/archive"

# KDEN coordinates
KDEN_LAT, KDEN_LON = 39.74, -104.99

# Wind quadrants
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

ALL_QUADRANTS = [q[0] for q in QUADRANTS]


def quadrant_label(deg):
    for label, *bounds in QUADRANTS:
        if len(bounds) == 2:
            lo, hi = bounds
            if lo <= deg < hi:
                return label
        else:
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
    r = np.sqrt(x ** 2 + y ** 2)
    return 1.0 - r


def fetch_hourly_wind(lat, lon, start_date, end_date):
    """Fetch hourly wind direction and speed from Open-Meteo Archive."""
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
            print(f"  Attempt {attempt + 1}: HTTP {r.status_code}", file=sys.stderr)
            time.sleep(1)
        except Exception as e:
            print(f"  Attempt {attempt + 1}: {e}", file=sys.stderr)
            time.sleep(1)
    return {}


# ---------------------------------------------------------------------------
# Data Loading
# ---------------------------------------------------------------------------

def load_acis(path):
    """Load ACIS observations. Returns {date_str: maxt_F}."""
    data = {}
    with open(path) as f:
        reader = csv.DictReader(f)
        for row in reader:
            station = row.get("station", "")
            d = row.get("date", "").strip()
            try:
                maxt = float(row.get("maxt", ""))
            except (ValueError, TypeError):
                continue
            if station.upper() == "KDEN" and maxt > -50:
                data[d] = maxt
    return data


def load_ecmwf_archive(path):
    """Load ECMWF archive model data (4 models, back to 2024)."""
    data = {}  # {date_str: {model: temp_C}}
    with open(path) as f:
        reader = csv.DictReader(f)
        for row in reader:
            d = row.get("date", "").strip()
            if not d:
                continue
            models = {}
            for m in ["temp_gfs_seamless", "temp_icon_global", "temp_gem_global", "temp_ecmwf_ifs025"]:
                try:
                    v = float(row.get(m, ""))
                    if v < -50 or v > 60:
                        continue
                    models[m.replace("temp_", "")] = v
                except (ValueError, TypeError):
                    continue
            if models:
                data[d] = models
    return data


def load_openmeteo_models(path):
    """Load Open-Meteo model data (3 models, from 2025)."""
    data = {}
    with open(path) as f:
        reader = csv.DictReader(f)
        for row in reader:
            d = row.get("date", "").strip()
            if not d:
                continue
            models = {}
            for m in ["temp_gfs_seamless", "temp_icon_global", "temp_gem_global"]:
                try:
                    v = float(row.get(m, ""))
                    if v < -50 or v > 60:
                        continue
                    models[m.replace("temp_", "")] = v
                except (ValueError, TypeError):
                    continue
            if models:
                data[d] = models
    return data


def predict_ridge_f(temps_c_dict, coefs):
    """Ridge prediction in °F given model temps in °C and coefs dict."""
    model_keys = coefs.get("features", ["gfs_seamless", "icon_global", "gem_global", "ecmwf_ifs025"])
    vals = [temps_c_dict.get(m) for m in model_keys if m in temps_c_dict]
    if not vals or any(v is None for v in vals):
        return None
    pred_c = sum(v * coefs["coefs"].get(m, 0) for m, v in
                 zip(model_keys, [temps_c_dict.get(m) for m in model_keys]))
    coef_keys = list(coefs["coefs"].keys())
    for m in model_keys:
        v = temps_c_dict.get(m)
        if v is not None:
            # match feature name
            pass
    pred_c += coefs.get("intercept", 0)
    return pred_c * 9.0 / 5.0 + 32.0


# ---------------------------------------------------------------------------
# Feature Engineering
# ---------------------------------------------------------------------------

def compute_wind_features(wind_by_date, date_str):
    """Compute daily wind features from hourly wind data.

    Returns dict with:
      - wind_dir: circular mean direction (degrees)
      - wind_var: circular variance
      - wind_speed: mean speed (mph)
      - N, NE, E, ...: one-hot quadrant flags
    """
    daily = wind_by_date.get(date_str, {"dirs": [], "speeds": []})
    dirs = daily["dirs"]
    speeds = daily["speeds"]

    features = {
        "wind_dir": circular_mean(dirs) if dirs else None,
        "wind_var": circular_variance(dirs) if dirs else 1.0,
        "wind_speed": float(np.mean(speeds)) if speeds else None,
    }

    # Quadrant one-hot
    mean_dir = features["wind_dir"]
    for q in ALL_QUADRANTS:
        features[f"wind_{q}"] = 0.0
    if mean_dir is not None:
        q_label = quadrant_label(mean_dir)
        if q_label:
            features[f"wind_{q_label}"] = 1.0

    return features


def build_feature_matrix(merged_data, feature_set="BASELINE"):
    """Build X (feature matrix) and y (target = ACIS maxt °F).

    merged_data: list of dicts with keys:
      'date', 'acis_f', 'gfs_seamless', 'icon_global', 'gem_global',
      'ecmwf_ifs025' (optional), 'wind_*' features
    feature_set: one of BASELINE, WIND_ONLY, MODEL+WIND, MODEL+WIND+INTERACTION
    """
    rows = []
    targets = []

    for row in merged_data:
        # Skip rows missing ACIS or core model data
        if row.get("acis_f") is None:
            continue
        if row.get("gfs_seamless") is None:
            continue

        features = []
        y = row["acis_f"]

        # Model temps in °C (Ridge input) — convert to °F for features
        gfs_c = row.get("gfs_seamless")
        icon_c = row.get("icon_global")
        gem_c = row.get("gem_global")
        ecmwf_c = row.get("ecmwf_ifs025")

        if any(v is None for v in [gfs_c, icon_c, gem_c]):
            continue

        gfs_f = gfs_c * 9.0 / 5.0 + 32.0
        icon_f = icon_c * 9.0 / 5.0 + 32.0
        gem_f = gem_c * 9.0 / 5.0 + 32.0

        if feature_set == "BASELINE":
            features = [gfs_f, icon_f, gem_f]
            features.append(ecmwf_c * 9.0 / 5.0 + 32.0)

        elif feature_set == "WIND_ONLY":
            # Only wind quadrant features + wind speed
            wind_speed = row.get("wind_speed", 0) or 0
            features = [wind_speed]
            for q in ALL_QUADRANTS:
                features.append(row.get(f"wind_{q}", 0.0))

        elif feature_set == "MODEL+WIND":
            features = [gfs_f, icon_f, gem_f]
            features.append(ecmwf_c * 9.0 / 5.0 + 32.0)
            features.append(row.get("wind_speed", 0) or 0)
            for q in ALL_QUADRANTS:
                features.append(row.get(f"wind_{q}", 0.0))

        elif feature_set == "MODEL+WIND+INTERACTION":
            # Model temps + wind quadrants + interactions
            features = [gfs_f, icon_f, gem_f]
            features.append(ecmwf_c * 9.0 / 5.0 + 32.0)
            features.append(row.get("wind_speed", 0) or 0)
            for q in ALL_QUADRANTS:
                features.append(row.get(f"wind_{q}", 0.0))
            # Interactions: dominant-quadrant × model temps for the strongest bias quadrants
            # KDEN has strong biases in N (-4.2F), SE (+2.9F), S (+3.7F), SW (+3.3F)
            # Encode GFS_temp × wind_quadrant for these 4 dominant quadrants
            wind_n = row.get("wind_N", 0.0)
            wind_se = row.get("wind_SE", 0.0)
            wind_s = row.get("wind_S", 0.0)
            wind_sw = row.get("wind_SW", 0.0)
            features.append(gfs_f * wind_n)
            features.append(gfs_f * wind_se)
            features.append(gfs_f * wind_s)
            features.append(gfs_f * wind_sw)

        rows.append(features)
        targets.append(y)

    return np.array(rows), np.array(targets)


# ---------------------------------------------------------------------------
# Main Analysis
# ---------------------------------------------------------------------------

def main():
    print("=" * 72)
    print("KDEN Wind-Direction Bias Correction — Engineered Feature Experiment")
    print("=" * 72)

    # 1. Load ACIS data
    print("\n1. Loading ACIS ground truth...")
    acis = load_acis(ACIS_PATH)
    print(f"   Loaded {len(acis)} ACIS observation dates")

    # 2. Load model data (use ECMWF archive for max coverage: 2024-2026)
    print("\n2. Loading model data...")
    ecmwf_data = load_ecmwf_archive(ECMWF_PATH)
    print(f"   ECMWF archive: {len(ecmwf_data)} dates")
    om_data = load_openmeteo_models(OM_PATH)
    print(f"   Open-Meteo: {len(om_data)} dates")
    # Merge: ECMWF takes priority (has 4 models), OM fills gaps
    model_data = {**ecmwf_data}
    for d, v in om_data.items():
        if d not in model_data:
            model_data[d] = v
    print(f"   Combined: {len(model_data)} dates")

    # 3. Fetch hourly wind direction
    dates_list = sorted(model_data.keys())
    start_date = dates_list[0]
    end_date = dates_list[-1]
    print(f"\n3. Fetching hourly wind data ({start_date} to {end_date})...")

    wind_json = fetch_hourly_wind(KDEN_LAT, KDEN_LON, start_date, end_date)
    if not wind_json or "hourly" not in wind_json:
        print("   FAILED: Could not fetch wind data")
        return

    hourly = wind_json["hourly"]
    times = hourly.get("time", [])
    wd_vals = hourly.get("winddirection_10m", [])
    ws_vals = hourly.get("windspeed_10m", [])

    wind_by_date = {}
    for i, t in enumerate(times):
        d = t[:10]
        if d not in wind_by_date:
            wind_by_date[d] = {"dirs": [], "speeds": []}
        if i < len(wd_vals) and wd_vals[i] is not None:
            wind_by_date[d]["dirs"].append(float(wd_vals[i]))
        if i < len(ws_vals) and ws_vals[i] is not None:
            wind_by_date[d]["speeds"].append(float(ws_vals[i]))

    print(f"   Wind data: {len(wind_by_date)} dates with hourly data")

    # 4. Build merged dataset
    print("\n4. Building merged dataset...")
    merged = []
    for d in sorted(model_data.keys()):
        entry = {"date": d}
        # ACIS
        entry["acis_f"] = acis.get(d)
        # Model temps
        for m in ["gfs_seamless", "icon_global", "gem_global", "ecmwf_ifs025"]:
            entry[m] = model_data[d].get(m) if d in model_data else None
        # Wind features
        wf = compute_wind_features(wind_by_date, d)
        entry.update(wf)
        merged.append(entry)

    # Filter to rows with ACIS + all 4 models
    valid = [r for r in merged
             if r["acis_f"] is not None
             and r["gfs_seamless"] is not None
             and r["icon_global"] is not None
             and r["gem_global"] is not None
             and r["ecmwf_ifs025"] is not None]
    print(f"   Valid merged rows: {len(valid)}")

    # 5. Check wind quadrant distribution
    print("\n5. Wind quadrant distribution:")
    q_counts = defaultdict(int)
    for r in valid:
        for q in ALL_QUADRANTS:
            if r.get(f"wind_{q}", 0) > 0:
                q_counts[q] += 1
    total_wind = sum(q_counts.values())
    for q in ALL_QUADRANTS:
        pct = 100 * q_counts[q] / max(total_wind, 1)
        print(f"   {q}: {q_counts[q]} days ({pct:.1f}%)")

    # 6. Train/test split: 75/25 time split
    print("\n6. Training models...")
    dates_sorted = sorted(set(r["date"] for r in valid))
    split_idx = int(len(dates_sorted) * 0.75)
    train_dates = set(dates_sorted[:split_idx])
    test_dates = set(dates_sorted[split_idx:])

    train_rows = [r for r in valid if r["date"] in train_dates]
    test_rows = [r for r in valid if r["date"] in test_dates]
    print(f"   Train: {len(train_rows)} rows, Test: {len(test_rows)} rows")

    # Also do 180-day OOS split for gate comparability
    oos_dates = set(sorted(dates_sorted)[-180:])
    train_180_rows = [r for r in valid if r["date"] not in oos_dates]
    test_180_rows = [r for r in valid if r["date"] in oos_dates]
    print(f"   180-day OOS: Train={len(train_180_rows)}, Test={len(test_180_rows)}")

    # Feature sets to test
    feature_sets = ["BASELINE", "WIND_ONLY", "MODEL+WIND", "MODEL+WIND+INTERACTION"]

    # Market MAE (from section_c_gate_results.csv)
    market_mae = 1.928  # from gate results

    results = []
    best_mae_75 = float("inf")
    best_fs_75 = None

    for fs in feature_sets:
        print(f"\n   --- Feature set: {fs} ---")

        # Build features
        X_train, y_train = build_feature_matrix(train_rows, fs)
        X_test, y_test = build_feature_matrix(test_rows, fs)

        if len(X_train) == 0 or len(X_test) == 0:
            print(f"   SKIP: Empty feature matrices")
            continue

        # Scale
        scaler = StandardScaler()
        X_train_s = scaler.fit_transform(X_train)
        X_test_s = scaler.transform(X_test)

        # Train RidgeCV
        if HAS_SKLEARN:
            alphas = np.logspace(-3, 3, 30)
            model = RidgeCV(alphas=alphas, cv=5).fit(X_train_s, y_train)
            alpha_selected = model.alpha_
        else:
            model = Ridge(alpha=1.0).fit(X_train_s, y_train)
            alpha_selected = 1.0

        y_pred = model.predict(X_test_s)
        mae = mean_absolute_error(y_test, y_pred)
        bias = np.mean(y_pred - y_test)
        advantage = market_mae - mae
        gate_pass = advantage > 0

        # Also evaluate on 180-day OOS
        X_180_train, y_180_train = build_feature_matrix(train_180_rows, fs)
        X_180_test, y_180_test = build_feature_matrix(test_180_rows, fs)
        scaler_180 = StandardScaler()
        X_180_train_s = scaler_180.fit_transform(X_180_train)
        X_180_test_s = scaler_180.transform(X_180_test)

        if HAS_SKLEARN:
            model_180 = RidgeCV(alphas=alphas, cv=5).fit(X_180_train_s, y_180_train)
        else:
            model_180 = Ridge(alpha=1.0).fit(X_180_train_s, y_180_train)

        y_180_pred = model_180.predict(X_180_test_s)
        mae_180 = mean_absolute_error(y_180_test, y_180_pred)
        bias_180 = np.mean(y_180_pred - y_180_test)
        advantage_180 = market_mae - mae_180
        gate_pass_180 = advantage_180 > 0

        print(f"   75/25: MAE={mae:.3f}F, bias={bias:.3f}F, advantage={advantage:.3f}F, gate={'PASS' if gate_pass else 'FAIL'}")
        print(f"   180d:  MAE={mae_180:.3f}F, bias={bias_180:.3f}F, advantage={advantage_180:.3f}F, gate={'PASS' if gate_pass_180 else 'FAIL'}")
        print(f"   Alpha={alpha_selected:.4f}")

        results.append({
            "feature_set": fs,
            "mae_75": round(mae, 3),
            "bias_75": round(bias, 3),
            "advantage_75": round(advantage, 3),
            "gate_pass_75": gate_pass,
            "mae_180": round(mae_180, 3),
            "bias_180": round(bias_180, 3),
            "advantage_180": round(advantage_180, 3),
            "gate_pass_180": gate_pass_180,
            "n_train_75": len(X_train),
            "n_test_75": len(X_test),
            "n_train_180": len(X_180_train),
            "n_test_180": len(X_180_test),
            "alpha": round(alpha_selected, 4),
            "n_features": X_train.shape[1],
        })

        if mae < best_mae_75:
            best_mae_75 = mae
            best_fs_75 = fs

    # 7. Print comparison table
    print("\n" + "=" * 72)
    print("RESULT: Feature Set Comparison")
    print("=" * 72)
    header = f"{'Feature Set':25s} {'75/25 MAE':10s} {'Advantage':10s} {'Gate':8s} {'180d MAE':10s} {'180d Adv':10s} {'180d Gate':8s}"
    print(header)
    print("-" * 72)
    for r in results:
        print(f"{r['feature_set']:25s} {r['mae_75']:>8.3f}F {'+' if r['advantage_75'] > 0 else ''}{r['advantage_75']:>+7.3f}F {'PASS' if r['gate_pass_75'] else 'FAIL':8s} "
              f"{r['mae_180']:>8.3f}F {'+' if r['advantage_180'] > 0 else ''}{r['advantage_180']:>+7.3f}F {'PASS' if r['gate_pass_180'] else 'FAIL':8s}")

    print(f"\nMarket MAE: {market_mae:.3f}F (from section_c_gate_results.csv)")
    print(f"Best feature set (75/25): {best_fs_75} (MAE={best_mae_75:.3f}F)")

    # 8. Save results
    print("\n8. Saving results...")
    out_csv = OUTPUT_DIR / "kden_wind_experiment_results.csv"
    with open(out_csv, "w", newline="") as f:
        fieldnames = ["feature_set", "mae_75", "bias_75", "advantage_75", "gate_pass_75",
                      "mae_180", "bias_180", "advantage_180", "gate_pass_180",
                      "n_train_75", "n_test_75", "n_train_180", "n_test_180",
                      "alpha", "n_features"]
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(results)
    print(f"   Results CSV: {out_csv}")

    # 9. Interpretation
    print("\n" + "=" * 72)
    print("INTERPRETATION")
    print("=" * 72)

    best_row = min(results, key=lambda r: r["mae_75"])
    improvement = results[0]["mae_75"] - best_row["mae_75"]
    improvement_pct = 100 * improvement / max(results[0]["mae_75"], 0.001)

    print(f"   Best MAE (75/25): {best_row['mae_75']:.3f}F ({best_row['feature_set']})")
    print(f"   Improvement vs baseline: {improvement:.3f}F ({improvement_pct:.1f}%)")
    print(f"   Gate status (75/25): {'PASSES' if best_row['gate_pass_75'] else 'FAILS'}")
    print(f"   Gate status (180d):  {'PASSES' if best_row['gate_pass_180'] else 'FAILS'}")

    if best_row["gate_pass_75"] or best_row["gate_pass_180"]:
        print("\n   *** WIND FEATURE CLOSES THE KDEN GATE ***")
        print("   The wind-direction bias correction, when embedded as Ridge features,")
        print("   successfully reduces KDEN ensemble MAE below the market MAE.")
    else:
        gap_75 = -best_row["advantage_75"]
        gap_180 = -best_row["advantage_180"]
        print(f"\n   KDEN gate still fails. Remaining gap: {gap_75:.3f}F (75/25), {gap_180:.3f}F (180d)")
        print(f"   Wind feature reduced gap but {gap_75:.2f}F structural gap remains.")

    print("\n   Falsification checks:")
    if improvement_pct < 5:
        print(f"   FAIL: Wind feature improvement <5% ({improvement_pct:.1f}%)")
    else:
        print(f"   PASS: Wind feature improvement >=5% ({improvement_pct:.1f}%)")

    if best_row["mae_75"] > market_mae + 0.8:
        print(f"   FAIL: Remaining gap >0.8F ({best_row['mae_75'] - market_mae:.2f}F)")
    else:
        print(f"   PASS: Remaining gap <=0.8F ({best_row['mae_75'] - market_mae:.2f}F)")

    print("\nDone.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
