"""
intraday_model_update_price_adjustment.py
==========================================
Phase 1 analysis: Do fresh NWP model updates correlate with bracket price adjustments?
Test whether the hourly ensemble mean forecast delta predicts subsequent price changes.

Hypothesis: When hourly ensemble mean changes by >= 0.5°F, the bracket midpoint
adjusts in the same direction over the next 30-60 minutes, and with a detectable lag.

Data sources:
  - data/processed/merged_1min/ — 1-min OHLC with ensemble forecasts per minute
  - data/external/ensemble_hourly/ — hourly ensemble forecasts for each city

Output:
  - reports/research/intraday_model_update_price_adjustment/
      phase1_delta_price_correlation.csv
      phase1_event_study.csv
      phase1_city_summary.csv
      analysis_report.md
"""

import json
import sys
from pathlib import Path
from collections import defaultdict

import numpy as np
import pandas as pd
from scipy import stats as sp_stats

ROOT = Path(__file__).resolve().parent.parent.parent
DATA_DIR = ROOT / "data" / "processed" / "merged_1min"
ENSEMBLE_DIR = ROOT / "data" / "external" / "ensemble_hourly"
OUT_DIR = ROOT / "reports" / "research" / "intraday_model_update_price_adjustment"
OUT_DIR.mkdir(parents=True, exist_ok=True)

CORE_CITIES = ["KLAX", "KMIA", "KATL", "KBOS", "KDCA", "KNYC",
               "KPHX", "KDEN", "KPHL", "KORD", "KSEA", "KSFO", "KHOU"]

# ICAO -> merged file city code
ICAO_TO_FILE_CITY = {
    "KLAX": "LAX", "KMIA": "MIA", "KATL": "ATL", "KBOS": "BOS",
    "KDCA": "DC", "KNYC": "NY", "KPHX": "PHX", "KDEN": "DEN",
    "KPHL": "PHIL", "KORD": "CHI", "KSEA": "SEA", "KSFO": "SFO",
    "KHOU": "HOU",
}

# GFS/ICON model update boundaries (hour of day UTC)
# GFS 00Z available ~03-04Z, GFS 06Z ~09-10Z, GFS 12Z ~15-16Z, GFS 18Z ~21-22Z
# Since hourly ensemble data is at exact hours, we use the hour AFTER init + latency
GFS_UPDATE_HOURS = {
    "00Z": 4,   # available ~04Z
    "06Z": 10,  # available ~10Z
    "12Z": 16,  # available ~16Z
    "18Z": 22,  # available ~22Z
}

# HRRR hourly, available ~30-60 min after init -> available at next hour
HRRR_UPDATE_HOURS = list(range(1, 24))  # every hour except 00Z (T-24h baseline)

np.random.seed(42)


def load_city_data(city_icao: str) -> pd.DataFrame:
    """Load 1-min merged data for a single city."""
    city_code = ICAO_TO_FILE_CITY.get(city_icao)
    if city_code is None:
        return None
    path = DATA_DIR / f"KXHIGH{city_code}_merged.csv"
    if not path.exists():
        print(f"  WARNING: {path} not found")
        return None
    df = pd.read_csv(path, parse_dates=["candle_ts_utc"])
    df = df.sort_values(["event_date", "bracket_ticker", "candle_ts_utc"]).reset_index(drop=True)
    return df


def compute_model_deltas_from_hourly(df: pd.DataFrame, window_hours: int = 6) -> pd.DataFrame:
    """
    For each event_date + bracket_ticker, compute the hourly delta in ensemble_mean_f
    over the previous window_hours. Mark hours where the GFS/ICON effectively updates
    (hours divisible by 6 for GFS windows).
    
    Returns a copy of df with additional columns:
      - ensemble_delta_1h: change in ensemble_mean_f over last 1 hour
      - ensemble_delta_6h: change over last 6 hours (GFS update window)
      - ensemble_delta_sign: direction of 1h delta (-1, 0, +1)
      - is_gfs_update_hour: True if hour aligns with GFS availability
    """
    df = df.copy()
    
    # Group by event_date + bracket_ticker and compute deltas
    for (event, bracket), group in df.groupby(["event_date", "bracket_ticker"]):
        idx = group.index
        # 1-hour delta
        df.loc[idx, "ensemble_mean_lag1h"] = group["ensemble_mean_f"].shift(1)
        # 6-hour delta
        df.loc[idx, "ensemble_mean_lag6h"] = group["ensemble_mean_f"].shift(6)
    
    df["ensemble_delta_1h"] = df["ensemble_mean_f"] - df["ensemble_mean_lag1h"]
    df["ensemble_delta_6h"] = df["ensemble_mean_f"] - df["ensemble_mean_lag6h"]
    df["ensemble_delta_sign"] = np.sign(df["ensemble_delta_1h"].fillna(0))
    
    # Mark GFS update hours (availability ~3-4h after init): hours 4, 10, 16, 22
    df["hour_utc"] = df["candle_ts_utc"].dt.hour
    df["is_gfs_update_hour"] = df["hour_utc"].isin([4, 10, 16, 22])
    
    # Mark HRRR-like hours (every hour is a potential update)
    df["is_hrrr_like"] = True  # all non-00Z hours
    
    return df


def compute_midpoint_deltas(df: pd.DataFrame, forward_minutes: int = 30) -> pd.DataFrame:
    """
    For each row, compute the midpoint delta over the next forward_minutes minutes.
    This is the price adjustment that we're trying to predict from model deltas.
    """
    df = df.copy()
    
    for (event, bracket), group in df.groupby(["event_date", "bracket_ticker"]):
        idx = group.index
        # Forward midpoint delta: midpoint at t+forward_minutes minus midpoint at t
        forward_rows = int(forward_minutes)  # 1-min data, so forward_minutes rows ahead
        df.loc[idx, "midpoint_forward_delta"] = (
            group["midpoint"].shift(-forward_rows) - group["midpoint"]
        )
        df.loc[idx, "midpoint_forward_30min"] = group["midpoint"].shift(-30)
        df.loc[idx, "midpoint_forward_60min"] = group["midpoint"].shift(-60)
    
    df["midpoint_delta_30min"] = df["midpoint_forward_30min"] - df["midpoint"]
    df["midpoint_delta_60min"] = df["midpoint_forward_60min"] - df["midpoint"]
    
    return df


def run_correlation_test(df: pd.DataFrame) -> dict:
    """
    C2: Correlation between model delta and forward midpoint delta.
    Test whether |ensemble_delta_1h| > 0.5°F rows show significant correlation
    between ensemble_delta_1h and midpoint_delta_30min.
    """
    # Filter to rows with meaningful model deltas and valid midpoint data
    valid = df.dropna(subset=["ensemble_delta_1h", "midpoint_delta_30min"]).copy()
    valid = valid[np.abs(valid["ensemble_delta_1h"]) > 0.5]  # meaningful model change
    
    if len(valid) < 50:
        return {"n_events": len(valid), "pearson_r": None, "p_value": None,
                "spearman_r": None, "spearman_p": None, "conclusion": "insufficient_data"}
    
    # Pearson correlation
    r_pearson, p_pearson = sp_stats.pearsonr(valid["ensemble_delta_1h"], valid["midpoint_delta_30min"])
    # Spearman rank correlation
    r_spearman, p_spearman = sp_stats.spearmanr(valid["ensemble_delta_1h"], valid["midpoint_delta_30min"])
    
    # Also direction agreement: sign(ensemble_delta) == sign(midpoint_delta)?
    direction_match = np.mean(
        np.sign(valid["ensemble_delta_1h"]) == np.sign(valid["midpoint_delta_30min"])
    )
    
    return {
        "n_events": len(valid),
        "pearson_r": r_pearson,
        "pearson_p": p_pearson,
        "spearman_r": r_spearman,
        "spearman_p": p_spearman,
        "direction_match_rate": direction_match,
        "mean_model_delta": valid["ensemble_delta_1h"].mean(),
        "mean_price_delta": valid["midpoint_delta_30min"].mean(),
        "std_price_delta": valid["midpoint_delta_30min"].std(),
        "conclusion": "significant" if p_pearson < 0.05 else "not_significant",
    }


def run_event_study(df: pd.DataFrame, city_icao: str) -> dict:
    """
    C1: Event study around GFS update hours.
    For each event_date where GFS updates (hours 4, 10, 16, 22 UTC),
    measure midpoint at t=-30min, t=0, t=+30min, t=+60min.
    Compare pre-update and post-update price slopes.
    """
    gfs_hours = [4, 10, 16, 22]
    
    # For each bracket across all events, align timestamps to GFS update windows
    results = []
    
    for (event, bracket), group in df.groupby(["event_date", "bracket_ticker"]):
        group = group.sort_values("candle_ts_utc").reset_index(drop=True)
        
        for gfs_hour in gfs_hours:
            # Find the row closest to GFS update hour for this event
            gfs_target = pd.Timestamp(f"{event} {gfs_hour:02d}:00:00")
            if gfs_target < group["candle_ts_utc"].min():
                continue
            if gfs_target > group["candle_ts_utc"].max():
                continue
            
            # Find the index of the closest timestamp to GFS update
            time_diffs = np.abs(group["candle_ts_utc"] - gfs_target)
            nearest_idx = time_diffs.idxmin()
            nearest_row = group.loc[nearest_idx]
            
            # Skip if too far from actual target time
            if abs(time_diffs.min().total_seconds()) > 1800:  # > 30 min away
                continue
            
            # Pre-update (30 min before): midpoint at t-30
            pre_idx = max(0, nearest_idx - 30)
            pre_midpoint = group.iloc[pre_idx]["midpoint"]
            
            # At update time
            at_midpoint = nearest_row["midpoint"]
            
            # Post-update (30 min after)
            post30_idx = min(len(group) - 1, nearest_idx + 30)
            post30_midpoint = group.iloc[post30_idx]["midpoint"]
            
            # Post-update (60 min after)
            post60_idx = min(len(group) - 1, nearest_idx + 60)
            post60_midpoint = group.iloc[post60_idx]["midpoint"]
            
            # Ensemble delta around update
            model_before = nearest_row["ensemble_mean_lag1h"] if pd.notna(nearest_row.get("ensemble_mean_lag1h")) else nearest_row["ensemble_mean_f"]
            model_after = nearest_row["ensemble_mean_f"]
            
            results.append({
                "city": city_icao,
                "event_date": event,
                "bracket_ticker": bracket,
                "gfs_hour": gfs_hour,
                "update_timestamp": gfs_target,
                "pre_midpoint_30min": pre_midpoint,
                "at_midpoint": at_midpoint,
                "post_midpoint_30min": post30_midpoint,
                "post_midpoint_60min": post60_midpoint,
                "pre_delta_30min": at_midpoint - pre_midpoint,       # price change BEFORE
                "post_delta_30min": post30_midpoint - at_midpoint,   # price change AFTER (30min)
                "post_delta_60min": post60_midpoint - at_midpoint,   # price change AFTER (60min)
                "model_before": model_before,
                "model_after": model_after,
                "model_delta": model_after - model_before,
                "volume_at_update": nearest_row.get("trade_volume", 0),
            })
    
    if not results:
        return {"city": city_icao, "n_events": 0, "conclusion": "no_events"}
    
    event_df = pd.DataFrame(results)
    
    # Test: Is post-update price change significantly different from pre-update?
    pre_deltas = event_df["pre_delta_30min"].dropna().values
    post_deltas = event_df["post_delta_30min"].dropna().values
    
    if len(pre_deltas) < 10 or len(post_deltas) < 10:
        return {"city": city_icao, "n_events": len(event_df), "conclusion": "insufficient_events"}
    
    paired = min(len(pre_deltas), len(post_deltas))
    t_stat, p_value = sp_stats.ttest_rel(pre_deltas[:paired], post_deltas[:paired])
    
    # Also test: absolute price change (volatility) pre vs post
    abs_pre = np.abs(pre_deltas)
    abs_post = np.abs(post_deltas)
    t_abs, p_abs = sp_stats.ttest_rel(abs_pre[:paired], abs_post[:paired])
    
    return {
        "city": city_icao,
        "n_events": len(event_df),
        "n_updates_with_delta": len(event_df[event_df["model_delta"].abs() > 0.5]),
        "mean_pre_delta": pre_deltas.mean(),
        "mean_post_delta_30min": post_deltas.mean(),
        "mean_abs_pre_delta": abs_pre.mean(),
        "mean_abs_post_delta_30min": abs_post.mean(),
        "t_stat_pre_vs_post": t_stat,
        "p_value_pre_vs_post": p_value,
        "t_stat_abs_change": t_abs,
        "p_value_abs_change": p_abs,
        "pre_post_different": "significant" if p_value < 0.05 else "not_significant",
        "abs_change_different": "significant" if p_abs < 0.05 else "not_significant",
        "model_delta_direction_match": np.mean(
            np.sign(event_df["model_delta"]) == np.sign(event_df["post_delta_30min"])
        ) if len(event_df) > 10 else None,
    }


def run_gfs_block_test(df: pd.DataFrame, city_icao: str) -> dict:
    """
    Block test: Compare price delta in the 30min AFTER GFS update vs
    the 30min BEFORE GFS update, for each GFS update hour, pooled.
    """
    gfs_hours = [4, 10, 16, 22]
    
    blocks = []
    for (event, bracket), group in df.groupby(["event_date", "bracket_ticker"]):
        group = group.sort_values("candle_ts_utc").reset_index(drop=True)
        
        for gfs_hour in gfs_hours:
            gfs_target = pd.Timestamp(f"{event} {gfs_hour:02d}:00:00")
            if gfs_target < group["candle_ts_utc"].min() or gfs_target > group["candle_ts_utc"].max():
                continue
            
            time_diffs = np.abs(group["candle_ts_utc"] - gfs_target)
            nearest_idx = time_diffs.idxmin()
            
            if abs(time_diffs.min().total_seconds()) > 1800:
                continue
            
            # 30min pre-slice: [nearest_idx - 30, nearest_idx]
            pre_start = max(0, nearest_idx - 30)
            pre_slice = group.iloc[pre_start:nearest_idx + 1]
            # 30min post-slice: [nearest_idx, nearest_idx + 30]
            post_end = min(len(group) - 1, nearest_idx + 30)
            post_slice = group.iloc[nearest_idx:post_end + 1]
            
            if len(pre_slice) < 5 or len(post_slice) < 5:
                continue
            
            blocks.append({
                "city": city_icao,
                "event_date": event,
                "bracket_ticker": bracket,
                "gfs_hour": gfs_hour,
                "pre_midpoint_change": pre_slice["midpoint"].iloc[-1] - pre_slice["midpoint"].iloc[0],
                "post_midpoint_change": post_slice["midpoint"].iloc[-1] - post_slice["midpoint"].iloc[0],
                "pre_volatility": pre_slice["midpoint"].std(),
                "post_volatility": post_slice["midpoint"].std(),
                "model_delta": group.iloc[nearest_idx].get("ensemble_delta_1h", 0),
            })
    
    if not blocks:
        return {"city": city_icao, "n_blocks": 0}
    
    block_df = pd.DataFrame(blocks)
    
    # Paired t-test: pre vs post midpoint change
    pre_changes = block_df["pre_midpoint_change"].values
    post_changes = block_df["post_midpoint_change"].values
    
    t_stat, p_value = sp_stats.ttest_rel(pre_changes, post_changes)
    
    # Also test: is absolute post-change > absolute pre-change?
    abs_pre = np.abs(pre_changes)
    abs_post = np.abs(post_changes)
    t_abs, p_abs = sp_stats.ttest_rel(abs_pre, abs_post)
    
    # Direction agreement: model delta direction vs post-change direction
    valid_sign = block_df.dropna(subset=["model_delta"])
    direction_match = np.mean(
        np.sign(valid_sign["model_delta"]) == np.sign(valid_sign["post_midpoint_change"])
    ) if len(valid_sign) > 10 else None
    
    # Test: is mean post-change non-zero? (price moves after update)
    t_zero, p_zero = sp_stats.ttest_1samp(post_changes, 0)
    
    return {
        "city": city_icao,
        "n_blocks": len(block_df),
        "mean_pre_change": pre_changes.mean(),
        "mean_post_change": post_changes.mean(),
        "mean_abs_pre": abs_pre.mean(),
        "mean_abs_post": abs_post.mean(),
        "t_stat_pre_vs_post": t_stat,
        "p_value_pre_vs_post": p_value,
        "t_stat_abs_change": t_abs,
        "p_value_abs_change": p_abs,
        "t_stat_post_nonzero": t_zero,
        "p_value_post_nonzero": p_zero,
        "direction_match_rate": direction_match,
        "std_post_change": post_changes.std(),
        "prop_positive_post": np.mean(post_changes > 0),
        "conclusion_pre_post_diff": "significant" if p_value < 0.05 else "not_significant",
        "conclusion_post_nonzero": "significant" if p_zero < 0.05 else "not_significant",
    }


def main():
    print("=" * 72)
    print("Phase 1: Intraday Model-Update Price Adjustment Analysis")
    print("=" * 72)
    
    all_city_results = {}
    all_event_studies = []
    all_block_tests = []
    
    for city in CORE_CITIES:
        print(f"\n--- Processing {city} ---")
        df = load_city_data(city)
        if df is None:
            print(f"  SKIPPED: No data for {city}")
            continue
        
        print(f"  Loaded {len(df):,} rows")
        
        # Compute model deltas and midpoint forward deltas
        df = compute_model_deltas_from_hourly(df)
        df = compute_midpoint_deltas(df)
        
        # C2: Correlation test
        corr = run_correlation_test(df)
        print(f"  Correlation: n={corr.get('n_events', 0)}, "
              f"r={corr.get('pearson_r', 'N/A'):.4f}" if corr.get('pearson_r') else f"  Correlation: insufficient data")
        if corr.get('pearson_r'):
            print(f"    Pearson r={corr['pearson_r']:.4f}, p={corr['pearson_p']:.4f}, "
                  f"direction_match={corr.get('direction_match_rate', 0):.3f}")
        
        # C1: Event study around GFS update hours
        es = run_event_study(df, city)
        all_event_studies.append(es)
        print(f"  Event study: n={es.get('n_events', 0)} events, "
              f"pre_vs_post_p={es.get('p_value_pre_vs_post', 'N/A')}")
        
        # Block test
        bt = run_gfs_block_test(df, city)
        all_block_tests.append(bt)
        print(f"  Block test: n={bt.get('n_blocks', 0)} blocks, "
              f"pre={bt.get('mean_pre_change', 0):+.6f}, "
              f"post={bt.get('mean_post_change', 0):+.6f}, "
              f"p_pre_vs_post={bt.get('p_value_pre_vs_post', 'N/A')}")
        if bt.get('direction_match_rate') is not None:
            print(f"    Model-price direction match: {bt['direction_match_rate']:.3f}")
        
        all_city_results[city] = {
            "correlation": corr,
            "event_study": es,
            "block_test": bt,
            "n_total_rows": len(df),
            "n_events": df["event_date"].nunique() if "event_date" in df.columns else 0,
        }
    
    # Save intermediate CSVs
    es_df = pd.DataFrame(all_event_studies)
    es_path = OUT_DIR / "phase1_event_study_results.csv"
    es_df.to_csv(es_path, index=False)
    print(f"\nSaved event study results: {es_path}")
    
    bt_df = pd.DataFrame(all_block_tests)
    bt_path = OUT_DIR / "phase1_block_test_results.csv"
    bt_df.to_csv(bt_path, index=False)
    print(f"Saved block test results: {bt_path}")
    
    # Summary JSON
    summary = {
        "cities_tested": list(all_city_results.keys()),
        "n_cities": len(all_city_results),
        "per_city": {k: {
            "correlation_r": v["correlation"].get("pearson_r"),
            "correlation_p": v["correlation"].get("pearson_p"),
            "correlation_n": v["correlation"].get("n_events", 0),
            "event_study_pre_vs_post_p": v["event_study"].get("p_value_pre_vs_post"),
            "block_test_pre_vs_post_p": v["block_test"].get("p_value_pre_vs_post"),
            "block_test_post_nonzero_p": v["block_test"].get("p_value_post_nonzero"),
            "block_test_n": v["block_test"].get("n_blocks", 0),
            "direction_match": v["block_test"].get("direction_match_rate"),
        } for k, v in all_city_results.items()}
    }
    
    summary_path = OUT_DIR / "phase1_summary_results.json"
    with open(summary_path, "w") as f:
        json.dump(summary, f, indent=2, default=str)
    print(f"Saved summary: {summary_path}")
    
    # Print aggregate conclusions
    print("\n" + "=" * 72)
    print("Aggregate Conclusions")
    print("=" * 72)
    
    # How many cities show significant pre-vs-post price change?
    sig_cities = sum(
        1 for bt in all_block_tests
        if bt.get("p_value_pre_vs_post", 1) < 0.05
    )
    print(f"\nC1 - Event study (price change pre vs post GFS update):")
    print(f"  {sig_cities}/{len(all_block_tests)} cities show significant difference")
    
    # How many cities show non-zero post-update price change?
    nonzero_cities = sum(
        1 for bt in all_block_tests
        if bt.get("p_value_post_nonzero", 1) < 0.05
    )
    print(f"  {nonzero_cities}/{len(all_block_tests)} cities show non-zero post-update price change")
    
    # Average direction match
    dir_matches = [bt.get("direction_match_rate") for bt in all_block_tests if bt.get("direction_match_rate") is not None]
    if dir_matches:
        print(f"  Mean direction match rate: {np.mean(dir_matches):.3f} "
              f"(>0.5 means price moves WITH model delta)")
    
    # C2 - Correlation summary
    sig_corr = sum(
        1 for c in all_city_results.values()
        if c["correlation"].get("pearson_p", 1) < 0.05
    )
    print(f"\nC2 - Model delta vs price delta correlation:")
    print(f"  {sig_corr}/{len(all_city_results)} cities show significant correlation")
    
    mean_r = np.mean([
        c["correlation"].get("pearson_r", 0) or 0
        for c in all_city_results.values()
        if c["correlation"].get("pearson_r") is not None
    ])
    print(f"  Mean Pearson r: {mean_r:.4f}")
    
    print("\nDone.")
    
    return all_city_results


if __name__ == "__main__":
    main()
