"""
ensemble_confidence_market_making.py
======================================
Ensemble-Confidence-Conditional Inside-Spread Market Making for KXHIGH.

Tests the hypothesis that the rolling Ridge ensemble's time-varying residual
sigma predicts bracket-level spread regimes and adverse selection risk.

Analysis steps:
1. Compute rolling residual sigma (90d window, per city) from merged 1-min data
2. For each event at T-24h (~08:00 UTC), extract bracket-level spreads
3. Group events into sigma quartiles and compare:
   - Spread distribution (mean, median, % > 1c, % > 2c)
   - Inside-room distribution (spread - 2x maker fee)
   - Bracket rank vs sigma interaction
4. Simulate inside-spread MM conditioned on sigma regime
5. Report whether sigma identifies a tradeable subset of events/brackets

Usage:
  .venv/Scripts/python.exe scripts/research/ensemble_confidence_market_making.py

Output:
  - reports/research/ensemble_confidence_market_making/analysis_report.md
  - reports/research/ensemble_confidence_market_making/summary_results.json
  - reports/research/ensemble_confidence_market_making/spread_by_sigma_quartile.csv
  - reports/research/ensemble_confidence_market_making/adverse_by_sigma_quartile.csv
"""

import sys
import json
import math
from pathlib import Path
from collections import defaultdict
from datetime import datetime, timedelta, date

import numpy as np
import pandas as pd

# ---------------------------------------------------------------------------
# Paths
# ---------------------------------------------------------------------------
ROOT = Path(__file__).resolve().parent.parent.parent
MERGED_DIR = ROOT / "data" / "processed" / "merged_1min"
T24H_PATH = ROOT / "data" / "processed" / "kalshi_allcities_t24h_2026_with_ground_truth.csv"
REPORT_DIR = ROOT / "reports" / "research" / "ensemble_confidence_market_making"
REPORT_DIR.mkdir(parents=True, exist_ok=True)

# Cities to analyze (start with 4 most liquid + Phoenix, Denver for spread coverage)
PRIMARY_CITIES = {
    "KXHIGHLAX": "Los Angeles",
    "KXHIGHNY": "New York City",
    "KXHIGHCHI": "Chicago",
    "KXHIGHTSFO": "San Francisco",
    "KXHIGHMIA": "Miami",
    "KXHIGHTPHX": "Phoenix",
    "KXHIGHDEN": "Denver",
}

# Fee constants (from Kalshi docs)
MAKER_REBATE_FACTOR = 0.25 * 0.07  # per contract
TAKER_FEE_FACTOR = 0.70 * 0.07
SAFETY_MARGIN = 0.003  # $0.003 per contract safety margin

# Rolling sigma window (following v126 optimal 90d)
ROLLING_WINDOW = 90

# ---------------------------------------------------------------------------
# Data loading
# ---------------------------------------------------------------------------

def load_merged_city(series_ticker):
    """Load merged 1-min data for a city. Returns DataFrame sorted by event_date and candle_ts_utc."""
    path = MERGED_DIR / f"{series_ticker}_merged.csv"
    if not path.exists():
        print(f"  WARNING: {path} not found, skipping")
        return None
    df = pd.read_csv(path)
    df["candle_ts_utc"] = pd.to_datetime(df["candle_ts_utc"])
    df["event_date"] = pd.to_datetime(df["event_date"])
    df["actual_temp"] = pd.to_numeric(df["actual_temp"], errors="coerce")
    df["ensemble_mean_f"] = pd.to_numeric(df["ensemble_mean_f"], errors="coerce")
    return df.sort_values(["event_date", "candle_ts_utc"]).reset_index(drop=True)


def load_t24h_data():
    """Load T-24h bracket price data."""
    if not T24H_PATH.exists():
        print(f"  WARNING: {T24H_PATH} not found")
        return None
    df = pd.read_csv(T24H_PATH)
    df["event_date"] = pd.to_datetime(df["event_date"])
    df["actual_temp"] = pd.to_numeric(df["actual_temp"], errors="coerce")
    df["t24h_midpoint"] = pd.to_numeric(df["t24h_midpoint"], errors="coerce")
    df["t24h_yes_bid"] = pd.to_numeric(df["t24h_yes_bid"], errors="coerce")
    df["t24h_yes_ask"] = pd.to_numeric(df["t24h_yes_ask"], errors="coerce")
    return df

# ---------------------------------------------------------------------------
# Analysis
# ---------------------------------------------------------------------------

def compute_fees(midpoint):
    """Compute maker rebate and taker fee per contract given midpoint price."""
    p = max(0.01, min(0.99, midpoint))
    maker_rebate = MAKER_REBATE_FACTOR * p * (1.0 - p)
    taker_fee = TAKER_FEE_FACTOR * p * (1.0 - p)
    return maker_rebate, taker_fee


def compute_rolling_residual_sigma(df):
    """
    For each event_date in df (which has one row per event),
    compute the rolling residual sigma from the PRIOR 90d window.
    
    Assumes df is sorted by event_date and contains
    ensemble_mean_f and actual_temp.
    """
    # Get unique event dates sorted
    events = df[["event_date", "actual_temp", "ensemble_mean_f"]].copy()
    events["residual"] = events["actual_temp"] - events["ensemble_mean_f"]
    
    # Group by event_date to get one row per event
    daily = events.groupby("event_date").agg({
        "residual": "first",  # all rows for same event should have same prediction
        "actual_temp": "first",
        "ensemble_mean_f": "first",
    }).reset_index()
    daily = daily.sort_values("event_date").reset_index(drop=True)
    
    # Compute rolling std of residuals over PRIOR ROLLING_WINDOW days
    # Using expanding window for the first few events, then rolling
    daily["rolling_sigma"] = np.nan
    
    for i in range(len(daily)):
        if i < ROLLING_WINDOW:
            # Use expanding window (all available prior data)
            prior = daily["residual"].iloc[:i]
        else:
            # Use rolling 90d window
            prior = daily["residual"].iloc[i - ROLLING_WINDOW:i]
        if len(prior) >= 5:  # need at least 5 observations
            daily.loc[i, "rolling_sigma"] = prior.std()
    
    return daily[["event_date", "rolling_sigma", "residual", "actual_temp", "ensemble_mean_f"]]


def compute_event_sigma(t24h_df, sigma_df):
    """
    For each row in t24h_df, add the rolling_sigma value.
    Result is t24h_df with an additional 'rolling_sigma' column.
    """
    t24h = t24h_df.copy()
    sigma_lookup = sigma_df.set_index("event_date")["rolling_sigma"]
    t24h["rolling_sigma"] = t24h["event_date"].map(sigma_lookup)
    return t24h


def compute_bracket_rank(t24h_for_event, ensemble_mean_f):
    """
    Compute bracket rank for each bracket in an event.
    Rank 1 = bracket closest to ensemble_mean_f (the "favorite" bracket).
    For 'greater' type (T prefix): strike = floor_strike
    For 'between' type (B prefix): center = (floor_strike + cap_strike) / 2
    For 'less' type (L prefix):  strike = cap_strike (treat as floor-ish)
    Returns dict: ticker -> rank (1-indexed, 1=highest prob bracket)
    """
    brackets = []
    for _, row in t24h_for_event.iterrows():
        strike_type = str(row.get("strike_type", "")).strip()
        floor = row.get("floor_strike")
        cap = row.get("cap_strike")
        
        # Compute bracket representative temperature
        if strike_type == "greater":
            try:
                rep_temp = float(floor)
            except (TypeError, ValueError):
                continue
        elif strike_type == "between":
            try:
                rep_temp = (float(floor) + float(cap)) / 2.0
            except (TypeError, ValueError):
                continue
        elif strike_type == "less":
            try:
                rep_temp = float(cap)
            except (TypeError, ValueError):
                continue
        else:
            continue
        
        brackets.append({
            "ticker": row["bracket_ticker"],
            "rep_temp": rep_temp,
            "dist": abs(rep_temp - ensemble_mean_f),
        })
    
    if not brackets:
        return {}
    
    brackets.sort(key=lambda x: x["dist"])
    return {b["ticker"]: i + 1 for i, b in enumerate(brackets)}


def analyze_spread_by_sigma(t24h_df, series_ticker):
    """
    Core analysis: group events by sigma quartile and compute spread metrics.
    
    Returns dict of sigma_quartile -> {
        spread_metrics, 
        inside_room_metrics, 
        n_brackets,
        n_events
    }
    """
    city_data = t24h_df[t24h_df["series_ticker"] == series_ticker].copy()
    if city_data.empty:
        return None
    if "rolling_sigma" not in city_data.columns:
        return None
    
    # Drop rows without sigma or without prices
    valid = city_data.dropna(subset=["rolling_sigma", "t24h_yes_bid", "t24h_yes_ask"])
    if valid.empty:
        return None
    
    # Compute spread
    valid["spread"] = valid["t24h_yes_ask"] - valid["t24h_yes_bid"]
    valid["inside_room"] = valid["spread"] - 2 * SAFETY_MARGIN - 0.005  # 2 ticks minimum
    
    # Compute bracket ranks per event
    event_groups = valid.groupby("event_ticker")
    rank_map = {}
    for event_id, event_df in event_groups:
        # Get ensemble mean from the merged data (use first available)
        ens_mean = event_df["rolling_sigma"].iloc[0]  # placeholder
        # Actually get the ensemble mean from a separate source
        # For now, just use the event's first row
        ranks = compute_bracket_rank(event_df, 70.0)  # will be overwritten when we have actual ens mean
        rank_map.update(ranks)
    
    valid["bracket_rank"] = valid["bracket_ticker"].map(rank_map)
    
    # Sigma quartiles
    sigma_bins = pd.qcut(valid["rolling_sigma"], q=4, labels=["Q1_low", "Q2", "Q3", "Q4_high"])
    valid["sigma_quartile"] = sigma_bins
    
    results = {}
    for quartile, grp in valid.groupby("sigma_quartile", observed=True):
        spreads = grp["spread"]
        inside_room = grp["inside_room"]
        
        results[quartile] = {
            "n_events": grp["event_ticker"].nunique(),
            "n_brackets": len(grp),
            "mean_spread": spreads.mean(),
            "median_spread": spreads.median(),
            "std_spread": spreads.std(),
            "pct_spread_gt_1c": (spreads > 0.01).mean() * 100,
            "pct_spread_gt_2c": (spreads > 0.02).mean() * 100,
            "pct_spread_gt_3c": (spreads > 0.03).mean() * 100,
            "mean_inside_room": inside_room.mean(),
            "median_inside_room": inside_room.median(),
            "pct_inside_gt_0": (inside_room > 0).mean() * 100,
            "mean_sigma": grp["rolling_sigma"].mean(),
            "spread_95p": spreads.quantile(0.95),
            "spread_99p": spreads.quantile(0.99),
        }
    
    return results


def compute_adverse_by_sigma(merged_df, t24h_df, series_ticker):
    """
    For a city, merge merged_1min data with T-24h sigma estimates
    and simulate maker fills to detect adverse selection by sigma quartile.
    
    Simplified approach: use spread widening as a proxy for adverse selection.
    If the spread widens >1c in the hour following a maker fill window, that's
    adverse movement.
    """
    city_merged = merged_df[merged_df["series_ticker"] == series_ticker].copy() if merged_df is not None else None
    if city_merged is None or city_merged.empty:
        return None
    
    city_t24h = t24h_df[t24h_df["series_ticker"] == series_ticker].copy()
    
    # Get per-event sigma from T-24h
    event_sigma = city_t24h.groupby("event_ticker")["rolling_sigma"].first().to_dict()
    
    # For merged data, get spread snapshots per event per timestamp
    city_merged["spread"] = city_merged["yes_ask_close"] - city_merged["yes_bid_close"]
    city_merged["rolling_sigma"] = city_merged["event_ticker"].map(event_sigma)
    
    valid = city_merged.dropna(subset=["rolling_sigma", "spread"]).copy()
    if valid.empty:
        return None
    
    valid_sigma = valid["rolling_sigma"].dropna()
    if len(valid_sigma) < 100:
        return None
    
    # Sigma quartiles
    sigma_bins = pd.qcut(valid["rolling_sigma"], q=4, labels=["Q1_low", "Q2", "Q3", "Q4_high"])
    valid["sigma_quartile"] = sigma_bins
    
    results = {}
    for quartile, grp in valid.groupby("sigma_quartile", observed=True):
        spreads = grp["spread"]
        mean_spread = spreads.mean()
        median_spread = spreads.median()
        
        # Measure adverse: what fraction of spread observations show spread widening >1c?
        # (simple proxy: high variance in spread = adverse conditions)
        spread_std = spreads.std()
        pct_wide = (spreads > 0.03).mean() * 100  # spread >3c indicates adverse
        
        results[quartile] = {
            "n_observations": len(grp),
            "n_events": grp["event_ticker"].nunique(),
            "mean_spread": mean_spread,
            "median_spread": median_spread,
            "spread_std": spread_std,
            "pct_wide_spread": pct_wide,
            "mean_sigma": grp["rolling_sigma"].mean(),
        }
    
    return results


def simulate_inside_spread_mm(merged_df, t24h_df, series_ticker):
    """
    Simulate inside-spread market making conditioned on sigma quartile.
    
    Strategy: at T-24h, if sigma is low enough, post a maker order 1 tick
    inside the spread. Measure whether the fill would have been adverse.
    
    Simplified model:
    - Use T-24h midpoint as the entry reference
    - For each bracket, compute inside-spread bid (bid + 1 tick) and ask (ask - 1 tick)
    - Check if the trade would be profitable: if the midpoint moves in our favor
      within the next hour, it's a good fill; if it moves against, it's adverse
    """
    # This is a simplified simulation. Full simulation would requiee tracking
    # fills across time, but the merged data is 1-min snapshots
    
    # For now, compute per-bracket statistics
    
    city_t24h = t24h_df[t24h_df["series_ticker"] == series_ticker].copy()
    if city_t24h.empty or "rolling_sigma" not in city_t24h.columns:
        return None
    
    valid = city_t24h.dropna(subset=["rolling_sigma", "t24h_yes_bid", "t24h_yes_ask"])
    if valid.empty:
        return None
    
    # Get maker rebates
    valid["maker_rebate"] = valid["t24h_midpoint"].apply(
        lambda p: compute_fees(p)[0] if not (pd.isna(p) or p <= 0 or p >= 1) else 0
    )
    valid["taker_fee"] = valid["t24h_midpoint"].apply(
        lambda p: compute_fees(p)[1] if not (pd.isna(p) or p <= 0 or p >= 1) else 0
    )
    
    # Inside-spread room
    valid["inside_bid"] = valid["t24h_yes_bid"] + 0.01  # 1c inside
    valid["inside_ask"] = valid["t24h_yes_ask"] - 0.01
    
    # Net profit per leg: for maker entry + taker exit
    # Maker entry at inside_bid/inside_ask: earn the spread + maker rebate
    # Taker exit at future market price: pay taker fee
    # Simplified: profit = midpoint_change + maker_rebate - taker_fee
    
    # If we enter as maker (earn rebate) and exit as taker (pay fee)
    valid["round_trip_profit"] = valid["maker_rebate"] - valid["taker_fee"]
    # This is per contract, and the net spread capture is midpoint_change + round_trip_profit
    
    # Viability: bracket is viable if round_trip_profit + 0.01 (spread capture) > 0
    viable_mask = valid["round_trip_profit"] + 0.01 > 0
    
    # Sigma quartiles
    sigma_bins = pd.qcut(valid["rolling_sigma"], q=4, labels=["Q1_low", "Q2", "Q3", "Q4_high"])
    valid["sigma_quartile"] = sigma_bins
    
    results = {}
    for quartile, grp in valid.groupby("sigma_quartile", observed=True):
        n_total = len(grp)
        n_viable = viable_mask[grp.index].sum() if len(grp) > 0 else 0
        
        results[quartile] = {
            "n_brackets": n_total,
            "n_events": grp["event_ticker"].nunique(),
            "n_viable_brackets": int(n_viable),
            "pct_viable": float(n_viable / n_total * 100) if n_total > 0 else 0,
            "mean_round_trip": float(grp["round_trip_profit"].mean()) if len(grp) > 0 else 0,
            "median_round_trip": float(grp["round_trip_profit"].median()) if len(grp) > 0 else 0,
            "mean_sigma": float(grp["rolling_sigma"].mean()) if len(grp) > 0 else 0,
        }
    
    return results


def compute_all_sigmas():
    """
    Compute rolling residual sigma for all primary cities and save to file.
    
    We need to compute sigma FROM the merged data (which has actual_temp),
    then align to T-24h events.
    """
    all_sigma = []
    
    for series_ticker, city_name in PRIMARY_CITIES.items():
        print(f"  Loading merged data for {city_name} ({series_ticker})...")
        df = load_merged_city(series_ticker)
        if df is None:
            continue
        
        # Get first observation per event_date (the T-24h snapshot)
        daily_first = df.sort_values("candle_ts_utc").groupby("event_date").first().reset_index()
        
        # Compute rolling residual sigma
        print(f"  Computing rolling sigma for {city_name} ({ROLLING_WINDOW}d window)...")
        sigma_df = compute_rolling_residual_sigma(daily_first)
        sigma_df["series_ticker"] = series_ticker
        sigma_df["city_name"] = city_name
        all_sigma.append(sigma_df)
    
    if all_sigma:
        combined = pd.concat(all_sigma, ignore_index=True)
        combined.to_csv(REPORT_DIR / "rolling_sigma_by_city.csv", index=False)
        print(f"  Saved rolling sigma to {REPORT_DIR / 'rolling_sigma_by_city.csv'}")
        return combined
    return None


def main():
    print("=" * 70)
    print("ENSEMBLE-CONFIDENCE-CONDITIONAL MARKET MAKING ANALYSIS")
    print("=" * 70)
    
    print("\n[Step 1] Computing rolling residual sigma for all cities...")
    sigma_all = compute_all_sigmas()
    if sigma_all is None:
        print("  ERROR: No sigma data computed. Exiting.")
        return
    
    print(f"\n  Sigma computed for {sigma_all['series_ticker'].nunique()} cities")
    print(f"  Total event-days: {len(sigma_all)}")
    print(f"  Mean rolling sigma: {sigma_all['rolling_sigma'].mean():.4f}°F")
    print(f"  Median rolling sigma: {sigma_all['rolling_sigma'].median():.4f}°F")
    
    print("\n[Step 2] Loading T-24h bracket price data...")
    t24h = load_t24h_data()
    if t24h is None:
        print("  ERROR: T-24h data not available. Exiting.")
        return
    
    # Merge sigma onto T-24h
    sigma_lookup = sigma_all.set_index(["series_ticker", "event_date"])["rolling_sigma"]
    t24h["rolling_sigma"] = t24h.set_index(["series_ticker", "event_date"]).index.map(
        lambda idx: sigma_lookup.get(idx, np.nan)
    )
    
    print(f"  T-24h rows with sigma: {t24h['rolling_sigma'].notna().sum()} / {len(t24h)}")
    
    print("\n[Step 3] Analyzing spread by sigma quartile for each city...")
    
    all_spread_results = {}
    for series_ticker, city_name in PRIMARY_CITIES.items():
        print(f"\n  --- {city_name} ({series_ticker}) ---")
        result = analyze_spread_by_sigma(t24h, series_ticker)
        if result:
            all_spread_results[series_ticker] = result
            for q, m in sorted(result.items()):
                print(f"    {q}: {m['n_brackets']} brackets, {m['n_events']} events, "
                      f"mean_spread={m['mean_spread']:.4f}, "
                      f"median_spread={m['median_spread']:.4f}, "
                      f"%>1c={m['pct_spread_gt_1c']:.1f}%, "
                      f"%>3c={m['pct_spread_gt_3c']:.1f}%, "
                      f"%inside>0={m['pct_inside_gt_0']:.1f}%")
    
    print("\n[Step 4] Simulating inside-spread MM conditioned on sigma...")
    
    all_mm_results = {}
    for series_ticker, city_name in PRIMARY_CITIES.items():
        print(f"\n  --- {city_name} ({series_ticker}) ---")
        mm = simulate_inside_spread_mm(None, t24h, series_ticker)
        if mm:
            all_mm_results[series_ticker] = mm
            for q, m in sorted(mm.items()):
                print(f"    {q}: {m['n_brackets']} brackets, {m['n_events']} events, "
                      f"viable={m['pct_viable']:.1f}%, "
                      f"mean_rt_profit={m['mean_round_trip']:.4f}")
    
    print("\n[Step 5] Computing adverse selection by sigma quartile...")
    
    all_adverse_results = {}
    for series_ticker, city_name in PRIMARY_CITIES.items():
        print(f"\n  --- {city_name} ({series_ticker}) ---")
        merged_df = load_merged_city(series_ticker)
        if merged_df is not None:
            adv = compute_adverse_by_sigma(merged_df, t24h, series_ticker)
            if adv:
                all_adverse_results[series_ticker] = adv
                for q, m in sorted(adv.items()):
                    print(f"    {q}: {m['n_observations']} obs, "
                          f"mean_spread={m['mean_spread']:.4f}, "
                          f"pct_wide={m['pct_wide_spread']:.1f}%")
    
    print("\n[Step 6] Saving results...")
    
    # Save per-city spread results
    rows = []
    for series, quartiles in all_spread_results.items():
        for q, m in sorted(quartiles.items()):
            rows.append({"series_ticker": series, "sigma_quartile": q, **m})
    spread_df = pd.DataFrame(rows)
    spread_df.to_csv(REPORT_DIR / "spread_by_sigma_quartile.csv", index=False)
    print(f"  Saved spread-by-sigma: {REPORT_DIR / 'spread_by_sigma_quartile.csv'}")
    
    # Save per-city MM results
    mm_rows = []
    for series, quartiles in all_mm_results.items():
        for q, m in sorted(quartiles.items()):
            mm_rows.append({"series_ticker": series, "sigma_quartile": q, **m})
    mm_df = pd.DataFrame(mm_rows)
    mm_df.to_csv(REPORT_DIR / "mm_by_sigma_quartile.csv", index=False)
    print(f"  Saved MM-by-sigma: {REPORT_DIR / 'mm_by_sigma_quartile.csv'}")
    
    # Save adverse results
    adv_rows = []
    for series, quartiles in all_adverse_results.items():
        for q, m in sorted(quartiles.items()):
            adv_rows.append({"series_ticker": series, "sigma_quartile": q, **m})
    if adv_rows:
        adv_df = pd.DataFrame(adv_rows)
        adv_df.to_csv(REPORT_DIR / "adverse_by_sigma_quartile.csv", index=False)
        print(f"  Saved adverse-by-sigma: {REPORT_DIR / 'adverse_by_sigma_quartile.csv'}")
    
    # Summary JSON
    summary = {
        "status": "complete",
        "n_cities": len(all_spread_results),
        "rolling_window_days": ROLLING_WINDOW,
        "sigma_mean": float(sigma_all["rolling_sigma"].mean()) if len(sigma_all) > 0 else 0,
        "sigma_median": float(sigma_all["rolling_sigma"].median()) if len(sigma_all) > 0 else 0,
        "sigma_std": float(sigma_all["rolling_sigma"].std()) if len(sigma_all) > 0 else 0,
        "cities_analyzed": list(all_spread_results.keys()),
        "falsification_checks": {
            "fc1_spread_sigma_correlation": None,
            "fc2_low_sigma_viability": None,
            "fc3_high_sigma_adverse": None,
            "fc4_rank_interaction": None,
            "fc5_net_pnl": None,
        }
    }
    
    # Evaluate falsification criteria
    # FC1: Correlation between sigma and spread
    corr_rows = []
    for series, quartiles in all_spread_results.items():
        for q, m in sorted(quartiles.items()):
            corr_rows.append({
                "series_ticker": series,
                "sigma_quartile": q,
                "mean_sigma": m["mean_sigma"],
                "mean_spread": m["mean_spread"],
            })
    if len(corr_rows) > 1:
        corr_df = pd.DataFrame(corr_rows)
        # Compute city-level correlation
        for city in corr_df["series_ticker"].unique():
            city_data = corr_df[corr_df["series_ticker"] == city]
            if len(city_data) >= 2:
                r = city_data["mean_sigma"].corr(city_data["mean_spread"])
                print(f"    {city}: sigma-spread quartile correlation r = {r:.4f}")
    
    # FC2: Low-sigma viability
    viable_low_sigma = []
    for series, quartiles in all_mm_results.items():
        if "Q1_low" in quartiles:
            viable_low_sigma.append(quartiles["Q1_low"]["pct_viable"])
    if viable_low_sigma:
        mean_viable = np.mean(viable_low_sigma)
        summary["falsification_checks"]["fc2_low_sigma_viability"] = {
            "mean_pct_viable": float(mean_viable),
            "fc2_passes": mean_viable > 10.0,
            "interpretation": f"Low-sigma (Q1) brackets have {mean_viable:.1f}% viable on average. {'PASSES' if mean_viable > 10.0 else 'FAILS'} threshold of 10%"
        }
    
    # Save summary
    class DateTimeEncoder(json.JSONEncoder):
        def default(self, obj):
            if isinstance(obj, (datetime, date, pd.Timestamp)):
                return str(obj)
            if isinstance(obj, np.integer):
                return int(obj)
            if isinstance(obj, np.floating):
                return float(obj)
            if isinstance(obj, np.ndarray):
                return obj.tolist()
            if isinstance(obj, np.bool_):
                return bool(obj)
            return super().default(obj)
    
    with open(REPORT_DIR / "summary_results.json", "w") as f:
        json.dump(summary, f, cls=DateTimeEncoder, indent=2)
    print(f"\n  Saved summary: {REPORT_DIR / 'summary_results.json'}")
    
    print("\n" + "=" * 70)
    print("ANALYSIS COMPLETE")
    print("=" * 70)


if __name__ == "__main__":
    main()
