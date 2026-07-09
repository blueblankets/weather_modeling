"""
per_model_subset_optimization.py
==================================
Systematic per-model error decomposition and model subset selection
for city-specific ensemble optimization across 13 KXHIGH cities.

Hypothesis: The optimal NWP model subset varies significantly by city.
A city-specific model selection strategy beats the "all 5 models"
ensemble for at least 5/13 KXHIGH cities.

Data sources (all existing in repo, no new API calls):
  - data/external/ecmwf_archive/K*_ecmwf.csv (GFS, ECMWF IFS04, IFS025, ICON, GEM) - °C
  - reports/research/hrrr_ensemble_integration/hrrr_data_raw.csv (HRRR) - °F
  - data/external/acis_K*_daily.csv (ACIS ground truth) - °F

Output:
  - reports/research/per_model_subset_optimization/
    - per_model_mae.csv — Per-model MAE by city
    - per_city_subset_results.csv — All 31 subsets per city, sorted by MAE
    - optimal_subsets_summary.csv — Best 3/4/5-model subsets per city
    - bias_structure.csv — Per-model bias characteristics by city
    - analysis_report.md — Detailed interpretation
"""

import sys, json, warnings, itertools
from pathlib import Path
from datetime import datetime, timezone

import numpy as np
import pandas as pd

from sklearn.linear_model import Ridge, RidgeCV
from sklearn.preprocessing import StandardScaler
from sklearn.metrics import mean_absolute_error

warnings.filterwarnings("ignore")
np.random.seed(42)

ROOT = Path(__file__).resolve().parent.parent.parent
DATA_DIR = ROOT / "data"
OUTPUT_DIR = ROOT / "reports" / "research" / "per_model_subset_optimization"
OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

CITIES = [
    "KATL", "KBOS", "KDCA", "KDEN", "KHOU",
    "KLAX", "KMIA", "KNYC", "KORD", "KPHL",
    "KPHX", "KSEA", "KSFO",
]

# --- Helper: F to C conversion ---
def f_to_c(f):
    return (f - 32) * 5 / 9

def c_to_f(c):
    return c * 9 / 5 + 32

# --- Step 1: Load and merge all data ---
print("=" * 60)
print("PER-MODEL SUBSET OPTIMIZATION FOR CITY ENSEMBLES")
print("=" * 60)

all_data = {}

for city in CITIES:
    # 1a. Load ECMWF archive data (4 global models + ECMWF IFS04 and IFS025)
    ec_path = DATA_DIR / "external" / "ecmwf_archive" / f"{city}_ecmwf.csv"
    if not ec_path.exists():
        print(f"  WARNING: No ECMWF archive for {city}, skipping")
        continue
    
    ec = pd.read_csv(ec_path, parse_dates=["date"])
    
    # 1b. Load HRRR data
    hrrr_path = ROOT / "reports" / "research" / "hrrr_ensemble_integration" / "hrrr_data_raw.csv"
    hrrr = pd.read_csv(hrrr_path, parse_dates=["date"])
    hrrr_city = hrrr[hrrr["station"] == city].copy()
    
    if len(hrrr_city) == 0:
        print(f"  WARNING: No HRRR data for {city}, skipping")
        continue
    
    # 1c. Load ACIS ground truth
    acis_path = DATA_DIR / "external" / f"acis_{city}_daily.csv"
    acis = pd.read_csv(acis_path, parse_dates=["date"])
    acis_city = acis[acis["station"] == city].copy() if "station" in acis.columns else acis.copy()
    
    # --- Merge ---
    # ECMWF archive has: date, temp_gfs_seamless, temp_ecmwf_ifs04, temp_ecmwf_ifs025,
    #                    temp_icon_global, temp_gem_global, station
    # All in °C
    
    df = ec[["date"]].copy()
    
    # Global models (from ECMWF archive) — convert from °C to °F
    for col, name in [("temp_gfs_seamless", "gfs"), ("temp_ecmwf_ifs04", "ecmwf_ifs04"),
                       ("temp_ecmwf_ifs025", "ecmwf_ifs025"), 
                       ("temp_icon_global", "icon"), ("temp_gem_global", "gem")]:
        if col in ec.columns:
            df[f"{name}_f"] = ec[col].apply(lambda x: c_to_f(x) if pd.notna(x) else np.nan)
    
    # HRRR (already in °F)
    hrrr_renamed = hrrr_city[["date", "temp_f"]].rename(columns={"temp_f": "hrrr_f"})
    df = df.merge(hrrr_renamed, on="date", how="left")
    
    # ACIS ground truth max temp (°F)
    acis_renamed = acis_city[["date", "maxt"]].rename(columns={"maxt": "actual_f"})
    df = df.merge(acis_renamed, on="date", how="left")
    
    # Drop dates without actual_f
    df = df.dropna(subset=["actual_f"])
    
    # Sort by date
    df = df.sort_values("date").reset_index(drop=True)
    
    all_data[city] = df
    print(f"  {city}: {len(df)} days loaded ({df['date'].min().date()} to {df['date'].max().date()})")

print()

# --- Step 2: Per-model MAE ---
print("=" * 60)
print("PER-MODEL MAE BY CITY")
print("=" * 60)

model_cols = ["gfs_f", "ecmwf_ifs04_f", "ecmwf_ifs025_f", "icon_f", "gem_f", "hrrr_f"]
model_names = ["GFS", "ECMWF IFS04", "ECMWF IFS025", "ICON", "GEM", "HRRR"]

per_model_mae_rows = []

for city in CITIES:
    if city not in all_data:
        continue
    df = all_data[city]
    actual = df["actual_f"]
    
    for col, name in zip(model_cols, model_names):
        if col not in df.columns:
            continue
        valid = df[col].notna()
        if valid.sum() < 10:
            continue
        mae = mean_absolute_error(actual[valid], df.loc[valid, col])
        mse = np.mean((actual[valid] - df.loc[valid, col]) ** 2)
        bias = np.mean(df.loc[valid, col] - actual[valid])
        n = valid.sum()
        per_model_mae_rows.append({
            "city": city, "model": name, "mae_f": round(mae, 4),
            "rmse_f": round(np.sqrt(mse), 4), "bias_f": round(bias, 4),
            "n_days": n
        })

per_model_mae_df = pd.DataFrame(per_model_mae_rows)
per_model_mae_df.to_csv(OUTPUT_DIR / "per_model_mae.csv", index=False)

# Print per-model MAE
for city in CITIES:
    if city not in all_data:
        continue
    print(f"\n  {city}:")
    city_rows = per_model_mae_df[per_model_mae_df["city"] == city].sort_values("mae_f")
    for _, r in city_rows.iterrows():
        print(f"    {r['model']:14s}  MAE={r['mae_f']:.3f}°F  RMSE={r['rmse_f']:.3f}°F  Bias={r['bias_f']:+.3f}°F  n={r['n_days']}")

print()

# --- Step 3: Subset selection ---
print("=" * 60)
print("MODEL SUBSET SELECTION ANALYSIS")
print("=" * 60)

# Model name mapping back to columns
model_to_col = {n: c for n, c in zip(model_names, model_cols)}
available_models = {city: [] for city in CITIES}

for city in CITIES:
    if city not in all_data:
        continue
    for col, name in zip(model_cols, model_names):
        if col in all_data[city].columns and all_data[city][col].notna().sum() > 50:
            available_models[city].append(name)

# Walk-forward validation
# Initial train: first 6 months
# Step size: 1 month
# Rolling Ridge: 120d window within training set

subset_results = []

for city in CITIES:
    if city not in all_data:
        continue
    
    df = all_data[city].copy()
    models = available_models[city]
    
    if len(models) == 0:
        continue
    
    # Remove HRRR-singular case
    hrrr_available = "HRRR" in models
    n_models = len(models)
    
    print(f"\n  {city}: {n_models} models available: {', '.join(models)}")
    
    # Generate subsets: all non-empty subsets except the "all models" baseline
    all_subsets = []
    for r in range(1, n_models + 1):
        for subset in itertools.combinations(models, r):
            all_subsets.append(list(subset))
    
    n_subsets = len(all_subsets)
    print(f"    Testing {n_subsets} model subsets...")
    
    # Walk-forward parameters
    df = df.sort_values("date").reset_index(drop=True)
    dates = df["date"]
    total_days = len(df)
    
    # First 180 days as initial training, then monthly steps
    initial_train_days = 180  # ~6 months
    step_days = 30  # ~1 month
    ridge_window = 120  # 120-day rolling window
    
    # We'll evaluate each month as a test window
    # Start test from initial_train_days
    test_results = []  # list of (test_start_idx, test_end_idx, subset_name, mae, n_test)
    
    for subset in all_subsets:
        subset_name = "+".join(subset)
        subset_cols = [model_to_col[m] for m in subset]
        
        test_mae_list = []
        test_n_list = []
        test_dates_list = []
        
        idx = initial_train_days
        while idx < total_days:
            test_end = min(idx + step_days, total_days)
            
            train_data = df.iloc[:idx]
            test_data = df.iloc[idx:test_end]
            
            if len(test_data) < 5:
                break
            
            # Rolling Ridge: use last ridge_window days of training
            train_window = train_data.iloc[-ridge_window:] if len(train_data) > ridge_window else train_data
            
            train_X = train_window[subset_cols].values
            train_y = train_window["actual_f"].values
            
            test_X = test_data[subset_cols].values
            test_y = test_data["actual_f"].values
            
            # Drop rows with NaN in any predictor
            train_valid = ~np.isnan(train_X).any(axis=1)
            test_valid = ~np.isnan(test_X).any(axis=1)
            
            if train_valid.sum() < 30 or test_valid.sum() < 3:
                idx = test_end
                continue
            
            train_X_v = train_X[train_valid]
            train_y_v = train_y[train_valid]
            test_X_v = test_X[test_valid]
            test_y_v = test_y[test_valid]
            
            # Standardize
            scaler = StandardScaler()
            train_X_s = scaler.fit_transform(train_X_v)
            test_X_s = scaler.transform(test_X_v)
            
            # Ridge with alpha search
            try:
                ridge = RidgeCV(alphas=[0.1, 1.0, 10.0, 100.0], fit_intercept=True)
                ridge.fit(train_X_s, train_y_v)
                preds = ridge.predict(test_X_s)
                
                mae = mean_absolute_error(test_y_v, preds)
                test_mae_list.append(mae)
                test_n_list.append(len(test_y_v))
                test_dates_list.append(f"{test_data['date'].iloc[0].date()}_{test_data['date'].iloc[-1].date()}")
            except Exception:
                pass
            
            idx = test_end
        
        if len(test_mae_list) > 0:
            # Weighted average MAE by test window size
            weights = np.array(test_n_list)
            weighted_mae = np.average(test_mae_list, weights=weights)
            
            subset_results.append({
                "city": city,
                "subset": subset_name,
                "n_models": len(subset),
                "models": "+".join(sorted(subset)),
                "mean_mae_f": round(weighted_mae, 4),
                "n_test_windows": len(test_mae_list),
                "n_test_events": sum(test_n_list),
            })
    
    print(f"    Got results for {len([s for s in subset_results if s['city'] == city])} subsets")

print()

# --- Step 4: Find optimal subsets per city ---
print("=" * 60)
print("OPTIMAL SUBSETS BY CITY")
print("=" * 60)

subset_df = pd.DataFrame(subset_results)

# Get baseline "all models" MAE per city
baseline = {}
for city in CITIES:
    city_rows = subset_df[subset_df["city"] == city]
    all_row = city_rows[city_rows["subset"] == "+".join(sorted(available_models[city]))]
    if len(all_row) > 0:
        baseline[city] = all_row["mean_mae_f"].values[0]
    else:
        # Find the largest subset
        max_n = city_rows["n_models"].max()
        max_rows = city_rows[city_rows["n_models"] == max_n]
        if len(max_rows) > 0:
            baseline[city] = max_rows.sort_values("mean_mae_f").iloc[0]["mean_mae_f"]

optimal_rows = []

for city in CITIES:
    city_rows = subset_df[subset_df["city"] == city].copy()
    if len(city_rows) == 0:
        continue
    
    best = city_rows.sort_values("mean_mae_f").iloc[0]
    all_models_set = "+".join(sorted(available_models[city]))
    all_row = city_rows[city_rows["subset"] == all_models_set]
    baseline_mae = all_row["mean_mae_f"].values[0] if len(all_row) > 0 else best["mean_mae_f"]
    
    improvement = baseline_mae - best["mean_mae_f"]
    pct_improvement = (improvement / baseline_mae) * 100 if baseline_mae > 0 else 0
    
    # Is the optimal subset different from "all models"?
    optimal_differs = best["subset"] != all_models_set
    
    empty_models_in_all = set(available_models[city]) - set(best["subset"].split("+"))
    dropped_from_all = "+".join(sorted(empty_models_in_all)) if empty_models_in_all else "none"
    
    baseline_mae_v = baseline.get(city, best["mean_mae_f"])
    
    optimal_rows.append({
        "city": city,
        "n_models_available": len(available_models[city]),
        "best_subset": best["subset"],
        "best_mae_f": round(best["mean_mae_f"], 4),
        "best_3_subset": best_3_subset,
        "best_3_mae_f": round(best_3_mae, 4) if best_3_mae is not None else None,
        "best_4_subset": best_4_subset,
        "best_4_mae_f": round(best_4_mae, 4) if best_4_mae is not None else None,
        "all_models_mae_f": round(baseline_mae_v, 4),
        "improvement_f": round(improvement, 4),
        "improvement_pct": round(pct_improvement, 2),
        "dropped_models": dropped_from_all,
        "optimal_differs": optimal_differs,
    })
    
    print(f"\n  {city}:")
    print(f"    Available: {len(available_models[city])} models → {', '.join(available_models[city])}")
    print(f"    BEST SUBSET: {best['subset']}  MAE={best['mean_mae_f']:.4f}°F")
    print(f"    ALL MODELS:  MAE={baseline_mae_v:.4f}°F")
    print(f"    Improvement: {improvement:.4f}°F ({pct_improvement:.2f}%)")
    if best_3_subset:
        print(f"    Best 3-model: {best_3_subset}  MAE={best_3_mae:.4f}°F")
    if best_4_subset:
        print(f"    Best 4-model: {best_4_subset}  MAE={best_4_mae:.4f}°F")
    print(f"    Dropped vs all: {dropped_from_all}")
    print(f"    Optimal differs from all? {'YES' if optimal_differs else 'No'}")

optimal_df = pd.DataFrame(optimal_rows)
optimal_df.to_csv(OUTPUT_DIR / "optimal_subsets_summary.csv", index=False)
subset_df.to_csv(OUTPUT_DIR / "per_city_subset_results.csv", index=False)

print()
print("=" * 60)
print("SUMMARY STATISTICS")
print("=" * 60)

# How many cities have optimal subset different from all?
n_differs = optimal_df["optimal_differs"].sum()
n_total = len(optimal_df)
print(f"\n  Cities where optimal subset ≠ all models: {n_differs}/{n_total}")

# Mean improvement
mean_imp = optimal_df["improvement_f"].mean()
print(f"  Mean improvement from subset selection: {mean_imp:.4f}°F")

# Cities with >0.10°F improvement
big_improvers = optimal_df[optimal_df["improvement_f"] > 0.10]
print(f"  Cities with >0.10°F improvement: {len(big_improvers)}")
for _, r in big_improvers.iterrows():
    print(f"    {r['city']}: {r['improvement_f']:.4f}°F (best={r['best_subset']}, dropped={r['dropped_models']})")

# Most frequently dropped models
dropped_counts = {}
for _, r in optimal_df.iterrows():
    if r["dropped_models"] and r["dropped_models"] != "none":
        for m in r["dropped_models"].split("+"):
            dropped_counts[m] = dropped_counts.get(m, 0) + 1
if dropped_counts:
    print(f"\n  Most frequently dropped models:")
    for m, c in sorted(dropped_counts.items(), key=lambda x: -x[1]):
        print(f"    {m}: dropped {c}/{n_total} cities")

# H3 test: ECMWF in top 3 for coastal cities
coastal = ["KSFO", "KSEA", "KLAX", "KBOS"]
print(f"\n  H3 Test (ECMWF marine effect):")
for city in coastal:
    city_opt = optimal_df[optimal_df["city"] == city]
    if len(city_opt) > 0:
        has_ecmwf = "ECMWF IFS025" in city_opt.iloc[0]["best_subset"] or "ECMWF IFS04" in city_opt.iloc[0]["best_subset"]
        ec_type = "IFS025" if "ECMWF IFS025" in city_opt.iloc[0]["best_subset"] else ("IFS04" if "ECMWF IFS04" in city_opt.iloc[0]["best_subset"] else "none")
        print(f"    {city}: ECMWF in best subset? {'YES (' + ec_type + ')' if has_ecmwf else 'NO'}")

# --- Step 5: Bias structure analysis ---
print()
print("=" * 60)
print("BIAS STRUCTURE ANALYSIS")
print("=" * 60)

bias_rows = []

for city in CITIES:
    if city not in all_data:
        continue
    df = all_data[city]
    actual = df["actual_f"]
    
    for col, name in zip(model_cols, model_names):
        if col not in df.columns:
            continue
        valid = df[col].notna()
        if valid.sum() < 50:
            continue
        
        errors = df.loc[valid, col] - actual[valid]
        
        # Mean bias
        mean_bias = np.mean(errors)
        # Bias std
        bias_std = np.std(errors)
        # Error autocorrelation (lag-1)
        err_series = errors.values
        if len(err_series) > 5:
            autocorr = np.corrcoef(err_series[:-1], err_series[1:])[0, 1] if np.std(err_series[:-1]) > 0 and np.std(err_series[1:]) > 0 else 0
        else:
            autocorr = 0
        
        # Seasonal bias patterns
        df_valid = df.loc[valid].copy()
        df_valid["month"] = df_valid["date"].dt.month
        monthly_bias = df_valid.groupby("month").apply(
            lambda g: np.mean(g[col] - g["actual_f"])
        ).to_dict()
        
        bias_rows.append({
            "city": city,
            "model": name,
            "mean_bias_f": round(mean_bias, 4),
            "bias_std_f": round(bias_std, 4),
            "abs_bias_mag_f": round(abs(mean_bias), 4),
            "error_autocorr_lag1": round(autocorr, 4),
            "n_days": valid.sum(),
            **{f"bias_month_{m}": round(monthly_bias.get(m, 0), 4) for m in range(1, 13)}
        })

bias_df = pd.DataFrame(bias_rows)
bias_df.to_csv(OUTPUT_DIR / "bias_structure.csv", index=False)

# Print bias summary
for city in CITIES:
    if city not in all_data:
        continue
    city_bias = bias_df[bias_df["city"] == city].sort_values("abs_bias_mag_f", ascending=False)
    print(f"\n  {city} bias structure:")
    for _, r in city_bias.iterrows():
        autocorr_str = f"AC={r['error_autocorr_lag1']:.3f}" if not np.isnan(r['error_autocorr_lag1']) else "AC=N/A"
        print(f"    {r['model']:14s}  bias={r['mean_bias_f']:+7.4f}°F  std={r['bias_std_f']:.4f}°F  {autocorr_str}  n={r['n_days']}")

# --- Step 6: Falsification check ---
print()
print("=" * 60)
print("FALSIFICATION CHECK")
print("=" * 60)

f1 = n_differs >= 5  # F1: subset differs from all for ≥5 cities
f2 = len(big_improvers) >= 3  # F2: >0.10°F improvement for ≥3 cities
f3 = mean_imp > 0.02  # F3: mean improvement > 0.02°F

# H3: ECMWF in top 3 for ≥3/4 coastal cities
h3_pass = 0
for city in coastal:
    city_opt = optimal_df[optimal_df["city"] == city]
    if len(city_opt) > 0:
        has_ecmwf = "ECMWF IFS025" in city_opt.iloc[0]["best_subset"] or "ECMWF IFS04" in city_opt.iloc[0]["best_subset"]
        if has_ecmwf:
            h3_pass += 1
f4 = h3_pass >= 3  # F4: ECMWF marine effect confirmed

# H5: Model rankings vary by city (H1)
model_ranks = {}
for city in CITIES:
    city_mae = per_model_mae_df[per_model_mae_df["city"] == city].sort_values("mae_f")
    for rank, (_, r) in enumerate(city_mae.iterrows(), 1):
        if r["model"] not in model_ranks:
            model_ranks[r["model"]] = {}
        model_ranks[r["model"]][city] = {"rank": rank, "mae": r["mae_f"]}

# Check if any model is consistently best
consistent_best = True
for model, cities_data in model_ranks.items():
    ranks = [d["rank"] for d in cities_data.values()]
    if len(ranks) >= 3 and len([r for r in ranks if r == 1]) >= len(ranks) * 0.7:
        consistent_best = False
        break
f5 = not consistent_best  # F5: No single model is best for >70% of cities

print(f"  F1 (≥5 cities where optimal ≠ all-models): {n_differs}/{n_total} → {'PASS' if f1 else 'WEAK'}")
print(f"  F2 (≥3 cities with >0.10°F improvement): {len(big_improvers)} → {'PASS' if f2 else 'WEAK'}")
print(f"  F3 (Mean improvement > 0.02°F): {mean_imp:.4f}°F → {'PASS' if f3 else 'FAIL'}")
print(f"  F4 (ECMWF top-3 for ≥3/4 coastal): {h3_pass}/4 → {'PASS' if f4 else 'FAIL'}")
print(f"  F5 (Model rankings vary by city): → {'PASS (rankings differ)' if f5 else 'FAIL (one model dominates)'}")

# Collect key metrics for report
summary = {
    "cities_analyzed": n_total,
    "cities_optimal_differs": int(n_differs),
    "cities_big_improvement": len(big_improvers),
    "mean_improvement_f": round(mean_imp, 4),
    "big_improvers": big_improvers.to_dict("records") if len(big_improvers) > 0 else [],
    "falsification": {
        "F1_optimal_differs_pass": bool(f1),
        "F2_big_improvement_pass": bool(f2),
        "F3_mean_improvement_pass": bool(f3),
        "F4_ecmwf_marine_pass": bool(f4),
        "F5_model_variation_pass": bool(f5),
    }
}

with open(OUTPUT_DIR / "summary_results.json", "w") as f:
    json.dump(summary, f, indent=2, default=str)

print(f"\n  Results saved to {OUTPUT_DIR}")
print("=" * 60)
