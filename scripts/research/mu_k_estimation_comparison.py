"""
mu_k_estimation_comparison.py
=================================
Compare 5 methods of estimating market-implied temperature (mu_k) from
Kalshi KXHIGH bracket prices. Measure each method's MAE vs actual
settlement temperature, per city, and determine which method produces
the best ensemble-vs-market advantage.

Methods:
1. Baseline (current) — highest-midpoint bracket center
2. Probability-weighted mean — sum(bracket_center * midpoint) / sum(midpoint)
3. Volume-weighted bracket center — highest-volume bracket center
4. CDF interpolation — linear interpolation of bracket prices as CDF, find temp where CDF=0.5
5. Gaussian CDF fit — fit N(mu, sigma) minimizing MSE(bracket_price, CDF_prediction)

Usage:
  .venv/Scripts/python.exe scripts/research/mu_k_estimation_comparison.py

Output:
  reports/research/mu_k_estimation_improvement/analysis_report.md
  reports/research/mu_k_estimation_improvement/per_city_results.csv
  reports/research/mu_k_estimation_improvement/gate_comparison.csv
"""

import os
import sys
import json
import math
from pathlib import Path
from datetime import datetime
from collections import defaultdict

import numpy as np
import pandas as pd
from scipy import stats, optimize

ROOT = Path(__file__).resolve().parent.parent.parent

# Paths
MARKET_DATA = ROOT / "data" / "processed" / "kalshi_allcities_t24h_2026_with_ground_truth.csv"
GATE_RESULTS = ROOT / "strategies" / "weather_modeling" / "section_c_gate_results.csv"
OUTPUT_DIR = ROOT / "reports" / "research" / "mu_k_estimation_improvement"
OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

# Gate-passing cities
GATE_CITIES = ["KLAX", "KMIA", "KATL", "KBOS", "KHOU", "KNYC", "KDCA", "KSFO", "KPHX", "KSEA"]

# Ensemble MAEs from section_c_gate_results.csv (best features per city)
ENSEMBLE_MAE = {
    "KLAX": 0.998,
    "KMIA": 0.984,
    "KATL": 1.393,
    "KBOS": 1.858,
    "KHOU": 1.270,
    "KNYC": 1.542,
    "KDCA": 1.785,
    "KSFO": 1.722,
    "KPHX": 0.937,
    "KSEA": 1.331,
}


def get_bracket_center(row):
    """Get the center temperature of a bracket."""
    if row["strike_type"] == "between":
        if pd.notna(row["floor_strike"]) and pd.notna(row["cap_strike"]):
            return (float(row["floor_strike"]) + float(row["cap_strike"])) / 2
    elif row["strike_type"] == "greater":
        if pd.notna(row["floor_strike"]):
            return float(row["floor_strike"]) + 0.5
    elif row["strike_type"] == "less":
        if pd.notna(row["cap_strike"]):
            return float(row["cap_strike"]) - 0.5
    return None


def get_bracket_bounds(row):
    """Get the left and right bounds of a bracket (for CDF)."""
    left = None
    right = None
    if row["strike_type"] == "between":
        if pd.notna(row["floor_strike"]):
            left = float(row["floor_strike"])
        if pd.notna(row["cap_strike"]):
            right = float(row["cap_strike"])
    elif row["strike_type"] == "greater":
        if pd.notna(row["floor_strike"]):
            left = float(row["floor_strike"])
        right = left + 30  # arbitrary upper bound
    elif row["strike_type"] == "less":
        if pd.notna(row["cap_strike"]):
            right = float(row["cap_strike"])
        left = right - 30  # arbitrary lower bound
    return left, right


def method_baseline(event_rows):
    """
    Current method: sort by midpoint descending, take highest bracket's center.
    """
    sorted_rows = sorted(event_rows, key=lambda r: r["midpoint"], reverse=True)
    if not sorted_rows:
        return None
    return sorted_rows[0]["center"]


def method_pw_mean(event_rows):
    """
    Probability-weighted mean of bracket centers.
    mu_k = sum(bracket_center * midpoint_price) / sum(midpoint_price)
    """
    total_weight = 0.0
    total_weighted_temp = 0.0
    
    for r in event_rows:
        center = r["center"]
        mp = r["midpoint"]
        if center is None or mp is None or mp <= 0 or mp >= 1:
            continue
        # Use a small offset to avoid division by zero with near-zero brackets
        weight = mp
        total_weight += weight
        total_weighted_temp += center * weight
    
    if total_weight < 0.001:
        return None
    return total_weighted_temp / total_weight


def method_volume_weighted(event_rows):
    """
    Pick the bracket with the highest trade volume, use its center.
    If volume is missing/zero, fall back to baseline.
    """
    valid = [r for r in event_rows if r.get("volume") is not None and r["volume"] > 0]
    if not valid:
        return method_baseline(event_rows)
    best = max(valid, key=lambda r: r["volume"])
    return best["center"]


def method_cdf_interpolation(event_rows):
    """
    Treat bracket midpoints as CDF values at bracket temperatures.
    Linearly interpolate to find the temperature where CDF=0.5.
    """
    points = []
    for r in event_rows:
        center = r["center"]
        mp = r["midpoint"]
        if center is None or mp is None:
            continue
        points.append((center, mp))
    
    if len(points) < 2:
        return None
    
    # Sort by temperature
    points.sort(key=lambda x: x[0])
    
    # Clamp: if no data below/above 0.5, extrapolate
    temps = np.array([p[0] for p in points])
    cdfs = np.array([p[1] for p in points])
    
    # Find where CDF crosses 0.5
    if cdfs[0] >= 0.5:
        # All brackets at 0.5+; mu_k is at or below lowest temp
        return temps[0] - 1.0
    if cdfs[-1] <= 0.5:
        # All brackets at 0.5-; mu_k is at or above highest temp
        return temps[-1] + 1.0
    
    # Linear interpolation
    for i in range(len(points) - 1):
        if cdfs[i] <= 0.5 <= cdfs[i + 1]:
            t = (0.5 - cdfs[i]) / (cdfs[i + 1] - cdfs[i])
            return temps[i] + t * (temps[i + 1] - temps[i])
    
    return None


def gaussian_cdf_fit(points):
    """
    Fit N(mu, sigma) to bracket midpoint prices by minimizing
    MSE between observed prices and predicted CDF probabilities.
    Uses brute-force grid search for speed and reliability.
    """
    points = [(c, mp) for c, mp in points if mp > 0.001 and mp < 0.999]
    if len(points) < 2:
        return None, None
    
    temps = np.array([p[0] for p in points])
    prices = np.array([p[1] for p in points])
    
    # Grid search over mu and sigma
    total_w = max(np.sum(prices), 0.001)
    mu_center = np.sum(temps * prices) / total_w
    sigma_center = max(0.5, np.sqrt(np.sum(prices * (temps - mu_center) ** 2) / total_w))
    
    # Fast grid: 20x20 grid over plausible ranges
    mu_range = np.linspace(mu_center - 10, mu_center + 10, 40)
    sigma_range = np.linspace(max(0.3, sigma_center * 0.3), min(20, sigma_center * 2.5), 30)
    
    best_loss = float('inf')
    best_mu = mu_center
    best_sigma = sigma_center
    
    for mu in mu_range:
        # Precompute CDF for all sigma at this mu
        for sigma in sigma_range:
            predicted = stats.norm.cdf(temps, mu, sigma)
            loss = np.mean((prices - predicted) ** 2)
            if loss < best_loss:
                best_loss = loss
                best_mu = mu
                best_sigma = sigma
    
    if 50 < best_mu < 130 and 0.1 < best_sigma < 20:
        return best_mu, best_sigma
    
    return mu_center, sigma_center


def method_gaussian_fit(event_rows):
    """
    Fit Gaussian CDF to all bracket prices.
    Returns mu_k (and also sigma_k for analysis).
    """
    points = []
    for r in event_rows:
        center = r["center"]
        mp = r["midpoint"]
        if center is not None and mp is not None and mp >= 0 and mp <= 1:
            # Get the left bound for CDF interpretation
            # For "greater" brackets, P(T > floor) = price. CDF at floor = 1 - price.
            # For "less" brackets, P(T < cap) = price. CDF at cap = price.
            # For "between", need to assign CDF at the midpoint.
            if r["strike_type"] == "greater":
                # P(T > floor) = price → CDF(floor) = 1 - price
                cdf_point = 1.0 - mp
                temp_point = r["left"]
            elif r["strike_type"] == "less":
                # P(T < cap) = price → CDF(cap) = price
                cdf_point = mp
                temp_point = r["right"]
            else:  # between
                # Use bracket center as the point on the CDF
                cdf_point = mp
                temp_point = center
            points.append((temp_point, mp))
    
    if len(points) < 2:
        return None, None
    
    mu, sigma = gaussian_cdf_fit(points)
    return mu, sigma


def run_analysis():
    print("=" * 60)
    print("MU_K ESTIMATION METHOD COMPARISON")
    print("=" * 60)
    print()
    
    # Load market data
    print("Loading market data...")
    df = pd.read_csv(MARKET_DATA)
    df["event_date"] = pd.to_datetime(df["event_date"])
    print(f"  Total rows: {len(df)}")
    
    # Filter to gate-passing cities
    df = df[df["nws_station"].isin(GATE_CITIES)].copy()
    print(f"  Gate-passing city rows: {len(df)}")
    
    # Filter valid bracket types
    valid_types = ["between", "greater", "less"]
    df = df[df["strike_type"].isin(valid_types)].copy()
    print(f"  Valid bracket rows: {len(df)}")
    
    # Drop rows with missing prices/bracket info
    df = df.dropna(subset=["t24h_yes_bid", "t24h_yes_ask", "t24h_midpoint"])
    print(f"  With valid prices: {len(df)}")
    
    # Add bracket centers and bounds
    df["center"] = df.apply(get_bracket_center, axis=1)
    bounds = df.apply(get_bracket_bounds, axis=1)
    df["left"] = bounds.apply(lambda x: x[0])
    df["right"] = bounds.apply(lambda x: x[1])
    
    # Drop rows without a center
    df = df.dropna(subset=["center"])
    print(f"  With bracket centers: {len(df)}")
    print()
    
    # Group by (city, event_date) — each group is one event's brackets
    groups = df.groupby(["nws_station", "event_date"])
    print(f"  Unique events: {len(groups)}")
    print()
    
    # Run each method
    all_results = []
    method_names = ["baseline", "pw_mean", "volume", "cdf_interp", "gaussian"]
    method_col_map = {"baseline": "mu_baseline", "pw_mean": "mu_pw_mean", "volume": "mu_volume", "cdf_interp": "mu_cdf_interp", "gaussian": "mu_gaussian"}
    
    for (city, event_date), group in groups:
        actual_temp = group["actual_temp"].iloc[0]
        result_actual = group["result"].iloc[0]
        
        # Build event_rows
        event_rows = []
        for _, row in group.iterrows():
            event_rows.append({
                "center": row["center"],
                "midpoint": row["t24h_midpoint"],
                "bid": row["t24h_yes_bid"],
                "ask": row["t24h_yes_ask"],
                "volume": row["total_volume"] if pd.notna(row["total_volume"]) else 0,
                "strike_type": row["strike_type"],
                "left": row["left"],
                "right": row["right"],
            })
        
        mu_baseline = method_baseline(event_rows)
        mu_pw_mean = method_pw_mean(event_rows)
        mu_volume = method_volume_weighted(event_rows)
        mu_cdf_interp = method_cdf_interpolation(event_rows)
        mu_gaussian, sigma_gaussian = method_gaussian_fit(event_rows)
        
        record = {
            "city": city,
            "event_date": event_date,
            "actual_temp": actual_temp,
            "result": result_actual,
            "n_brackets": len(event_rows),
            "mu_baseline": mu_baseline,
            "mu_pw_mean": mu_pw_mean,
            "mu_volume": mu_volume,
            "mu_cdf_interp": mu_cdf_interp,
            "mu_gaussian": mu_gaussian,
            "sigma_gaussian": sigma_gaussian,
        }
        all_results.append(record)
    
    results_df = pd.DataFrame(all_results)
    print(f"Total events analyzed: {len(results_df)}")
    print()
    
    # Compute MAE for each method, per city
    print("=" * 60)
    print("PER-CITY MAE BY METHOD")
    print("=" * 60)
    
    city_results = []
    for city in GATE_CITIES:
        city_data = results_df[results_df["city"] == city].copy()
        
        city_row = {"city": city, "n_events": len(city_data)}
        ensemble_mae = ENSEMBLE_MAE.get(city, None)
        
        for method in method_names:
            col = method_col_map[method]
            valid = city_data.dropna(subset=[col])
            if len(valid) > 0:
                mae = (valid["actual_temp"] - valid[col]).abs().mean()
                mae_std = (valid["actual_temp"] - valid[col]).abs().std()
                bias = (valid["actual_temp"] - valid[col]).mean()
                city_row[f"mae_{method}"] = round(mae, 3)
                city_row[f"mae_std_{method}"] = round(mae_std, 3)
                city_row[f"bias_{method}"] = round(bias, 3)
                city_row[f"n_{method}"] = len(valid)
                
                # Ensemble advantage
                if ensemble_mae is not None:
                    adv = ensemble_mae - mae
                    city_row[f"adv_{method}"] = round(adv, 3)
                    # Gate pass threshold
                    passes = "TRUE" if adv >= 0 else "FALSE"
                    city_row[f"gate_{method}"] = passes
                else:
                    city_row[f"adv_{method}"] = None
                    city_row[f"gate_{method}"] = "?"
            else:
                city_row[f"mae_{method}"] = None
                city_row[f"mae_std_{method}"] = None
                city_row[f"bias_{method}"] = None
                city_row[f"n_{method}"] = 0
                city_row[f"adv_{method}"] = None
                city_row[f"gate_{method}"] = "?"
        
        city_results.append(city_row)
        
        # Print
        print(f"\n{city} ({len(city_data)} events, ensemble MAE={ensemble_mae}):")
        for method in method_names:
            col = method_col_map[method]
            mae = city_row.get(f"mae_{method}")
            adv = city_row.get(f"adv_{method}")
            gate = city_row.get(f"gate_{method}")
            n = city_row.get(f"n_{method}", 0)
            bias = city_row.get(f"bias_{method}")
            if mae is not None:
                print(f"  {method:20s}: MAE={mae:.3f}F  adv={adv:+.3f}F  gate={gate}  bias={bias:+.3f}F  n={n}")
            else:
                print(f"  {method:20s}: (no valid estimates)")
    
    city_df = pd.DataFrame(city_results)
    
    # Overall ranking
    print("\n" + "=" * 60)
    print("OVERALL RANKING (mean MAE across cities)")
    print("=" * 60)
    
    overall = {}
    for method in method_names:
        maes = [r.get(f"mae_{method}") for r in city_results if r.get(f"mae_{method}") is not None]
        advs = [r.get(f"adv_{method}") for r in city_results if r.get(f"adv_{method}") is not None]
        if maes:
            overall[method] = {
                "mean_mae": round(np.mean(maes), 3),
                "std_mae": round(np.std(maes), 3),
                "mean_adv": round(np.mean(advs), 3) if advs else None,
                "cities_improved": sum(1 for r in city_results if r.get(f"adv_{method}") is not None and r.get(f"adv_{method}") > r.get(f"adv_baseline", 0) if r.get(f"adv_baseline") is not None),
                "cities_passing": sum(1 for r in city_results if r.get(f"gate_{method}") == "TRUE"),
            }
    
    for method in sorted(overall.keys(), key=lambda m: overall[m]["mean_mae"]):
        o = overall[method]
        print(f"  {method:20s}: mean MAE={o['mean_mae']:.3f}F  ±{o['std_mae']:.3f}F  pass={o['cities_passing']}/10")
    
    # Best method per city
    print("\n" + "=" * 60)
    print("BEST METHOD PER CITY")
    print("=" * 60)
    
    for r in city_results:
        city = r["city"]
        best_method = min(method_names, key=lambda m: r.get(f"mae_{m}", 999) or 999)
        best_mae = r.get(f"mae_{best_method}")
        baseline_mae = r.get("mae_baseline")
        improvement = (baseline_mae - best_mae) / baseline_mae * 100 if baseline_mae and best_mae and baseline_mae > 0 else 0
        print(f"  {city}: best={best_method}  MAE={best_mae:.3f}F  vs baseline={baseline_mae:.3f}F  ({improvement:+.1f}%)")
    
    # Gate status comparison: which cities change status with improved methods?
    print("\n" + "=" * 60)
    print("GATE STATUS COMPARISON")
    print("=" * 60)
    print(f"{'City':<8} {'Baseline':<10} {'PW_mean':<10} {'Vol_wt':<10} {'CDF_int':<10} {'Gauss':<10}")
    print("-" * 58)
    
    status_changes = []
    for r in city_results:
        city = r["city"]
        baseline_gate = r.get("gate_baseline", "?")
        pw_gate = r.get("gate_pw_mean", "?")
        vol_gate = r.get("gate_volume_weighted", "?")
        cdf_gate = r.get("gate_cdf_interp", "?")
        gauss_gate = r.get("gate_gaussian_fit", "?")
        
        print(f"{city:<8} {baseline_gate:<10} {pw_gate:<10} {vol_gate:<10} {cdf_gate:<10} {gauss_gate:<10}")
        
        gates = [baseline_gate, pw_gate, vol_gate, cdf_gate, gauss_gate]
        true_count = sum(1 for g in gates if g == "TRUE")
        false_count = sum(1 for g in gates if g == "FALSE")
        if false_count > 0 and true_count > 0:
            status_changes.append(f"{city}: {true_count} pass / {false_count} fail across methods")
    
    if status_changes:
        print(f"\nCities with mixed gate status across methods:")
        for s in status_changes:
            print(f"  {s}")
    else:
        print("\nNo cities change gate status across methods.")
    
    # Concordance: how often do methods agree on mu_k direction?
    print("\n" + "=" * 60)
    print("METHOD CONCORDANCE ANALYSIS")
    print("=" * 60)
    
    # How often does each method agree with baseline within 1F?
    for method in method_names[1:]:  # skip baseline
        col_b = "mu_baseline"
        col_m = f"mu_{method}"
        valid = results_df.dropna(subset=[col_b, col_m])
        if len(valid) > 0:
            diff = (valid[col_b] - valid[col_m]).abs()
            within_1f = (diff <= 1.0).mean() * 100
            mean_diff = diff.mean()
            max_diff = diff.max()
            print(f"  {method:20s}: {within_1f:.1f}% within 1F of baseline, mean diff={mean_diff:.3f}F, max diff={max_diff:.3f}F")
    
    # Write outputs
    print("\nWriting outputs...")
    
    # Per-city results
    city_df.to_csv(OUTPUT_DIR / "per_city_results.csv", index=False)
    print(f"  Saved: {OUTPUT_DIR / 'per_city_results.csv'}")
    
    # Full event-level results
    results_df.to_csv(OUTPUT_DIR / "event_level_results.csv", index=False)
    print(f"  Saved: {OUTPUT_DIR / 'event_level_results.csv'}")
    
    # Gate comparison
    gate_rows = []
    for r in city_results:
        gate_rows.append({
            "city": r["city"],
            "n_events": r["n_events"],
            "ensemble_mae": ENSEMBLE_MAE.get(r["city"]),
            "baseline_mae": r.get("mae_baseline"),
            "baseline_adv": r.get("adv_baseline"),
            "baseline_gate": r.get("gate_baseline"),
            "pw_mean_mae": r.get("mae_pw_mean"),
            "pw_mean_adv": r.get("adv_pw_mean"),
            "pw_mean_gate": r.get("gate_pw_mean"),
            "cdf_interp_mae": r.get("mae_cdf_interp"),
            "cdf_interp_adv": r.get("adv_cdf_interp"),
            "cdf_interp_gate": r.get("gate_cdf_interp"),
            "gaussian_mae": r.get("mae_gaussian_fit"),
            "gaussian_adv": r.get("adv_gaussian_fit"),
            "gaussian_gate": r.get("gate_gaussian_fit"),
        })
    gate_df = pd.DataFrame(gate_rows)
    gate_df.to_csv(OUTPUT_DIR / "gate_comparison.csv", index=False)
    print(f"  Saved: {OUTPUT_DIR / 'gate_comparison.csv'}")
    
    print("\nDone!")
    
    # Return results for report generation
    return results_df, city_df, overall, status_changes


if __name__ == "__main__":
    results_df, city_df, overall, status_changes = run_analysis()
