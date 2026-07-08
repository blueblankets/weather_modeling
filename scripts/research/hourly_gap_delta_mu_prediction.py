"""
hourly_gap_delta_mu_prediction.py
===================================
Test whether the gap between hourly-derived daily max and model-supplied daily max
("hourly gap") predicts the market's implied temperature error (delta_mu).

Hypothesis: The hourly gap (hourly-derived max - model-supplied max) for GFS and ICON
at T-24h predicts delta_mu (actual_temp - market_mu_k). When the model supplies a daily
max that differs from its own hourly forecasts, the market prices off the supplied value
and inherits a predictable error.

Outputs:
  - hourly_gap_features.csv — Merged dataset with hourly gaps + delta_mu per event
  - per_city_results.csv — Per-city regression and correlation results
  - combined_results.json — Summary metrics
  - analysis_report.md — This script's findings
"""

import json
import sys
import math
import warnings
from pathlib import Path
from datetime import datetime, timedelta

import numpy as np
import pandas as pd
from sklearn.linear_model import Ridge, LinearRegression
from sklearn.ensemble import GradientBoostingRegressor
from xgboost import XGBRegressor
from sklearn.preprocessing import StandardScaler
from sklearn.metrics import mean_squared_error, r2_score, mean_absolute_error
from scipy import stats as sp_stats

warnings.filterwarnings("ignore")
np.random.seed(42)

ROOT = Path(__file__).resolve().parent.parent.parent
ECMWF_DIR = ROOT / "data" / "external" / "ecmwf_archive"
ACIS_DIR = ROOT / "data" / "external"
HOURLY_DIR = ROOT / "data" / "external" / "ensemble_hourly"
MARKET_DATA = ROOT / "data" / "processed" / "kalshi_allcities_t24h_2026_with_ground_truth.csv"
OUT_DIR = ROOT / "reports" / "research" / "hourly_gap_delta_mu_prediction"
OUT_DIR.mkdir(parents=True, exist_ok=True)

ALL_CITIES = sorted([
    "KLAX", "KBOS", "KDCA", "KATL", "KSFO", "KNYC", "KPHL",
    "KHOU", "KPHX", "KMIA", "KDEN", "KSEA", "KORD",
])

# Map KORD -> KMDW for hourly data, and for merge, keep KMDW as the station
STATION_TO_HOURLY = {"KORD": "KMDW"}

# The market data uses KMDW for Chicago hourly data (NWS station). 
# When we load hourly data for KORD, we use KMDW data but tag it as KMDW so it matches market data.
HOURLY_STATION_TAG = {"KORD": "KMDW"}
MARKET_STATION_MAP = {"KORD": "KMDW", "KMDW": "KORD"}

# =========================================================================
# Data loading
# =========================================================================

def load_ecmwf_data():
    """Load and merge ECMWF archive data (model-supplied daily max)."""
    dfs = []
    for f in sorted(ECMWF_DIR.glob("*_ecmwf.csv")):
        st = f.stem.replace("_ecmwf", "")
        df = pd.read_csv(f)
        # Tag the station the same way as hourly data for consistent merge
        tag_st = HOURLY_STATION_TAG.get(st, st)
        df["station"] = tag_st
        dfs.append(df)
    ecmwf = pd.concat(dfs, ignore_index=True)
    ecmwf["date"] = pd.to_datetime(ecmwf["date"])
    for col in ["temp_gfs_seamless", "temp_icon_global", "temp_gem_global",
                "temp_ecmwf_ifs025", "temp_ecmwf_ifs04"]:
        if col in ecmwf.columns:
            ecmwf[f"{col}_f"] = ecmwf[col] * 9.0 / 5.0 + 32.0
    ecmwf["ecmwf_f"] = ecmwf["temp_ecmwf_ifs04_f"].fillna(ecmwf["temp_ecmwf_ifs025_f"])
    return ecmwf


def load_hourly_data(stations):
    """Load hourly ensemble data for given stations, compute daily max per model."""
    daily_records = []
    for st in stations:
        hourly_st = STATION_TO_HOURLY.get(st, st)
        # Use the tag that matches market data station naming
        tag_st = HOURLY_STATION_TAG.get(st, st)
        path = HOURLY_DIR / f"ensemble_{hourly_st}_hourly.csv"
        if not path.exists():
            print(f"  [WARN] No hourly data for {st} ({hourly_st})")
            continue
        hourly = pd.read_csv(path)
        hourly["datetime"] = pd.to_datetime(hourly["datetime"])
        hourly["date"] = pd.to_datetime(hourly["date"])
        
        for date, grp in hourly.groupby("date"):
            row = {"station": tag_st, "date": date}
            for model in ["temp_gfs_seamless_f", "temp_icon_global_f", "temp_gem_global_f"]:
                vals = grp[model].dropna()
                if len(vals) > 0:
                    row[f"{model}_daily_max"] = vals.max()
                    row[f"{model}_daily_min"] = vals.min()
                    row[f"{model}_daily_mean"] = vals.mean()
                    row[f"{model}_n_hours"] = len(vals)
                else:
                    row[f"{model}_daily_max"] = np.nan
                    row[f"{model}_daily_min"] = np.nan
                    row[f"{model}_daily_mean"] = np.nan
                    row[f"{model}_n_hours"] = 0
            
            # Hourly-derived ensemble stats
            model_cols = ["temp_gfs_seamless_f", "temp_icon_global_f", "temp_gem_global_f"]
            all_vals = grp[model_cols].values.flatten()
            all_vals = all_vals[~np.isnan(all_vals)]
            if len(all_vals) > 0:
                row["hourly_ensemble_mean"] = all_vals.mean()
                row["hourly_ensemble_min"] = all_vals.min()
                row["hourly_ensemble_max"] = all_vals.max()
            else:
                row["hourly_ensemble_mean"] = np.nan
                row["hourly_ensemble_min"] = np.nan
                row["hourly_ensemble_max"] = np.nan
            
            daily_records.append(row)
    
    return pd.DataFrame(daily_records)


def load_market_data():
    """Load KXHIGH market data and compute mu_k per event using pw_mean."""
    df = pd.read_csv(MARKET_DATA)
    df["event_date"] = pd.to_datetime(df["event_date"])
    
    # Compute mu_k per event using probability-weighted mean
    event_mus = []
    for (nws_station, event_date), grp in df.groupby(["nws_station", "event_date"]):
        grp = grp.copy()
        grp["midpoint"] = grp["t24h_midpoint"].fillna(
            (grp["t24h_yes_bid"] + grp["t24h_yes_ask"]) / 2
        )
        
        mu_k = None
        mu_k_method = None
        
        # Try pw_mean (probability-weighted mean)
        yes_rows = grp[grp["strike_type"].isin(["greater", "less"])]
        if len(yes_rows) >= 2:
            # For T-strike events (greater/less), we can compute mu from the distribution
            # Probability-weighted mean: sum across all brackets
            b_rows = grp[grp["strike_type"] == "between"]
            t_rows = grp[grp["strike_type"].isin(["greater", "less"])]
            
            if len(b_rows) > 0:
                # Use all bracket midpoints as a weighted estimate
                weights = grp["midpoint"].clip(lower=0.01)
                # Map bracket to approximate temperature: between brackets use midpoint temp
                # For between: (floor + cap) / 2
                grp["approx_temp"] = np.where(
                    grp["strike_type"] == "between",
                    (grp["floor_strike"] + grp["cap_strike"]) / 2.0,
                    np.where(
                        grp["strike_type"] == "greater",
                        grp["floor_strike"] + 1.0,  # slightly above floor
                        grp["cap_strike"] - 1.0       # slightly below cap
                    )
                )
                mu_k = np.average(grp["approx_temp"], weights=weights)
                mu_k_method = "pw_mean_brackets"
        
        if mu_k is None:
            # Fallback: simple midpoint of the bracket range
            mu_k = grp["approx_temp"].mean() if "approx_temp" in grp.columns else np.nan
            mu_k_method = "simple_mean"
        
        # Get the actual temp
        actual_temp = grp["actual_temp"].iloc[0] if "actual_temp" in grp.columns else np.nan
        
        event_mus.append({
            "city": nws_station,
            "event_date": event_date,
            "mu_k": mu_k,
            "mu_k_method": mu_k_method,
            "actual_temp": actual_temp,
            "n_brackets": len(grp),
        })
    
    return pd.DataFrame(event_mus)


# =========================================================================
# Analysis
# =========================================================================

print("=" * 70)
print("HOURLY GAP → delta_mu PREDICTION")
print("=" * 70)

# 1. Load hourly data and compute daily max
print("\n[1/5] Loading hourly ensemble data...")
hourly_daily = load_hourly_data(ALL_CITIES)
print(f"  Loaded {len(hourly_daily)} daily records from hourly data")

# 2. Load ECMWF archive (model-supplied daily max)
print("\n[2/5] Loading ECMWF archive (model-supplied daily max)...")
ecmwf = load_ecmwf_data()
print(f"  Loaded {len(ecmwf)} records from ECMWF archive")

# 3. Compute hourly gap features
print("\n[3/5] Computing hourly gap features...")
hourly_daily["date_str"] = hourly_daily["date"].dt.strftime("%Y-%m-%d")
ecmwf["date_str"] = ecmwf["date"].dt.strftime("%Y-%m-%d")

# Rename ECMWF columns to avoid conflicting with hourly daily max columns
ecmwf_gap = ecmwf[["station", "date_str", "temp_gfs_seamless_f", "temp_icon_global_f", "temp_gem_global_f", "ecmwf_f"]].copy()
ecmwf_gap.columns = ["station", "date_str", 
                      "supplied_gfs_f", "supplied_icon_f", "supplied_gem_f", "supplied_ecmwf_f"]

merged = hourly_daily.merge(ecmwf_gap, on=["station", "date_str"], how="inner")

# Compute gaps: hourly-derived daily max - model-supplied daily max
merged["gfs_hourly_gap"] = merged["temp_gfs_seamless_f_daily_max"] - merged["supplied_gfs_f"]
merged["icon_hourly_gap"] = merged["temp_icon_global_f_daily_max"] - merged["supplied_icon_f"]

# Also compute absolute and normalized gaps
for col in ["gfs_hourly_gap", "icon_hourly_gap"]:
    abs_mean = merged[col].abs().mean()
    merged[f"{col}_abs"] = merged[col].abs()
    merged[f"{col}_norm"] = merged[col] / max(abs_mean, 0.01)

# Ensemble-level gap: hourly-derived ensemble max vs mean of supplied model values
merged["ensemble_gap"] = merged["hourly_ensemble_max"] - (
    merged["supplied_gfs_f"] + merged["supplied_icon_f"] + merged["supplied_gem_f"]
).div(3)

print(f"  Merged: {len(merged)} records with hourly gaps")

# 4. Load market data and compute delta_mu
print("\n[4/5] Loading market data and computing delta_mu...")
market = load_market_data()
market["date_str"] = market["event_date"].dt.strftime("%Y-%m-%d")
print(f"  Market events: {len(market)}")

# 5. Merge hourly gaps with market data
print("\n[5/5] Merging features with market targets...")
analysis = merged.merge(
    market[["city", "date_str", "mu_k", "actual_temp", "mu_k_method", "n_brackets"]],
    left_on=["station", "date_str"],
    right_on=["city", "date_str"],
    how="inner"
)
analysis["delta_mu"] = analysis["actual_temp"] - analysis["mu_k"]
analysis["abs_delta_mu"] = analysis["delta_mu"].abs()

print(f"  Analysis dataset: {len(analysis)} records across {analysis['city'].nunique()} cities")

# Save features
analysis.to_csv(OUT_DIR / "hourly_gap_features.csv", index=False)
print(f"\n  Saved: hourly_gap_features.csv ({len(analysis)} rows)")

# =========================================================================
# Per-city analysis
# =========================================================================

print("\n" + "=" * 70)
print("PER-CITY ANALYSIS")
print("=" * 70)

results_rows = []

for city in sorted(analysis["city"].unique()):
    city_df = analysis[analysis["city"] == city].dropna(subset=["delta_mu", "gfs_hourly_gap", "icon_hourly_gap"])
    
    if len(city_df) < 20:
        print(f"\n  {city}: {len(city_df)} events — too few, skipping")
        continue
    
    print(f"\n  {city} — {len(city_df)} events")
    
    # Basic stats
    mean_delta = city_df["delta_mu"].mean()
    std_delta = city_df["delta_mu"].std()
    mean_gap_gfs = city_df["gfs_hourly_gap"].mean()
    mean_gap_icon = city_df["icon_hourly_gap"].mean()
    
    # Univariate correlations: hourly gap vs delta_mu
    corr_gfs = city_df["gfs_hourly_gap"].corr(city_df["delta_mu"])
    corr_icon = city_df["icon_hourly_gap"].corr(city_df["delta_mu"])
    corr_gfs_abs = city_df["gfs_hourly_gap_abs"].corr(city_df["abs_delta_mu"])
    corr_icon_abs = city_df["icon_hourly_gap_abs"].corr(city_df["abs_delta_mu"])
    
    # Spearman rank correlation (more robust)
    sp_gfs, p_gfs = sp_stats.spearmanr(city_df["gfs_hourly_gap"], city_df["delta_mu"])
    sp_icon, p_icon = sp_stats.spearmanr(city_df["icon_hourly_gap"], city_df["delta_mu"])
    
    # =============================================
    # Walk-forward regression
    # =============================================
    city_df_sorted = city_df.sort_values("date_str")
    split_idx = int(len(city_df_sorted) * 0.6)
    train = city_df_sorted.iloc[:split_idx]
    test = city_df_sorted.iloc[split_idx:]
    
    features = ["gfs_hourly_gap", "icon_hourly_gap", "gfs_hourly_gap_abs", "icon_hourly_gap_abs"]
    X_train = train[features].values
    y_train = train["delta_mu"].values
    X_test = test[features].values
    y_test = test["delta_mu"].values
    
    # Ridge regression
    scaler = StandardScaler()
    X_train_s = scaler.fit_transform(X_train)
    X_test_s = scaler.transform(X_test)
    
    ridge = Ridge(alpha=1.0)
    ridge.fit(X_train_s, y_train)
    y_pred_ridge = ridge.predict(X_test_s)
    r2_ridge = r2_score(y_test, y_pred_ridge)
    mae_ridge = mean_absolute_error(y_test, y_pred_ridge)
    
    # Directional accuracy
    dir_acc = np.mean(np.sign(y_pred_ridge) == np.sign(y_test)) * 100
    
    # Baseline: predict mean
    y_baseline = np.full_like(y_test, y_train.mean())
    r2_baseline = r2_score(y_test, y_baseline)
    
    # XGBoost (nonlinear — best performer in v103)
    xgb = XGBRegressor(n_estimators=100, max_depth=3, learning_rate=0.1, random_state=42)
    xgb.fit(X_train, y_train)
    y_pred_xgb = xgb.predict(X_test)
    r2_xgb = r2_score(y_test, y_pred_xgb)
    dir_acc_xgb = np.mean(np.sign(y_pred_xgb) == np.sign(y_test)) * 100
    
    # GBM
    gbm = GradientBoostingRegressor(n_estimators=100, max_depth=3, learning_rate=0.1, random_state=42)
    gbm.fit(X_train, y_train)
    y_pred_gbm = gbm.predict(X_test)
    r2_gbm = r2_score(y_test, y_pred_gbm)
    
    # Univariate regressions
    lr_gfs = LinearRegression()
    lr_gfs.fit(X_train[:, [0]], y_train)
    y_pred_gfs = lr_gfs.predict(X_test[:, [0]])
    r2_gfs_lr = r2_score(y_test, y_pred_gfs)
    
    lr_icon = LinearRegression()
    lr_icon.fit(X_train[:, [1]], y_train)
    y_pred_icon = lr_icon.predict(X_test[:, [1]])
    r2_icon_lr = r2_score(y_test, y_pred_icon)
    
    # =============================================
    # Quintile analysis: high-gap vs low-gap events
    # =============================================
    high_gap = city_df.nlargest(len(city_df) // 5, "gfs_hourly_gap_abs")
    low_gap = city_df.nsmallest(len(city_df) // 5, "gfs_hourly_gap_abs")
    
    high_gap_mean_delta = high_gap["abs_delta_mu"].mean()
    low_gap_mean_delta = low_gap["abs_delta_mu"].mean()
    
    # Mann-Whitney test
    if len(high_gap) >= 5 and len(low_gap) >= 5:
        mw_stat, mw_p = sp_stats.mannwhitneyu(
            high_gap["abs_delta_mu"], low_gap["abs_delta_mu"],
            alternative="greater"
        )
    else:
        mw_stat, mw_p = np.nan, np.nan
    
    # Print summary
    print(f"    Mean delta_mu: {mean_delta:+.3f}°F  |  Mean GFS gap: {mean_gap_gfs:+.3f}°F  |  Mean ICON gap: {mean_gap_icon:+.3f}°F")
    print(f"    Corr(GFS gap, delta_mu): {corr_gfs:+.4f}  |  Corr(ICON gap, delta_mu): {corr_icon:+.4f}")
    print(f"    Spearman(GFS gap, delta_mu): {sp_gfs:+.4f} (p={p_gfs:.4f})  |  Spearman(ICON gap, delta_mu): {sp_icon:+.4f} (p={p_icon:.4f})")
    print(f"    Ridge R²: {r2_ridge:+.4f}  |  XGBoost R²: {r2_xgb:+.4f}  |  GBM R²: {r2_gbm:+.4f}")
    print(f"    Directional accuracy: {dir_acc:.1f}% (Ridge) / {dir_acc_xgb:.1f}% (XGB)  |  Baseline R²: {r2_baseline:+.4f}")
    print(f"    High-gap |delta_mu|: {high_gap_mean_delta:.3f}°F  |  Low-gap |delta_mu|: {low_gap_mean_delta:.3f}°F")
    print(f"    MW test p (high > low): {mw_p:.4f}")
    
    results_rows.append({
        "city": city,
        "n_events": len(city_df),
        "mean_delta_mu_f": round(mean_delta, 4),
        "std_delta_mu_f": round(std_delta, 4),
        "mean_gfs_gap_f": round(mean_gap_gfs, 4),
        "mean_icon_gap_f": round(mean_gap_icon, 4),
        "corr_gfs_gap": round(corr_gfs, 4),
        "corr_icon_gap": round(corr_icon, 4),
        "spearman_gfs": round(sp_gfs, 4),
        "p_spearman_gfs": round(p_gfs, 4),
        "spearman_icon": round(sp_icon, 4),
        "p_spearman_icon": round(p_icon, 4),
        "ridge_r2": round(r2_ridge, 4),
        "xgb_r2": round(r2_xgb, 4),
        "gbm_r2": round(r2_gbm, 4),
        "xgb_dir_acc": round(dir_acc_xgb, 1),
        "gfs_univariate_r2": round(r2_gfs_lr, 4),
        "icon_univariate_r2": round(r2_icon_lr, 4),
        "ridge_mae_f": round(mae_ridge, 4),
        "directional_accuracy_pct": round(dir_acc, 1),
        "baseline_r2": round(r2_baseline, 4),
        "high_gap_abs_delta_mu_f": round(high_gap_mean_delta, 4),
        "low_gap_abs_delta_mu_f": round(low_gap_mean_delta, 4),
        "mw_test_p": round(mw_p, 4),
        "train_size": len(train),
        "test_size": len(test),
    })

results_df = pd.DataFrame(results_rows)
results_df.to_csv(OUT_DIR / "per_city_results.csv", index=False)
print(f"\n  Saved: per_city_results.csv ({len(results_df)} cities)")

# =========================================================================
# Summary
# =========================================================================

print("\n" + "=" * 70)
print("SUMMARY")
print("=" * 70)

n_positive_r2 = (results_df["ridge_r2"] > 0).sum()
n_xgb_positive_r2 = (results_df["xgb_r2"] > 0).sum()
n_significant_spearman = (results_df["p_spearman_gfs"] < 0.10).sum()
n_positive_mw = (results_df["mw_test_p"] < 0.10).sum()

summary = {
    "n_cities": len(results_df),
    "n_cities_positive_r2": int(n_positive_r2),
    "n_cities_xgb_positive_r2": int(n_xgb_positive_r2),
    "n_cities_significant_spearman_gfs": int(n_significant_spearman),
    "n_cities_positive_mw_test": int(n_positive_mw),
    "mean_ridge_r2": round(results_df["ridge_r2"].mean(), 4),
    "max_ridge_r2": round(results_df["ridge_r2"].max(), 4),
    "best_ridge_city": results_df.loc[results_df["ridge_r2"].idxmax(), "city"],
    "mean_xgb_r2": round(results_df["xgb_r2"].mean(), 4),
    "max_xgb_r2": round(results_df["xgb_r2"].max(), 4),
    "best_xgb_city": results_df.loc[results_df["xgb_r2"].idxmax(), "city"],
    "mean_gbm_r2": round(results_df["gbm_r2"].mean(), 4),
    "mean_directional_accuracy": round(results_df["directional_accuracy_pct"].mean(), 1),
    "mean_xgb_dir_acc": round(results_df["xgb_dir_acc"].mean(), 1),
    "mean_gfs_spearman": round(results_df["spearman_gfs"].mean(), 4),
    "mean_icon_spearman": round(results_df["spearman_icon"].mean(), 4),
    "mean_high_gap_abs_delta_mu": round(results_df["high_gap_abs_delta_mu_f"].mean(), 4),
    "mean_low_gap_abs_delta_mu": round(results_df["low_gap_abs_delta_mu_f"].mean(), 4),
}

print(f"  Cities analyzed: {summary['n_cities']}")
print(f"  Cities with positive Ridge R²: {summary['n_cities_positive_r2']}/{summary['n_cities']}")
print(f"  Cities with positive XGBoost R²: {summary['n_cities_xgb_positive_r2']}/{summary['n_cities']}")
print(f"  Cities with significant GFS Spearman (p<0.10): {summary['n_cities_significant_spearman_gfs']}")
print(f"  Cities where high-gap > low-gap |delta_mu| (p<0.10): {summary['n_cities_positive_mw_test']}/{summary['n_cities']}")
print(f"  Mean Ridge R²: {summary['mean_ridge_r2']:+f}")
print(f"  Max Ridge R²: {summary['max_ridge_r2']:+f} (city: {summary['best_ridge_city']})")
print(f"  Mean XGBoost R²: {summary['mean_xgb_r2']:+f}")
print(f"  Max XGBoost R²: {summary['max_xgb_r2']:+f} (city: {summary['best_xgb_city']})")
print(f"  Mean GBM R²: {summary['mean_gbm_r2']:+f}")
print(f"  Mean directional accuracy (Ridge): {summary['mean_directional_accuracy']:.1f}%")
print(f"  Mean directional accuracy (XGBoost): {summary['mean_xgb_dir_acc']:.1f}%")
print(f"  Mean GFS Spearman: {summary['mean_gfs_spearman']:+f}")
print(f"  Mean ICON Spearman: {summary['mean_icon_spearman']:+f}")
print(f"  Mean |delta_mu| on high-gap events: {summary['mean_high_gap_abs_delta_mu']:.3f}°F")
print(f"  Mean |delta_mu| on low-gap events: {summary['mean_low_gap_abs_delta_mu']:.3f}°F")

with open(OUT_DIR / "combined_results.json", "w") as f:
    json.dump(summary, f, indent=2)
print(f"\n  Saved: combined_results.json")

# =========================================================================
# Falsification Criteria Assessment
# =========================================================================

print("\n" + "=" * 70)
print("FALSIFICATION CRITERIA ASSESSMENT")
print("=" * 70)

fc1 = summary["n_cities_positive_r2"] >= 1 and summary["max_ridge_r2"] > 0.10
print(f"\n  F1: At least 1 city with R² > +0.10")
print(f"      Max R²: {summary['max_ridge_r2']:+f} — {'PASS ✓' if summary['max_ridge_r2'] > 0.10 else 'FAIL ✗'}")

fc2 = summary["n_cities_positive_mw_test"] >= 2
print(f"\n  F2: At least 2 cities where high-gap events have higher |delta_mu| (p<0.10)")
print(f"      {summary['n_cities_positive_mw_test']} cities — {'PASS ✓' if summary['n_cities_positive_mw_test'] >= 2 else 'FAIL ✗'}")

fc3 = summary["mean_gfs_spearman"] > 0 and summary["mean_icon_spearman"] > 0
print(f"\n  F3: Mean Spearman correlations positive (signal direction matches mechanism)")
print(f"      GFS: {summary['mean_gfs_spearman']:+f}, ICON: {summary['mean_icon_spearman']:+f} — {'PASS ✓' if fc3 else 'FAIL ✗'}")

fc4 = summary["mean_high_gap_abs_delta_mu"] > summary["mean_low_gap_abs_delta_mu"]
print(f"\n  F4: High-gap events have higher |delta_mu| than low-gap events")
print(f"      High: {summary['mean_high_gap_abs_delta_mu']:.3f}°F vs Low: {summary['mean_low_gap_abs_delta_mu']:.3f}°F")
print(f"      {'PASS ✓' if fc4 else 'FAIL ✗'}")

all_pass = fc1 and fc2 and fc3 and fc4
print(f"\n  OVERALL: {'ALL CRITERIA PASS ✓' if all_pass else 'NOT ALL CRITERIA PASS'}")
if all_pass:
    print(f"  HYPOTHESIS CONFIRMED: Hourly gap predicts delta_mu for at least some cities.")
else:
    print(f"  HYPOTHESIS NOT CONFIRMED: Hourly gap does not consistently predict delta_mu.")

print("\nDone.")
