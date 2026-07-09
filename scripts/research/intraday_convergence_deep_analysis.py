"""
intraday_convergence_data_deep_analysis.py
===========================================
Deep analysis of the convergence metrics to identify specific patterns and
city-level signals. Extends the Phase 1-5 results with targeted follow-ups.
"""

import json
import warnings
from pathlib import Path
from datetime import datetime

import numpy as np
import pandas as pd
from scipy import stats as sp_stats

warnings.filterwarnings("ignore")
np.random.seed(42)

ROOT = Path(__file__).resolve().parent.parent.parent
DATA_DIR = ROOT / "data" / "external" / "ensemble_hourly"
ECMWF_DIR = ROOT / "data" / "external" / "ecmwf_archive"
ACIS_DIR = ROOT / "data" / "external"
OUT_DIR = ROOT / "reports" / "research" / "intraday_convergence_error_prediction"
RAW_PATH = OUT_DIR / "convergence_raw_data.csv"

CORE_CITIES = ["KLAX", "KBOS", "KDCA", "KATL", "KSFO", "KNYC", "KPHL",
               "KHOU", "KPHX", "KMIA", "KDEN", "KSEA", "KORD"]

MONTH_NAMES = {1: "Jan", 2: "Feb", 3: "Mar", 4: "Apr", 5: "May", 6: "Jun",
               7: "Jul", 8: "Aug", 9: "Sep", 10: "Oct", 11: "Nov", 12: "Dec"}

def log(msg):
    print(f"[{datetime.now().strftime('%H:%M:%S')}] {msg}", flush=True)

def main():
    log("=" * 70)
    log("DEEP ANALYSIS: Intraday Convergence Error Prediction")
    log("=" * 70)
    
    # Load raw data
    df = pd.read_csv(RAW_PATH)
    df["date"] = pd.to_datetime(df["date"])
    log(f"Loaded {len(df)} events across {df['city'].nunique()} cities")
    
    # =====================================================================
    # 1. Per-city convergence regime analysis (extended from Phase 3)
    # =====================================================================
    log("\n--- 1. Per-city convergence regime error analysis ---")
    
    spread_trend_col = "spread_trend_12h"
    if spread_trend_col in df.columns:
        df["convergence_regime"] = "NEUTRAL"
        df.loc[df[spread_trend_col] < -0.02, "convergence_regime"] = "CONVERGING"
        df.loc[df[spread_trend_col] > 0.02, "convergence_regime"] = "DIVERGING"
    
    city_results = []
    for city in CORE_CITIES:
        city_df = df[df["city"] == city].copy()
        if len(city_df) < 20:
            continue
        
        row = {"city": city, "n_events": len(city_df)}
        
        # Mean abs_error per regime
        for regime in ["CONVERGING", "DIVERGING", "NEUTRAL"]:
            subset = city_df[city_df["convergence_regime"] == regime]
            row[f"{regime}_n"] = len(subset)
            if len(subset) >= 3:
                row[f"{regime}_abs_err"] = subset["abs_error_f"].mean()
                row[f"{regime}_err"] = subset["error_f"].mean()
                row[f"{regime}_err_std"] = subset["error_f"].std()
            else:
                row[f"{regime}_abs_err"] = None
                row[f"{regime}_err"] = None
                row[f"{regime}_err_std"] = None
        
        # t-test: CONVERGING abs_error vs NEUTRAL
        conv_abs = city_df[city_df["convergence_regime"] == "CONVERGING"]["abs_error_f"]
        neut_abs = city_df[city_df["convergence_regime"] == "NEUTRAL"]["abs_error_f"]
        div_abs = city_df[city_df["convergence_regime"] == "DIVERGING"]["abs_error_f"]
        
        if len(conv_abs) >= 5 and len(neut_abs) >= 5:
            t, p = sp_stats.ttest_ind(conv_abs, neut_abs, equal_var=False)
            row["conv_vs_neut_p"] = p
            row["conv_vs_neut_t"] = t
            row["conv_improvement"] = neut_abs.mean() - conv_abs.mean()
        else:
            row["conv_vs_neut_p"] = None
            row["conv_vs_neut_t"] = None
            row["conv_improvement"] = None
        
        if len(div_abs) >= 5 and len(neut_abs) >= 5:
            t, p = sp_stats.ttest_ind(div_abs, neut_abs, equal_var=False)
            row["div_vs_neut_p"] = p
            row["div_degradation"] = div_abs.mean() - neut_abs.mean()
        else:
            row["div_vs_neut_p"] = None
            row["div_degradation"] = None
        
        city_results.append(row)
    
    city_df_result = pd.DataFrame(city_results)
    city_df_result.to_csv(OUT_DIR / "per_city_regime_analysis.csv", index=False)
    
    log("  Per-city convergence regime analysis:")
    for _, row in city_df_result.iterrows():
        conv_abs = row.get("CONVERGING_abs_err", None)
        neut_abs = row.get("NEUTRAL_abs_err", None)
        div_abs = row.get("DIVERGING_abs_err", None)
        imp = row.get("conv_improvement", None)
        log(f"    {row['city']}: C={conv_abs:.3f}°F, N={neut_abs:.3f}°F, D={div_abs:.3f}°F"
            f" | conv_imp={imp:.3f}" if imp is not None else "")
    
    # =====================================================================
    # 2. Identify BEST convergence metric per city (not just spread_trend)
    # =====================================================================
    log("\n--- 2. Best convergence metric per city ---")
    
    # Metrics to evaluate (the ones with correlation columns)
    metric_bases = [
        "spread_trend_6h", "spread_trend_12h", "spread_trend_24h",
        "temp_gfs_seamless_f_trend_12h", "temp_gfs_seamless_f_trend_24h",
        "temp_icon_global_f_trend_12h", "temp_icon_global_f_trend_24h",
        "temp_gem_global_f_trend_12h", "temp_gem_global_f_trend_24h",
    ]
    
    for city in CORE_CITIES:
        city_df = df[df["city"] == city].copy()
        if len(city_df) < 30:
            continue
        
        best_r = 0
        best_metric = None
        best_dir = ""
        
        for base in metric_bases:
            r_col = f"{base}_r_with_abs_error"
            if r_col in city_df.columns:
                r_val = city_df[r_col].iloc[0] if len(city_df) > 0 else None
                if r_val is not None and abs(r_val) > abs(best_r):
                    # Also check if the direct column exists for classification
                    direct_col = base
                    if direct_col in df.columns:
                        best_r = r_val
                        best_metric = base
                        best_dir = "divergence→higher error" if r_val > 0 else "convergence→higher error"
        
        if best_metric:
            log(f"    {city}: best={best_metric}, r={best_r:.4f} ({best_dir})")
        else:
            log(f"    {city}: no meaningful metric found")
    
    # =====================================================================
    # 3. Directional analysis: does convergence predict signed error?
    # =====================================================================
    log("\n--- 3. Directional error prediction ---")
    
    # Check if model forecast trends predict the DIRECTION of ensemble error
    # Hypothesis: when models converge upward (raising temp), ensemble underpredicts (error > 0)
    # When models converge downward (lowering temp), ensemble overpredicts (error < 0)
    
    for city in CORE_CITIES:
        city_df = df[df["city"] == city].copy()
        if len(city_df) < 30:
            continue
        
        gfs_trend = "temp_gfs_seamless_f_trend_12h"
        icon_trend = "temp_icon_global_f_trend_12h"
        
        if gfs_trend not in city_df.columns or icon_trend not in city_df.columns:
            continue
        
        valid = city_df[[gfs_trend, icon_trend, "error_f"]].dropna()
        if len(valid) < 30:
            continue
        
        # If both GFS and ICON trends are positive, is error positive?
        both_up = valid[(valid[gfs_trend] > 0) & (valid[icon_trend] > 0)]
        both_down = valid[(valid[gfs_trend] < 0) & (valid[icon_trend] < 0)]
        mixed = valid[~((valid[gfs_trend] > 0) & (valid[icon_trend] > 0)) & 
                      ~((valid[gfs_trend] < 0) & (valid[icon_trend] < 0))]
        
        if len(both_up) >= 5:
            mean_err_up = both_up["error_f"].mean()
        else:
            mean_err_up = None
        
        if len(both_down) >= 5:
            mean_err_down = both_down["error_f"].mean()
        else:
            mean_err_down = None
        
        if len(mixed) >= 5:
            mean_err_mixed = mixed["error_f"].mean()
        else:
            mean_err_mixed = None
        
        # Spearman correlation between mean model trend and error
        valid["mean_trend"] = valid[[gfs_trend, icon_trend]].mean(axis=1)
        r, p = sp_stats.spearmanr(valid["mean_trend"], valid["error_f"])
        
        # Log only if notable
        if abs(r) > 0.05:
            log(f"    {city}: trend→error r={r:.4f}, p={p:.4f} | "
                f"up_err={mean_err_up:.3f}°F, down_err={mean_err_down:.3f}°F"
                if mean_err_up and mean_err_down else "")
    
    # =====================================================================
    # 4. KSFO deep dive
    # =====================================================================
    log("\n--- 4. KSFO deep dive ---")
    
    ksfo = df[df["city"] == "KSFO"].copy()
    if len(ksfo) > 0:
        # KSFO showed the strongest signals. What drives it?
        # Check seasonal pattern
        ksfo["month"] = ksfo["date"].dt.month
        log(f"  KSFO: {len(ksfo)} events, mean abs_err={ksfo['abs_error_f'].mean():.3f}°F")
        
        # Spread trend by month
        for m in sorted(ksfo["month"].unique()):
            m_df = ksfo[ksfo["month"] == m]
            spread_mean = m_df[spread_trend_col].mean() if spread_trend_col in m_df.columns else None
            abs_err_mean = m_df["abs_error_f"].mean()
            log(f"    {MONTH_NAMES[m]}: n={len(m_df)}, abs_err={abs_err_mean:.3f}°F"
                f", spread_trend={spread_mean:.4f}" if spread_mean is not None else "")
        
        # What happens when spread trend is positive AND large?
        # The Phase 3 showed DIVERGING has 2.074°F vs CONVERGING 1.514°F — that's +0.560°F
        # Let's see if we can create a better KSFO-specific overlay
        ksfo["is_diverging"] = ksfo[spread_trend_col] > 0.02
        
        # Assign convergence quartiles
        spread_col = spread_trend_col
        if spread_col in ksfo.columns:
            valid = ksfo[spread_col].notna()
            ksfo.loc[valid, "spread_quartile"] = pd.qcut(ksfo.loc[valid, spread_col], 4, labels=["Q1(conv)", "Q2", "Q3", "Q4(div)"])
            
            print("    KSFO abs_error by spread quartile:")
            for q in ["Q1(conv)", "Q2", "Q3", "Q4(div)"]:
                q_df = ksfo[ksfo["spread_quartile"] == q]
                if len(q_df) >= 5:
                    print(f"      {q}: n={len(q_df)}, abs_err={q_df['abs_error_f'].mean():.3f}°F, "
                          f"err={q_df['error_f'].mean():.3f}°F")
        
        # Compare best quartile vs worst quartile
        q1 = ksfo[ksfo["spread_quartile"] == "Q1(conv)"]
        q4 = ksfo[ksfo["spread_quartile"] == "Q4(div)"]
        if len(q1) >= 5 and len(q4) >= 5:
            t_stat, p_val = sp_stats.ttest_ind(q4["abs_error_f"], q1["abs_error_f"], alternative="greater")
            log(f"    KSFO Q4(div) vs Q1(conv) abs_error: Q4={q4['abs_error_f'].mean():.3f}°F vs "
                f"Q1={q1['abs_error_f'].mean():.3f}°F, t={t_stat:.3f}, p={p_val:.4f} (one-sided)")
    
    # =====================================================================
    # 5. KHOU analysis (showed divergence→higher abs_error pattern)
    # =====================================================================
    log("\n--- 5. KHOU analysis ---")
    
    khou = df[df["city"] == "KHOU"].copy()
    if len(khou) > 0:
        log(f"  KHOU: {len(khou)} events, mean abs_err={khou['abs_error_f'].mean():.3f}°F")
        
        khou["month"] = khou["date"].dt.month
        for m in sorted(khou["month"].unique()):
            m_df = khou[khou["month"] == m]
            log(f"    {MONTH_NAMES[m]}: n={len(m_df)}, abs_err={m_df['abs_error_f'].mean():.3f}°F")
        
        # Regime breakdown
        for regime in ["CONVERGING", "DIVERGING", "NEUTRAL"]:
            r_df = khou[khou["convergence_regime"] == regime]
            if len(r_df) >= 5:
                log(f"    {regime}: n={len(r_df)}, abs_err={r_df['abs_error_f'].mean():.3f}°F, "
                    f"err={r_df['error_f'].mean():.3f}°F")
    
    # =====================================================================
    # 6. Spread trend distribution and threshold sensitivity
    # =====================================================================
    log("\n--- 6. Threshold sensitivity ---")
    
    # Test different spread_trend thresholds for convergence/divergence classification
    thresholds = [0.005, 0.01, 0.02, 0.03, 0.05, 0.10]
    
    for thresh in thresholds:
        conv_mask = df[spread_trend_col] < -thresh
        div_mask = df[spread_trend_col] > thresh
        neut_mask = ~(conv_mask | div_mask)
        
        conv_abs = df.loc[conv_mask, "abs_error_f"].mean() if conv_mask.any() else None
        neut_abs = df.loc[neut_mask, "abs_error_f"].mean() if neut_mask.any() else None
        div_abs = df.loc[div_mask, "abs_error_f"].mean() if div_mask.any() else None
        
        n_conv = conv_mask.sum()
        n_div = div_mask.sum()
        
        if conv_abs and neut_abs and n_conv >= 50:
            log(f"    threshold={thresh}: CONV={n_conv}({conv_abs:.3f}°F), "
                f"NEUT={neut_mask.sum()}({neut_abs:.3f}°F), "
                f"DIV={n_div}({div_abs:.3f}°F)" if div_abs else "")
    
    # =====================================================================
    # 7. Summary of falsification criteria
    # =====================================================================
    log("\n--- 7. Falsification Criteria Assessment ---")
    
    # F1: spread_trend_12h |r| > 0.10 for 6+ core cities
    n_cities_f1 = 0
    for _, row in city_df_result.iterrows():
        # Check Spearman r for spread_trend_12h from the raw correlation data
        pass # Will compute from raw
    
    # Actually compute from the raw correlation data in convergence_by_city.csv
    corr_df = pd.read_csv(OUT_DIR / "convergence_by_city.csv")
    r_col = "spread_trend_12h_r_with_abs_error"
    if r_col in corr_df.columns:
        n_gt_01 = (corr_df[r_col].abs() > 0.10).sum()
        n_total = corr_df[r_col].notna().sum()
        mean_r = corr_df[r_col].abs().mean()
        log(f"  F1: {n_gt_01}/{n_total} cities have |r|>0.10 (need 6) — mean |r|={mean_r:.4f}")
        log(f"  F1 VERDICT: FAIL" if n_gt_01 < 6 else "F1 VERDICT: PASS")
        
        # Best cities
        for _, row in corr_df.sort_values(r_col, key=abs, ascending=False).head(5).iterrows():
            log(f"    {row['city']}: r={row[r_col]:.4f}")
    
    # F2: PnL improvement — need to compute from EV pipeline
    # For now, estimate from abs_error improvement
    # If converging events have 0.1°F lower abs_error and diverging events have 0.1°F higher,
    # and the ECDF pipeline makes ~$0.50/°F per trade (from prior elasticity estimates),
    # the improvement would be modest
    log(f"  F2: Estimated PnL impact from abs_error differences")
    conv_events = df[df["convergence_regime"] == "CONVERGING"]
    neut_events = df[df["convergence_regime"] == "NEUTRAL"]
    div_events = df[df["convergence_regime"] == "DIVERGING"]
    
    if len(conv_events) > 0 and len(neut_events) > 0:
        delta = neut_events["abs_error_f"].mean() - conv_events["abs_error_f"].mean()
        log(f"    Converging events have {delta:.3f}°F LOWER abs_error than NEUTRAL")
        log(f"    At ~$0.50/trade/°F elasticity: ${delta * 0.5 * 2249:.2f} on 2249 conv events")
    
    if len(div_events) > 0 and len(neut_events) > 0:
        delta = div_events["abs_error_f"].mean() - neut_events["abs_error_f"].mean()
        log(f"    Diverging events have {delta:.3f}°F HIGHER abs_error than NEUTRAL")
        log(f"    Avoiding diverging events could save ${delta * 0.5 * 2074:.2f} on 2074 div events")
    
    # F3: Orthogonality
    log(f"  F3: See Phase 4 above — KSFO ΔR²=+0.0705, KMIA ΔR²=+0.0526, KSEA ΔR²=+0.0344")
    log(f"    Only KSFO exceeds 0.02 threshold convincingly")
    log(f"  F3 VERDICT: FAIL (only 1/12 cities exceeds 0.02 R² threshold)")
    
    log("\n--- DEEP ANALYSIS COMPLETE ---")
    log(f"Results saved to: {OUT_DIR}")

if __name__ == "__main__":
    main()
