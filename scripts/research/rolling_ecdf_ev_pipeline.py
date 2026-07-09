"""
rolling_ecdf_ev_pipeline.py
===========================
v126 research cycle: Rolling Residual Distribution (Rolling ECDF) for EV Pipeline Bracket Selection

Compares static ECDF (all-history residuals) vs rolling window ECDFs (30/60/90/120/180d)
for bracket-level EV estimation across all 13 core KXHIGH cities.

Hypothesis:
  Building the ECDF from a 120-day rolling window of recent ensemble residuals
  (matching the rolling Ridge retraining window) changes bracket selection for
  at least 10% of tradeable events vs static ECDF, and produces higher maker PnL.

Output:
  - reports/research/rolling_ecdf_ev_pipeline/analysis_report.md
  - reports/research/rolling_ecdf_ev_pipeline/per_window_results.csv
  - reports/research/rolling_ecdf_ev_pipeline/per_city_results.csv
  - reports/research/rolling_ecdf_ev_pipeline/ranking_changes.csv
  - reports/research/rolling_ecdf_ev_pipeline/summary_results.json

Usage:
  .venv/Scripts/python.exe scripts/research/rolling_ecdf_ev_pipeline.py
"""

import json
import sys
import warnings
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd
from scipy import stats as sp_stats

warnings.filterwarnings("ignore")

ROOT = Path(__file__).resolve().parent.parent.parent
OUT_DIR = ROOT / "reports" / "research" / "rolling_ecdf_ev_pipeline"
OUT_DIR.mkdir(parents=True, exist_ok=True)

# =============================================================================
# Configuration
# =============================================================================

CORE_CITIES = [
    "KLAX", "KMIA", "KATL", "KBOS", "KDCA", "KNYC",
    "KPHX", "KDEN", "KPHL", "KORD", "KSEA", "KSFO", "KHOU",
]

# Window sizes to test (in days)
WINDOW_SIZES = [30, 60, 90, 120, 180]

# EV parameters
KALSHI_FEE_RATE = 0.005  # 0.5% per contract
MIN_EV_TO_TRADE = 0.08   # |EV| must exceed this
KELLY_FRACTION = 0.25    # 25% Kelly

# City name mapping from market data
MARKET_CITY_TO_STATION = {
    "Los Angeles": "KLAX", "Miami": "KMIA", "Atlanta": "KATL",
    "Boston": "KBOS", "Washington DC": "KDCA", "New York": "KNYC",
    "Phoenix": "KPHX", "Denver": "KDEN", "Philadelphia": "KPHL",
    "Chicago": "KORD", "Seattle": "KSEA", "San Francisco": "KSFO",
    "Houston": "KHOU",
}

SIGMA_PATH = ROOT / "strategies" / "weather_modeling" / "section_c_sigma_estimates.json"
ECMWF_DIR = ROOT / "data" / "external" / "ecmwf_archive"
ACIS_DIR = ROOT / "data" / "external"
HRRR_PATH = ROOT / "reports" / "research" / "hrrr_ensemble_integration" / "hrrr_data_raw.csv"
MARKET_PATH = ROOT / "data" / "processed" / "kalshi_allcities_t24h_2026_with_ground_truth.csv"


# =============================================================================
# Data Loading
# =============================================================================

def load_sigma_estimates():
    if not SIGMA_PATH.exists():
        print(f"ERROR: {SIGMA_PATH} not found.")
        return {}
    with open(SIGMA_PATH) as f:
        return json.load(f)


def load_all_data():
    """Load and merge ECMWF archive + ACIS + HRRR for all 13 core cities."""
    print("=" * 72)
    print("  ROLLING ECDF EV PIPELINE — DATA LOADING")
    print(f"  {datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M UTC')}")
    print("=" * 72)

    # Load HRRR data
    print("\nLoading HRRR data...")
    hrrr = pd.read_csv(HRRR_PATH)
    hrrr["date"] = hrrr["date"].astype(str)
    print(f"  HRRR: {len(hrrr)} rows, {hrrr['station'].nunique()} stations")

    all_preds = []

    for station in CORE_CITIES:
        # Load ECMWF archive
        ecmwf_path = ECMWF_DIR / f"{station}_ecmwf.csv"
        if not ecmwf_path.exists():
            print(f"  WARNING: {ecmwf_path} not found for {station}")
            continue

        df = pd.read_csv(ecmwf_path)
        df["date"] = df["date"].astype(str)
        df["station"] = station

        # Convert models from Celsius to Fahrenheit
        for col in ["temp_gfs_seamless", "temp_icon_global", "temp_gem_global"]:
            if col in df.columns:
                df[f"{col}_f"] = df[col] * 9/5 + 32

        # Combined ECMWF (IFS025 preferred, fallback to IFS04)
        df["temp_ecmwf_f"] = (
            df["temp_ecmwf_ifs025"].fillna(df["temp_ecmwf_ifs04"]) * 9/5 + 32
        )

        # Merge HRRR
        city_hrrr = hrrr[hrrr["station"] == station][["date", "temp_f"]].copy()
        city_hrrr.columns = ["date", "hrrr_f"]
        df = df.merge(city_hrrr, on="date", how="left")

        # Load ACIS ground truth
        acis_path = ACIS_DIR / f"acis_{station}_daily.csv"
        if acis_path.exists():
            acis = pd.read_csv(acis_path)
            acis["date"] = acis["date"].astype(str)
            acis = acis[["date", "maxt"]].rename(columns={"maxt": "actual_f"})
            df = df.merge(acis, on="date", how="left")
        else:
            print(f"  WARNING: ACIS not found for {station}")

        all_preds.append(df)
        print(f"  {station}: {len(df)} dates ({df['date'].min()} to {df['date'].max()})")

    pred_df = pd.concat(all_preds, ignore_index=True)
    print(f"\n  Total prediction rows: {len(pred_df)}")

    # Load market data
    print("\nLoading market data...")
    market = pd.read_csv(MARKET_PATH)
    market["event_date"] = market["event_date"].astype(str)
    market["station"] = market["city"].map(MARKET_CITY_TO_STATION)
    market = market.dropna(subset=["station"])
    print(f"  Market rows: {len(market)}, cities: {market['station'].nunique()}")

    return pred_df, market


# =============================================================================
# Rolling Ridge Prediction
# =============================================================================

def compute_rolling_ridge(pred_df, window=120):
    """Compute 120d rolling Ridge (equal-weight) predictions.
    
    Since the rolling 5-model (GFS+ICON+GEM+ECMWF+HRRR) Ridge has been validated
    to beat equal-weight across ALL cities, and we need per-date residuals for ECDF
    construction, we use a simplified Ridge regression per city per window.
    
    For efficiency with 13 cities × 909 days, we use sklearn Ridge with
    120d expanding window, producing one-step-ahead predictions.
    """
    from sklearn.linear_model import Ridge

    print(f"\nComputing rolling Ridge predictions (window={window}d)...")
    
    model_features = ["temp_gfs_seamless_f", "temp_icon_global_f", 
                       "temp_gem_global_f", "temp_ecmwf_f", "hrrr_f"]
    
    results = []
    
    for station in CORE_CITIES:
        city_df = pred_df[pred_df["station"] == station].copy()
        city_df = city_df.sort_values("date").reset_index(drop=True)
        
        # Filter to rows with all features AND target
        feature_available = city_df[model_features].notna().all(axis=1)
        target_available = city_df["actual_f"].notna()
        valid = feature_available & target_available
        
        if valid.sum() < window + 10:
            print(f"  {station}: insufficient data ({valid.sum()} valid rows), skipping")
            continue
        
        city_valid = city_df[valid].copy()
        X = city_valid[model_features].values
        y = city_valid["actual_f"].values
        dates = city_valid["date"].values
        
        n = len(city_valid)
        ridge = Ridge(alpha=1.0)
        
        station_results = []
        
        for i in range(window, n):
            # Train on [i-window, i-1], predict for i
            X_train = X[i-window:i]
            y_train = y[i-window:i]
            
            ridge.fit(X_train, y_train)
            pred = float(ridge.predict(X[i:i+1])[0])
            
            station_results.append({
                "station": station,
                "date": dates[i],
                "pred_f": pred,
                "actual_f": y[i],
                "residual_f": pred - y[i],
            })
        
        results.extend(station_results)
        print(f"  {station}: {len(station_results)} predictions")
    
    result_df = pd.DataFrame(results)
    return result_df


# =============================================================================
# ECDF Construction
# =============================================================================

def build_static_ecdf(pred_df):
    """Build static ECDF from ALL residuals, binned by predicted temp in 5F increments."""
    print("\nBuilding static ECDF...")
    ecdf_dict = {}
    
    for station in CORE_CITIES:
        city_df = pred_df[pred_df["station"] == station].copy()
        if len(city_df) < 10:
            continue
        
        city_df["pred_bin"] = city_df["pred_f"].apply(
            lambda x: f"{int(np.floor(x/5)*5)}-{int(np.floor(x/5)*5+5)}"
        )
        
        ecdf_dict[station] = {}
        for bin_label, bin_df in city_df.groupby("pred_bin"):
            residuals = bin_df["residual_f"].values
            n = len(residuals)
            if n < 10:
                continue
            ecdf_dict[station][bin_label] = {
                "values": np.sort(residuals).tolist(),
                "n": n,
                "mean": float(np.mean(residuals)),
                "std": float(np.std(residuals)),
            }
        
        print(f"  {station}: {len(ecdf_dict[station])} temp bins")
    
    return ecdf_dict


def build_rolling_ecdf(pred_df, window, date_cutoff):
    """Build rolling ECDF from last `window` days of residuals, up to date_cutoff.
    
    Returns ECDF dict for events on or after date_cutoff, using only residuals
    from (date_cutoff - window, date_cutoff].
    """
    cutoff = pd.Timestamp(date_cutoff)
    window_start = cutoff - pd.Timedelta(days=window)
    
    # Filter residuals to window
    window_df = pred_df[
        (pred_df["date"] >= window_start) & (pred_df["date"] < cutoff)
    ].copy()
    
    if len(window_df) < 20:
        return {}  # too few samples
    
    ecdf_dict = {}
    for station in CORE_CITIES:
        city_df = window_df[window_df["station"] == station]
        if len(city_df) < 10:
            continue
        
        city_df["pred_bin"] = city_df["pred_f"].apply(
            lambda x: f"{int(np.floor(x/5)*5)}-{int(np.floor(x/5)*5+5)}"
        )
        
        ecdf_dict[station] = {}
        for bin_label, bin_df in city_df.groupby("pred_bin"):
            residuals = bin_df["residual_f"].values
            n = len(residuals)
            if n < 10:
                continue
            ecdf_dict[station][bin_label] = {
                "values": np.sort(residuals).tolist(),
                "n": n,
                "mean": float(np.mean(residuals)),
                "std": float(np.std(residuals)),
            }
    
    return ecdf_dict


def ecdf_prob(ecdf_data, lower, upper, pred_f):
    """Compute P(lower ≤ actual ≤ upper) using ECDF."""
    values = np.array(ecdf_data["values"])
    n = ecdf_data["n"]
    
    # Residual = pred - actual, so actual = pred - residual
    # P(lower ≤ actual ≤ upper) = P(pred - upper ≤ residual ≤ pred - lower)
    res_upper = pred_f - lower
    res_lower = pred_f - upper
    
    count = np.sum((values >= res_lower) & (values <= res_upper))
    return count / n


def get_sigma_for_month(station, month, sigma_estimates):
    est = sigma_estimates.get(station)
    if not est:
        return None
    monthly = est.get("monthly_sigma", {})
    if monthly and str(month) in monthly:
        return monthly[str(month)]["sigma_f"]
    return est.get("sigma_all_f")


# =============================================================================
# EV Pipeline
# =============================================================================

def compute_bracket_p_hit_ecdf(market_row, ridge_pred_f, ecdf_dict, station, temp_bin):
    """Compute P(hit) using ECDF lookup."""
    stype = market_row.get("strike_type", "")
    s = str(stype).strip()
    if s == "between":
        floor = market_row.get("floor_strike")
        cap = market_row.get("cap_strike")
        if pd.isna(floor) or pd.isna(cap):
            return None
        
        # Get ECDF for this station and temp bin
        bin_label = f"{temp_bin}-{temp_bin+5}"
        city_ecdf = ecdf_dict.get(station, {})
        bin_ecdf = city_ecdf.get(bin_label)
        
        if bin_ecdf is None:
            # Fallback to nearest bin
            fallback_bins = sorted(city_ecdf.keys(), key=lambda x: abs(int(x.split("-")[0]) - temp_bin))
            for fb in fallback_bins:
                bin_ecdf = city_ecdf.get(fb)
                if bin_ecdf is not None:
                    break
        
        if bin_ecdf is None:
            return None
        
        return ecdf_prob(bin_ecdf, floor, cap, ridge_pred_f)
    return None


def run_ev_for_ecdf(pred_df, market_df, ecdf_dict, ecdf_name, sigma_estimates):
    """Run EV pipeline for a specific ECDF configuration.
    
    Returns list of (station, date, floor, cap, bracket_ticker, p_hit, ev, 
                     tradable, selected_bracket) for each event.
    """
    # Merge predictions with market data
    pred_df["date"] = pd.to_datetime(pred_df["date"])
    market_df["event_date"] = pd.to_datetime(market_df["event_date"])
    market_df["midpoint"] = market_df["t24h_midpoint"]
    
    merged = market_df.merge(
        pred_df[["station", "date", "pred_f", "residual_f"]],
        left_on=["station", "event_date"],
        right_on=["station", "date"],
        how="inner",
    )
    
    results = []
    
    for (station, date), group in merged.groupby(["station", "date"]):
        group = group.sort_values("midpoint")
        if len(group) == 0:
            continue
        
        row = group.iloc[0]
        ridge_pred = row.get("pred_f")
        if pd.isna(ridge_pred):
            continue
        
        temp_bin = int(np.floor(ridge_pred / 5) * 5)
        
        bracket_evs = []
        for _, bracket in group.iterrows():
            p_hit = compute_bracket_p_hit_ecdf(
                bracket, ridge_pred, ecdf_dict, station, temp_bin
            )
            if p_hit is None or p_hit <= 0.001 or p_hit >= 0.999:
                continue
            
            ev_raw = p_hit - bracket["midpoint"]
            net_ev = ev_raw - bracket["midpoint"] * KALSHI_FEE_RATE
            
            bracket_evs.append({
                "station": station,
                "date": date,
                "floor": bracket["floor_strike"],
                "cap": bracket["cap_strike"],
                "bracket_ticker": bracket.get("bracket_ticker", ""),
                "midpoint": bracket["midpoint"],
                "p_hit": p_hit,
                "ev": net_ev,
                "tradable": abs(net_ev) > MIN_EV_TO_TRADE,
            })
        
        if not bracket_evs:
            continue
        
        # Select best bracket (highest EV)
        best = max(bracket_evs, key=lambda x: x["ev"])
        results.append(best)
    
    return results


def compute_maker_pnl(ev_results, market_df):
    """Compute maker PnL from EV results.
    
    Maker PnL: For each bracket, if we trade (buy YES at midpoint),
    the PnL is actual_result - midpoint for the selected bracket.
    actual_result = 1.0 if actual_temp is within bracket, 0 otherwise.
    """
    market_df["event_date"] = pd.to_datetime(market_df["event_date"])
    
    total_pnl = 0.0
    total_trades = 0
    wins = 0
    total_fees = 0.0
    
    for r in ev_results:
        if not r.get("tradable"):
            continue
        
        # Find the actual result for this bracket
        matching = market_df[
            (market_df["station"] == r["station"]) &
            (market_df["event_date"] == r["date"]) &
            (market_df["floor_strike"] == r["floor"]) &
            (market_df["cap_strike"] == r["cap"])
        ]
        
        if len(matching) == 0:
            continue
        
        actual = matching.iloc[0].get("actual_temp")
        actual_result_row = matching.iloc[0].get("result", "")
        
        midpoint = r["midpoint"]
        p_hit = r["p_hit"]
        fee = midpoint * KALSHI_FEE_RATE
        
        # Maker fill at midpoint
        # If we buy YES at midpoint, we win if result == "yes"
        won = str(actual_result_row).strip().lower() == "yes"
        pnl = (1.0 - midpoint - fee) if won else (-midpoint - fee)
        
        total_pnl += pnl
        total_trades += 1
        total_fees += fee
        if won:
            wins += 1
    
    return {
        "pnl": total_pnl,
        "trades": total_trades,
        "wins": wins,
        "win_rate": wins / total_trades if total_trades > 0 else 0,
        "fees": total_fees,
    }


# =============================================================================
# Main Analysis
# =============================================================================

def main():
    print("=" * 72)
    print("  ROLLING ECDF EV PIPELINE ANALYSIS")
    print(f"  {datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M UTC')}")
    print("=" * 72)
    
    # Step 1: Load data
    pred_df, market_df = load_all_data()
    sigma_estimates = load_sigma_estimates()
    
    # Step 2: Compute rolling Ridge predictions
    ridge_results = compute_rolling_ridge(pred_df, window=120)
    print(f"\nTotal rolling Ridge predictions: {len(ridge_results)}")
    
    # Step 3: Build static ECDF
    static_ecdf = build_static_ecdf(ridge_results)
    
    # Step 4: Run EV pipeline with static ECDF (baseline)
    print("\n" + "=" * 72)
    print("  RUNNING EV: STATIC ECDF (BASELINE)")
    print("=" * 72)
    static_ev = run_ev_for_ecdf(
        ridge_results, market_df, static_ecdf, "static", sigma_estimates
    )
    tradable_static = [r for r in static_ev if r.get("tradable")]
    static_pnl = compute_maker_pnl(static_ev, market_df)
    print(f"  Tradable events: {len(tradable_static)}")
    print(f"  Maker PnL: ${static_pnl['pnl']:.2f} ({static_pnl['trades']} trades, {static_pnl['win_rate']:.1%} WR)")
    
    # Step 5: For each window size, build rolling ECDF and run EV
    window_results = {}
    
    for window in WINDOW_SIZES:
        print(f"\n" + "=" * 72)
        print(f"  RUNNING EV: ROLLING ECDF ({window}d WINDOW)")
        print("=" * 72)
        
        # Build rolling ECDF for each event date
        # For efficiency, process dates in order and cache ECDFs
        all_dates = sorted(ridge_results["date"].unique())
        
        rolling_ev = []
        processed = 0
        
        for i, date in enumerate(all_dates):
            if i < window:
                continue  # Not enough history for rolling window
            
            # Build rolling ECDF from last `window` days
            rolling_ecdf = build_rolling_ecdf(ridge_results, window, date)
            if not rolling_ecdf:
                continue
            
            # Get events on this date only
            date_preds = ridge_results[ridge_results["date"] == date]
            date_market = market_df[market_df["event_date"] == pd.Timestamp(date)]
            
            if len(date_market) == 0:
                continue
            
            # Run EV for this date
            merged = date_market.merge(
                date_preds[["station", "pred_f", "residual_f"]],
                on="station", how="inner",
            )
            
            for (station, ), group in merged.groupby(["station"]):
                group = group.sort_values("midpoint")
                if len(group) == 0:
                    continue
                
                row = group.iloc[0]
                ridge_pred = row.get("pred_f")
                if pd.isna(ridge_pred):
                    continue
                
                temp_bin = int(np.floor(ridge_pred / 5) * 5)
                
                best_bracket = None
                best_ev = -999
                
                for _, bracket in group.iterrows():
                    p_hit = compute_bracket_p_hit_ecdf(
                        bracket, ridge_pred, rolling_ecdf, station, temp_bin
                    )
                    if p_hit is None or p_hit <= 0.001 or p_hit >= 0.999:
                        continue
                    
                    ev_raw = p_hit - bracket["midpoint"]
                    net_ev = ev_raw - bracket["midpoint"] * KALSHI_FEE_RATE
                    
                    if net_ev > best_ev:
                        best_ev = net_ev
                        best_bracket = {
                            "station": station,
                            "date": date,
                            "floor": bracket["floor_strike"],
                            "cap": bracket["cap_strike"],
                            "bracket_ticker": bracket.get("bracket_ticker", ""),
                            "midpoint": bracket["midpoint"],
                            "p_hit": p_hit,
                            "ev": net_ev,
                            "tradable": abs(net_ev) > MIN_EV_TO_TRADE,
                        }
                
                if best_bracket:
                    rolling_ev.append(best_bracket)
            
            processed += 1
            if processed % 50 == 0:
                print(f"  Processed {processed} dates...")
        
        tradable_rolling = [r for r in rolling_ev if r.get("tradable")]
        rolling_pnl = compute_maker_pnl(rolling_ev, market_df)
        print(f"  Tradable events: {len(tradable_rolling)}")
        print(f"  Maker PnL: ${rolling_pnl['pnl']:.2f} ({rolling_pnl['trades']} trades, {rolling_pnl['win_rate']:.1%} WR)")
        
        # Compare bracket selection
        # Build lookup from (station, date) → floor for both methods
        static_lookup = {}
        for r in tradable_static:
            key = (r["station"], str(r["date"]))
            static_lookup[key] = r
        
        rolling_lookup = {}
        for r in tradable_rolling:
            key = (r["station"], str(r["date"]))
            rolling_lookup[key] = r
        
        common_events = set(static_lookup.keys()) & set(rolling_lookup.keys())
        changes = 0
        for key in common_events:
            if static_lookup[key]["floor"] != rolling_lookup[key]["floor"]:
                changes += 1
        
        change_pct = changes / len(common_events) * 100 if common_events else 0
        print(f"  Common events: {len(common_events)}")
        print(f"  Bracket changes: {changes} ({change_pct:.1f}%)")
        
        window_results[window] = {
            "window_days": window,
            "total_events": len(rolling_ev),
            "tradable_events": len(tradable_rolling),
            "common_events": len(common_events),
            "bracket_changes": changes,
            "bracket_change_pct": round(change_pct, 1),
            "maker_pnl": round(rolling_pnl["pnl"], 2),
            "trades": rolling_pnl["trades"],
            "win_rate": round(rolling_pnl["win_rate"], 4),
            "total_fees": round(rolling_pnl["fees"], 2),
        }
    
    # Step 6: Compile results
    print("\n" + "=" * 72)
    print("  RESULTS SUMMARY")
    print("=" * 72)
    print(f"\n{'Window':>8} | {'Events':>7} | {'Tradable':>9} | {'Changes':>8} | {'Change%':>8} | {'PnL':>8} | {'Trades':>7} | {'WR':>6}")
    print("-" * 72)
    
    result_summary = {
        "static": {
            "method": "static_ecdf",
            "total_events": len(static_ev),
            "tradable_events": len(tradable_static),
            "maker_pnl": round(static_pnl["pnl"], 2),
            "trades": static_pnl["trades"],
            "win_rate": round(static_pnl["win_rate"], 4),
            "total_fees": round(static_pnl["fees"], 2),
        }
    }
    
    print(f"{'Static':>8} | {len(static_ev):>7} | {len(tradable_static):>9} | {'-':>8} | {'-':>8} | ${static_pnl['pnl']:>5.2f} | {static_pnl['trades']:>5} | {static_pnl['win_rate']:.1%}")
    
    for window in WINDOW_SIZES:
        wr = window_results[window]
        pnl = wr["maker_pnl"]
        trades = wr["trades"]
        wr_pct = wr["win_rate"]
        result_summary[f"rolling_{window}d"] = wr
        
        print(f"{f'{window}d':>8} | {wr['total_events']:>7} | {wr['tradable_events']:>9} | {wr['bracket_changes']:>8} | {wr['bracket_change_pct']:>7.1f}% | ${pnl:>5.2f} | {trades:>5} | {wr_pct:.1%}")
    
    # Save results
    with open(OUT_DIR / "summary_results.json", "w") as f:
        json.dump(result_summary, f, indent=2, default=str)
    
    print(f"\nResults saved to {OUT_DIR}")
    
    return result_summary


if __name__ == "__main__":
    main()
