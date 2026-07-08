#!/usr/bin/env python3
"""
ecmwf_archive_skill_analysis.py
Run a focused 4-model comparison including ECMWF from the ecmwf_archive directory.
"""
import json, csv, warnings
from pathlib import Path
from collections import defaultdict
import numpy as np

warnings.filterwarnings('ignore')

ROOT = Path(__file__).resolve().parent.parent.parent
MODEL_DIR = ROOT / "data" / "external" / "ecmwf_archive"
OM_DIR = ROOT / "data" / "external"
OUTPUT_DIR = ROOT / "reports" / "research" / "individual_model_skill_analysis"

CITIES = ['KATL','KBOS','KDCA','KDEN','KHOU','KLAX','KMIA','KNYC','KORD','KPHL','KPHX','KSEA','KSFO']


def safe_float(v):
    try: return float(v)
    except: return np.nan

def read_csv(p):
    with open(p, newline='', encoding='utf-8') as f:
        return list(csv.DictReader(f))

results = []
for city in CITIES:
    ecmwf_file = MODEL_DIR / f"{city}_ecmwf.csv"
    om_file = OM_DIR / f"openmeteo_{city}_models.csv"
    if not ecmwf_file.exists() or not om_file.exists():
        print(f"{city}: SKIP - missing files")
        continue

    # Read ECMWF archive (date, tmax_ecmwf)
    ecmwf_data = {}
    for r in read_csv(ecmwf_file):
        d = r.get("date","").strip()
        t = safe_float(r.get("tmax_ecmwf", r.get("temp_ecmwf_ifs04", "")))
        if d and not np.isnan(t):
            ecmwf_data[d] = t

    # Read Open-Meteo (has GFS, ICON, GEM in Celsius, actual_temp in F)
    om_rows = read_csv(om_file)
    
    # Also try to join with actual_temp from the engineered_features CSV
    engineered_file = ROOT / "strategies" / "weather_modeling" / "engineered_features_training.csv"
    actuals = {}
    for r in read_csv(engineered_file):
        if r.get("station","").strip() == city:
            d = r.get("date","").strip()
            a = safe_float(r.get("actual_temp",""))
            if d and not np.isnan(a):
                actuals[d] = a  # Fahrenheit

    # Build merged rows: date, actual_f, gfs_f, icon_f, gem_f, ecmwf_f
    merged = []
    for r in om_rows:
        d = r.get("date","").strip()
        actual_f = actuals.get(d, np.nan)
        if np.isnan(actual_f):
            continue
        gfs = safe_float(r.get("temp_gfs_seamless",""))
        icon = safe_float(r.get("temp_icon_global",""))
        gem = safe_float(r.get("temp_gem_global",""))
        ecmwf_c = ecmwf_data.get(d, np.nan)  # ECMWF is in Celsius
        if np.isnan(gfs) or np.isnan(icon) or np.isnan(gem) or np.isnan(ecmwf_c):
            continue
        # Convert model C to F
        gfs_f = gfs * 9/5 + 32
        icon_f = icon * 9/5 + 32
        gem_f = gem * 9/5 + 32
        ecmwf_f = ecmwf_c * 9/5 + 32
        merged.append({
            "date": d,
            "actual_f": actual_f,
            "gfs_f": gfs_f,
            "icon_f": icon_f,
            "gem_f": gem_f,
            "ecmwf_f": ecmwf_f,
        })

    if len(merged) < 30:
        print(f"{city}: only {len(merged)} merged rows with 4 models — skip")
        continue

    actuals_arr = np.array([r["actual_f"] for r in merged])
    n = len(merged)
    
    models_4 = {
        "GFS": np.array([r["gfs_f"] for r in merged]),
        "ECMWF": np.array([r["ecmwf_f"] for r in merged]),
        "ICON": np.array([r["icon_f"] for r in merged]),
        "GEM": np.array([r["gem_f"] for r in merged]),
    }
    ensemble_4 = np.mean(list(models_4.values()), axis=0)

    # Per-model MAE
    cr = {"city": city, "n": n}
    for name, arr in models_4.items():
        mae = np.abs(arr - actuals_arr).mean()
        cr[f"{name}_mae"] = mae
    # Ensemble MAE
    ens_mae = np.abs(ensemble_4 - actuals_arr).mean()
    cr["ensemble_4_mae"] = ens_mae

    # Best single model
    best_m = min(models_4.keys(), key=lambda m: cr[f"{m}_mae"])
    cr["best_4model"] = best_m
    cr["best_4model_mae"] = cr[f"{best_m}_mae"]
    cr["ensemble_best_diff"] = ens_mae - cr["best_4model_mae"]

    # Winning %
    wins = defaultdict(int)
    for i in range(n):
        a = actuals_arr[i]
        dists = {m: abs(arr[i] - a) for m, arr in models_4.items()}
        min_d = min(dists.values())
        for m, d in dists.items():
            if d == min_d: wins[m] += 1
    cr["win_totals"] = n
    for m in models_4:
        cr[f"{m}_win_pct"] = wins.get(m, 0) / n * 100

    results.append(cr)

# Print
print("\n" + "=" * 100)
print("4-MODEL COMPARISON (GFS + ECMWF + ICON + GEM)")
print("=" * 100)
print(f"{'City':<8} {'N':<7} {'Ensemble':<10} {'Best':<8} {'Model':<8} {'Diff':<10} {'GFS':<9} {'ECMWF':<9} {'ICON':<9} {'GEM':<9}")
print("-" * 100)
for r in results:
    diff = r.get("ensemble_best_diff", np.nan)
    diff_s = f"{diff:.3f}" if not np.isnan(diff) else "N/A"
    print(f"{r['city']:<8} {r['n']:<7} {r['ensemble_4_mae']:<10.3f} {r['best_4model_mae']:<8.3f} "
          f"{r['best_4model']:<8} {diff_s:<10} "
          f"{r['GFS_mae']:<9.3f} {r['ECMWF_mae']:<9.3f} {r['ICON_mae']:<9.3f} {r['GEM_mae']:<9.3f}")

print("\n" + "=" * 100)
print("4-MODEL WINNING PERCENTAGE")
print("=" * 100)
print(f"{'City':<8} {'N':<7} {'GFS%':<8} {'ECMWF%':<8} {'ICON%':<8} {'GEM%':<8} {'Best(Win%)':<20}")
print("-" * 100)
for r in results:
    t = r["n"]
    print(f"{r['city']:<8} {t:<7} {r['GFS_win_pct']:<8.1f} {r['ECMWF_win_pct']:<8.1f} {r['ICON_win_pct']:<8.1f} {r['GEM_win_pct']:<8.1f} "
          f"{r['best_4model']+'('+str(round(r[r['best_4model']+'_win_pct'],1))+'%)':<20}")

# Save
output_csv = OUTPUT_DIR / "ecmwf_4model_comparison.csv"
with open(output_csv, 'w', newline='') as f:
    w = csv.writer(f)
    w.writerow(["city","n","ensemble_4_mae","best_4model","best_4model_mae","ensemble_best_diff",
                "GFS_mae","ECMWF_mae","ICON_mae","GEM_mae",
                "GFS_win_pct","ECMWF_win_pct","ICON_win_pct","GEM_win_pct"])
    for r in results:
        w.writerow([r.get(k,"") for k in ["city","n","ensemble_4_mae","best_4model","best_4model_mae","ensemble_best_diff",
                    "GFS_mae","ECMWF_mae","ICON_mae","GEM_mae",
                    "GFS_win_pct","ECMWF_win_pct","ICON_win_pct","GEM_win_pct"]])
print(f"\nSaved 4-model comparison to {output_csv}")
