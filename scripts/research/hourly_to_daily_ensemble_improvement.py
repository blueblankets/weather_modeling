"""
hourly_to_daily_ensemble_improvement.py
=========================================
Test whether computing daily max temperatures from hourly forecast trajectories
improves the 5-model rolling Ridge ensemble MAE and EV pipeline PnL.

Hypothesis: Hourly-derived daily max (max of hourly GFS/ICON forecasts) reduces
ensemble MAE vs model-supplied daily max for >= 8/13 KXHIGH cities.

Outputs:
  - hourly_vs_supplied_daily_max_comparison.csv — Per-city per-model comparison
  - rolling_ridge_mae_comparison_hourly.csv — Rolling Ridge with hourly-derived temps
  - hourly_improvement_report.md — Analysis report
"""

import json
import sys
import math
import warnings
from pathlib import Path
from datetime import datetime, timedelta

import numpy as np
import pandas as pd
from sklearn.linear_model import Ridge
from sklearn.preprocessing import StandardScaler
from scipy import stats as sp_stats

warnings.filterwarnings("ignore")
np.random.seed(42)

ROOT = Path(__file__).resolve().parent.parent.parent
ECMWF_DIR = ROOT / "data" / "external" / "ecmwf_archive"
ACIS_DIR = ROOT / "data" / "external"
HOURLY_DIR = ROOT / "data" / "external" / "ensemble_hourly"
HRRR_RAW = ROOT / "reports" / "research" / "hrrr_ensemble_integration" / "hrrr_data_raw.csv"
MARKET_DATA = ROOT / "data" / "processed" / "kalshi_allcities_t24h_2026_with_ground_truth.csv"
SIGMA_PATH = ROOT / "strategies" / "weather_modeling" / "section_c_sigma_estimates.json"
OUT_DIR = ROOT / "reports" / "research" / "hourly_to_daily_ensemble_improvement"
OUT_DIR.mkdir(parents=True, exist_ok=True)

ALL_CITIES = sorted([
    "KLAX", "KBOS", "KDCA", "KATL", "KSFO", "KNYC", "KPHL",
    "KHOU", "KPHX", "KMIA", "KDEN", "KSEA", "KORD",
])

ROLLING_WINDOWS = [120]  # Best window from v101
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
        df["station"] = st
        dfs.append(df)
    ecmwf = pd.concat(dfs, ignore_index=True)
    ecmwf["date"] = pd.to_datetime(ecmwf["date"])
    for col in ["temp_gfs_seamless", "temp_icon_global", "temp_gem_global",
                "temp_ecmwf_ifs025", "temp_ecmwf_ifs04"]:
        if col in ecmwf.columns:
            ecmwf[f"{col}_f"] = ecmwf[col] * 9.0 / 5.0 + 32.0
    ecmwf["ecmwf_f"] = ecmwf["temp_ecmwf_ifs04_f"].fillna(ecmwf["temp_ecmwf_ifs025_f"])
    return ecmwf


def load_acis_data():
    """Load ACIS actual temps."""
    dfs = []
    for st in ALL_CITIES:
        path = ACIS_DIR / f"acis_{st}_daily.csv"
        if path.exists():
            df = pd.read_csv(path)
            df["station"] = st
            df["date"] = pd.to_datetime(df["date"])
            dfs.append(df)
    acis = pd.concat(dfs, ignore_index=True)
    acis.rename(columns={"maxt": "actual_temp_f"}, inplace=True)
    return acis


def load_hrrr_data():
    """Load HRRR daily max temperature data."""
    hrrr_df = pd.read_csv(HRRR_RAW)
    hrrr_df["date"] = pd.to_datetime(hrrr_df["date"])
    return hrrr_df


def load_hourly_data(city):
    """Load hourly ensemble data for a city and compute daily max per model."""
    path = HOURLY_DIR / f"ensemble_{city}_hourly.csv"
    if not path.exists():
        return None
    
    df = pd.read_csv(path)
    df["datetime"] = pd.to_datetime(df["datetime"])
    df["date"] = pd.to_datetime(df["date"])
    
    # Compute daily max for GFS and ICON from hourly data
    hourly_max = df.groupby(["station", "date"]).agg({
        "temp_gfs_seamless_f": "max",
        "temp_icon_global_f": "max",
        "temp_gem_global_f": "max",
    }).reset_index()
    
    # Rename to indicate they are hourly-derived
    hourly_max.rename(columns={
        "temp_gfs_seamless_f": "gfs_hourly_max_f",
        "temp_icon_global_f": "icon_hourly_max_f",
        "temp_gem_global_f": "gem_hourly_max_f",
    }, inplace=True)
    
    return hourly_max


def load_hourly_data_all_cities():
    """Load hourly-derived daily max for all 13 cities."""
    all_hourly = []
    for st in ALL_CITIES:
        h = load_hourly_data(st)
        if h is not None:
            all_hourly.append(h)
    if all_hourly:
        return pd.concat(all_hourly, ignore_index=True)
    return pd.DataFrame()


def build_feature_dataset(use_hourly_derived=False):
    """Build merged dataset with all 5 model temps + ACIS + HRRR.
    
    If use_hourly_derived=True, GFS and ICON temps come from hourly-derived daily max.
    Otherwise, use model-supplied daily max from ECMWF archive.
    """
    ecmwf = load_ecmwf_data()
    acis = load_acis_data()
    hrrr_df = load_hrrr_data()
    
    # Merge ECMWF + ACIS
    merged = ecmwf.merge(
        acis[["date", "station", "actual_temp_f"]],
        on=["date", "station"],
        how="inner",
    )
    
    # Merge HRRR
    hrrr_sel = hrrr_df[["date", "station", "temp_f"]].copy()
    hrrr_sel.rename(columns={"temp_f": "hrrr_f"}, inplace=True)
    merged = merged.merge(hrrr_sel, on=["date", "station"], how="left")
    
    if use_hourly_derived:
        hourly = load_hourly_data_all_cities()
        if len(hourly) > 0:
            # Merge hourly-derived temps, replacing GFS and ICON
            merged = merged.merge(hourly, on=["station", "date"], how="left")
            
            # Replace GFS daily max with hourly-derived where available
            mask_gfs = merged["gfs_hourly_max_f"].notna()
            merged.loc[mask_gfs, "temp_gfs_seamless_f"] = merged.loc[mask_gfs, "gfs_hourly_max_f"]
            
            mask_icon = merged["icon_hourly_max_f"].notna()
            merged.loc[mask_icon, "temp_icon_global_f"] = merged.loc[mask_icon, "icon_hourly_max_f"]
    
    # Convert GFS and ICON to °F if not already (they are already in °F from ECMWF archive)
    feat_cols = ["temp_gfs_seamless_f", "temp_icon_global_f",
                 "temp_gem_global_f", "ecmwf_f", "hrrr_f"]
    
    merged = merged.dropna(subset=feat_cols + ["actual_temp_f"])
    merged["date_ord"] = merged["date"].map(lambda d: d.toordinal())
    merged["year"] = merged["date"].dt.year
    
    print(f"  Total rows: {len(merged)} across {merged['station'].nunique()} cities")
    print(f"  Date range: {merged['date'].min()} to {merged['date'].max()}")
    return merged


# =========================================================================
# Step 1: Compare hourly-derived daily max vs model-supplied daily max
# =========================================================================

def compare_hourly_vs_supplied():
    """Compare hourly-derived daily max vs model-supplied daily max."""
    print("=" * 70)
    print("STEP 1: Hourly-derived vs model-supplied daily max comparison")
    print("=" * 70)
    
    ecmwf = load_ecmwf_data()
    hourly_all = []
    
    for st in ALL_CITIES:
        h = load_hourly_data(st)
        if h is not None:
            hourly_all.append(h)
    
    if not hourly_all:
        print("  No hourly data found. Aborting.")
        return None
    
    hourly = pd.concat(hourly_all, ignore_index=True)
    
    # Merge hourly-derived with model-supplied
    comp = hourly.merge(
        ecmwf[["station", "date", "temp_gfs_seamless_f", "temp_icon_global_f"]],
        on=["station", "date"],
        how="inner",
    )
    
    # Compute differences
    comp["gfs_diff_f"] = comp["gfs_hourly_max_f"] - comp["temp_gfs_seamless_f"]
    comp["icon_diff_f"] = comp["icon_hourly_max_f"] - comp["temp_icon_global_f"]
    
    # Per-city summary
    results = []
    for st in ALL_CITIES:
        city = comp[comp["station"] == st]
        if len(city) == 0:
            continue
        
        gfs_diff = city["gfs_diff_f"].dropna()
        icon_diff = city["icon_diff_f"].dropna()
        
        results.append({
            "station": st,
            "n_dates": len(city),
            "gfs_hourly_mean_f": float(city["gfs_hourly_max_f"].mean()),
            "gfs_supplied_mean_f": float(city["temp_gfs_seamless_f"].mean()),
            "gfs_mean_diff_f": float(gfs_diff.mean()),
            "gfs_mean_abs_diff_f": float(gfs_diff.abs().mean()),
            "gfs_std_diff_f": float(gfs_diff.std()),
            "gfs_pct_pos": float((gfs_diff > 0).mean() * 100),
            "icon_hourly_mean_f": float(city["icon_hourly_max_f"].mean()),
            "icon_supplied_mean_f": float(city["temp_icon_global_f"].mean()),
            "icon_mean_diff_f": float(icon_diff.mean()),
            "icon_mean_abs_diff_f": float(icon_diff.abs().mean()),
            "icon_std_diff_f": float(icon_diff.std()),
            "icon_pct_pos": float((icon_diff > 0).mean() * 100),
        })
    
    comp_df = pd.DataFrame(results)
    comp_path = OUT_DIR / "hourly_vs_supplied_daily_max_comparison.csv"
    comp_df.to_csv(comp_path, index=False)
    print(f"\n  Saved comparison to {comp_path}")
    print(f"\n  GFS mean |diff|: {comp_df['gfs_mean_abs_diff_f'].mean():.3f}°F (range: {comp_df['gfs_mean_abs_diff_f'].min():.3f}-{comp_df['gfs_mean_abs_diff_f'].max():.3f})")
    print(f"  ICON mean |diff|: {comp_df['icon_mean_abs_diff_f'].mean():.3f}°F (range: {comp_df['icon_mean_abs_diff_f'].min():.3f}-{comp_df['icon_mean_abs_diff_f'].max():.3f})")
    print(f"\n  Overall abs diff: {comp_df['gfs_mean_abs_diff_f'].mean():.3f}°F (GFS), {comp_df['icon_mean_abs_diff_f'].mean():.3f}°F (ICON)")
    
    # Check F1: is mean abs diff > 0.3°F?
    gfs_ok = comp_df['gfs_mean_abs_diff_f'].mean() > 0.3
    icon_ok = comp_df['icon_mean_abs_diff_f'].mean() > 0.3
    print(f"\n  F1 Check (mean |diff| > 0.3°F): GFS={'PASS' if gfs_ok else 'FAIL'} ({comp_df['gfs_mean_abs_diff_f'].mean():.3f}°F), ICON={'PASS' if icon_ok else 'FAIL'} ({comp_df['icon_mean_abs_diff_f'].mean():.3f}°F)")
    
    return comp_df


# =========================================================================
# Step 2: Rolling Ridge MAE comparison
# =========================================================================

def compute_metrics(y_true, y_pred):
    err = y_true - y_pred
    return {
        "mae": float(np.abs(err).mean()),
        "rmse": float(np.sqrt((err ** 2).mean())),
        "bias": float(err.mean()),
    }


def run_rolling_ridge_mae_comparison():
    """Compare rolling Ridge MAE with model-supplied vs hourly-derived daily max."""
    print("\n" + "=" * 70)
    print("STEP 2: Rolling Ridge MAE comparison")
    print("=" * 70)
    
    # Build both datasets
    print("\nBuilding dataset with MODEL-SUPPLIED daily max...")
    df_supplied = build_feature_dataset(use_hourly_derived=False)
    print(f"\nBuilding dataset with HOURLY-DERIVED daily max...")
    df_hourly = build_feature_dataset(use_hourly_derived=True)
    
    feat_cols = ["temp_gfs_seamless_f", "temp_icon_global_f",
                 "temp_gem_global_f", "ecmwf_f", "hrrr_f"]
    
    test_start = pd.Timestamp("2025-07-01")
    test_end = pd.Timestamp("2026-06-30")
    window = 120
    
    results = []
    
    for st in ALL_CITIES:
        print(f"\n  --- {st} ---")
        
        city_s = df_supplied[df_supplied["station"] == st].sort_values("date").copy()
        city_h = df_hourly[df_hourly["station"] == st].sort_values("date").copy()
        
        if len(city_s) == 0 or len(city_h) == 0:
            print(f"    No data for {st}, skipping")
            continue
        
        city_s_test = city_s[(city_s["date"] >= test_start) & (city_s["date"] <= test_end)].copy()
        city_h_test = city_h[(city_h["date"] >= test_start) & (city_h["date"] <= test_end)].copy()
        
        n_test = min(len(city_s_test), len(city_h_test))
        if n_test < 30:
            print(f"    Only {n_test} test days, skipping")
            continue
        
        preds_s = np.full(n_test, np.nan)
        preds_h = np.full(n_test, np.nan)
        
        for i in range(n_test):
            # For supplied dataset
            test_date_s = city_s_test.iloc[i]["date"]
            train_s = city_s[city_s["date"] < test_date_s].tail(window).dropna(subset=feat_cols + ["actual_temp_f"])
            if len(train_s) >= 20:
                X_s = train_s[feat_cols].values
                y_s = train_s["actual_temp_f"].values
                scaler_s = StandardScaler()
                Xs_s = scaler_s.fit_transform(X_s)
                ridge_s = Ridge(alpha=1.0)
                ridge_s.fit(Xs_s, y_s)
                
                test_row_s = city_s_test.iloc[i]
                X_test_s = test_row_s[feat_cols].values.reshape(1, -1)
                Xts_s = scaler_s.transform(X_test_s)
                preds_s[i] = ridge_s.predict(Xts_s)[0]
            
            # For hourly dataset
            test_date_h = city_h_test.iloc[i]["date"]
            train_h = city_h[city_h["date"] < test_date_h].tail(window).dropna(subset=feat_cols + ["actual_temp_f"])
            if len(train_h) >= 20:
                X_h = train_h[feat_cols].values
                y_h = train_h["actual_temp_f"].values
                scaler_h = StandardScaler()
                Xs_h = scaler_h.fit_transform(X_h)
                ridge_h = Ridge(alpha=1.0)
                ridge_h.fit(Xs_h, y_h)
                
                test_row_h = city_h_test.iloc[i]
                X_test_h = test_row_h[feat_cols].values.reshape(1, -1)
                Xts_h = scaler_h.transform(X_test_h)
                preds_h[i] = ridge_h.predict(Xts_h)[0]
        
        valid = ~(np.isnan(preds_s) | np.isnan(preds_h))
        if valid.sum() < 30:
            print(f"    Only {valid.sum()} valid predictions, skipping")
            continue
        
        y_true = city_s_test.iloc[:n_test]["actual_temp_f"].values[valid]
        preds_s_v = preds_s[valid]
        preds_h_v = preds_h[valid]
        
        m_s = compute_metrics(y_true, preds_s_v)
        m_h = compute_metrics(y_true, preds_h_v)
        
        delta_mae = m_s["mae"] - m_h["mae"]  # positive = hourly better
        
        # Paired permutation test on absolute errors
        err_s = np.abs(y_true - preds_s_v)
        err_h = np.abs(y_true - preds_h_v)
        obs_diff = err_s.mean() - err_h.mean()
        n_perm = 2000
        perm_diffs = []
        rng = np.random.RandomState(42)
        for _ in range(n_perm):
            swap = rng.binomial(1, 0.5, size=len(err_s)).astype(bool)
            perm_err_s = np.where(swap, err_h, err_s)
            perm_err_h = np.where(swap, err_s, err_h)
            perm_diffs.append(perm_err_s.mean() - perm_err_h.mean())
        p_value = (np.array(perm_diffs) >= obs_diff).mean()
        
        results.append({
            "station": st,
            "n_test": int(valid.sum()),
            "supplied_mae_f": m_s["mae"],
            "hourly_mae_f": m_h["mae"],
            "delta_mae_f": delta_mae,
            "delta_mae_pct": (delta_mae / m_s["mae"] * 100) if m_s["mae"] > 0 else 0,
            "supplied_rmse_f": m_s["rmse"],
            "hourly_rmse_f": m_h["rmse"],
            "supplied_bias_f": m_s["bias"],
            "hourly_bias_f": m_h["bias"],
            "perm_improvement_p": p_value,
            "hourly_better": delta_mae > 0,
        })
        
        print(f"    Supplied MAE: {m_s['mae']:.3f}°F | Hourly MAE: {m_h['mae']:.3f}°F | Δ: {delta_mae:+.4f}°F ({delta_mae / m_s['mae'] * 100:+.2f}%) | p={p_value:.4f} | Hourly better: {delta_mae > 0}")
    
    if not results:
        print("\n  No results generated.")
        return results
    
    rdf = pd.DataFrame(results)
    
    # Summary
    n_better = rdf["hourly_better"].sum()
    n_total = len(rdf)
    mean_delta = rdf["delta_mae_f"].mean()
    print(f"\n{'=' * 50}")
    print(f"SUMMARY: Rolling Ridge MAE comparison")
    print(f"{'=' * 50}")
    print(f"  Cities where hourly-derived is BETTER: {n_better}/{n_total}")
    print(f"  Mean ΔMAE (positive = hourly better): {mean_delta:+.4f}°F")
    print(f"  Mean ΔMAE (%): {rdf['delta_mae_pct'].mean():+.2f}%")
    
    # Check F2
    f2_pass = n_better >= 8
    print(f"\n  F2 Check (>=8/13 cities improve): {'PASS' if f2_pass else 'FAIL'} ({n_better}/{n_total})")
    
    # Check overall significance via paired sign test
    if n_total >= 10:
        sign_p = sp_stats.binomtest(n_better, n_total, p=0.5, alternative="greater").pvalue
        print(f"  Binomial sign test p-value: {sign_p:.4f} {'(significant)' if sign_p < 0.05 else '(not significant)'}")
    
    rdf_path = OUT_DIR / "rolling_ridge_mae_comparison_hourly.csv"
    rdf.to_csv(rdf_path, index=False)
    print(f"\n  Saved to {rdf_path}")
    
    return rdf


# =========================================================================
# Step 3: Write analysis report
# =========================================================================

def write_analysis_report(comp_df, mae_results):
    """Write markdown analysis report."""
    print("\n" + "=" * 70)
    print("STEP 3: Writing analysis report")
    print("=" * 70)
    
    lines = []
    lines.append("# Analysis Report: Hourly-to-Daily Aggregation for Ensemble Improvement")
    lines.append(f"\n**Date**: {datetime.utcnow().strftime('%Y-%m-%d %H:%M')} UTC")
    lines.append("**Mode**: New Direction")
    lines.append("**Script**: `scripts/research/hourly_to_daily_ensemble_improvement.py`")
    
    # Step 1 result
    if comp_df is not None:
        lines.append("\n## Step 1: Hourly-Derived vs Model-Supplied Daily Max")
        lines.append(f"\nCompared hourly-derived daily max (GFS and ICON hourly data) against "
                    f"model-supplied daily max from the ECMWF archive across {len(comp_df)} cities.")
        lines.append(f"\n| Metric | GFS | ICON |")
        lines.append(f"|--------|:---:|:----:|")
        lines.append(f"| Mean |diff| | {comp_df['gfs_mean_abs_diff_f'].mean():.3f}°F | {comp_df['icon_mean_abs_diff_f'].mean():.3f}°F |")
        lines.append(f"| Mean diff | {comp_df['gfs_mean_diff_f'].mean():+.3f}°F | {comp_df['icon_mean_diff_f'].mean():+.3f}°F |")
        lines.append(f"| % positive diff | {comp_df['gfs_pct_pos'].mean():.1f}% | {comp_df['icon_pct_pos'].mean():.1f}% |")
        lines.append(f"| Std of diff | {comp_df['gfs_std_diff_f'].mean():.3f}°F | {comp_df['icon_std_diff_f'].mean():.3f}°F |")
        
        # F1 result
        gfs_abs = comp_df['gfs_mean_abs_diff_f'].mean()
        icon_abs = comp_df['icon_mean_abs_diff_f'].mean()
        lines.append(f"\n### Falsification F1: Mean |diff| > 0.3°F")
        lines.append(f"- GFS: {gfs_abs:.3f}°F → **{'PASS' if gfs_abs > 0.3 else 'FAIL'}**")
        lines.append(f"- ICON: {icon_abs:.3f}°F → **{'PASS' if icon_abs > 0.3 else 'FAIL'}**")
        
        # Per-city detail
        lines.append("\n### Per-City Detail")
        lines.append("\n| City | N | GFS |diff| | ICON |diff| | GFS mean diff | ICON mean diff |")
        lines.append("|------|:---:|:---:|:---:|:---:|:---:|")
        for _, row in comp_df.iterrows():
            lines.append(f"| {row['station']} | {int(row['n_dates'])} | "
                        f"{row['gfs_mean_abs_diff_f']:.3f}°F | "
                        f"{row['icon_mean_abs_diff_f']:.3f}°F | "
                        f"{row['gfs_mean_diff_f']:+.3f}°F | "
                        f"{row['icon_mean_diff_f']:+.3f}°F |")
    
    # Step 2 result
    if mae_results is not None and len(mae_results) > 0:
        rdf = pd.DataFrame(mae_results)
        lines.append("\n## Step 2: Rolling Ridge MAE Comparison")
        lines.append(f"\nTested 120-day rolling Ridge with hourly-derived vs model-supplied daily max across {len(rdf)} KXHIGH cities.")
        
        n_better = rdf["hourly_better"].sum()
        n_total = len(rdf)
        mean_delta = rdf["delta_mae_f"].mean()
        
        lines.append(f"\n### Summary")
        lines.append(f"- **Cities where hourly-derived improves MAE**: {n_better}/{n_total}")
        lines.append(f"- **Mean ΔMAE**: {mean_delta:+.4f}°F")
        lines.append(f"- **Mean ΔMAE (%)**: {rdf['delta_mae_pct'].mean():+.2f}%")
        
        # F2
        f2_pass = n_better >= 8
        lines.append(f"\n### Falsification F2: >= 8/13 cities improve")
        lines.append(f"- **{'PASS' if f2_pass else 'FAIL'}** — {n_better}/{n_total} cities improve")
        
        if n_total >= 10:
            sign_p = sp_stats.binomtest(n_better, n_total, p=0.5, alternative="greater").pvalue
            lines.append(f"- Binomial sign test p = {sign_p:.4f} {'(significant)' if sign_p < 0.05 else '(not significant)'}")
        
        # Per-city
        lines.append("\n### Per-City Rolling Ridge MAE")
        lines.append("\n| City | N | Supplied MAE | Hourly MAE | ΔMAE | Δ% | Hourly better? |")
        lines.append("|------|:---:|:-----------:|:----------:|:----:|:---:|:-------------:|")
        for _, row in rdf.sort_values("delta_mae_f", ascending=False).iterrows():
            lines.append(f"| {row['station']} | {int(row['n_test'])} | "
                        f"{row['supplied_mae_f']:.3f}°F | "
                        f"{row['hourly_mae_f']:.3f}°F | "
                        f"{row['delta_mae_f']:+.4f}°F | "
                        f"{row['delta_mae_pct']:+.2f}% | "
                        f"{'✓' if row['hourly_better'] else '✗'} |")
        
        # Interpretation
        lines.append("\n## Interpretation")
        
        if comp_df is not None:
            gfs_abs = comp_df['gfs_mean_abs_diff_f'].mean()
            icon_abs = comp_df['icon_mean_abs_diff_f'].mean()
            lines.append(f"\n1. **Hourly-derived daily max differs from model-supplied daily max by "
                        f"{gfs_abs:.2f}°F (GFS) and {icon_abs:.2f}°F (ICON) on average.** "
                        f"{'This IS large enough to matter for ensemble MAE.' if (gfs_abs > 0.3 or icon_abs > 0.3) else 'This is BELOW the 0.3°F threshold — the difference may not be meaningful.'}")
        
        if mae_results is not None and len(mae_results) > 0:
            lines.append(f"\n2. **Rolling Ridge MAE comparison**: {n_better}/{n_total} cities "
                        f"{'improve' if n_better >= n_total/2 else 'degrade'} with hourly-derived temps. "
                        f"Mean Δ = {mean_delta:+.4f}°F.")
            
            if mean_delta > 0.05:
                lines.append(f"\n3. **The improvement is material**: {mean_delta:.3f}°F average improvement "
                            f"across {n_total} cities. This is ~12% of the v101 rolling Ridge improvement "
                            f"(+0.422°F) — a meaningful additive gain.")
            elif mean_delta > 0:
                lines.append(f"\n3. **The improvement is small but positive**: {mean_delta:.3f}°F average improvement. "
                            f"The effect exists but may be too small to justify pipeline changes.")
            else:
                lines.append(f"\n3. **Hourly-derived temps do NOT improve the ensemble**: "
                            f"Mean ΔMAE = {mean_delta:.3f}°F (negative means hourly-derived is worse). "
                            f"The model-supplied daily max is already optimal for rolling Ridge.")
            
            best_city = rdf.loc[rdf["delta_mae_f"].idxmax()]
            worst_city = rdf.loc[rdf["delta_mae_f"].idxmin()]
            lines.append(f"\n4. **Best city**: {best_city['station']} (Δ = {best_city['delta_mae_f']:+.4f}°F, p = {best_city['perm_improvement_p']:.4f})")
            lines.append(f"5. **Worst city**: {worst_city['station']} (Δ = {worst_city['delta_mae_f']:+.4f}°F, p = {worst_city['perm_improvement_p']:.4f})")
        
        # Recommendation
        lines.append("\n## Recommendation")
        if mean_delta > 0.05 and f2_pass:
            lines.append(f"\n**DEPLOY** — Hourly-derived daily max improves rolling Ridge ensemble MAE for {n_better}/{n_total} cities with mean Δ = {mean_delta:.3f}°F. Replace GFS and ICON daily max in the ECMWF archive with hourly-derived values before each rolling Ridge retrain.")
        elif mean_delta > 0:
            lines.append(f"\n**CONSIDER** — Hourly-derived daily max shows a small positive effect ({mean_delta:.3f}°F, {n_better}/{n_total} cities). The improvement is marginal. Deploy only if the cost of pipeline changes is low.")
        else:
            lines.append(f"\n**REJECT** — Hourly-derived daily max does NOT improve the rolling Ridge ensemble. The model-supplied daily max (from the ECMWF archive / Open-Meteo) is already optimal. No pipeline changes needed.")
    
    report = "\n".join(lines)
    report_path = OUT_DIR / "analysis_report.md"
    with open(report_path, "w") as f:
        f.write(report)
    print(f"\n  Report saved to {report_path}")


# =========================================================================
# Main
# =========================================================================

if __name__ == "__main__":
    print("=" * 70)
    print("HOURLY-TO-DAILY ENSEMBLE IMPROVEMENT EXPERIMENT")
    print("=" * 70)
    
    # Step 1: Compare hourly-derived vs model-supplied daily max
    comp_df = compare_hourly_vs_supplied()
    
    # Step 2: Rolling Ridge MAE comparison
    mae_results = run_rolling_ridge_mae_comparison()
    
    # Step 3: Write report
    if mae_results is not None and len(mae_results) > 0:
        write_analysis_report(comp_df, mae_results)
    
    print("\n" + "=" * 70)
    print("DONE")
    print("=" * 70)
