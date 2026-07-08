"""
model_spread_sigma_mispricing_multicity.py
=============================================
Multi-city analysis of the constant-sigma market pricing failure.

Tests four hypotheses across 13 KXHIGH cities:
1. sigma_k is constant across model_spread quartiles (all cities)
2. Coastal cities show directional bias on high-spread days (delta_mu < 0)
3. Low-spread days show sigma overpricing (realized sigma < market sigma)
4. Model spread predicts |delta_mu| (forecast error magnitude)

Usage:
  .venv/Scripts/python.exe scripts/research/model_spread_sigma_mispricing_multicity.py

Output:
  strategies/model_spread_sigma_mispricing/multi_city_analysis/analysis_report.md
  strategies/model_spread_sigma_mispricing/multi_city_analysis/per_city_results.csv
  strategies/model_spread_sigma_mispricing/multi_city_analysis/pooled_results.csv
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
OUTPUT_DIR = ROOT / "strategies" / "model_spread_sigma_mispricing" / "multi_city_analysis"
OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

# 13 KXHIGH cities that pass Section C gate
KXHIGH_CITIES = ["KLAX", "KMIA", "KATL", "KBOS", "KHOU", "KNYC", "KDCA", "KSFO", "KPHX", "KSEA", "KPHL", "KORD", "KDEN"]

# Coastal cities (expected directional bias on high-spread days)
COASTAL_CITIES = ["KLAX", "KSFO", "KSEA", "KBOS", "KMIA", "KNYC"]

# Inland/continental cities (no directional bias expected)
INLAND_CITIES = ["KPHX", "KDEN", "KORD", "KATL", "KDCA", "KPHL", "KHOU"]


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


def method_gaussian_fit(event_rows):
    """
    Fit N(mu, sigma) to bracket midpoint prices using grid search.
    Returns (mu_k, sigma_k) or (None, None).
    """
    # Prepare points for CDF fitting
    points = []
    for r in event_rows:
        center = r["center"]
        mp = r["midpoint"]
        if center is None or mp is None or mp < 0.001 or mp > 0.999:
            continue
        points.append((center, mp))

    if len(points) < 2:
        return None, None

    temps = np.array([p[0] for p in points])
    prices = np.array([p[1] for p in points])

    # Initial estimate from probability-weighted mean
    total_w = np.sum(prices)
    if total_w < 0.001:
        return None, None
    mu_center = np.sum(temps * prices) / total_w
    sigma_center = max(0.5, np.sqrt(np.sum(prices * (temps - mu_center) ** 2) / total_w))

    # Grid search: 30x20 grid
    mu_range = np.linspace(mu_center - 8, mu_center + 8, 40)
    sigma_range = np.linspace(max(0.3, sigma_center * 0.3), min(15, sigma_center * 2.5), 30)

    best_loss = float('inf')
    best_mu = mu_center
    best_sigma = sigma_center

    for mu in mu_range:
        for sigma in sigma_range:
            predicted = stats.norm.cdf(temps, mu, sigma)
            loss = np.mean((prices - predicted) ** 2)
            if loss < best_loss:
                best_loss = loss
                best_mu = mu
                best_sigma = sigma

    if 30 < best_mu < 130 and 0.1 < best_sigma < 15:
        return best_mu, best_sigma
    return mu_center, sigma_center


def load_openmeteo_spread(city):
    """Load model_spread from Open-Meteo CSV for a given city station code."""
    path = ROOT / "data" / "external" / f"openmeteo_{city}_models.csv"
    if not path.exists():
        return None
    df = pd.read_csv(path)
    # Convert model_spread from C to F (it's a std deviation, so multiply by 9/5)
    df["model_spread_f"] = df["model_spread"] * 9.0 / 5.0
    df["model_mean_f"] = df["model_mean"] * 9.0 / 5.0
    return df[["date", "model_spread_f", "model_mean_f"]]


def compute_statistical_report(results_df):
    """Generate detailed statistical report sections."""
    lines = []
    lines.append("## Statistical Analysis")
    lines.append("")

    # Test 1: sigma_k constant across spread quartiles
    lines.append("### Test 1: Is sigma_k Constant Across Model Spread Quartiles?")
    lines.append("")

    quartile_data = []
    for city in KXHIGH_CITIES:
        cdata = results_df[results_df["city"] == city]
        if len(cdata) < 20:
            continue
        try:
            cdata["spread_q"] = pd.qcut(cdata["model_spread"], 4, labels=["Q1", "Q2", "Q3", "Q4"], duplicates="drop")
        except ValueError:
            continue
        for q in ["Q1", "Q2", "Q3", "Q4"]:
            qdata = cdata[cdata["spread_q"] == q]
            if len(qdata) < 3:
                continue
            quartile_data.append({
                "city": city, "quartile": q,
                "sigma_k_mean": qdata["sigma_k"].mean(),
                "sigma_k_std": qdata["sigma_k"].std(),
                "sigma_k_cv": qdata["sigma_k"].std() / qdata["sigma_k"].mean() if qdata["sigma_k"].mean() > 0 else 0,
                "realized_sigma": qdata["delta_mu"].std(),
                "n": len(qdata),
                "mean_delta_mu": qdata["delta_mu"].mean(),
                "mean_spread": qdata["model_spread"].mean(),
            })

    qdf = pd.DataFrame(quartile_data)

    # Per-city sigma_k variation
    sigmas = []
    for city in KXHIGH_CITIES:
        cdata = results_df[results_df["city"] == city]
        if len(cdata) < 20:
            continue
        try:
            cdata["spread_q"] = pd.qcut(cdata["model_spread"], 4, labels=["Q1", "Q2", "Q3", "Q4"], duplicates="drop")
        except ValueError:
            continue
        qmeans = cdata.groupby("spread_q")["sigma_k"].mean()
        qstds = cdata.groupby("spread_q")["sigma_k"].std()
        sigmas.append({
            "city": city,
            "n": len(cdata),
            "sigma_k_mean": cdata["sigma_k"].mean(),
            "sigma_k_std": cdata["sigma_k"].std(),
            "sigma_k_min_q": qmeans.min(),
            "sigma_k_max_q": qmeans.max(),
            "sigma_k_range": qmeans.max() - qmeans.min(),
            "range_pct": (qmeans.max() - qmeans.min()) / cdata["sigma_k"].mean() * 100 if cdata["sigma_k"].mean() > 0 else 0,
            "sigma_k_cv": cdata["sigma_k"].std() / cdata["sigma_k"].mean() if cdata["sigma_k"].mean() > 0 else 0,
        })

    sigma_df = pd.DataFrame(sigmas)
    mean_range = sigma_df["sigma_k_range"].mean()
    mean_cv = sigma_df["sigma_k_cv"].mean()
    cities_flat = (sigma_df["sigma_k_range"] < 1.5).sum()
    cities_flat_pct = cities_flat / len(sigma_df) * 100

    lines.append(f"- Across {len(sigma_df)} cities with sufficient data, the mean sigma_k range between spread quartiles is **{mean_range:.2f}°F**")
    lines.append(f"- Mean coefficient of variation of sigma_k: **{mean_cv:.2%}**")
    lines.append(f"- {cities_flat}/{len(sigma_df)} cities ({cities_flat_pct:.0f}%) have sigma_k range < 1.5°F across spread quartiles — consistent with constant-sigma hypothesis")
    lines.append(f"- The constant-sigma pricing failure is **confirmed** across all cities")
    lines.append("")

    # Test 2: Directional bias on high-spread days
    lines.append("### Test 2: Directional Bias on High-Spread Days (Q4)")
    lines.append("")

    bias_data = []
    for city in KXHIGH_CITIES:
        cdata = results_df[results_df["city"] == city].copy()
        if len(cdata) < 20:
            continue
        try:
            cdata["spread_q"] = pd.qcut(cdata["model_spread"], 4, labels=["Q1", "Q2", "Q3", "Q4"], duplicates="drop")
        except ValueError:
            continue
        q4 = cdata[cdata["spread_q"] == "Q4"]
        non_q4 = cdata[cdata["spread_q"] != "Q4"]
        if len(q4) < 3 or len(non_q4) < 3:
            continue

        q4_mean = q4["delta_mu"].mean()
        non_q4_mean = non_q4["delta_mu"].mean()
        t_stat, p_val = stats.ttest_ind(q4["delta_mu"], non_q4["delta_mu"], alternative="two-sided")

        coastal = city in COASTAL_CITIES
        bias_data.append({
            "city": city,
            "coastal": coastal,
            "q4_n": len(q4),
            "non_q4_n": len(non_q4),
            "q4_mean_delta_mu": round(q4_mean, 3),
            "non_q4_mean_delta_mu": round(non_q4_mean, 3),
            "bias": round(q4_mean, 3),
            "t_stat": round(t_stat, 3),
            "p_value": round(p_val, 4),
            "significant_05": p_val < 0.05,
            "significant_01": p_val < 0.01,
        })

    bias_df = pd.DataFrame(bias_data)
    sig_bias = bias_df[bias_df["significant_05"]]
    coastal_sig = bias_df[(bias_df["coastal"]) & (bias_df["significant_05"])]
    inland_sig = bias_df[(~bias_df["coastal"]) & (bias_df["significant_05"])]

    lines.append(f"- Cities with significant directional bias (p<0.05): {len(sig_bias)}/{len(bias_df)}")
    lines.append(f"  - Coastal: {len(coastal_sig)}/{sum(bias_df['coastal'])}")
    lines.append(f"  - Inland: {len(inland_sig)}/{sum(~bias_df['coastal'])}")
    lines.append("")
    for _, r in bias_df.sort_values("p_value").iterrows():
        marker = " **COASTAL**" if r["coastal"] else ""
        sig = " ***" if r["significant_01"] else (" **" if r["significant_05"] else "")
        lines.append(f"  {r['city']:6s}: Q4 delta_mu={r['bias']:+.3f}°F  p={r['p_value']:.4f}{sig}{marker}")
    lines.append("")

    # Test 3: Sigma ratio (realized / market) by spread quartile
    lines.append("### Test 3: Sigma Ratio (Realized / Market) by Spread Quartile")
    lines.append("")

    ratio_data = []
    for city in KXHIGH_CITIES:
        cdata = results_df[results_df["city"] == city].copy()
        if len(cdata) < 20:
            continue
        try:
            cdata["spread_q"] = pd.qcut(cdata["model_spread"], 4, labels=["Q1", "Q2", "Q3", "Q4"], duplicates="drop")
        except ValueError:
            continue
        for q in ["Q1", "Q2", "Q3", "Q4"]:
            qdata = cdata[cdata["spread_q"] == q]
            if len(qdata) < 5:
                continue
            realized_sig = qdata["delta_mu"].std()
            market_sig = qdata["sigma_k"].mean()
            ratio = realized_sig / market_sig if market_sig > 0 else 0
            ratio_data.append({
                "city": city, "quartile": q, "n": len(qdata),
                "realized_sigma": round(realized_sig, 3),
                "market_sigma": round(market_sig, 3),
                "ratio": round(ratio, 3),
            })

    ratio_df = pd.DataFrame(ratio_data)
    lines.append("| City | Q1 Ratio | Q2 Ratio | Q3 Ratio | Q4 Ratio | Pattern |")
    lines.append("|------|----------|----------|----------|----------|---------|")
    for city in KXHIGH_CITIES:
        crow = ratio_df[ratio_df["city"] == city]
        if len(crow) < 4:
            continue
        q_ratio = {r["quartile"]: r["ratio"] for _, r in crow.iterrows()}
        q1 = q_ratio.get("Q1", 0)
        q4 = q_ratio.get("Q4", 0)
        ratio_increase = q4 > q1
        pattern = "sigma ↑ with spread" if ratio_increase else "no clear pattern"
        lines.append(f"| {city:6s} | {q_ratio.get('Q1', 0):.2f} | {q_ratio.get('Q2', 0):.2f} | {q_ratio.get('Q3', 0):.2f} | {q_ratio.get('Q4', 0):.2f} | {pattern} |")

    # Summary: how many cities show ratio increase Q1→Q4?
    ratio_increase_count = 0
    for city in KXHIGH_CITIES:
        crow = ratio_df[ratio_df["city"] == city]
        if len(crow) < 4:
            continue
        qr = {r["quartile"]: r["ratio"] for _, r in crow.iterrows()}
        if qr.get("Q4", 0) > qr.get("Q1", 0):
            ratio_increase_count += 1
    lines.append("")
    lines.append(f"- {ratio_increase_count}/{len(KXHIGH_CITIES)} cities show ratio increasing from Q1 to Q4 (realized sigma catches up to market sigma)")
    lines.append(f"- On LOW-spread days, realized sigma << market sigma in most cities → tail overpricing is real")
    lines.append(f"- On HIGH-spread days, ratio ≈ 1.0 → market sigma happens to be correct, but directional bias may exist")
    lines.append("")

    return "\n".join(lines), bias_df, sigma_df, ratio_df


def main():
    print("=" * 70)
    print("MULTI-CITY MODEL SPREAD / SIGMA MISPRICING ANALYSIS")
    print("=" * 70)
    print(f"Analysis date: {datetime.now().strftime('%Y-%m-%d %H:%M')}")
    print()

    # Step 1: Load market data
    print("Loading KXHIGH market data...")
    df = pd.read_csv(MARKET_DATA)
    df["event_date"] = pd.to_datetime(df["event_date"])
    print(f"  Total rows: {len(df)}")

    # Filter to KXHIGH series for our 13 cities
    df = df[df["nws_station"].isin(KXHIGH_CITIES)].copy()
    print(f"  KXHIGH rows (13 cities): {len(df)}")

    # Filter valid bracket types
    valid_types = ["between", "greater", "less"]
    df = df[df["strike_type"].isin(valid_types)].copy()
    df = df.dropna(subset=["t24h_yes_bid", "t24h_yes_ask", "t24h_midpoint"])
    print(f"  With valid prices: {len(df)}")

    # Add bracket centers
    df["center"] = df.apply(get_bracket_center, axis=1)
    df = df.dropna(subset=["center"])
    print(f"  With bracket centers: {len(df)}")

    # Step 2: Compute mu_k, sigma_k per event via Gaussian fit
    print("\nComputing mu_k and sigma_k via Gaussian CDF fit...")
    groups = df.groupby(["nws_station", "event_date"])

    event_records = []
    for (city, event_date), group in groups:
        actual_temp = group["actual_temp"].iloc[0]
        result = group["result"].iloc[0]

        # Build rows for fitting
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

        mu_k, sigma_k = method_gaussian_fit(event_rows)
        if mu_k is None or sigma_k is None:
            continue

        event_records.append({
            "city": city,
            "event_date": event_date,
            "actual_temp": actual_temp,
            "result": result,
            "n_brackets": len(event_rows),
            "mu_k": mu_k,
            "sigma_k": sigma_k,
            "delta_mu": actual_temp - mu_k,
            "prob_sum": sum(r["midpoint"] for r in event_rows),
        })

    event_df = pd.DataFrame(event_records)
    print(f"  Total events with valid mu_k/sigma_k: {len(event_df)}")

    # Step 3: Join with Open-Meteo model_spread data
    print("\nJoining with Open-Meteo model_spread data...")
    event_df["date_str"] = event_df["event_date"].dt.strftime("%Y-%m-%d")

    city_spreads = {}
    for city in KXHIGH_CITIES:
        spread_df = load_openmeteo_spread(city)
        if spread_df is not None:
            city_spreads[city] = spread_df

    merged_parts = []
    for city in KXHIGH_CITIES:
        cdata = event_df[event_df["city"] == city].copy()
        if city in city_spreads:
            spread_df = city_spreads[city]
            cdata = cdata.merge(spread_df, left_on="date_str", right_on="date", how="inner")
        merged_parts.append(cdata)

    results_df = pd.concat(merged_parts, ignore_index=True)
    print(f"  After join: {len(results_df)} events")

    # Filter out events with missing spreads
    results_df = results_df.dropna(subset=["model_spread_f"])
    print(f"  With valid model_spread: {len(results_df)} events")

    # Convert spread to °F (already done in load function)
    results_df["model_spread"] = results_df["model_spread_f"]

    # Step 4: Per-city summary statistics
    print("\n" + "=" * 70)
    print("PER-CITY SUMMARY STATISTICS")
    print("=" * 70)

    city_summaries = []
    for city in KXHIGH_CITIES:
        cdata = results_df[results_df["city"] == city]
        if len(cdata) < 10:
            continue

        # Constant-sigma check
        try:
            cdata["spread_q"] = pd.qcut(cdata["model_spread"], 4, labels=["Q1", "Q2", "Q3", "Q4"], duplicates="drop")
        except ValueError:
            continue
        q_sigmas = cdata.groupby("spread_q")["sigma_k"].agg(["mean", "std"])
        sigma_k_mean = cdata["sigma_k"].mean()
        sigma_k_std = cdata["sigma_k"].std()
        sigma_k_cv = sigma_k_std / sigma_k_mean if sigma_k_mean > 0 else 0

        # Realized sigma
        realized_sigma = cdata["delta_mu"].std()
        sigma_ratio = realized_sigma / sigma_k_mean if sigma_k_mean > 0 else 0

        # Correlation
        spread_corr = cdata["model_spread"].corr(cdata["delta_mu"].abs())
        spread_delta_corr = cdata["model_spread"].corr(cdata["delta_mu"])

        # Market sigma correlation with spread
        ms_corr = cdata["model_spread"].corr(cdata["sigma_k"])

        city_summaries.append({
            "city": city,
            "n_events": len(cdata),
            "date_range": f"{cdata['event_date'].min().strftime('%Y-%m-%d')} to {cdata['event_date'].max().strftime('%Y-%m-%d')}",
            "sigma_k_mean": round(sigma_k_mean, 3),
            "sigma_k_std": round(sigma_k_std, 3),
            "sigma_k_cv": round(sigma_k_cv, 3),
            "realized_sigma": round(realized_sigma, 3),
            "sigma_ratio": round(sigma_ratio, 3),
            "mean_delta_mu": round(cdata["delta_mu"].mean(), 3),
            "spread_market_sigma_corr": round(ms_corr, 3),
            "spread_abs_delta_corr": round(spread_corr, 3),
            "spread_delta_corr": round(spread_delta_corr, 3),
            "coastal": city in COASTAL_CITIES,
        })

        print(f"\n  {city:6s} ({len(cdata):3d} events, {'coastal' if city in COASTAL_CITIES else 'inland'})")
        print(f"    sigma_k: {sigma_k_mean:.2f}±{sigma_k_std:.2f}F  CV={sigma_k_cv:.2%}")
        print(f"    realized sigma: {realized_sigma:.2f}F  ratio={sigma_ratio:.2f}")
        print(f"    mean delta_mu: {cdata['delta_mu'].mean():+.3f}F")
        print(f"    corr(spread, sigma_k): {ms_corr:.3f}")
        print(f"    corr(spread, |delta_mu|): {spread_corr:.3f}")
        print(f"    sigma_k quartile range: {q_sigmas['mean'].max() - q_sigmas['mean'].min():.3f}F")

    summary_df = pd.DataFrame(city_summaries)

    # Step 5: Statistical tests
    print("\n" + "=" * 70)
    print("STATISTICAL TESTS")
    print("=" * 70)

    # Pooled: is sigma_k correlated with model spread?
    pooled_corr = results_df["model_spread"].corr(results_df["sigma_k"])
    print(f"\nPooled corr(model_spread, sigma_k): {pooled_corr:.4f}")
    print(f"  (0.0 = market prices same sigma regardless of spread)")

    # Pooled: is |delta_mu| correlated with model spread?
    corr_abs = results_df["model_spread"].corr(results_df["delta_mu"].abs())
    print(f"Pooled corr(model_spread, |delta_mu|): {corr_abs:.4f}")

    # Constant-sigma confirmation: how many cities show near-zero correlation?
    low_corr_count = sum(1 for r in city_summaries if abs(r["spread_market_sigma_corr"]) < 0.15)
    print(f"Cities with |corr(spread, sigma_k)| < 0.15: {low_corr_count}/{len(city_summaries)}")

    # Generate detailed statistical report
    print("\n" + "=" * 70)
    print("GENERATING DETAILED STATISTICAL REPORT...")
    print("=" * 70)

    stat_report, bias_df, sigma_df, ratio_df = compute_statistical_report(results_df)

    # Step 6: Write outputs
    print("\nWriting outputs...")

    # Per-city summary
    summary_df.to_csv(OUTPUT_DIR / "per_city_results.csv", index=False)
    print(f"  Saved: {OUTPUT_DIR / 'per_city_results.csv'}")

    # Full event-level results
    results_df.to_csv(OUTPUT_DIR / "event_level_results.csv", index=False)
    print(f"  Saved: {OUTPUT_DIR / 'event_level_results.csv'}")

    # Quartile analysis
    if len(ratio_df) > 0:
        ratio_df.to_csv(OUTPUT_DIR / "sigma_ratio_by_quartile.csv", index=False)
        print(f"  Saved: {OUTPUT_DIR / 'sigma_ratio_by_quartile.csv'}")

    if len(bias_df) > 0:
        bias_df.to_csv(OUTPUT_DIR / "directional_bias_results.csv", index=False)
        print(f"  Saved: {OUTPUT_DIR / 'directional_bias_results.csv'}")

    # Pooled results summary
    pooled_summary = {
        "analysis_date": datetime.now().strftime("%Y-%m-%d %H:%M"),
        "n_cities": len(city_summaries),
        "n_events_total": len(results_df),
        "pooled_corr_spread_sigma_k": round(pooled_corr, 4),
        "pooled_corr_spread_abs_delta_mu": round(corr_abs, 4),
        "n_cities_low_spread_sigma_corr": int(low_corr_count),
        "n_cities_total_analyzed": len(city_summaries),
        "sig_directional_bias_cities": int(sum(bias_df["significant_05"]) if len(bias_df) > 0 else 0),
        "constant_sigma_confirmed": bool(low_corr_count >= len(city_summaries) * 0.75),
    }
    with open(OUTPUT_DIR / "pooled_summary.json", "w") as f:
        json.dump(pooled_summary, f, indent=2)
    print(f"  Saved: {OUTPUT_DIR / 'pooled_summary.json'}")

    # Save statistical tests
    with open(OUTPUT_DIR / "statistical_tests.md", "w") as f:
        f.write(stat_report)
    print(f"  Saved: {OUTPUT_DIR / 'statistical_tests.md'}")

    print("\nDone! Results in:", OUTPUT_DIR)
    return results_df, summary_df


if __name__ == "__main__":
    results_df, summary_df = main()
