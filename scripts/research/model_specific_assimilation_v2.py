"""
model_specific_assimilation_v2.py (v2)
=============================================
V2 pivot: Per-model attribution at 1-min resolution is NOT feasible because
model temperature changes are synchronized at hourly boundaries in the merged
data (97.9% multi-model events across all models).

NEW APPROACH: Cross-sectional correlation analysis
- For each city, compute per-bracket correlation between market midpoint and
  each model's temperature across all time points in a trading day.
- Which model's temperature best explains market price variation?
- Does the model with the highest correlation match the model with the best
  forecast skill (GFS for most cities)?

This answers: "Which model's forecast does the market actually price from?"
rather than "Which model's updates cause price changes?"

Usage:
  .venv/Scripts/python.exe scripts/research/model_specific_assimilation_v2.py

Output:
  reports/research/model_specific_assimilation/analysis_report_v2.md
"""

import sys
import warnings
from pathlib import Path
from datetime import datetime, timezone
from collections import defaultdict, Counter

import pandas as pd
import numpy as np

warnings.filterwarnings("ignore")

ROOT = Path(__file__).resolve().parent.parent.parent
DATA_DIR = ROOT / "data" / "processed" / "merged_1min"
REPORT_DIR = ROOT / "reports" / "research" / "model_specific_assimilation"
OUT_DIR = REPORT_DIR / "data"
OUT_DIR.mkdir(parents=True, exist_ok=True)

MODEL_TEMP_COLS = {
    "GFS": "temp_gfs_seamless_f",
    "ICON": "temp_icon_global_f",
    "GEM": "temp_gem_global_f",
}

ALL_CITIES = {
    "KLAX": "KXHIGHLAX_merged.csv", "KNYC": "KXHIGHNY_merged.csv",
    "KATL": "KXHIGHTATL_merged.csv", "KBOS": "KXHIGHTBOS_merged.csv",
    "KMIA": "KXHIGHMIA_merged.csv", "KHOU": "KXHIGHTHOU_merged.csv",
    "KDCA": "KXHIGHTDC_merged.csv", "KPHX": "KXHIGHTPHX_merged.csv",
    "KSFO": "KXHIGHTSFO_merged.csv", "KSEA": "KXHIGHTSEA_merged.csv",
}

# Model skill ranking from individual_model_skill_analysis
MODEL_SKILL_RANKING = {
    # (best_model, worst_model) per city - extracted from Section C analysis
    "KLAX": ("GFS", "GEM"),   # GFS 97% weight
    "KMIA": ("GFS", "GEM"),
    "KATL": ("GFS", "GEM"),
    "KBOS": ("GFS", "GEM"),
    "KHOU": ("GFS", "GEM"),
    "KNYC": ("GFS", "GEM"),
    "KDCA": ("GFS", "GEM"),
    "KSFO": ("GFS", "GEM"),
    "KPHX": ("GFS", "GEM"),
    "KSEA": ("GFS", "GEM"),
}


def load_city(city_code, filename):
    """Load all data for a city."""
    csv_path = DATA_DIR / filename
    cols = [
        "event_date", "datetime", "bracket_ticker",
        "yes_bid_close", "yes_ask_close",
    ] + list(MODEL_TEMP_COLS.values())
    df = pd.read_csv(csv_path, usecols=cols, low_memory=False)
    df["datetime"] = pd.to_datetime(df["datetime"])
    df["event_date"] = df["event_date"].astype(str)
    df["midpoint"] = (df["yes_bid_close"] + df["yes_ask_close"]) / 2
    return df


def compute_per_date_correlations(df):
    """
    For each (event_date, bracket_ticker) pair with enough observations,
    compute the Spearman correlation between market midpoint and each model's
    temperature. Return the best-model counts per city.
    """
    records = []

    for (ed, bracket), grp in df.groupby(["event_date", "bracket_ticker"]):
        grp = grp.sort_values("datetime")
        if len(grp) < 10:  # need minimum observations for meaningful correlation
            continue

        # Compute correlations
        cors = {}
        for model_key, col in MODEL_TEMP_COLS.items():
            valid = grp[["midpoint", col]].dropna()
            if len(valid) < 10:
                cors[model_key] = None
                continue
            # Spearman rank correlation
            mp_rank = valid["midpoint"].rank()
            temp_rank = valid[col].rank()
            r = mp_rank.corr(temp_rank)
            if pd.notna(r):
                cors[model_key] = r

        if not cors or all(v is None for v in cors.values()):
            continue

        # Find best model (highest |correlation|)
        valid_cors = {k: v for k, v in cors.items() if v is not None}
        if not valid_cors:
            continue

        best_model = max(valid_cors, key=lambda k: abs(valid_cors[k]))
        best_r = valid_cors[best_model]

        # Ensemble mean correlation
        grp_copy = grp.copy()
        grp_copy["ensemble_mean"] = grp_copy[[c for c in MODEL_TEMP_COLS.values() if c in grp_copy.columns]].mean(axis=1)
        valid_ens = grp_copy[["midpoint", "ensemble_mean"]].dropna()
        if len(valid_ens) >= 10:
            ens_r = valid_ens["midpoint"].rank().corr(valid_ens["ensemble_mean"].rank())
        else:
            ens_r = None

        records.append({
            "event_date": ed,
            "bracket": bracket,
            "n_obs": len(grp),
            "best_model": best_model,
            "best_r": best_r,
            "GFS_r": valid_cors.get("GFS"),
            "ICON_r": valid_cors.get("ICON"),
            "GEM_r": valid_cors.get("GEM"),
            "ensemble_r": ens_r,
            "GFS_minus_ICON": (valid_cors.get("GFS") or 0) - (valid_cors.get("ICON") or 0),
            "GFS_minus_GEM": (valid_cors.get("GFS") or 0) - (valid_cors.get("GEM") or 0),
        })

    return pd.DataFrame(records)


def compute_model_disagreement_structure(df):
    """
    Analyze which model is most often the outlier (largest deviation from ensemble mean).
    """
    uniq = df[["event_date", "datetime"] + list(MODEL_TEMP_COLS.values())].drop_duplicates()
    uniq = uniq.sort_values("datetime").reset_index(drop=True)

    mean_temp = uniq[[c for c in MODEL_TEMP_COLS.values()]].mean(axis=1)
    gfs_dev = (uniq["temp_gfs_seamless_f"] - mean_temp).abs()
    icon_dev = (uniq["temp_icon_global_f"] - mean_temp).abs()
    gem_dev = (uniq["temp_gem_global_f"] - mean_temp).abs()

    model_disagreement = uniq[[c for c in MODEL_TEMP_COLS.values()]].std(axis=1)

    outliers = []
    for i in range(len(uniq)):
        devs = {
            "GFS": gfs_dev.iloc[i],
            "ICON": icon_dev.iloc[i],
            "GEM": gem_dev.iloc[i],
        }
        max_val = max(devs.values())
        # If within 0.01F of each other, it's a tie
        top = [k for k, v in devs.items() if abs(v - max_val) < 0.01]
        outliers.append(top[0] if len(top) == 1 else "TIE")

    outlier_counts = Counter(outliers)
    return {
        "outlier_counts": dict(outlier_counts),
        "mean_disagreement": float(model_disagreement.mean()),
        "median_disagreement": float(model_disagreement.median()),
        "pct_disagreement_gt_2f": float((model_disagreement > 2.0).mean() * 100),
        "pct_disagreement_gt_5f": float((model_disagreement > 5.0).mean() * 100),
        "total_samples": len(uniq),
    }


def compute_model_bracket_correlation_subset(df, n_sample_dates=30):
    """
    Expand analysis: For sampled event dates, compute the full per-bracket
    time-series correlation between midpoint and each model temp.
    This allows us to see which model's temperature trajectory the
    bracket prices follow most closely.
    """
    all_dates = sorted(df["event_date"].unique())
    if len(all_dates) > n_sample_dates:
        sampled = np.random.choice(all_dates, n_sample_dates, replace=False)
    else:
        sampled = all_dates

    results = []
    for ed in sampled:
        day_df = df[df["event_date"] == ed].copy()
        if len(day_df) < 100:
            continue

        for bracket, grp in day_df.groupby("bracket_ticker"):
            grp = grp.sort_values("datetime")
            if len(grp) < 20:
                continue

            # Per-model correlation with midpoint
            cors = {}
            for model_key, col in MODEL_TEMP_COLS.items():
                valid = grp[["midpoint", col]].dropna()
                if len(valid) < 20:
                    cors[model_key] = None
                    continue
                r = valid["midpoint"].rank().corr(valid[col].rank())
                cors[model_key] = r if pd.notna(r) else None

            # Ensemble mean
            grp["ensemble"] = grp[[c for c in MODEL_TEMP_COLS.values()]].mean(axis=1)
            valid_ens = grp[["midpoint", "ensemble"]].dropna()
            ens_r = valid_ens["midpoint"].rank().corr(valid_ens["ensemble"].rank()) if len(valid_ens) >= 20 else None

            valid_cors = {k: v for k, v in cors.items() if v is not None}
            if not valid_cors:
                continue

            best = max(valid_cors, key=lambda k: abs(valid_cors[k]))
            results.append({
                "event_date": ed,
                "bracket": bracket,
                "n_obs": len(grp),
                "best_model": best,
                "GFS_r": cors.get("GFS"),
                "ICON_r": cors.get("ICON"),
                "GEM_r": cors.get("GEM"),
                "ensemble_r": ens_r,
                "GFS_beats_ICON": (cors.get("GFS") or 0) > (cors.get("ICON") or 0),
                "GFS_beats_GEM": (cors.get("GFS") or 0) > (cors.get("GEM") or 0),
            })

    return pd.DataFrame(results)


def generate_report(city_summary, city_detailed):
    """Generate markdown report."""
    lines = [
        "# Model-Specific Market Assimilation Analysis (V2)",
        "",
        f"**Date**: {datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M UTC')}",
        "**Mode**: New Direction — Cross-sectional model-price correlation analysis",
        "",
        "---",
        "",
        "## Overview",
        "",
        "**Problem**: Per-model event attribution is not feasible at 1-min resolution because",
        "all three model temperature values (GFS/ICON/GEM) change at nearly the same timestamps",
        "in the merged data (~98% multi-model events). The underlying model runs happen at",
        "different times, but Open-Meteo archives all models at the same hourly boundary.",
        "",
        "**V2 Approach**: Instead of event-based analysis, compute per-bracket Spearman",
        "correlations between market midpoint and each model's temperature across all time",
        "points within each event day. The model whose temperature best correlates with",
        "market prices is the model the market is effectively 'pricing from.'",
        "",
        "---",
        "",
        "## Cross-City Summary",
        "",
        "### Model-Outlier Structure (Overall Disagreement Patterns)",
        "",
        "Which model is most often the outlier (largest deviation from 3-model mean)?",
        "This tells us which model provides the 'different voice' in the ensemble.",
        "",
        "| City | GEM outlier | ICON outlier | GFS outlier | TIE | Mean |σ| |",
        "|------|------------|-------------|-------------|-----|----------|",
    ]

    for city_code in sorted(city_summary):
        cs = city_summary[city_code]
        if "error" in cs:
            continue
        oc = cs.get("outlier_structure", {})
        oc_counts = oc.get("outlier_counts", {})
        total = sum(oc_counts.values()) or 1
        lines.append(
            f"| {city_code} | {oc_counts.get('GEM',0)} ({oc_counts.get('GEM',0)/total*100:.0f}%) | "
            f"{oc_counts.get('ICON',0)} ({oc_counts.get('ICON',0)/total*100:.0f}%) | "
            f"{oc_counts.get('GFS',0)} ({oc_counts.get('GFS',0)/total*100:.0f}%) | "
            f"{oc_counts.get('TIE',0)} ({oc_counts.get('TIE',0)/total*100:.0f}%) | "
            f"{oc['mean_disagreement']:.1f}F |"
        )

    lines.append("")
    lines.append("### Best Model for Market Price Correlation")
    lines.append("")
    lines.append(
        "For each (event_date, bracket) pair, compute Spearman ρ between midpoint and each model's "
        "temperature. The model with highest |ρ| is the 'best explainer' of market prices."
    )
    lines.append("")
    lines.append("| City | N (date-bracket pairs) | Best = GFS | Best = ICON | Best = GEM | Best = Ensemble | GFS wins % |")
    lines.append("|------|------------------------|------------|-------------|-------------|-----------------|------------|")

    for city_code in sorted(city_summary):
        cs = city_summary[city_code]
        if "error" in cs or cs.get("n_pairs", 0) == 0:
            continue
        n = cs["n_pairs"]
        gfs = cs.get("gfs_wins", 0)
        icon = cs.get("icon_wins", 0)
        gem = cs.get("gem_wins", 0)
        ens = cs.get("ensemble_wins", 0)
        lines.append(
            f"| {city_code} | {n} | {gfs} ({gfs/max(n,1)*100:.0f}%) | "
            f"{icon} ({icon/max(n,1)*100:.0f}%) | {gem} ({gem/max(n,1)*100:.0f}%) | "
            f"{ens} ({ens/max(n,1)*100:.0f}%) | {gfs/max(n,1)*100:.0f}% |"
        )

    lines.append("")
    lines.append("### Mean Spearman ρ by Model")
    lines.append("")
    lines.append("| City | GFS ρ | ICON ρ | GEM ρ | Ensemble ρ | Ensemble > GFS? | N |")
    lines.append("|------|-------|--------|-------|------------|-----------------|---|")

    for city_code in sorted(city_summary):
        cs = city_summary[city_code]
        if "error" in cs or cs.get("n_pairs", 0) == 0:
            continue
        lines.append(
            f"| {city_code} | {cs.get('mean_gfs_r', 0):.3f} | {cs.get('mean_icon_r', 0):.3f} | "
            f"{cs.get('mean_gem_r', 0):.3f} | {cs.get('mean_ensemble_r', 0):.3f} | "
            f"{'YES' if cs.get('ensemble_beats_gfs', False) else 'no'} | {cs['n_pairs']} |"
        )

    lines.append("")
    lines.append("### GFS Advantage Over Alternatives")
    lines.append("")
    lines.append("| City | GFS vs ICON (mean Δρ) | GFS vs GEM (mean Δρ) | GFS beats both? |")
    lines.append("|------|------------------------|-----------------------|-----------------|")

    for city_code in sorted(city_summary):
        cs = city_summary[city_code]
        if "error" in cs or cs.get("n_pairs", 0) == 0:
            continue
        beat_both = cs.get("gfs_wins", 0) > max(cs.get("icon_wins", 0), cs.get("gem_wins", 0))
        lines.append(
            f"| {city_code} | {cs.get('mean_r_diff_gfs_icon', 0):+.3f} | "
            f"{cs.get('mean_r_diff_gfs_gem', 0):+.3f} | {'YES' if beat_both else 'no'} |"
        )

    # Detailed per-city section
    lines.append("")
    lines.append("---")
    lines.append("## Per-City Detail")
    lines.append("")

    for city_code in sorted(city_summary):
        cs = city_summary[city_code]
        if "error" in cs:
            lines.append(f"### {city_code}")
            lines.append(f"**Error**: {cs['error']}")
            lines.append("")
            continue

        lines.append(f"### {city_code}")
        lines.append("")

        # Outlier structure
        oc = cs.get("outlier_structure", {})
        lines.append(f"**Model Disagreement**: Mean = {oc.get('mean_disagreement', 0):.1f}F, "
                     f">2°F = {oc.get('pct_disagreement_gt_2f', 0):.0f}%, "
                     f">5°F = {oc.get('pct_disagreement_gt_5f', 0):.0f}%")
        lines.append(f"**Most frequent outlier**: {max(oc.get('outlier_counts', {}), key=lambda k: oc['outlier_counts'].get(k, 0))}")
        lines.append("")

        # Correlation by model
        lines.append("**Price-Model Correlation**")
        lines.append(f"- Total (date, bracket) pairs: {cs.get('n_pairs', 0)}")
        lines.append(f"- Best model = GFS: {cs.get('gfs_wins', 0)} ({cs.get('gfs_wins',0)/max(cs.get('n_pairs',1),1)*100:.0f}%)")
        lines.append(f"- Best model = ICON: {cs.get('icon_wins', 0)} ({cs.get('icon_wins',0)/max(cs.get('n_pairs',1),1)*100:.0f}%)")
        lines.append(f"- Best model = GEM: {cs.get('gem_wins', 0)} ({cs.get('gem_wins',0)/max(cs.get('n_pairs',1),1)*100:.0f}%)")
        lines.append(f"- Best model = Ensemble: {cs.get('ensemble_wins', 0)} ({cs.get('ensemble_wins',0)/max(cs.get('n_pairs',1),1)*100:.0f}%)")
        lines.append(f"- Mean ρ: GFS={cs.get('mean_gfs_r', 0):.3f}, ICON={cs.get('mean_icon_r', 0):.3f}, "
                     f"GEM={cs.get('mean_gem_r', 0):.3f}, Ensemble={cs.get('mean_ensemble_r', 0):.3f}")
        lines.append(f"- GFS vs ICON Δρ: {cs.get('mean_r_diff_gfs_icon', 0):+.3f}")
        lines.append(f"- GFS vs GEM Δρ: {cs.get('mean_r_diff_gfs_gem', 0):+.3f}")
        lines.append("")

        if cs.get("mean_ensemble_r", 0) > cs.get("mean_gfs_r", 0):
            lines.append("**Ensemble beats GFS** — the market prices a blend, not a single model.")
        else:
            advantage = (cs.get("mean_gfs_r", 0) - cs.get("mean_ensemble_r", 0))
            lines.append(f"**GFS beats ensemble** by {advantage:.3f} ρ — the market may anchor on GFS specifically.")
        lines.append("")

    lines.append("---")
    lines.append("## Conclusion")
    lines.append("")
    lines.append("*To be filled after analysis.*")
    lines.append("")
    lines.append("## Falsification Criteria Assessment")
    lines.append("")
    lines.append("| Criterion | Result |")
    lines.append("|-----------|--------|")
    lines.append("| 1. No model consistently best explains prices | |")
    lines.append("| 2. GFS is NOT the best in GFS-dominant cities | |")
    lines.append("| 3. Ensemble beats GFS in most cities | |")
    lines.append("| 4. Model correlation so low (<0.2) as to be meaningless | |")
    lines.append("")

    return "\n".join(lines)


def run():
    print("=" * 60)
    print("Model-Specific Assimilation Analysis V2")
    print("Cross-sectional model-price correlation")
    print(f"Cities: {len(ALL_CITIES)}")
    print("=" * 60)

    city_summary = {}
    city_detailed = {}

    for city_code, filename in ALL_CITIES.items():
        print(f"\n--- {city_code} ---", file=sys.stderr)
        print(f"Loading {filename}...", file=sys.stderr)

        try:
            df = load_city(city_code, filename)
        except Exception as e:
            print(f"  ERROR loading: {e}", file=sys.stderr)
            city_summary[city_code] = {"error": str(e)}
            continue

        print(f"  {len(df):,} rows", file=sys.stderr)

        # 1. Model disagreement structure
        print(f"  Computing disagreement structure...", file=sys.stderr)
        oc = compute_model_disagreement_structure(df)
        print(f"    Mean |sigma|={oc['mean_disagreement']:.1f}F, "
              f">5F={oc['pct_disagreement_gt_5f']:.0f}%", file=sys.stderr)

        # 2. Per-date-bracket correlation analysis
        print(f"  Computing per-bracket model-price correlations...", file=sys.stderr)
        corr_df = compute_per_date_correlations(df)
        if len(corr_df) == 0:
            city_summary[city_code] = {"error": "no correlation results", "outlier_structure": oc}
            continue

        print(f"    {len(corr_df)} (date, bracket) pairs analyzed", file=sys.stderr)

        # Best model counts
        best_counts = corr_df["best_model"].value_counts()
        gfs_wins = int(best_counts.get("GFS", 0))
        icon_wins = int(best_counts.get("ICON", 0))
        gem_wins = int(best_counts.get("GEM", 0))

        # Ensemble best: count where |ensemble_r| > max(|GFS_r|, |ICON_r|, |GEM_r|)
        ensemble_better = 0
        for _, row in corr_df.iterrows():
            ens_r = row.get("ensemble_r")
            if pd.isna(ens_r):
                continue
            max_model = max(
                abs(row.get("GFS_r", 0) or 0),
                abs(row.get("ICON_r", 0) or 0),
                abs(row.get("GEM_r", 0) or 0),
            )
            if abs(ens_r) > max_model + 0.01:
                ensemble_better += 1

        # Mean r values
        mean_gfs = corr_df["GFS_r"].mean()
        mean_icon = corr_df["ICON_r"].mean()
        mean_gem = corr_df["GEM_r"].mean()
        mean_ens = corr_df["ensemble_r"].mean()
        mean_gfs_icon_diff = corr_df["GFS_minus_ICON"].mean()
        mean_gfs_gem_diff = corr_df["GFS_minus_GEM"].mean()

        summary = {
            "outlier_structure": oc,
            "n_pairs": len(corr_df),
            "gfs_wins": gfs_wins,
            "icon_wins": icon_wins,
            "gem_wins": gem_wins,
            "ensemble_wins": ensemble_better,
            "mean_gfs_r": float(mean_gfs) if pd.notna(mean_gfs) else 0,
            "mean_icon_r": float(mean_icon) if pd.notna(mean_icon) else 0,
            "mean_gem_r": float(mean_gem) if pd.notna(mean_gem) else 0,
            "mean_ensemble_r": float(mean_ens) if pd.notna(mean_ens) else 0,
            "mean_r_diff_gfs_icon": float(mean_gfs_icon_diff) if pd.notna(mean_gfs_icon_diff) else 0,
            "mean_r_diff_gfs_gem": float(mean_gfs_gem_diff) if pd.notna(mean_gfs_gem_diff) else 0,
            "ensemble_beats_gfs": mean_ens > mean_gfs if pd.notna(mean_gfs) and pd.notna(mean_ens) else False,
        }
        city_summary[city_code] = summary
        city_detailed[city_code] = corr_df

        print(f"    GFS wins: {gfs_wins}/{len(corr_df)} ({gfs_wins/len(corr_df)*100:.0f}%)", file=sys.stderr)
        print(f"    Mean ρ: GFS={mean_gfs:.3f}, ICON={mean_icon:.3f}, GEM={mean_gem:.3f}, Ensemble={mean_ens:.3f}", file=sys.stderr)
        print(f"    GFS vs ICON: Δρ={mean_gfs_icon_diff:+.3f}, GFS vs GEM: Δρ={mean_gfs_gem_diff:+.3f}", file=sys.stderr)

        # Save detailed results
        out_csv = OUT_DIR / f"{city_code}_model_correlation.csv"
        corr_df.to_csv(out_csv, index=False)
        print(f"    Saved {out_csv}", file=sys.stderr)

    # Generate report
    print(f"\nGenerating report...", file=sys.stderr)
    report = generate_report(city_summary, city_detailed)
    report_path = REPORT_DIR / "analysis_report_v2.md"
    report_path.write_text(report)
    print(f"Report saved: {report_path}", file=sys.stderr)

    print(f"\n{'=' * 60}")
    print("SUMMARY")
    print("=" * 60)
    for city_code in sorted(city_summary):
        cs = city_summary[city_code]
        if "error" in cs:
            print(f"{city_code}: ERROR - {cs['error']}")
            continue
        oc = cs.get("outlier_structure", {})
        top_outlier = max(oc.get("outlier_counts", {}), key=lambda k: oc["outlier_counts"].get(k, 0))
        print(f"\n{city_code}: N={cs['n_pairs']}, Outlier={top_outlier}, "
              f"GFS wins={cs['gfs_wins']}/{cs['n_pairs']} ({cs['gfs_wins']/max(cs['n_pairs'],1)*100:.0f}%)")
        print(f"  ρ: GFS={cs['mean_gfs_r']:.3f}, ICON={cs['mean_icon_r']:.3f}, "
              f"GEM={cs['mean_gem_r']:.3f}, Ens={cs['mean_ensemble_r']:.3f}")
        print(f"  GFS-ICON Δ={cs['mean_r_diff_gfs_icon']:+.3f}, GFS-GEM Δ={cs['mean_r_diff_gfs_gem']:+.3f}, "
              f"Ensemble>GFS={cs['ensemble_beats_gfs']}")

    print("\nDone.")
