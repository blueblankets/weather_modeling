"""
intraday_model_update_hhrr_analysis.py
========================================
Phase 2: HRRR daily_max fresh forecast analysis.
Use the HRRR backfill data (canonical_snapshots.csv) as the true
fresh-forecast signal. Test: when HRRR's daily_max prediction for a
target date changes materially between consecutive runs, does the
KXHIGH bracket price adjust?

Key data:
  - data/intraday_weather_model_backfill/canonical_snapshots.csv
    HRRR backfill: 273K rows, 13 cities, Apr 2 - May 29 2026
    Has daily_max_temp_f_for_target_date per init_time per station
  - data/processed/merged_1min/
    1-min OHLC with bracket prices

Output:
  - reports/research/intraday_model_update_price_adjustment/
      phase2_hhrr_correlation.csv
      phase2_hhrr_event_study.csv
      phase2_city_summary.csv
      analysis_report_phase2.md
"""

import json
import sys
from pathlib import Path
from collections import defaultdict
import warnings
warnings.filterwarnings("ignore")

import numpy as np
import pandas as pd
from scipy import stats as sp_stats

ROOT = Path(__file__).resolve().parent.parent.parent
HRRR_PATH = ROOT / "data" / "intraday_weather_model_backfill" / "canonical_snapshots.csv"
MERGED_DIR = ROOT / "data" / "processed" / "merged_1min"
OUT_DIR = ROOT / "reports" / "research" / "intraday_model_update_price_adjustment"
OUT_DIR.mkdir(parents=True, exist_ok=True)

np.random.seed(42)

# Mapping: ICAO -> merged file code
ICAO_TO_MERGED = {
    "KLAX": "LAX", "KMIA": "MIA", "KATL": "ATL", "KBOS": "BOS",
    "KDCA": "DC", "KNYC": "NY", "KPHX": "PHX", "KDEN": "DEN",
    "KPHL": "PHIL", "KORD": "CHI", "KSEA": "SEA", "KSFO": "SFO",
    "KHOU": "HOU",
}

# Hourly HRRR availability: model init times produce daily_max. 
# We track how daily_max changes between consecutive init times.
HRRR_INIT_HOURS = list(range(24))  # HRRR runs every hour


def load_hrrr_daily_max() -> pd.DataFrame:
    """Load HRRR backfill data, extract daily_max per init_time per target_date."""
    print("Loading HRRR backfill data...")
    df = pd.read_csv(HRRR_PATH)
    df = df[df["model_key"] == "hrrr_conus"].copy()
    # parse HRRR init_time robustly
    init_parsed = pd.to_datetime(df["model_init_time_utc"])
    if hasattr(init_parsed.dtype, 'tz') and init_parsed.dt.tz is not None:
        df["init_time"] = init_parsed.dt.tz_localize(None)
    else:
        df["init_time"] = init_parsed
    df["target_date"] = pd.to_datetime(df["target_date_utc"]).dt.date
    df["init_hour"] = df["init_time"].dt.hour
    
    # Filter to target dates within the 1-min merged data range
    df = df[(df["target_date"] >= pd.Timestamp("2026-04-02").date()) &
            (df["target_date"] <= pd.Timestamp("2026-05-29").date())]
    
    # For each init_time + station, get the daily_max for each target_date
    # HRRR runs predict for multiple target dates. We want the prediction for
    # target_date = max(target_date_utc) that each init_time covers (i.e., the
    # daily max of the target date that each HRRR run is predicting).
    
    # Group by (station, init_time, target_date) and get first non-null daily_max
    daily_max = df.groupby(["station", "init_time", "target_date"],
                            as_index=False)["daily_max_temp_f_for_target_date"].first()
    daily_max = daily_max.dropna(subset=["daily_max_temp_f_for_target_date"])
    
    # Only keep target dates where init_time is within 3 days before or on the target date
    # (HRRR only forecasts out to 48h, so this captures all relevant runs)
    daily_max["init_date"] = daily_max["init_time"].dt.date
    daily_max["days_before_target"] = (daily_max["target_date"] - daily_max["init_date"]).apply(
        lambda x: x.days if hasattr(x, 'days') else (pd.Timestamp(x).date() - daily_max["init_date"].iloc[0]).days
    )
    
    # Actually simpler: compute days diff
    daily_max["days_before"] = (pd.to_datetime(daily_max["target_date"].astype(str)) - 
                                 pd.to_datetime(daily_max["init_time"].dt.date.astype(str))).dt.days
    
    daily_max = daily_max[daily_max["days_before"] <= 2]  # HRRR valid up to 48h
    
    daily_max = daily_max.sort_values(["station", "target_date", "init_time"]).reset_index(drop=True)
    
    # Compute HRRR daily_max deltas between consecutive init times for same target
    daily_max["hrrr_daily_max_delta"] = daily_max.groupby(
        ["station", "target_date"]
    )["daily_max_temp_f_for_target_date"].diff()
    
    print(f"  {len(daily_max):,} rows, {len(daily_max['station'].unique())} stations")
    print(f"  Target date range: {daily_max['target_date'].min()} to {daily_max['target_date'].max()}")
    
    return daily_max


def load_merged_1min(station_icao: str) -> pd.DataFrame:
    """Load 1-min merged data for a station."""
    code = ICAO_TO_MERGED.get(station_icao)
    if code is None:
        return None
    
    # Try different file naming patterns
    paths_to_try = [
        MERGED_DIR / f"KXHIGH{code}_merged.csv",  # e.g. LAX
        MERGED_DIR / f"KXHIGHT{code}_merged.csv",  # e.g. TLAX
    ]
    for p in paths_to_try:
        if p.exists():
            df = pd.read_csv(p, parse_dates=["candle_ts_utc"])
            # candle_ts_utc is tz-naive but represents UTC; make HRRR init_time tz-naive too
            df["event_date"] = pd.to_datetime(df["event_date"]).dt.date
            return df
    
    print(f"  WARNING: no merged data found for {station_icao}")
    return None


def align_hrrr_to_bracket_prices(hrrr: pd.DataFrame, merged: pd.DataFrame, 
                                  station: str, max_lag_minutes: int = 60) -> pd.DataFrame:
    """
    Align HRRR init times to bracket price changes.
    For each HRRR init time that produces a meaningful daily_max delta,
    find the bracket prices in the merged data at:
      - t = init_time (when the fresh HRRR run is theoretically available)
      - t + 15min
      - t + 30min
      - t + 60min
    """
    events = []
    
    # Filter HRRR to material deltas (>0.5°F)
    hrrr_sig = hrrr[(hrrr["station"] == station) & 
                     (hrrr["hrrr_daily_max_delta"].abs() > 0.5)].copy()
    
    if len(hrrr_sig) == 0:
        return pd.DataFrame()
    
    for _, hrow in hrrr_sig.iterrows():
        target = hrow["target_date"]
        init_time = hrow["init_time"]
        delta = hrow["hrrr_daily_max_delta"]
        
        # Get brackets for this event date from merged data
        event_data = merged[merged["event_date"] == target]
        if len(event_data) == 0:
            continue
        
        # For each bracket ticker in the merged data, track price around init_time
        for bracket, bdata in event_data.groupby("bracket_ticker"):
            bdata = bdata.sort_values("candle_ts_utc").reset_index(drop=True)
            
            # Find rows within time window of init_time
            time_diff = (bdata["candle_ts_utc"] - init_time).dt.total_seconds() / 60
            # Before init: within 30 min before
            before_mask = (time_diff >= -30) & (time_diff < 0)
            # After init: within 0 to 60 min after
            after_mask = (time_diff >= 0) & (time_diff <= max_lag_minutes)
            
            before_rows = bdata[before_mask]
            after_rows = bdata[after_mask]
            
            if len(before_rows) == 0 or len(after_rows) == 0:
                continue
            
            before_mid = before_rows["midpoint"].mean()
            after_15min = after_rows[after_rows["candle_ts_utc"] <= init_time + pd.Timedelta(minutes=15)]["midpoint"].mean()
            after_30min = after_rows[after_rows["candle_ts_utc"] <= init_time + pd.Timedelta(minutes=30)]["midpoint"].mean()
            after_60min = after_rows["midpoint"].mean()  # all within 60 min
            
            events.append({
                "station": station,
                "target_date": target,
                "init_time": init_time,
                "bracket_ticker": bracket,
                "hrrr_delta": delta,
                "hrrr_delta_sign": np.sign(delta),
                "midpoint_before": before_mid,
                "midpoint_after_15min": after_15min,
                "midpoint_after_30min": after_30min,
                "midpoint_after_60min": after_60min,
                "midpoint_delta_15min": after_15min - before_mid if not (pd.isna(after_15min) or pd.isna(before_mid)) else np.nan,
                "midpoint_delta_30min": after_30min - before_mid if not (pd.isna(after_30min) or pd.isna(before_mid)) else np.nan,
                "midpoint_delta_60min": after_60min - before_mid if not (pd.isna(after_60min) or pd.isna(before_mid)) else np.nan,
                "n_before": len(before_rows),
                "n_after_15min": len(after_rows[after_rows["candle_ts_utc"] <= init_time + pd.Timedelta(minutes=15)]),
                "n_after_30min": len(after_rows[after_rows["candle_ts_utc"] <= init_time + pd.Timedelta(minutes=30)]),
            })
    
    return pd.DataFrame(events)


def run_direction_test(events: pd.DataFrame) -> dict:
    """
    Test: Do bracket prices move in the direction of HRRR daily_max delta?
    direction_match = sign(hrrr_delta) == sign(midpoint_delta_30min)
    """
    if len(events) < 20:
        return {"n_events": len(events), "conclusion": "insufficient_data"}
    
    valid = events.dropna(subset=["midpoint_delta_30min"])
    if len(valid) < 20:
        return {"n_events": len(events), "valid": len(valid), "conclusion": "insufficient_valid"}
    
    # Direction match rate
    valid = valid.copy()
    valid["direction_match"] = valid["hrrr_delta_sign"] == np.sign(valid["midpoint_delta_30min"])
    match_rate = valid["direction_match"].mean()
    
    # Test: is match_rate > 0.5? (binomial test)
    n_matches = int(valid["direction_match"].sum())
    n_total = len(valid)
    # One-sided: is match_rate > 0.5?
    # binom_test renamed in newer scipy; use binomtest or manual normal approx
    try:
        from scipy.stats import binomtest
        result = binomtest(n_matches, n_total, 0.5, alternative='greater')
        p_value = result.pvalue
    except ImportError:
        from scipy.stats import binom
        p_value = binom.sf(n_matches - 1, n_total, 0.5)
    
    # Correlation between hrrr_delta and midpoint_delta
    r, p_corr = sp_stats.pearsonr(valid["hrrr_delta"], valid["midpoint_delta_30min"])
    
    # Mean price delta when HRRR increases vs decreases
    inc = valid[valid["hrrr_delta"] > 0]["midpoint_delta_30min"]
    dec = valid[valid["hrrr_delta"] < 0]["midpoint_delta_30min"]
    
    return {
        "n_events": len(events),
        "n_valid": len(valid),
        "direction_match_rate": match_rate,
        "n_matches": int(n_matches),
        "p_binom": p_value,
        "pearson_r": r,
        "pearson_p": p_corr,
        "mean_price_delta_hrrr_inc": inc.mean(),
        "mean_price_delta_hrrr_dec": dec.mean(),
        "abs_mean_price_delta": valid["midpoint_delta_30min"].abs().mean(),
        "std_price_delta": valid["midpoint_delta_30min"].std(),
        "match_significant": "yes" if p_value < 0.05 else "no",
    }


def run_event_study_by_delta_magnitude(events: pd.DataFrame) -> dict:
    """
    Stratify by HRRR delta magnitude and compute price response for each stratum.
    """
    if len(events) < 50:
        return {"n_events": len(events), "conclusion": "insufficient_data"}
    
    valid = events.dropna(subset=["midpoint_delta_30min"]).copy()
    
    # Stratify by |hrrr_delta|
    bins = [0, 1, 2, 5, 10, 100]
    labels = ["0-1°F", "1-2°F", "2-5°F", "5-10°F", "10°F+"]
    valid["delta_mag_bin"] = pd.cut(valid["hrrr_delta"].abs(), bins=bins, labels=labels)
    
    strata = []
    for label, group in valid.groupby("delta_mag_bin"):
        if len(group) < 5:
            continue
        strata.append({
            "delta_mag_bin": label,
            "n": len(group),
            "mean_price_delta_30min": group["midpoint_delta_30min"].mean(),
            "std_price_delta": group["midpoint_delta_30min"].std(),
            "direction_match_rate": (np.sign(group["hrrr_delta"]) == np.sign(group["midpoint_delta_30min"])).mean(),
            "mean_abs_price_delta": group["midpoint_delta_30min"].abs().mean(),
        })
    
    return {
        "n_events": len(events),
        "n_valid": len(valid),
        "strata": strata,
    }


def run_price_response_regression(events: pd.DataFrame) -> dict:
    """
    OLS regression: midpoint_delta_30min ~ hrrr_delta + I(hrrr_delta * init_hour)
    Test whether HRRR delta is a significant predictor of price change.
    """
    from sklearn.linear_model import LinearRegression
    
    if len(events) < 50:
        return {"n_events": len(events), "conclusion": "insufficient_data"}
    
    valid = events.dropna(subset=["midpoint_delta_30min"]).copy()
    if len(valid) < 50:
        return {"n_events": len(events), "n_valid": len(valid), "conclusion": "insufficient_valid"}
    
    # Simple regression: price_delta ~ hrrr_delta
    X = valid[["hrrr_delta"]].values
    y = valid["midpoint_delta_30min"].values
    
    model = LinearRegression()
    model.fit(X, y)
    
    # Also test with interaction: HRRR delta * hour of day
    valid["init_hour"] = valid["init_time"].dt.hour
    X2 = valid[["hrrr_delta", "init_hour"]].values
    model2 = LinearRegression()
    model2.fit(X2, y)
    
    return {
        "n_valid": len(valid),
        "simple_coef": model.coef_[0],
        "simple_intercept": model.intercept_,
        "simple_r2": model.score(X, y),
        "multi_coef": model2.coef_.tolist(),
        "multi_intercept": model2.intercept_,
        "multi_r2": model2.score(X2, y),
    }


def main():
    print("=" * 72)
    print("Phase 2: HRRR Daily-Max Fresh Forecast Analysis")
    print("=" * 72)
    
    # Load HRRR daily max data
    hrrr = load_hrrr_daily_max()
    
    # Stats on HRRR sig changes
    sig_changes = hrrr[hrrr["hrrr_daily_max_delta"].abs() > 0.5]
    print(f"\nHRRR significant changes (>0.5°F): {len(sig_changes):,} "
          f"({100*len(sig_changes)/len(hrrr):.1f}%)")
    
    # Per-city stats
    cities = hrrr["station"].unique()
    print(f"Testing {len(cities)} cities")
    
    all_city_results = {}
    all_events = []
    
    for station in sorted(cities):
        print(f"\n--- {station} ---")
        
        # Load 1-min merged data
        merged = load_merged_1min(station)
        if merged is None:
            print(f"  SKIPPED")
            continue
        
        print(f"  Merged data: {len(merged):,} rows, "
              f"{merged['event_date'].nunique()} event dates")
        
        # Align HRRR init times to bracket price changes
        events = align_hrrr_to_bracket_prices(hrrr, merged, station, max_lag_minutes=60)
        print(f"  Aligned events: {len(events)}")
        
        if len(events) < 20:
            print(f"  INSUFFICIENT EVENTS")
            continue
        
        all_events.append(events)
        
        # Direction test
        dir_test = run_direction_test(events)
        print(f"  Direction match: {dir_test.get('direction_match_rate', 'N/A')}, "
              f"p={dir_test.get('p_binom', 'N/A')}, "
              f"n={dir_test.get('n_valid', 0)}")
        
        # Event study by delta magnitude
        strata = run_event_study_by_delta_magnitude(events)
        if strata.get("strata"):
            print(f"  By magnitude:")
            for s in strata["strata"]:
                print(f"    {s['delta_mag_bin']}: n={s['n']}, "
                      f"match={s['direction_match_rate']:.3f}, "
                      f"mean_price_delta={s['mean_price_delta_30min']:+.6f}")
        
        # Regression
        reg = run_price_response_regression(events)
        print(f"  Regression: coef={reg.get('simple_coef', 'N/A')}, "
              f"R²={reg.get('simple_r2', 'N/A')}")
        
        all_city_results[station] = {
            "n_aligned_events": len(events),
            "direction_test": dir_test,
            "strata": strata,
            "regression": reg,
        }
    
    # Save combined events
    if all_events:
        combined = pd.concat(all_events, ignore_index=True)
        combined.to_csv(OUT_DIR / "phase2_hhrr_aligned_events.csv", index=False)
        print(f"\nSaved combined events: {OUT_DIR / 'phase2_hhrr_aligned_events.csv'}")
        print(f"  {len(combined)} total events across {combined['station'].nunique()} cities")
    
    # Aggregate conclusions
    print("\n" + "=" * 72)
    print("Aggregate Conclusions")
    print("=" * 72)
    
    match_cities = [
        (k, v["direction_test"]) for k, v in all_city_results.items()
        if v.get("direction_test", {}).get("match_significant") == "yes"
    ]
    print(f"\nDirection match test (>0.5):")
    print(f"  {len(match_cities)}/{len(all_city_results)} cities significant")
    
    # Pool all events for overall test
    if all_events:
        all_ev = pd.concat(all_events, ignore_index=True)
        all_valid = all_ev.dropna(subset=["midpoint_delta_30min"])
        if len(all_valid) > 50:
            overall_match = (np.sign(all_valid["hrrr_delta"]) == np.sign(all_valid["midpoint_delta_30min"])).mean()
            print(f"  Overall direction match rate: {overall_match:.4f}")
            
            r_overall, p_overall = sp_stats.pearsonr(all_valid["hrrr_delta"], all_valid["midpoint_delta_30min"])
            print(f"  Overall Pearson r={r_overall:.4f}, p={p_overall:.4f}")
            
            # Binomial test on pooled
            n_matches = int((np.sign(all_valid["hrrr_delta"]) == np.sign(all_valid["midpoint_delta_30min"])).sum())
            try:
                from scipy.stats import binomtest
                pool_p = binomtest(n_matches, len(all_valid), 0.5, alternative='greater').pvalue
            except ImportError:
                from scipy.stats import binom
                pool_p = binom.sf(n_matches - 1, len(all_valid), 0.5)
            print(f"  Pooled binomial: {n_matches}/{len(all_valid)} matches, p={pool_p:.4f}")
    
    # Summary JSON
    summary = {
        "cities_tested": list(all_city_results.keys()),
        "n_cities": len(all_city_results),
        "per_city": {k: {
            "n_events": v["n_aligned_events"],
            "direction_match_rate": v["direction_test"].get("direction_match_rate"),
            "p_binom": v["direction_test"].get("p_binom"),
            "match_significant": v["direction_test"].get("match_significant"),
            "pearson_r": v["direction_test"].get("pearson_r"),
            "pearson_p": v["direction_test"].get("pearson_p"),
            "regression_coef": v["regression"].get("simple_coef"),
            "regression_r2": v["regression"].get("simple_r2"),
        } for k, v in all_city_results.items()}
    }
    
    summary_path = OUT_DIR / "phase2_summary_results.json"
    with open(summary_path, "w") as f:
        json.dump(summary, f, indent=2, default=str)
    print(f"\nSaved summary: {summary_path}")
    
    print("\nDone.")
    return all_city_results


if __name__ == "__main__":
    main()
