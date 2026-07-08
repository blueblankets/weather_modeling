"""
model_spread_sigma_mispricing_multicity_v2.py
===============================================
Multi-city analysis of the constant-sigma market pricing failure.
Uses probability-weighted mean (pw_mean) for robust mu_k estimation.
Tests sigma_k constancy, directional bias, and sigma ratio across spread quartiles.

Usage:
  .venv/Scripts/python.exe scripts/research/model_spread_sigma_mispricing_multicity_v2.py

Output:
  strategies/model_spread_sigma_mispricing/multi_city_analysis_v2/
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
from scipy import stats

ROOT = Path(__file__).resolve().parent.parent.parent

# Paths
MARKET_DATA = ROOT / "data" / "processed" / "kalshi_allcities_t24h_2026_with_ground_truth.csv"
OUTPUT_DIR = ROOT / "strategies" / "model_spread_sigma_mispricing" / "multi_city_analysis_v2"
OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

# 13 KXHIGH cities
KXHIGH_CITIES = ["KLAX", "KMIA", "KATL", "KBOS", "KHOU", "KNYC", "KDCA", "KSFO", "KPHX", "KSEA", "KPHL", "KORD", "KDEN"]
COASTAL = ["KLAX", "KSFO", "KSEA", "KBOS", "KMIA", "KNYC"]


def get_bracket_center(row):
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


def estimate_mu_sigma(event_rows):
    """
    Robust estimation of mu_k (market-implied temperature) and sigma_k
    (market-implied uncertainty) from bracket prices.

    mu_k = probability-weighted mean of bracket centers
    sigma_k = sqrt(weighted variance around mu_k), clipped to [0.5, 15]
    """
    valid = []
    for r in event_rows:
        if r["center"] is not None and r["midpoint"] is not None and 0 < r["midpoint"] < 1:
            valid.append(r)

    if len(valid) < 2:
        return None, None

    temps = np.array([r["center"] for r in valid])
    weights = np.array([r["midpoint"] for r in valid])

    # Remove near-zero weights
    mask = weights > 0.001
    temps = temps[mask]
    weights = weights[mask]

    if len(temps) < 2 or weights.sum() < 0.001:
        return None, None

    total_w = weights.sum()
    mu_k = np.sum(temps * weights) / total_w

    # Weighted variance
    variance = np.sum(weights * (temps - mu_k) ** 2) / total_w
    sigma_k = max(0.5, min(15.0, np.sqrt(variance)))

    return mu_k, sigma_k


def load_openmeteo_spread(city):
    path = ROOT / "data" / "external" / f"openmeteo_{city}_models.csv"
    if not path.exists():
        return None
    df = pd.read_csv(path)
    df["model_spread_f"] = df["model_spread"] * 9.0 / 5.0
    df["model_mean_f"] = df["model_mean"] * 9.0 / 5.0
    return df[["date", "model_spread_f", "model_mean_f"]]


def main():
    print("=" * 70)
    print("MULTI-CITY MODEL SPREAD / SIGMA MISPRICING ANALYSIS (v2)")
    print("=" * 70)
    print(f"Analysis date: {datetime.now().strftime('%Y-%m-%d %H:%M')}")
    print()

    # Step 1: Load market data
    print("Loading KXHIGH market data...")
    df = pd.read_csv(MARKET_DATA)
    df["event_date"] = pd.to_datetime(df["event_date"])
    print(f"  Total rows: {len(df)}")

    df = df[df["nws_station"].isin(KXHIGH_CITIES)].copy()
    print(f"  KXHIGH rows (13 cities): {len(df)}")

    valid_types = ["between", "greater", "less"]
    df = df[df["strike_type"].isin(valid_types)].copy()
    df = df.dropna(subset=["t24h_yes_bid", "t24h_yes_ask", "t24h_midpoint"])
    print(f"  With valid prices: {len(df)}")

    df["center"] = df.apply(get_bracket_center, axis=1)
    df = df.dropna(subset=["center"])
    print(f"  With bracket centers: {len(df)}")

    # Step 2: Estimate mu_k and sigma_k via robust probability-weighted mean
    print("\nEstimating mu_k and sigma_k (pw_mean)...")
    groups = df.groupby(["nws_station", "event_date"])

    event_records = []
    for (city, event_date), group in groups:
        actual_temp = group["actual_temp"].iloc[0]
        result = group["result"].iloc[0]

        event_rows = []
        for _, row in group.iterrows():
            event_rows.append({
                "center": row["center"],
                "midpoint": row["t24h_midpoint"],
                "bid": row["t24h_yes_bid"],
                "ask": row["t24h_yes_ask"],
                "volume": row["total_volume"] if pd.notna(row["total_volume"]) else 0,
                "strike_type": row["strike_type"],
            })

        mu_k, sigma_k = estimate_mu_sigma(event_rows)
        if mu_k is None or sigma_k is None:
            continue

        event_records.append({
            "city": city,
            "event_date": event_date,
            "actual_temp": actual_temp,
            "result": result,
            "n_brackets": len(event_rows),
            "mu_k": round(mu_k, 3),
            "sigma_k": round(sigma_k, 3),
            "delta_mu": round(actual_temp - mu_k, 3),
            "prob_sum": round(sum(r["midpoint"] for r in event_rows), 3),
        })

    event_df = pd.DataFrame(event_records)
    print(f"  Total events: {len(event_df)}")
    print(f"  delta_mu stats: mean={event_df['delta_mu'].mean():+.3f}F, std={event_df['delta_mu'].std():.3f}F")
    print(f"  sigma_k stats: mean={event_df['sigma_k'].mean():.3f}F, std={event_df['sigma_k'].std():.3f}F")

    # Step 3: Join with Open-Meteo
    print("\nJoining with Open-Meteo model_spread...")
    event_df["date_str"] = event_df["event_date"].dt.strftime("%Y-%m-%d")

    merged_parts = []
    for city in KXHIGH_CITIES:
        cdata = event_df[event_df["city"] == city].copy()
        spread_df = load_openmeteo_spread(city)
        if spread_df is not None:
            cdata = cdata.merge(spread_df, left_on="date_str", right_on="date", how="inner")
        merged_parts.append(cdata)

    results_df = pd.concat(merged_parts, ignore_index=True)
    results_df = results_df.dropna(subset=["model_spread_f"])
    results_df["model_spread"] = results_df["model_spread_f"]
    print(f"  With spread: {len(results_df)} events")

    # Step 4: Per-city analysis
    print("\n" + "=" * 70)
    print("PER-CITY RESULTS")
    print("=" * 70)

    city_rows = []
    for city in KXHIGH_CITIES:
        cdata = results_df[results_df["city"] == city]
        if len(cdata) < 20:
            continue

        # Recompute percentile-based model_spread quartiles
        try:
            cdata = cdata.copy()
            cdata["spread_q"] = pd.qcut(cdata["model_spread"], 4, labels=["Q1", "Q2", "Q3", "Q4"], duplicates="drop")
        except ValueError:
            continue

        # Sigma_k per quartile
        q_summary = cdata.groupby("spread_q")["sigma_k"].agg(["mean", "std", "count"])
        sigma_q_range = q_summary["mean"].max() - q_summary["mean"].min()

        # Realized sigma per quartile
        q_realized = cdata.groupby("spread_q")["delta_mu"].agg(lambda x: x.std())
        q_means = cdata.groupby("spread_q")["delta_mu"].mean()
        q_spreads = cdata.groupby("spread_q")["model_spread"].mean()

        # Market sigma correlations
        ms_corr = cdata["model_spread"].corr(cdata["sigma_k"])
        md_corr = cdata["model_spread"].corr(cdata["delta_mu"].abs())
        md_dir_corr = cdata["model_spread"].corr(cdata["delta_mu"])

        # Directional bias test: Q4 vs rest
        q4 = cdata[cdata["spread_q"] == "Q4"]
        non_q4 = cdata[cdata["spread_q"] != "Q4"]
        if len(q4) >= 3 and len(non_q4) >= 3:
            t_stat, p_val = stats.ttest_ind(q4["delta_mu"], non_q4["delta_mu"], alternative="two-sided")
        else:
            t_stat, p_val = 0, 1.0

        mkt_sig = cdata["sigma_k"].mean()
        real_sig = cdata["delta_mu"].std()
        sig_ratio = real_sig / mkt_sig if mkt_sig > 0 else 0

        # Sigma ratio by quartile
        q1_data = cdata[cdata["spread_q"] == "Q1"]
        q4_data = cdata[cdata["spread_q"] == "Q4"]
        q1_ratio = q1_data["delta_mu"].std() / q1_data["sigma_k"].mean() if len(q1_data) >= 3 and q1_data["sigma_k"].mean() > 0 else 0
        q4_ratio = q4_data["delta_mu"].std() / q4_data["sigma_k"].mean() if len(q4_data) >= 3 and q4_data["sigma_k"].mean() > 0 else 0

        city_rows.append({
            "city": city,
            "coastal": city in COASTAL,
            "n": len(cdata),
            "sigma_k_mean": round(mkt_sig, 2),
            "sigma_k_std": round(cdata["sigma_k"].std(), 2),
            "sigma_k_cv_pct": round(cdata["sigma_k"].std() / mkt_sig * 100, 1) if mkt_sig > 0 else 0,
            "sigma_q_range": round(sigma_q_range, 2),
            "realized_sigma": round(real_sig, 2),
            "sig_ratio": round(sig_ratio, 2),
            "mean_delta_mu": round(cdata["delta_mu"].mean(), 2),
            "q4_delta_mu_bias": round(q4["delta_mu"].mean(), 2),
            "bias_p_value": round(p_val, 4),
            "bias_significant_05": p_val < 0.05,
            "corr_spread_sigma": round(ms_corr, 3),
            "corr_spread_abs_delta": round(md_corr, 3),
            "sigma_q1_ratio": round(q1_ratio, 2),
            "sigma_q4_ratio": round(q4_ratio, 2),
            "q1_spread": round(q_spreads.get("Q1", 0), 2),
            "q4_spread": round(q_spreads.get("Q4", 0), 2),
        })

    city_df = pd.DataFrame(city_rows)

    # Print per-city
    for _, r in city_df.iterrows():
        sig = " ***" if r["bias_p_value"] < 0.01 else (" **" if r["bias_p_value"] < 0.05 else "")
        coastal_m = " (C)" if r["coastal"] else " (I)"
        print(f"\n  {r['city']:6s}{coastal_m} n={r['n']:3d}")
        print(f"    sigma_k={r['sigma_k_mean']:.2f}±{r['sigma_k_std']:.2f}F  CV={r['sigma_k_cv_pct']:.1f}%  Q-range={r['sigma_q_range']:.2f}F")
        print(f"    realized sigma={r['realized_sigma']:.2f}F  ratio={r['sig_ratio']:.2f}")
        print(f"    mean delta_mu={r['mean_delta_mu']:+.2f}F")
        print(f"    Q4 delta_mu={r['q4_delta_mu_bias']:+.2f}F  p={r['bias_p_value']:.4f}{sig}")
        print(f"    corr(spread, sigma_k)={r['corr_spread_sigma']:.3f}")
        print(f"    sigma ratio Q1={r['sigma_q1_ratio']:.2f}  Q4={r['sigma_q4_ratio']:.2f}")

    # Step 5: Pooled results
    print("\n" + "=" * 70)
    print("POOLED RESULTS")
    print("=" * 70)

    pooled_corr = results_df["model_spread"].corr(results_df["sigma_k"])
    pooled_corr_abs = results_df["model_spread"].corr(results_df["delta_mu"].abs())

    # Constant sigma: how many cities have corr(spread, sigma_k) < |0.15|?
    low_corr_count = int(sum(abs(city_df["corr_spread_sigma"]) < 0.15))
    print(f"\nPooled corr(spread, sigma_k): {pooled_corr:.4f}  (n={len(results_df)})")
    print(f"Cities with |corr| < 0.15: {low_corr_count}/{len(city_df)}")

    # Directional bias summary
    sig_cities = city_df[city_df["bias_significant_05"]]
    coastal_sig = sig_cities[sig_cities["coastal"]]
    inland_sig = sig_cities[~sig_cities["coastal"]]
    print(f"\nDirectional bias on high-spread days (Q4):")
    print(f"  Significant (p<0.05): {len(sig_cities)}/{len(city_df)}")
    print(f"    Coastal: {len(coastal_sig)}/{sum(city_df['coastal'])}")
    print(f"    Inland:  {len(inland_sig)}/{sum(~city_df['coastal'])}")

    for _, r in sig_cities.sort_values("bias_p_value").iterrows():
        print(f"    {r['city']:6s}: Q4 bias={r['q4_delta_mu_bias']:+.2f}F  p={r['bias_p_value']:.4f}")

    # Sigma ratio pattern
    ratio_up = sum(city_df["sigma_q4_ratio"] > city_df["sigma_q1_ratio"])
    print(f"\nSigma ratio Q1→Q4 increases in: {ratio_up}/{len(city_df)} cities")

    # Cities with q1_ratio < 0.7 (big overconfidence on low-spread days)
    low_q1 = city_df[city_df["sigma_q1_ratio"] < 0.7]
    print(f"Low-spread overpricing (Q1 ratio < 0.7): {len(low_q1)}/{len(city_df)} cities")
    for _, r in low_q1.iterrows():
        print(f"    {r['city']:6s}: Q1 ratio={r['sigma_q1_ratio']:.2f}")

    # Step 6: Falsification check results
    print("\n" + "=" * 70)
    print("FALSIFICATION CHECK RESULTS")
    print("=" * 70)

    checks = []

    # F1: Constant sigma replicates across 6/13 cities
    f1_pass = low_corr_count >= 6
    checks.append(("F1: sigma_k constant across spread (≥6 cities |corr|<0.15)",
                    f"{low_corr_count}/{len(city_df)} cities pass", f1_pass))

    # F2: Directional bias significant for coastal cities
    coastal_count = sum(city_df["coastal"])
    coastal_sig_count = len(coastal_sig)
    f2_pass = coastal_sig_count >= 2  # at least 2 coastal cities
    checks.append(("F2: Coastal directional bias sig (≥2 coastal cities p<0.05)",
                    f"{coastal_sig_count}/{coastal_count} coastal cities", f2_pass))

    # F3: Correlation between spread and |delta_mu| is positive (models disagree => more error)
    f3_pass = pooled_corr_abs > 0.10
    checks.append(("F3: corr(spread, |delta_mu|) > 0.10",
                    f"{pooled_corr_abs:.3f}", f3_pass))

    # F4: Sigma ratio increases with spread (ratio Q1 < ratio Q4)
    f4_pass = ratio_up >= 7  # majority
    checks.append(("F4: Sigma ratio increases Q1→Q4 (≥7/13 cities)",
                    f"{ratio_up}/{len(city_df)} cities", f4_pass))

    print()
    for label, result, passed in checks:
        status = "PASS" if passed else "FAIL"
        print(f"  [{status}] {label}")
        print(f"         {result}")

    # Step 7: Write outputs
    print("\nWriting outputs...")
    city_df.to_csv(OUTPUT_DIR / "per_city_results.csv", index=False)
    results_df.to_csv(OUTPUT_DIR / "event_level_results.csv", index=False)
    print(f"  Saved: {OUTPUT_DIR / 'per_city_results.csv'}")
    print(f"  Saved: {OUTPUT_DIR / 'event_level_results.csv'}")

    pooled = {
        "analysis_date": datetime.now().strftime("%Y-%m-%d %H:%M"),
        "n_cities": len(city_df),
        "n_events": len(results_df),
        "pooled_corr_spread_sigma": round(pooled_corr, 4),
        "pooled_corr_spread_abs_delta": round(pooled_corr_abs, 4),
        "n_cities_constant_sigma": low_corr_count,
        "n_significant_bias_cities": len(sig_cities),
        "n_coastal_sig_bias": len(coastal_sig),
        "n_ratio_increase": ratio_up,
        "falsification_f1_constant_sigma": f1_pass,
        "falsification_f2_coastal_bias": f2_pass,
        "falsification_f3_spread_error_corr": f3_pass,
        "falsification_f4_ratio_increase": f4_pass,
        "overall_outcome": all([f1_pass, f2_pass, f4_pass]),
    }

    with open(OUTPUT_DIR / "pooled_summary.json", "w") as f:
        json.dump(pooled, f, indent=2)
    print(f"  Saved: {OUTPUT_DIR / 'pooled_summary.json'}")

    print("\nDone!")
    return results_df, city_df


if __name__ == "__main__":
    results_df, city_df = main()
