#!/usr/bin/env python3
"""
individual_model_skill_analysis.py

Analyze which individual NWP model (GFS, ECMWF IFS04, ICON, GEM) performs best
per city, how they compare to the equal-weight ensemble, and whether a
weighted/subset ensemble can beat the equal-weight baseline.

NOTE: In engineered_features_training.csv:
- actual_temp is in FAHRENHEIT
- Model temperatures (temp_gfs_seamless, etc.) are in CELSIUS
- The _f columns (model_mean_f, etc.) are the model temps converted to F
"""

import sys
import json
import csv
import warnings
from pathlib import Path
from collections import defaultdict
import numpy as np

warnings.filterwarnings('ignore')

ROOT = Path(__file__).resolve().parent.parent.parent
DATA_FILE = ROOT / "strategies" / "weather_modeling" / "engineered_features_training.csv"
OUTPUT_DIR = ROOT / "reports" / "research" / "individual_model_skill_analysis"

MODEL_COLS = [
    "temp_gfs_seamless",
    "temp_ecmwf_ifs04",
    "temp_icon_global",
    "temp_gem_global",
]
MODEL_NAMES = ["GFS", "ECMWF", "ICON", "GEM"]


def read_csv(filepath):
    rows = []
    with open(filepath, newline='', encoding='utf-8') as f:
        reader = csv.DictReader(f)
        for r in reader:
            rows.append(r)
    return rows


def safe_float(val):
    try:
        return float(val)
    except (ValueError, TypeError):
        return np.nan


def compute_mae(actual_f, pred_f):
    """Return MAE between two arrays, ignoring NaN."""
    mask = ~(np.isnan(actual_f) | np.isnan(pred_f))
    if mask.sum() == 0:
        return np.nan, 0
    return np.abs(actual_f[mask] - pred_f[mask]).mean(), mask.sum()


# --- Parse data ---
all_rows = read_csv(DATA_FILE)
print(f"Loaded {len(all_rows)} rows from {DATA_FILE.name}")

parsed = []
for r in all_rows:
    station = r.get("station", "").strip()
    date = r.get("date", "").strip()
    # actual_temp is in Fahrenheit already
    actual_f = safe_float(r.get("actual_temp", ""))
    if np.isnan(actual_f):
        continue

    # Model temps are in Celsius — convert to Fahrenheit
    models_c = {}
    for col, name in zip(MODEL_COLS, MODEL_NAMES):
        v = safe_float(r.get(col, ""))
        if not np.isnan(v):
            models_c[name] = v

    if len(models_c) == 0:
        continue

    models_f = {k: v * 9.0 / 5.0 + 32.0 for k, v in models_c.items()}

    parsed.append({
        "station": station,
        "date": date,
        "actual_f": actual_f,
        "models_f": models_f,
        "n_models": len(models_f),
    })

print(f"Parsed {len(parsed)} rows with valid actual_temp and at least one model")

cities = sorted(set(r["station"] for r in parsed))
print(f"Cities ({len(cities)}): {', '.join(cities)}")

# --- Per-model MAE per city ---
results = []

for city in cities:
    city_rows = [r for r in parsed if r["station"] == city]
    n = len(city_rows)

    actuals = np.array([r["actual_f"] for r in city_rows])
    model_preds = {}
    for m in MODEL_NAMES:
        vals = [r["models_f"].get(m, np.nan) for r in city_rows]
        model_preds[m] = np.array(vals, dtype=float)

    # Equal-weight ensemble: mean of all available models per row
    ensemble_vals = np.array([
        np.mean(list(r["models_f"].values())) for r in city_rows
    ], dtype=float)

    city_result = {"city": city, "n_rows": n}

    # Per-model MAE
    for m in MODEL_NAMES:
        mae, cnt = compute_mae(actuals, model_preds[m])
        city_result[f"{m}_mae"] = mae
        city_result[f"{m}_n"] = cnt

    # Ensemble MAE (on rows with >= 2 models, matching how model_mean is built)
    ensemble_mask = np.array([
        r["n_models"] >= 2 for r in city_rows
    ], dtype=bool) & ~np.isnan(ensemble_vals) & ~np.isnan(actuals)
    ens_mae, ens_n = compute_mae(actuals[ensemble_mask], ensemble_vals[ensemble_mask])
    city_result["ensemble_mae"] = ens_mae
    city_result["ensemble_n"] = ens_n

    # Best single model by MAE
    best_mae = 999.0
    best_model = "NONE"
    for m in MODEL_NAMES:
        mae = city_result.get(f"{m}_mae", 999.0)
        if not np.isnan(mae) and mae < best_mae:
            best_mae = mae
            best_model = m
    city_result["best_single_model"] = best_model
    city_result["best_single_mae"] = best_mae

    # Best model vs ensemble
    if not np.isnan(ens_mae) and not np.isnan(best_mae):
        city_result["ensemble_best_diff"] = ens_mae - best_mae
    else:
        city_result["ensemble_best_diff"] = np.nan

    # Winning percentage: which model is closest each day (on rows with >=2 models)
    wins = defaultdict(int)
    totals = 0
    for i in range(n):
        if not ensemble_mask[i]:
            continue
        a = actuals[i]
        dists = {}
        for m in MODEL_NAMES:
            v = model_preds[m][i]
            if not np.isnan(v):
                dists[m] = abs(v - a)
        if len(dists) < 2:
            continue
        min_dist = min(dists.values())
        for m, d in dists.items():
            if d == min_dist:
                wins[m] += 1
        totals += 1

    city_result["win_totals"] = totals
    for m in MODEL_NAMES:
        city_result[f"{m}_wins"] = wins.get(m, 0)
        city_result[f"{m}_win_pct"] = wins.get(m, 0) / max(totals, 1) * 100

    # Bootstrap significance: best model vs ensemble (paired days)
    paired_diffs = []
    for i in range(n):
        if not ensemble_mask[i]:
            continue
        e_val = ensemble_vals[i]
        bm = city_result["best_single_model"]
        b_val = model_preds[bm][i]
        if not np.isnan(b_val):
            e_err = abs(e_val - actuals[i])
            b_err = abs(b_val - actuals[i])
            paired_diffs.append(e_err - b_err)  # positive = ensemble worse

    paired_diffs = np.array(paired_diffs)
    if len(paired_diffs) >= 30:
        n_boot = 5000
        boot_means = np.zeros(n_boot)
        for b in range(n_boot):
            idx = np.random.randint(0, len(paired_diffs), len(paired_diffs))
            boot_means[b] = paired_diffs[idx].mean()
        ci_lo = np.percentile(boot_means, 5)
        ci_hi = np.percentile(boot_means, 95)
        mean_diff = paired_diffs.mean()
        city_result["paired_mean_diff"] = mean_diff
        city_result["paired_ci_lo_90"] = ci_lo
        city_result["paired_ci_hi_90"] = ci_hi
        city_result["paired_significant"] = "YES" if ci_lo > 0 else "NO"
    else:
        city_result["paired_mean_diff"] = np.nan
        city_result["paired_ci_lo_90"] = np.nan
        city_result["paired_ci_hi_90"] = np.nan
        city_result["paired_significant"] = "INSUFFICIENT"

    results.append(city_result)

# --- Print ---
print("\n" + "=" * 100)
print("INDIVIDUAL MODEL SKILL ANALYSIS (model temps C -> F, actual_temp already F)")
print("=" * 100)
print(f"{'City':<8} {'N':<7} {'Ensemble':<10} {'Best':<8} {'Model':<8} {'Diff':<8} {'p<0.10':<8} {'GFS':<9} {'ECMWF':<9} {'ICON':<9} {'GEM':<9}")
print("-" * 100)
for r in results:
    diff = r.get("ensemble_best_diff", np.nan)
    sig = r.get("paired_significant", "?")
    diff_s = f"{diff:.3f}" if not np.isnan(diff) else "N/A"
    print(f"{r['city']:<8} {r['n_rows']:<7} {r['ensemble_mae']:<10.3f} {r['best_single_mae']:<8.3f} "
          f"{r['best_single_model']:<8} {diff_s:<8} {sig:<8} "
          f"{r['GFS_mae']:<9.3f} {r['ECMWF_mae']:<9.3f} {r['ICON_mae']:<9.3f} {r['GEM_mae']:<9.3f}")

# Winning percentage
print("\n" + "=" * 100)
print("WINNING PERCENTAGE")
print("=" * 100)
print(f"{'City':<8} {'N':<7} {'GFS%':<8} {'ECMWF%':<8} {'ICON%':<8} {'GEM%':<8} {'Best(Win%)':<20}")
print("-" * 100)
for r in results:
    t = r.get("win_totals", 0)
    pcts = {m: r.get(f"{m}_win_pct", 0) for m in MODEL_NAMES}
    best_w = max(pcts, key=pcts.get)
    print(f"{r['city']:<8} {t:<7} {pcts['GFS']:<8.1f} {pcts['ECMWF']:<8.1f} {pcts['ICON']:<8.1f} {pcts['GEM']:<8.1f} {best_w+'('+str(round(pcts[best_w],1))+'%)':<20}")

# --- Save ---
OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
output_csv = OUTPUT_DIR / "model_skill_comparison.csv"
with open(output_csv, 'w', newline='') as f:
    w = csv.writer(f)
    w.writerow(["city","n_rows","ensemble_mae","best_single_model","best_single_mae",
                "ensemble_best_diff","paired_mean_diff","paired_ci_lo_90","paired_ci_hi_90",
                "paired_significant","GFS_mae","ECMWF_mae","ICON_mae","GEM_mae",
                "GFS_n","ECMWF_n","ICON_n","GEM_n",
                "GFS_wins","ECMWF_wins","ICON_wins","GEM_wins",
                "GFS_win_pct","ECMWF_win_pct","ICON_win_pct","GEM_win_pct"])
    for r in results:
        w.writerow([r.get(k, "") for k in [
            "city","n_rows","ensemble_mae","best_single_model","best_single_mae",
            "ensemble_best_diff","paired_mean_diff","paired_ci_lo_90","paired_ci_hi_90",
            "paired_significant","GFS_mae","ECMWF_mae","ICON_mae","GEM_mae",
            "GFS_n","ECMWF_n","ICON_n","GEM_n",
            "GFS_wins","ECMWF_wins","ICON_wins","GEM_wins",
            "GFS_win_pct","ECMWF_win_pct","ICON_win_pct","GEM_win_pct"]])

output_json = OUTPUT_DIR / "model_skill_comparison.json"
def sanitize(obj):
    if isinstance(obj, (np.integer,)): return int(obj)
    if isinstance(obj, (np.floating,)): return float(obj)
    return obj
with open(output_json, 'w') as f:
    json.dump(results, f, indent=2, default=sanitize)

print(f"\nSaved to {output_csv}")
print(f"Saved to {output_json}")

# Summary
print("\n" + "=" * 100)
print("KEY FINDINGS")
print("=" * 100)
sig_ct = sum(1 for r in results if r.get("paired_significant") == "YES")
non_ct = sum(1 for r in results if r.get("paired_significant") == "NO")
print(f"Best model beats ensemble significantly (p<0.10): {sig_ct}/{len(results)} cities")
model_cts = defaultdict(int)
for r in results:
    model_cts[r["best_single_model"]] += 1
print(f"Best-model-by-city distribution: {dict(model_cts)}")
diffs = [r.get("ensemble_best_diff", np.nan) for r in results]
valid = [d for d in diffs if not np.isnan(d)]
if valid:
    print(f"Mean improvement: {np.mean(valid):.3f}F, Max: {max(valid):.3f}F")
