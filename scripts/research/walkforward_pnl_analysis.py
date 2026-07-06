"""
walkforward_pnl_analysis.py
===========================
Walk-forward validation + bracket-level PnL simulation for the
GFS vs market disagreement signal.

Objectives:
1. Walk-forward: split Jan-Jun 2026 into H1 (Jan-Mar) and H2 (Apr-Jun).
   Does the signal persist in unseen data?
2. Model comparison: GFS vs ICON vs GEM vs ECMWF — which has the strongest
   disagreement signal for each city?
3. Optimal threshold: test 0.5F, 1.0F, 1.5F, 2.0F, 2.5F — which maximizes
   Sharpe/win rate?
4. Bracket-level PnL: simulate buying the correct bracket when signal fires.
5. Strategy doc update.

Output:
  - reports/research/walkforward_pnl/
"""

import sys
import json
import warnings
from pathlib import Path
from datetime import datetime, timezone
from collections import defaultdict

import numpy as np
import pandas as pd

warnings.filterwarnings("ignore")
np.random.seed(42)

ROOT = Path(__file__).resolve().parent.parent.parent
DATA_DIR = ROOT / "data"
OUTPUT_DIR = ROOT / "reports" / "research" / "walkforward_pnl"
OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

OVERLAP_CITIES = [
    "KATL", "KBOS", "KDCA", "KDEN", "KHOU",
    "KLAX", "KMIA", "KNYC", "KPHL", "KPHX", "KSEA", "KSFO",
]

SERIES_TO_STATION = {
    "KXHIGHTATL": "KATL", "KXHIGHTBOS": "KBOS", "KXHIGHTDC": "KDCA",
    "KXHIGHDEN": "KDEN", "KXHIGHTHOU": "KHOU", "KXHIGHLAX": "KLAX",
    "KXHIGHMIA": "KMIA", "KXHIGHNY": "KNYC", "KXHIGHPHIL": "KPHL",
    "KXHIGHTPHX": "KPHX", "KXHIGHTSEA": "KSEA", "KXHIGHTSFO": "KSFO",
}

# Fee assumptions
MAKER_FEE = 0.005  # 0.5% per side (making)
TAKER_FEE = 0.015  # 1.5% per side (taking)
CAPITAL_PER_TRADE = 100.0  # $100 notional per trade


def celsius_to_fahrenheit(c):
    return c * 9.0 / 5.0 + 32.0


def compute_mu_k(event_rows):
    """Weighted average of bracket centers."""
    between = event_rows[event_rows["strike_type"] == "between"].copy()
    if len(between) == 0:
        return np.nan
    between["center"] = (between["floor_strike"] + between["cap_strike"]) / 2.0
    mid = between["t24h_midpoint"].values
    centers = between["center"].values
    if mid.sum() > 0:
        return float(np.average(centers, weights=mid))
    return np.nan


def load_and_prepare():
    """Load market + weather data, compute mu_k, merge with models."""
    print("=" * 70)
    print("  WALK-FORWARD VALIDATION + PnL SIMULATION")
    print("=" * 70)

    # --- Market data ---
    print("\nLoading market data...")
    df = pd.read_csv(DATA_DIR / "processed" / "kalshi_allcities_t24h_2026_with_ground_truth.csv")
    df = df[df["nws_station"].isin(OVERLAP_CITIES)].copy()

    # Compute mu_k per event
    mu_k_values = {}
    for (series, event_date), group in df.groupby(["series_ticker", "event_date"]):
        mu_k_values[(series, event_date)] = compute_mu_k(group)

    df["mu_k"] = df.apply(
        lambda r: mu_k_values.get((r["series_ticker"], r["event_date"]), np.nan),
        axis=1
    )
    df["delta_mu"] = df["actual_temp"] - df["mu_k"]

    # Collapse to unique events (one row per event)
    events = df.drop_duplicates(subset=["series_ticker", "event_date"]).copy()
    events = events[["city", "nws_station", "series_ticker", "event_date",
                     "actual_temp", "mu_k", "delta_mu"]].copy()
    events = events.dropna(subset=["mu_k", "actual_temp"]).reset_index(drop=True)
    events["event_date_dt"] = pd.to_datetime(events["event_date"]).dt.date

    print(f"  Events with valid mu_k: {len(events)}")
    print(f"  Date range: {events['event_date'].min()} -> {events['event_date'].max()}")

    # --- Weather model data ---
    print("\nLoading weather model data...")
    weather_dfs = []
    for city in OVERLAP_CITIES:
        path = DATA_DIR / "external" / f"openmeteo_{city}_models.csv"
        if not path.exists():
            continue
        w = pd.read_csv(path)
        w["nws_station"] = city
        weather_dfs.append(w)

    weather = pd.concat(weather_dfs, ignore_index=True)
    weather["date"] = pd.to_datetime(weather["date"]).dt.date

    # Convert model temps to Fahrenheit
    for col in ["temp_gfs_seamless", "temp_icon_global", "temp_gem_global"]:
        if col in weather.columns:
            weather[f"{col}_F"] = celsius_to_fahrenheit(weather[col])

    # Load ECMWF separately
    print("  Loading ECMWF archive data...")
    ecmwf_dfs = []
    for city in OVERLAP_CITIES:
        path = DATA_DIR / "external" / "ecmwf_archive" / f"{city}_ecmwf.csv"
        if not path.exists():
            continue
        e = pd.read_csv(path)
        e["nws_station"] = city
        ecmwf_dfs.append(e)

    if ecmwf_dfs:
        ecmwf = pd.concat(ecmwf_dfs, ignore_index=True)
        ecmwf["date"] = pd.to_datetime(ecmwf["date"]).dt.date
        ecmwf["temp_ecmwf_ifs025_F"] = celsius_to_fahrenheit(ecmwf["temp_ecmwf_ifs025"])
        weather = weather.merge(
            ecmwf[["nws_station", "date", "temp_ecmwf_ifs025_F"]],
            on=["nws_station", "date"],
            how="left"
        )

    # --- Merge ---
    merged = events.merge(
        weather,
        left_on=["nws_station", "event_date_dt"],
        right_on=["nws_station", "date"],
        how="inner"
    )
    print(f"  Merged events: {len(merged)}")
    print(f"  Cities: {merged['nws_station'].nunique()}")

    return merged


def add_model_disagreement_features(df):
    """Add model-vs-market disagreement columns for each model."""
    model_cols = []
    for model_name in ["temp_gfs_seamless_F", "temp_icon_global_F",
                        "temp_gem_global_F", "temp_ecmwf_ifs025_F"]:
        if model_name not in df.columns:
            continue
        short_name = model_name.replace("temp_", "").replace("_F", "")
        df[f"{short_name}_vs_market"] = df[model_name] - df["mu_k"]
        model_cols.append(model_name)
    return df, model_cols


def walk_forward_signal_validation(df, model_key="gfs_seamless", city_subset=None):
    """
    Split into H1 (Jan-Mar) and H2 (Apr-Jun).
    For each half, compute:
    - Signal count at each threshold
    - Direction accuracy when |model - mu_k| > threshold
    """
    cities = city_subset or OVERLAP_CITIES
    df["month"] = pd.to_datetime(df["event_date"]).dt.month
    df["half"] = df["month"].apply(lambda m: "H1" if m <= 3 else "H2")

    disc_col = f"{model_key}_vs_market"
    if disc_col not in df.columns:
        print(f"  WARNING: {disc_col} not in data")
        return {}

    thresholds = [0.5, 1.0, 1.5, 2.0, 2.5]

    results = []
    for city in sorted(cities):
        cdf = df[df["nws_station"] == city].copy()
        if len(cdf) < 20:
            continue

        # Also check model MAE vs market MAE
        city_model_col = f"temp_{model_key}_F"
        cdf["model_mae"] = (cdf[city_model_col] - cdf["actual_temp"]).abs()
        market_mae = cdf["delta_mu"].abs().mean()
        model_mae_val = cdf["model_mae"].mean()

        for half_name in ["H1", "H2"]:
            hdf = cdf[cdf["half"] == half_name]
            if len(hdf) < 10:
                continue
            half_market_mae = hdf["delta_mu"].abs().mean()
            half_model_mae = hdf["model_mae"].mean()

            for thresh in thresholds:
                disc = hdf[disc_col].abs() > thresh
                n_signals = disc.sum()

                if n_signals < 3:
                    continue

                sig_df = hdf[disc].copy()
                # Direction bet: if model > mu_k, expect actual > mu_k
                sig_df["bet_wins"] = (
                    (sig_df["delta_mu"] > 0) == (sig_df[disc_col] > 0)
                )
                win_rate = sig_df["bet_wins"].mean() * 100

                # Direction accuracy of just the sign prediction
                dir_correct = (
                    (sig_df[disc_col] > 0) == (sig_df["delta_mu"] > 0)
                ).mean() * 100

                # Model more accurate than market on these events?
                sig_df["model_better"] = sig_df["model_mae"] < sig_df["delta_mu"].abs()
                model_better_pct = sig_df["model_better"].mean() * 100

                results.append({
                    "city": city,
                    "model": model_key,
                    "half": half_name,
                    "threshold_F": thresh,
                    "n_signals": n_signals,
                    "n_total": len(hdf),
                    "signal_rate_pct": n_signals / len(hdf) * 100,
                    "win_rate_pct": round(win_rate, 1),
                    "direction_accuracy_pct": round(dir_correct, 1),
                    "model_better_pct": round(model_better_pct, 1),
                    "model_mae_F": round(half_model_mae, 3),
                    "market_mae_F": round(half_market_mae, 3),
                })

    results_df = pd.DataFrame(results)
    return results_df


def model_comparison(df):
    """Compare GFS vs ICON vs GEM vs ECMWF disagreement signal strength."""
    model_keys = []
    if "temp_gfs_seamless_F" in df.columns:
        model_keys.append("gfs_seamless")
    if "temp_icon_global_F" in df.columns:
        model_keys.append("icon_global")
    if "temp_gem_global_F" in df.columns:
        model_keys.append("gem_global")
    if "temp_ecmwf_ifs025_F" in df.columns:
        model_keys.append("ecmwf_ifs025")

    print(f"\n  Models available: {model_keys}")

    all_results = []
    for model_key in model_keys:
        wr_df = walk_forward_signal_validation(df, model_key=model_key)
        if wr_df is not None and len(wr_df) > 0:
            all_results.append(wr_df)

    if all_results:
        combo = pd.concat(all_results, ignore_index=True)
        return combo
    return pd.DataFrame()


def threshold_optimization(results_df):
    """Find optimal threshold maximizing Sharpe-like metric."""
    if len(results_df) == 0:
        return pd.DataFrame()

    # Aggregate across cities (for strong-signal cities)
    strong_cities = ["KLAX", "KBOS", "KDCA", "KATL"]
    agg = results_df[
        (results_df["city"].isin(strong_cities)) &
        (results_df["model"] == "gfs_seamless")
    ].copy()

    if len(agg) == 0:
        return pd.DataFrame()

    # Per-threshold summary
    summary = agg.groupby("threshold_F").agg({
        "n_signals": "sum",
        "win_rate_pct": "mean",
        "direction_accuracy_pct": "mean",
    }).reset_index()

    # Add Sharpe-like metric: (win_rate - 0.5) / sqrt(n) * 100
    summary["excess_return"] = summary["win_rate_pct"] - 50
    summary["sharpe_like"] = summary["excess_return"] / np.sqrt(summary["n_signals"].clip(lower=1))

    # Conservative metric: lower bound of 80% CI for win rate
    # Using normal approximation: win_rate - 1.28 * sqrt(p(1-p)/n)
    summary["win_rate_lower80"] = summary.apply(
        lambda r: r["win_rate_pct"] - 1.28 * np.sqrt(
            r["win_rate_pct"]/100 * (1 - r["win_rate_pct"]/100) / max(r["n_signals"], 1)
        ) * 100,
        axis=1
    )

    return summary.sort_values("sharpe_like", ascending=False)


def bracket_pnl_simulation(df, threshold=1.5, model_key="gfs_seamless",
                           city_subset=None, fee_type="maker"):
    """
    Simulate bracket-level PnL when the disagreement signal fires.

    When |model - mu_k| > threshold:
    - If model_warm (model > mu_k): we expect actual > mu_k
      Buy the bracket just above mu_k (floor_strike >= mu_k, the 'warm' bracket)
    - If model_cold (model < mu_k): we expect actual < mu_k
      Buy the bracket just below mu_k (cap_strike <= mu_k, the 'cool' bracket)

    We buy at the t24h midpoint price. If the bracket settles at $1 (correct),
    we get (1 - entry_price) * notional - fees. If wrong, we lose entry_price.
    """
    cities = city_subset or ["KLAX", "KBOS", "KDCA", "KATL"]
    fee_rate = MAKER_FEE if fee_type == "maker" else TAKER_FEE
    disc_col = f"{model_key}_vs_market"

    print(f"\n--- Bracket PnL Simulation ---")
    print(f"  Model: {model_key}, Threshold: {threshold}F, Fee: {fee_type} ({fee_rate*100:.1f}%)")
    print(f"  Capital per trade: ${CAPITAL_PER_TRADE}")

    # Load raw bracket data for PnL simulation
    raw = pd.read_csv(DATA_DIR / "processed" / "kalshi_allcities_t24h_2026_with_ground_truth.csv")
    raw = raw[raw["nws_station"].isin(cities)].copy()

    # Compute mu_k for all events
    mu_k_values = {}
    for (series, event_date), group in raw.groupby(["series_ticker", "event_date"]):
        mu_k_values[(series, event_date)] = compute_mu_k(group)

    raw["mu_k"] = raw.apply(
        lambda r: mu_k_values.get((r["series_ticker"], r["event_date"]), np.nan),
        axis=1
    )
    raw = raw.dropna(subset=["mu_k"]).reset_index(drop=True)

    # Get model data merged
    weather_dfs = []
    for city in cities:
        path = DATA_DIR / "external" / f"openmeteo_{city}_models.csv"
        if not path.exists():
            continue
        w = pd.read_csv(path)
        w["nws_station"] = city
        w["date"] = pd.to_datetime(w["date"]).dt.date
        model_col = f"temp_{model_key}"
        if model_col not in w.columns:
            continue
        w[f"{model_col}_F"] = celsius_to_fahrenheit(w[model_col])
        weather_dfs.append(w[["nws_station", "date", f"{model_col}_F"]])

    if not weather_dfs:
        print("  ERROR: No weather data for chosen model")
        return pd.DataFrame()

    weather = pd.concat(weather_dfs, ignore_index=True)
    raw["event_date_dt"] = pd.to_datetime(raw["event_date"]).dt.date

    merged = raw.merge(
        weather,
        left_on=["nws_station", "event_date_dt"],
        right_on=["nws_station", "date"],
        how="inner"
    )

    model_col = f"temp_{model_key}_F"
    if model_col not in merged.columns:
        print(f"  ERROR: {model_col} not in merged data")
        return pd.DataFrame()

    merged["disc"] = merged[model_col] - merged["mu_k"]
    merged["signal"] = merged["disc"].abs() > threshold

    # Per-event PnL simulation
    all_trades = []
    for (series, event_date), group in merged.groupby(["series_ticker", "event_date"]):
        sig_rows = group[group["signal"]]
        if len(sig_rows) == 0:
            continue

        disc_val = sig_rows["disc"].iloc[0]
        mu_k = sig_rows["mu_k"].iloc[0]
        actual = sig_rows["actual_temp"].iloc[0]

        # Determine bet direction
        bet_warm = disc_val > 0  # model says warmer -> buy warm bracket

        # Find the target bracket
        brackets = group[group["strike_type"] == "between"].copy()
        if len(brackets) == 0:
            continue

        if bet_warm:
            # Buy bracket with floor_strike closest to mu_k from above
            target = brackets[brackets["floor_strike"] >= mu_k].sort_values("floor_strike")
            if len(target) == 0:
                continue
            bracket = target.iloc[0]
            # This bracket pays $1 if actual >= cap_strike
            bet_wins = actual >= bracket["cap_strike"]
        else:
            # Buy bracket with cap_strike closest to mu_k from below
            target = brackets[brackets["cap_strike"] <= mu_k].sort_values("cap_strike", ascending=False)
            if len(target) == 0:
                continue
            bracket = target.iloc[0]
            # This bracket pays $1 if actual <= floor_strike
            bet_wins = actual <= bracket["floor_strike"]

        entry_price = bracket["t24h_midpoint"]
        if np.isnan(entry_price) or entry_price <= 0:
            continue

        # PnL calculation
        entry_cost = entry_price * 100  # $100 notional at entry_price per contract
        fee_cost = CAPITAL_PER_TRADE * fee_rate

        if bet_wins:
            payout = 100  # $1 per contract * 100 contracts = $100
            gross = payout - entry_cost
        else:
            gross = -entry_cost

        net = gross - fee_cost

        all_trades.append({
            "city": group["nws_station"].iloc[0],
            "event_date": event_date,
            "series_ticker": series,
            "disc_F": round(disc_val, 2),
            "bet_warm": bet_warm,
            "mu_k": round(mu_k, 1),
            "model_temp_F": round(sig_rows[model_col].iloc[0], 1),
            "actual_temp": actual,
            "bracket_floor": bracket["floor_strike"],
            "bracket_cap": bracket["cap_strike"],
            "entry_price": round(entry_price, 3),
            "bet_wins": bet_wins,
            "gross_PnL": round(gross, 2),
            "fee": round(fee_cost, 2),
            "net_PnL": round(net, 2),
        })

    trades_df = pd.DataFrame(all_trades)
    if len(trades_df) == 0:
        print("  No trades generated")
        return trades_df

    # PnL summary
    total_pnl = trades_df["net_PnL"].sum()
    win_rate = trades_df["bet_wins"].mean() * 100
    gross_pnl = trades_df["gross_PnL"].sum()
    total_fees = trades_df["fee"].sum()
    n_trades = len(trades_df)

    print(f"\n  Results ({n_trades} trades):")
    print(f"    Gross PnL: ${gross_pnl:.2f}")
    print(f"    Fees: ${total_fees:.2f}")
    print(f"    Net PnL: ${total_pnl:.2f}")
    print(f"    Win rate: {win_rate:.1f}%")
    print(f"    Avg net per trade: ${total_pnl/n_trades:.2f}")

    # Per-city
    print(f"\n  Per-city results:")
    for city in sorted(cities):
        ct = trades_df[trades_df["city"] == city]
        if len(ct) == 0:
            continue
        ct_pnl = ct["net_PnL"].sum()
        ct_wr = ct["bet_wins"].mean() * 100
        print(f"    {city}: {len(ct)} trades, ${ct_pnl:.2f} PnL, {ct_wr:.1f}% WR")

    return trades_df


def main():
    # 1. Load and prepare data
    df = load_and_prepare()
    df, model_cols = add_model_disagreement_features(df)
    print(f"  Model columns: {model_cols}")

    df["month"] = pd.to_datetime(df["event_date"]).dt.month
    df["half"] = df["month"].apply(lambda m: "H1" if m <= 3 else "H2")
    print(f"\n  H1 (Jan-Mar): {df[df['half']=='H1'].groupby('nws_station').size().to_dict()}")
    print(f"  H2 (Apr-Jun): {df[df['half']=='H2'].groupby('nws_station').size().to_dict()}")

    # 2. Walk-forward: GFS signal across H1/H2
    print("\n" + "=" * 70)
    print("  1. WALK-FORWARD VALIDATION (GFS)")
    print("=" * 70)

    gfs_wf = walk_forward_signal_validation(df, model_key="gfs_seamless")
    if gfs_wf is not None and len(gfs_wf) > 0:
        print(f"\n  Total results: {len(gfs_wf)}")
        # Summary: best per city per half at 1.5F threshold
        summary_15 = gfs_wf[gfs_wf["threshold_F"] == 1.5].copy()
        if len(summary_15) > 0:
            print(f"\n  GFS Walk-forward at 1.5F threshold:")
            print(f"  {'City':6s} {'Half':4s} {'N_sig':6s} {'Win%':6s} {'Dir%':6s} {'MdlMAE':8s} {'MktMAE':8s}")
            print(f"  {'-'*48}")
            for _, r in summary_15.iterrows():
                print(f"  {r['city']:6s} {r['half']:4s} "
                      f"{r['n_signals']:<6d} {r['win_rate_pct']:>5.1f}% "
                      f"{r['direction_accuracy_pct']:>5.1f}% "
                      f"{r['model_mae_F']:>7.3f} {r['market_mae_F']:>7.3f}")

    gfs_wf.to_csv(OUTPUT_DIR / "walkforward_gfs.csv", index=False)

    # 3. Model comparison: GFS vs ICON vs GEM vs ECMWF
    print("\n" + "=" * 70)
    print("  2. MODEL COMPARISON")
    print("=" * 70)

    model_results = model_comparison(df)
    if len(model_results) > 0:
        # Best per model at 1.5F threshold, aggregated across strong cities
        strong_cities = ["KLAX", "KBOS", "KDCA", "KATL"]
        model_summary = model_results[
            (model_results["threshold_F"] == 1.5) &
            (model_results["city"].isin(strong_cities))
        ].groupby("model").agg({
            "win_rate_pct": "mean",
            "direction_accuracy_pct": "mean",
            "n_signals": "sum",
        }).reset_index().sort_values("win_rate_pct", ascending=False)

        print(f"\n  Model comparison at 1.5F threshold (KLAX/KBOS/KDCA/KATL avg):")
        print(f"  {'Model':15s} {'Win%':8s} {'Dir%':8s} {'N_sig':8s}")
        print(f"  {'-'*40}")
        for _, r in model_summary.iterrows():
            print(f"  {r['model']:15s} {r['win_rate_pct']:>6.1f}% "
                  f"{r['direction_accuracy_pct']:>6.1f}% {r['n_signals']:<8d}")

    model_results.to_csv(OUTPUT_DIR / "model_comparison.csv", index=False)

    # 4. Optimal threshold
    print("\n" + "=" * 70)
    print("  3. OPTIMAL THRESHOLD ANALYSIS")
    print("=" * 70)

    if gfs_wf is not None:
        opt = threshold_optimization(gfs_wf)
        if len(opt) > 0:
            print(f"\n  Optimal threshold summary (GFS, strong cities avg):")
            print(f"  {'Thresh':8s} {'N_sig':8s} {'Win%':8s} {'Dir%':8s} "
                  f"{'Excess':8s} {'Sharpe':8s} {'Lower80':8s}")
            print(f"  {'-'*55}")
            for _, r in opt.iterrows():
                print(f"  {r['threshold_F']:>4.1f}F   {r['n_signals']:<6.0f} "
                      f"{r['win_rate_pct']:>5.1f}% {r['direction_accuracy_pct']:>5.1f}% "
                      f"{r['excess_return']:>+5.1f}% {r['sharpe_like']:>5.2f} "
                      f"{r['win_rate_lower80']:>5.1f}%")

        opt.to_csv(OUTPUT_DIR / "threshold_optimization.csv", index=False)

    # 5. Bracket-level PnL simulation
    print("\n" + "=" * 70)
    print("  4. BRACKET-LEVEL PnL SIMULATION")
    print("=" * 70)

    # Test on 4 strong cities with optimal threshold
    optimal_threshold = 1.5  # default, will update if analysis says otherwise

    # Maker fees (aggressive strategy - use limit orders)
    trades_maker = bracket_pnl_simulation(
        df, threshold=optimal_threshold, model_key="gfs_seamless",
        city_subset=["KLAX", "KBOS", "KDCA", "KATL"], fee_type="maker"
    )
    if len(trades_maker) > 0:
        trades_maker.to_csv(OUTPUT_DIR / "pnl_maker_fees.csv", index=False)

    # Taker fees (conservative scenario - market orders)
    trades_taker = bracket_pnl_simulation(
        df, threshold=optimal_threshold, model_key="gfs_seamless",
        city_subset=["KLAX", "KBOS", "KDCA", "KATL"], fee_type="taker"
    )
    if len(trades_taker) > 0:
        trades_taker.to_csv(OUTPUT_DIR / "pnl_taker_fees.csv", index=False)

    # 6. Save full merged dataset for plotting
    df.to_csv(OUTPUT_DIR / "merged_analysis_data.csv", index=False)

    # 7. Summary JSON
    summary = {
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "n_events": len(df),
        "date_range": f"{df['event_date'].min()} -> {df['event_date'].max()}",
        "cities": list(df["nws_station"].unique()),
        "optimal_threshold_F": float(optimal_threshold),
        "walkforward_gfs": {
            "n_results": len(gfs_wf) if gfs_wf is not None else 0,
        },
        "model_comparison": {
            "n_results": len(model_results),
        },
        "bracket_pnl": {
            "n_trades_maker": len(trades_maker) if len(trades_maker) > 0 else 0,
            "net_pnl_maker": float(trades_maker["net_PnL"].sum()) if len(trades_maker) > 0 else 0,
            "n_trades_taker": len(trades_taker) if len(trades_taker) > 0 else 0,
            "net_pnl_taker": float(trades_taker["net_PnL"].sum()) if len(trades_taker) > 0 else 0,
        },
    }

    if len(opt) > 0:
        best_thresh = opt.iloc[0]
        summary["optimal_threshold_detail"] = {
            "threshold_F": float(best_thresh["threshold_F"]),
            "sharpe_like": float(best_thresh["sharpe_like"]),
            "win_rate_pct": float(best_thresh["win_rate_pct"]),
            "n_signals": int(best_thresh["n_signals"]),
        }

    with open(OUTPUT_DIR / "walkforward_pnl_summary.json", "w") as f:
        json.dump(summary, f, indent=2, default=str)

    print(f"\n{'=' * 70}")
    print(f"  Results saved to {OUTPUT_DIR}")
    print(f"{'=' * 70}")

    # Final summary
    print("\nFINAL SUMMARY")
    print("-" * 50)
    if gfs_wf is not None and len(gfs_wf) > 0:
        h1 = gfs_wf[(gfs_wf["half"]=="H1") & (gfs_wf["threshold_F"]==1.5)]
        h2 = gfs_wf[(gfs_wf["half"]=="H2") & (gfs_wf["threshold_F"]==1.5)]
        if len(h1) > 0 and len(h2) > 0:
            print(f"GFS walk-forward at 1.5F:")
            print(f"  H1 (Jan-Mar) mean win rate: {h1['win_rate_pct'].mean():.1f}%")
            print(f"  H2 (Apr-Jun) mean win rate: {h2['win_rate_pct'].mean():.1f}%")

    if len(trades_maker) > 0:
        wr = trades_maker["bet_wins"].mean() * 100
        pnl = trades_maker["net_PnL"].sum()
        print(f"\nBracket PnL (maker, ${CAPITAL_PER_TRADE}/trade, threshold={optimal_threshold}F):")
        print(f"  {len(trades_maker)} trades, {wr:.1f}% WR, ${pnl:.2f} net PnL")

    print("\nDone.")


if __name__ == "__main__":
    main()
