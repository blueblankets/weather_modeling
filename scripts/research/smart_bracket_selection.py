"""
smart_bracket_selection.py
===========================
Smart bracket selection for the GFS vs market disagreement signal.

Problem:
  Current bracket selection (nearest bracket above/below mu_k) works for
  KLAX/KBOS/KDCA but KATL only achieves 43% PnL win rate despite 82%
  direction accuracy. The issue is KATL's non-uniform bracket spacing.

Approach:
  1. Pool-implied probability-weighted bracket selection:
     - Use all bracket midpoint prices to reconstruct the market's full
       probability distribution over temperature
     - Select the bracket with the highest expected value given the
       directional signal (model says warmer -> buy warm-side bracket
       with best risk/reward)
  2. Compare three strategies:
     A. Naive nearest bracket (baseline)
     B. Pool-implied probability-weighted
     C. Max expected value given signal direction

Reference:
  - walkforward_pnl_analysis.py: bracket_pnl_simulation() for baseline
  - data/processed/kalshi_allcities_t24h_2026_with_ground_truth.csv

Output:
  - reports/research/smart_bracket_selection/
"""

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
OUTPUT_DIR = ROOT / "reports" / "research" / "smart_bracket_selection"
OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

# Focus cities
STRONG_CITIES = ["KLAX", "KBOS", "KDCA", "KATL"]

# Fee assumptions
MAKER_FEE = 0.005
CAPITAL_PER_TRADE = 100.0


def celsius_to_fahrenheit(c):
    return c * 9.0 / 5.0 + 32.0


def compute_mu_k_weighted(event_rows):
    """Weighted average of bracket centers (current method)."""
    between = event_rows[event_rows["strike_type"] == "between"].copy()
    if len(between) == 0:
        return np.nan
    between["center"] = (between["floor_strike"] + between["cap_strike"]) / 2.0
    mid = between["t24h_midpoint"].values
    centers = between["center"].values
    if mid.sum() > 0:
        return float(np.average(centers, weights=mid))
    return np.nan


def estimate_pool_probabilities(event_rows):
    """
    Reconstruct the full probability distribution from bracket prices.

    Each 'between' bracket with midpoint price 'p' implies the market
    assigns probability ~p to the event settling in that bracket.
    Returns a DataFrame of bracket_i, floor_i, cap_i, prob_i.
    """
    between = event_rows[event_rows["strike_type"] == "between"].copy()
    if len(between) == 0:
        return None

    between["center"] = (between["floor_strike"] + between["cap_strike"]) / 2.0
    between["width"] = between["cap_strike"] - between["floor_strike"]
    between = between[between["t24h_midpoint"] > 0].copy()

    if len(between) == 0:
        return None

    # Normalize midpoint prices to probabilities
    total_price = between["t24h_midpoint"].sum()
    if total_price <= 0:
        return None

    between["prob"] = between["t24h_midpoint"] / total_price
    between = between.sort_values("floor_strike").reset_index(drop=True)
    return between[["floor_strike", "cap_strike", "center", "width",
                     "t24h_midpoint", "prob"]]


def select_bracket_naive(event_rows, mu_k, bet_warm):
    """Strategy A: nearest bracket above/below mu_k (baseline)."""
    brackets = event_rows[event_rows["strike_type"] == "between"].copy()
    if len(brackets) == 0:
        return None

    if bet_warm:
        target = brackets[brackets["floor_strike"] >= mu_k].sort_values("floor_strike")
        if len(target) == 0:
            return None
        return target.iloc[0]
    else:
        target = brackets[brackets["cap_strike"] <= mu_k].sort_values("cap_strike", ascending=False)
        if len(target) == 0:
            return None
        return target.iloc[0]


def select_bracket_prob_weighted(event_rows, mu_k, bet_warm):
    """
    Strategy B: pool-implied probability-weighted bracket selection.

    Instead of just taking the nearest bracket, consider ALL brackets
    on the warm/cool side and pick the one with the best risk/reward
    given the pool-implied probabilities.
    """
    prob_df = estimate_pool_probabilities(event_rows)
    if prob_df is None or len(prob_df) < 2:
        return select_bracket_naive(event_rows, mu_k, bet_warm)

    if bet_warm:
        # Warm side: brackets with floor_strike >= mu_k
        candidates = prob_df[prob_df["floor_strike"] >= mu_k].copy()
    else:
        # Cool side: brackets with cap_strike <= mu_k
        candidates = prob_df[prob_df["cap_strike"] <= mu_k].copy()

    if len(candidates) == 0:
        return select_bracket_naive(event_rows, mu_k, bet_warm)

    # Compute expected value for each candidate:
    # - If we buy at t24h_midpoint and the bracket wins (settles $1),
    #   our net = (1 - entry_price) * capital - fees
    # - If it loses, net = -entry_price * capital - fees
    # - Expected net = P(win) * (1-entry_price)*capital + P(lose) * (-entry_price*capital) - fees
    # - We use the pool-implied prob as P(win)

    for _, bracket in candidates.iterrows():
        entry_price = bracket["t24h_midpoint"]
        win_prob = bracket["prob"]

        ev = win_prob * (1.0 - entry_price) * CAPITAL_PER_TRADE + \
             (1.0 - win_prob) * (-entry_price * CAPITAL_PER_TRADE) - \
             CAPITAL_PER_TRADE * MAKER_FEE

        candidates.loc[_, "ev"] = ev

    # Pick the bracket with highest expected value
    best = candidates.loc[candidates["ev"].idxmax()]
    return best


def select_bracket_max_ev_given_signal(event_rows, mu_k, actual_temp, bet_warm):
    """
    Strategy C: Max EV given signal direction using KNOWN outcome.

    This is an oracle strategy — it uses the actual temperature to compute
    what the optimal bracket choice would have been. It shows the upper
    bound of bracket selection improvement.

    We consider ALL brackets on the signal-consistent side and pick
    the one with the best ex-post PnL.
    """
    brackets = event_rows[event_rows["strike_type"] == "between"].copy()
    if len(brackets) == 0:
        return None

    if bet_warm:
        candidates = brackets[brackets["floor_strike"] >= mu_k].copy()
    else:
        candidates = brackets[brackets["cap_strike"] <= mu_k].copy()

    if len(candidates) == 0:
        return None

    best_ev = -float("inf")
    best_bracket = None

    for _, bracket in candidates.iterrows():
        entry_price = bracket["t24h_midpoint"]
        if np.isnan(entry_price) or entry_price <= 0:
            continue

        if bet_warm:
            bet_wins = actual_temp >= bracket["cap_strike"]
        else:
            bet_wins = actual_temp <= bracket["floor_strike"]

        if bet_wins:
            gross = 100 - entry_price * 100
        else:
            gross = -entry_price * 100

        net = gross - CAPITAL_PER_TRADE * MAKER_FEE

        if net > best_ev:
            best_ev = net
            best_bracket = bracket

    return best_bracket


def simulate_trade(bracket_entry, mu_k, actual_temp, bet_warm, strategy_name):
    """Simulate a single trade given a selected bracket."""
    entry_price = bracket_entry["t24h_midpoint"]
    if np.isnan(entry_price) or entry_price <= 0:
        return None

    if bet_warm:
        bet_wins = actual_temp >= bracket_entry["cap_strike"]
    else:
        bet_wins = actual_temp <= bracket_entry["floor_strike"]

    entry_cost = entry_price * 100
    fee_cost = CAPITAL_PER_TRADE * MAKER_FEE

    if bet_wins:
        gross = 100 - entry_cost
    else:
        gross = -entry_cost

    net = gross - fee_cost

    return {
        "strategy": strategy_name,
        "floor_strike": bracket_entry.get("floor_strike", bracket_entry.get("floor_strike", None)),
        "cap_strike": bracket_entry.get("cap_strike", bracket_entry.get("cap_strike", None)),
        "entry_price": round(entry_price, 3),
        "bet_wins": bet_wins,
        "net_pnl": round(net, 2),
        "mu_k": round(mu_k, 1),
        "actual_temp": actual_temp,
    }


def main():
    print("=" * 70)
    print("  SMART BRACKET SELECTION ANALYSIS")
    print("=" * 70)

    # Load data
    print("\nLoading market data...")
    df = pd.read_csv(DATA_DIR / "processed" / "kalshi_allcities_t24h_2026_with_ground_truth.csv")
    df = df[df["nws_station"].isin(STRONG_CITIES)].copy()

    # Compute mu_k (weighted average, current method)
    print("Computing mu_k...")
    mu_k_values = {}
    for (series, event_date), group in df.groupby(["series_ticker", "event_date"]):
        mu_k_values[(series, event_date)] = compute_mu_k_weighted(group)

    df["mu_k"] = df.apply(
        lambda r: mu_k_values.get((r["series_ticker"], r["event_date"]), np.nan),
        axis=1
    )

    # Load GFS model data
    print("Loading GFS model data...")
    weather_dfs = []
    for city in STRONG_CITIES:
        path = DATA_DIR / "external" / f"openmeteo_{city}_models.csv"
        if not path.exists():
            continue
        w = pd.read_csv(path)
        w["nws_station"] = city
        w["date"] = pd.to_datetime(w["date"]).dt.date
        if "temp_gfs_seamless" in w.columns:
            w["temp_gfs_seamless_F"] = celsius_to_fahrenheit(w["temp_gfs_seamless"])
            weather_dfs.append(w[["nws_station", "date", "temp_gfs_seamless_F"]])
        elif "temp_gfs_seamless_f" in w.columns:
            weather_dfs.append(w[["nws_station", "date", "temp_gfs_seamless_f"]])

    if not weather_dfs:
        # Try lowercase columns
        weather_dfs = []
        for city in STRONG_CITIES:
            path = DATA_DIR / "external" / f"openmeteo_{city}_models.csv"
            if not path.exists():
                continue
            w = pd.read_csv(path)
            w["nws_station"] = city
            w["date"] = pd.to_datetime(w["date"]).dt.date
            print(f"  {city} columns: {list(w.columns)}")
            weather_dfs.append(w)

    weather = pd.concat(weather_dfs, ignore_index=True)
    df["event_date_dt"] = pd.to_datetime(df["event_date"]).dt.date

    merged = df.merge(
        weather,
        left_on=["nws_station", "event_date_dt"],
        right_on=["nws_station", "date"],
        how="inner"
    )

    # Find GFS column
    gfs_col = None
    for col in merged.columns:
        if "gfs" in col.lower():
            gfs_col = col
            break

    if gfs_col is None:
        print("ERROR: No GFS column found")
        return

    print(f"  Using GFS column: {gfs_col}")
    merged["disc"] = merged[gfs_col] - merged["mu_k"]
    merged["bet_warm"] = merged["disc"] > 0

    # Filter to events with |disc| > 1.5F (signal threshold)
    threshold = 1.5
    merged["signal"] = merged["disc"].abs() > threshold
    signal_events = merged[merged["signal"]].copy()
    print(f"  Signal events: {len(signal_events)}")
    print(f"  Per city: {signal_events.groupby('nws_station')['event_date'].nunique().to_dict()}")

    # ================================================================
    # Compare bracket selection strategies
    # ================================================================
    print("\n" + "=" * 70)
    print("  BRACKET SELECTION STRATEGY COMPARISON")
    print("=" * 70)

    strategies_results = defaultdict(list)

    for (series_ticker, event_date), group in merged.groupby(["series_ticker", "event_date"]):
        sig_rows = group[group["signal"]]
        if len(sig_rows) == 0:
            continue

        disc_val = sig_rows["disc"].iloc[0]
        mu_k = sig_rows["mu_k"].iloc[0]
        actual_temp = sig_rows["actual_temp"].iloc[0]
        bet_warm = disc_val > 0
        city = group["nws_station"].iloc[0]

        # Get all rows for this event (including non-signal rows for bracket context)
        event_all = merged[
            (merged["series_ticker"] == series_ticker) &
            (merged["event_date"] == event_date)
        ]

        # Strategy A: Naive nearest bracket
        bracket_a = select_bracket_naive(event_all, mu_k, bet_warm)
        if bracket_a is not None:
            trade_a = simulate_trade(bracket_a, mu_k, actual_temp, bet_warm, "A_naive")
            if trade_a is not None:
                trade_a["city"] = city
                trade_a["event_date"] = str(event_date)
                trade_a["disc_F"] = round(disc_val, 2)
                strategies_results["A_naive"].append(trade_a)

        # Strategy B: Pool-probability-weighted
        bracket_b = select_bracket_prob_weighted(event_all, mu_k, bet_warm)
        if bracket_b is not None:
            trade_b = simulate_trade(bracket_b, mu_k, actual_temp, bet_warm, "B_prob_weighted")
            if trade_b is not None:
                trade_b["city"] = city
                trade_b["event_date"] = str(event_date)
                trade_b["disc_F"] = round(disc_val, 2)
                strategies_results["B_prob_weighted"].append(trade_b)

        # Strategy C: Oracle (max EV given signal)
        bracket_c = select_bracket_max_ev_given_signal(event_all, mu_k, actual_temp, bet_warm)
        if bracket_c is not None:
            trade_c = simulate_trade(bracket_c, mu_k, actual_temp, bet_warm, "C_oracle")
            if trade_c is not None:
                trade_c["city"] = city
                trade_c["event_date"] = str(event_date)
                trade_c["disc_F"] = round(disc_val, 2)
                strategies_results["C_oracle"].append(trade_c)

    # Report per strategy
    all_summaries = []
    for strategy_name, trades in sorted(strategies_results.items()):
        trades_df = pd.DataFrame(trades)
        if len(trades_df) == 0:
            continue

        total_pnl = trades_df["net_pnl"].sum()
        win_rate = trades_df["bet_wins"].mean() * 100
        n_trades = len(trades_df)
        avg_pnl = trades_df["net_pnl"].mean()

        print(f"\n  {strategy_name:25s}: {n_trades:4d} trades, "
              f"${total_pnl:>8.2f} PnL, {win_rate:>5.1f}% WR, "
              f"${avg_pnl:>+6.2f}/trade")

        # Per city
        for city in STRONG_CITIES:
            ct = trades_df[trades_df["city"] == city]
            if len(ct) == 0:
                continue
            cpnl = ct["net_pnl"].sum()
            cwr = ct["bet_wins"].mean() * 100
            print(f"    {city:6s}: {len(ct):3d} trades, ${cpnl:>8.2f} PnL, {cwr:>5.1f}% WR")

        all_summaries.append({
            "strategy": strategy_name,
            "n_trades": n_trades,
            "total_pnl": round(total_pnl, 2),
            "win_rate_pct": round(win_rate, 1),
            "avg_pnl_per_trade": round(avg_pnl, 2),
        })

        # Save per-strategy trades
        trades_df.to_csv(OUTPUT_DIR / f"trades_{strategy_name}.csv", index=False)

    # ================================================================
    # Detailed KATL analysis
    # ================================================================
    print("\n" + "=" * 70)
    print("  KATL BRACKET STRUCTURE DEEP DIVE")
    print("=" * 70)

    # Load all KATL events to inspect bracket structure
    katl_raw = pd.read_csv(DATA_DIR / "processed" / "kalshi_allcities_t24h_2026_with_ground_truth.csv")
    katl_raw = katl_raw[katl_raw["nws_station"] == "KATL"].copy()

    # Sample a few events and show bracket structure
    sample_events = katl_raw["event_date"].unique()[:5]
    print(f"\n  Sample KATL events (first 5):")
    for event_date in sample_events:
        event = katl_raw[katl_raw["event_date"] == event_date].copy()
        between = event[event["strike_type"] == "between"].copy()
        between["center"] = (between["floor_strike"] + between["cap_strike"]) / 2.0
        between = between.sort_values("floor_strike")
        print(f"\n  Event: {event_date}")
        print(f"  {'Bracket':>10s} {'Floor':>6s} {'Cap':>6s} {'Midpoint':>10s}")
        print(f"  {'-'*35}")
        for _, br in between.iterrows():
            print(f"  {br.get('strike_type','?'):>10s} {br['floor_strike']:>6.1f} "
                  f"{br['cap_strike']:>6.1f} {br['t24h_midpoint']:>10.3f}")

        mu_k_val = compute_mu_k_weighted(event)
        actual = event["actual_temp"].iloc[0] if "actual_temp" in event.columns else None
        print(f"  mu_k={mu_k_val:.1f}F, actual={actual}" if actual else f"  mu_k={mu_k_val:.1f}F")

    # ================================================================
    # Save final summary
    # ================================================================
    summary = {
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "threshold_F": threshold,
        "n_cities": len(STRONG_CITIES),
        "strategies": all_summaries,
        "total_events": len(signal_events),
    }

    with open(OUTPUT_DIR / "smart_bracket_selection_summary.json", "w") as f:
        json.dump(summary, f, indent=2)

    print(f"\n{'=' * 70}")
    print(f"  Results saved to {OUTPUT_DIR}")
    print(f"{'=' * 70}")

    # Final summary
    print("\nFINAL SUMMARY")
    print("-" * 50)
    print(f"  Threshold: {threshold}F")
    print(f"  Strong cities: {STRONG_CITIES}")
    print()
    for s in all_summaries:
        print(f"  {s['strategy']:25s}: {s['n_trades']:4d} trades, "
              f"${s['total_pnl']:>8.2f} PnL, {s['win_rate_pct']:>5.1f}% WR")


if __name__ == "__main__":
    main()
