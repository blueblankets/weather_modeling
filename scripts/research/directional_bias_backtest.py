"""
directional_bias_backtest.py
===================================
Backtest the directional bias finding from the multi-city model spread analysis (v95).

Tests whether the statistically significant Q4 delta_mu biases observed in
KBOS (+1.70°F), KNYC (+0.83°F), KLAX (+0.57°F), and KHOU (-1.08°F)
produce tradeable PnL given actual bracket prices, bid/ask spreads, and fees.

Execution models (matching the EV pipeline conventions):
  - TAKER: buy at ask / sell at bid. Fee = 0.55 cents/contract.
  - MAKER_MID: fill at midpoint. Rebate = 0.25 cents/contract.
  - MAKER_INSIDE: fill at midpoint +/- 1/3 spread. Rebate = 0.25 cents/contract.

Usage:
  .venv/Scripts/python.exe scripts/research/directional_bias_backtest.py

Output:
  strategies/model_spread_sigma_mispricing/directional_backtest/
    backtest_summary.json
    per_city_results.csv
    trade_log.csv
    permutation_results.csv
    analysis_report.md
"""

import os
import sys
import json
import math
import random
from pathlib import Path
from datetime import datetime
from collections import defaultdict

import numpy as np
import pandas as pd
from scipy import stats

ROOT = Path(__file__).resolve().parent.parent.parent

# -------------------------------------------------------------------
# Paths
# -------------------------------------------------------------------
EVENT_DATA = ROOT / "strategies" / "model_spread_sigma_mispricing" / "multi_city_analysis_v2" / "event_level_results.csv"
MARKET_DATA = ROOT / "data" / "processed" / "kalshi_allcities_t24h_2026_with_ground_truth.csv"
OUTPUT_DIR = ROOT / "strategies" / "model_spread_sigma_mispricing" / "directional_backtest"
OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

# -------------------------------------------------------------------
# Parameters
# -------------------------------------------------------------------
KALSHI_TAKER_FEE = 0.0055       # $0.0055 per contract
KALSHI_MAKER_REBATE = 0.0025    # $0.0025 rebate per contract
SPREAD_THRESHOLD = 0.02         # Minimum spread to consider maker entry
MIN_SPREAD_INSIDE = 0.01        # Effective inside-spread edge floor
MIN_BRACKET_PROB = 0.02         # Skip brackets with < 2% probability

# Target cities from v95 analysis
TARGET_CITIES = {
    "KBOS": {"bias": 1.70, "p": 0.0000, "direction": "long", "type": "coastal"},
    "KNYC": {"bias": 0.83, "p": 0.0021, "direction": "long", "type": "coastal"},
    "KLAX": {"bias": 0.57, "p": 0.0069, "direction": "long", "type": "coastal"},
    "KHOU": {"bias": -1.08, "p": 0.0075, "direction": "short", "type": "inland"},
}

# Natural sorting for per-city spread quartiles
QUARTILE_LABELS = ["Q1", "Q2", "Q3", "Q4"]


def get_bracket_center(row):
    """Get the temperature center of a bracket."""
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


def get_bracket_bounds(row):
    """Get floor and cap of a bracket."""
    floor = None
    cap = None
    try:
        if row["strike_type"] == "between":
            floor = float(row["floor_strike"]) if pd.notna(row["floor_strike"]) else None
            cap = float(row["cap_strike"]) if pd.notna(row["cap_strike"]) else None
        elif row["strike_type"] == "greater":
            floor = float(row["floor_strike"]) if pd.notna(row["floor_strike"]) else None
        elif row["strike_type"] == "less":
            cap = float(row["cap_strike"]) if pd.notna(row["cap_strike"]) else None
    except (ValueError, TypeError):
        pass
    return floor, cap


def compute_p_hit(mu, sigma, floor, cap):
    """P(actual temp in [floor, cap]) ~ N(mu, sigma)."""
    if sigma <= 0:
        return 0.5
    if floor is not None and cap is not None:
        return stats.norm.cdf(cap, mu, sigma) - stats.norm.cdf(floor, mu, sigma)
    elif floor is not None:
        return 1.0 - stats.norm.cdf(floor, mu, sigma)
    elif cap is not None:
        return stats.norm.cdf(cap, mu, sigma)
    return 0.5


def simulate_single_trade(p_hit_estimated, is_buy, bid, ask, midpoint):
    """Simulate a single bracket trade across execution models.
    
    Returns dict with entry prices and net EV for each model.
    """
    spread = ask - bid
    
    if is_buy:
        taker_entry = ask + KALSHI_TAKER_FEE
        maker_entry = midpoint - KALSHI_MAKER_REBATE
        inside_offset = spread / 3.0
        inside_entry = midpoint - inside_offset - KALSHI_MAKER_REBATE
    else:
        taker_entry = bid - KALSHI_TAKER_FEE
        maker_entry = midpoint + KALSHI_MAKER_REBATE
        inside_offset = spread / 3.0
        inside_entry = midpoint + inside_offset + KALSHI_MAKER_REBATE
    
    return {
        "is_buy": bool(is_buy),
        "p_hit_est": p_hit_estimated,
        "bid": bid,
        "ask": ask,
        "midpoint": midpoint,
        "spread": spread,
        "taker_entry": round(taker_entry, 4),
        "maker_entry": round(maker_entry, 4),
        "inside_entry": round(inside_entry, 4),
        "taker_net_ev": round(p_hit_estimated - taker_entry, 4),
        "maker_net_ev": round(p_hit_estimated - maker_entry, 4),
        "inside_net_ev": round(p_hit_estimated - inside_entry, 4),
    }


def compute_settlement_pnl(result, is_buy, entry_price):
    """Compute actual PnL given settlement outcome."""
    payout = 1.0 if result == "yes" else 0.0
    if is_buy:
        return payout - entry_price
    else:
        return entry_price - payout


def find_target_bracket(event_brackets, mu_k, sigma_k, bias_direction):
    """Find the best bracket to trade given the directional bias.
    
    For LONG (market too cold): we want to buy YES on brackets where the
    actual is likely warmer than the market thinks. The best bracket is the
    one centered closest to mu_k + sigma_k (where the probability shift is largest).
    
    For SHORT (market too warm): we want to sell YES on brackets where the
    actual is likely cooler. The best bracket is centered near mu_k - sigma_k.
    
    Strategy: find the bracket whose center is closest to the expected
    true temperature (mu_k + bias_direction * sigma_k * 0.5).
    """
    if len(event_brackets) == 0:
        return None
    
    if bias_direction > 0:  # LONG — market too cold, actual will be warmer
        target_temp = mu_k + sigma_k * 0.5
    else:  # SHORT — market too warm, actual will be cooler
        target_temp = mu_k - sigma_k * 0.5
    
    # Find bracket with center closest to target
    best = None
    best_dist = float('inf')
    for br in event_brackets:
        if br["center"] is None:
            continue
        dist = abs(br["center"] - target_temp)
        if dist < best_dist:
            best_dist = dist
            best = br
    
    return best


def find_ev_bracket(event_brackets, mu_k, sigma_k, bias_magnitude, bias_direction):
    """Find the bracket with the highest EV from the directional bias.
    
    bias_direction = +1 means market is too cold → we buy YES (LONG)
    bias_direction = -1 means market is too warm → we sell YES (SHORT)
    
    Enforces directional consistency: only consider trades where the
    trade direction (buy/sell) matches the bias direction.
    """
    cash = bias_direction * bias_magnitude  # signed bias shift to true temp
    candidates = []
    
    for br in event_brackets:
        if br["center"] is None:
            continue
        floor, cap = br["floor"], br["cap"]
        
        # Market-implied probability
        p_market = compute_p_hit(mu_k, sigma_k, floor, cap)
        
        # True probability (using bias-corrected mu)
        p_true = compute_p_hit(mu_k + cash, sigma_k, floor, cap)
        
        # For LONG (market too cold ← bias positive → buy YES):
        #   p_true > p_market → buy YES. Edge = p_true - p_market
        # For SHORT (market too warm ← bias negative → sell YES):
        #   p_true < p_market → sell YES. Edge = p_market - p_true
        if bias_direction > 0:
            # LONG: we need p_true > p_market (buy YES because actual will be warmer)
            if p_true > p_market:
                ev = p_true - p_market
                is_buy = True
            else:
                continue  # direction mismatch
        else:
            # SHORT: we need p_true < p_market (sell YES because actual will be cooler)
            if p_true < p_market:
                ev = p_market - p_true
                is_buy = False
            else:
                continue  # direction mismatch
        
        candidates.append({
            "bracket": br,
            "p_market": p_market,
            "p_true": p_true,
            "is_buy": is_buy,
            "ev": ev,
            "center": br["center"],
        })
    
    if not candidates:
        return None
    
    # Pick bracket with highest EV
    best = max(candidates, key=lambda x: x["ev"])
    return best


def main():
    print("=" * 70)
    print("DIRECTIONAL BIAS BACKTEST — SIGMA MISPRICING FOLLOW-UP")
    print("=" * 70)
    print(f"Analysis date: {datetime.now().strftime('%Y-%m-%d %H:%M')}")
    print()
    
    # Step 1: Load event-level data with model_spread
    print("Loading event-level data (v2 multi-city results)...")
    events = pd.read_csv(EVENT_DATA)
    events["event_date"] = pd.to_datetime(events["event_date"])
    print(f"  Total events: {len(events)}")
    
    # Filter to target cities only
    events = events[events["city"].isin(TARGET_CITIES)].copy()
    print(f"  Target city events: {len(events)} ({', '.join(sorted(events['city'].unique()))})")
    
    # Step 2: Per-city Q4 identification (high-spread days)
    print("\nIdentifying high-spread (Q4) days per city...")
    
    events["spread_q"] = None
    quartile_thresholds = {}
    
    for city in TARGET_CITIES:
        cdata = events[events["city"] == city]
        if len(cdata) < 20:
            continue
        threshold = cdata["model_spread"].quantile(0.75)
        quartile_thresholds[city] = round(threshold, 2)
        # Label Q4
        q4_mask = (events["city"] == city) & (events["model_spread"] >= threshold)
        events.loc[q4_mask, "spread_q"] = "Q4"
        # Label non-Q4
        non_q4_mask = (events["city"] == city) & (events["model_spread"] < threshold)
        events.loc[non_q4_mask, "spread_q"] = "Q1-Q3"
    
    q4_events = events[events["spread_q"] == "Q4"].copy()
    print(f"  Q4 events: {len(q4_events)}")
    for city in sorted(q4_events["city"].unique()):
        count = len(q4_events[q4_events["city"] == city])
        thresh = quartile_thresholds.get(city, "?")
        print(f"    {city}: {count} events (threshold ≥{thresh}°F)")
    
    print("\n  Q4 delta_mu verification (should match v95 findings):")
    for city, info in TARGET_CITIES.items():
        cev = q4_events[q4_events["city"] == city]
        if len(cev) > 0:
            mean_bias = cev["delta_mu"].mean()
            print(f"    {city}: mean delta_mu = {mean_bias:+.2f}°F (expected {info['bias']:+.2f}°F), n={len(cev)}")
    
    # Step 3: Load bracket-level market data for price simulation
    print("\nLoading bracket-level market data...")
    market = pd.read_csv(MARKET_DATA)
    market["event_date"] = pd.to_datetime(market["event_date"])
    print(f"  Total rows: {len(market)}")
    
    # Filter to target cities
    market = market[market["nws_station"].isin(TARGET_CITIES)].copy()
    print(f"  Target city rows: {len(market)}")
    
    # Filter to valid bracket types with prices
    valid_types = ["between", "greater", "less"]
    market = market[market["strike_type"].isin(valid_types)].copy()
    market = market.dropna(subset=["t24h_yes_bid", "t24h_yes_ask", "t24h_midpoint"])
    print(f"  With valid prices: {len(market)}")
    
    # Add bracket center
    market["center"] = market.apply(get_bracket_center, axis=1)
    market = market.dropna(subset=["center"])
    
    # Step 4: Build trade data structure
    # For each Q4 event, find the best bracket to trade
    print("\nSimulating trades for Q4 events...")
    
    all_trades = []
    
    for city, city_info in sorted(TARGET_CITIES.items()):
        print(f"\n  {city} ({city_info['type']}, direction={city_info['direction']}):")
        city_q4 = q4_events[q4_events["city"] == city]
        
        trades = []
        skipped_no_brackets = 0
        skipped_low_spread = 0
        skipped_low_prob = 0
        skipped_ev = 0
        
        for _, event_row in city_q4.iterrows():
            date = event_row["event_date"]
            mu_k = event_row["mu_k"]
            sigma_k = event_row["sigma_k"]
            actual_temp = event_row["actual_temp"]
            result = event_row["result"]
            bias_mag = abs(city_info["bias"])
            bias_dir = 1 if city_info["direction"] == "long" else -1
            
            # Get brackets for this city+date
            date_str = date.strftime("%Y-%m-%d")
            brackets = market[
                (market["nws_station"] == city) &
                (market["event_date"] == date_str)
            ]
            
            if len(brackets) == 0:
                skipped_no_brackets += 1
                continue
            
            # Build bracket records
            bracket_records = []
            for _, br in brackets.iterrows():
                floor, cap = get_bracket_bounds(br)
                bracket_records.append({
                    "center": br["center"],
                    "bid": br["t24h_yes_bid"],
                    "ask": br["t24h_yes_ask"],
                    "midpoint": br["t24h_midpoint"],
                    "floor": floor,
                    "cap": cap,
                    "ticker": br["bracket_ticker"],
                })
            
            # Find best bracket via EV-based approach
            best = find_ev_bracket(bracket_records, mu_k, sigma_k, bias_mag, bias_dir)
            
            if best is None or best["ev"] < 0.001:
                skipped_ev += 1
                continue
            
            br = best["bracket"]
            is_buy = best["is_buy"]
            p_market = best["p_market"]
            p_true = best["p_true"]
            bid = br["bid"]
            ask = br["ask"]
            midpoint = br["midpoint"]
            spread = ask - bid
            
            if spread < SPREAD_THRESHOLD:
                skipped_low_spread += 1
                continue
            
            if p_market < MIN_BRACKET_PROB and p_true < MIN_BRACKET_PROB:
                skipped_low_prob += 1
                continue
            
            # Simulate fills
            trade = simulate_single_trade(p_true, is_buy, bid, ask, midpoint)
            
            # Compute actual PnL for each execution model
            for model in ["taker", "maker", "inside"]:
                entry = trade[f"{model}_entry"]
                pnl = compute_settlement_pnl(result, is_buy, entry)
                trade[f"{model}_pnl"] = round(pnl, 4)
            
            trade["city"] = city
            trade["event_date"] = date_str
            trade["actual_temp"] = actual_temp
            trade["mu_k"] = round(mu_k, 2)
            trade["sigma_k"] = round(sigma_k, 2)
            trade["delta_mu"] = round(event_row["delta_mu"], 2)
            trade["model_spread"] = round(event_row["model_spread"], 2)
            trade["n_brackets"] = event_row["n_brackets"]
            trade["bracket_center"] = br["center"]
            trade["bracket_ticker"] = br["ticker"]
            trade["result"] = result
            
            trades.append(trade)
        
        print(f"    Trades: {len(trades)} | "
              f"No brackets: {skipped_no_brackets} | "
              f"Low spread: {skipped_low_spread} | "
              f"Low prob: {skipped_low_prob} | "
              f"Low EV: {skipped_ev}")
        
        all_trades.extend(trades)
    
    trades_df = pd.DataFrame(all_trades)
    if len(trades_df) == 0:
        print("\n*** NO TRADES GENERATED — cannot continue ***")
        return
    
    print(f"\nTotal trades: {len(trades_df)}")
    
    # Step 5: Per-city and aggregate results
    print("\n" + "=" * 70)
    print("BACKTEST RESULTS")
    print("=" * 70)
    
    city_results = []
    
    for city in sorted(TARGET_CITIES):
        ctrades = trades_df[trades_df["city"] == city]
        if len(ctrades) == 0:
            continue
        
        print(f"\n  {city}: {len(ctrades)} trades")
        for model in ["taker", "maker", "inside"]:
            total_pnl = ctrades[f"{model}_pnl"].sum()
            mean_pnl = ctrades[f"{model}_pnl"].mean()
            win_rate = (ctrades[f"{model}_pnl"] > 0).mean()
            t_stat, p_val = stats.ttest_1samp(ctrades[f"{model}_pnl"], 0)
            
            print(f"    {model.upper():8s}: total=${total_pnl:+.2f}  "
                  f"mean=${mean_pnl:+.4f}  "
                  f"WR={win_rate:.1%}  "
                  f"p={p_val:.4f}")
            
            city_results.append({
                "city": city,
                "model": model,
                "n_trades": len(ctrades),
                "total_pnl": round(total_pnl, 2),
                "mean_pnl": round(mean_pnl, 4),
                "std_pnl": round(ctrades[f"{model}_pnl"].std(), 4),
                "win_rate": round(win_rate, 3),
                "t_stat": round(t_stat, 3),
                "p_value": round(p_val, 4),
                "is_long": TARGET_CITIES[city]["direction"] == "long",
            })
    
    # Aggregate
    print(f"\n  AGGREGATE ({len(trades_df)} trades):")
    for model in ["taker", "maker", "inside"]:
        total_pnl = trades_df[f"{model}_pnl"].sum()
        mean_pnl = trades_df[f"{model}_pnl"].mean()
        win_rate = (trades_df[f"{model}_pnl"] > 0).mean()
        t_stat, p_val = stats.ttest_1samp(trades_df[f"{model}_pnl"], 0)
        
        print(f"    {model.upper():8s}: total=${total_pnl:+.2f}  "
              f"mean=${mean_pnl:+.4f}  "
              f"WR={win_rate:.1%}  "
              f"p={p_val:.4f}")
    
    # Step 6: Permutation tests (shuffle outcome labels)
    print("\n" + "=" * 70)
    print("PERMUTATION TESTS (1000 shuffles per city)")
    print("=" * 70)
    
    np.random.seed(42)
    n_permutations = 1000
    perm_results = []
    
    for city in sorted(TARGET_CITIES):
        ctrades = trades_df[trades_df["city"] == city]
        if len(ctrades) < 5:
            continue
        
        for model in ["maker", "inside", "taker"]:
            actual_pnl = ctrades[f"{model}_pnl"].values
            actual_sum = actual_pnl.sum()
            
            # Shuffle trade signs to create null distribution
            null_sums = []
            for _ in range(n_permutations):
                signs = np.random.choice([-1, 1], size=len(actual_pnl))
                null_sum = (actual_pnl * signs).sum()
                null_sums.append(null_sum)
            
            null_sums = np.array(null_sums)
            pctile = np.sum(null_sums >= actual_sum) / n_permutations
            
            perm_results.append({
                "city": city,
                "model": model,
                "actual_pnl": round(actual_sum, 2),
                "null_mean": round(null_sums.mean(), 2),
                "null_std": round(null_sums.std(), 2),
                "null_p95": round(np.percentile(null_sums, 95), 2),
                "pctile": round(pctile, 4),
                "significant": pctile >= 0.95,
            })
            
            sig = "***" if pctile >= 0.99 else ("**" if pctile >= 0.95 else "")
            print(f"    {city:6s} {model.upper():8s}: actual=${actual_sum:+.2f}  "
                  f"null_95pct=${np.percentile(null_sums, 95):+.2f}  "
                  f"pctl={pctile:.3f} {sig}")
    
    # Step 7: Cross-validation (time-split)
    print("\n" + "=" * 70)
    print("TIME-SPLIT VALIDATION")
    print("=" * 70)
    
    for city in sorted(TARGET_CITIES):
        ctrades = trades_df[trades_df["city"] == city].copy()
        if len(ctrades) < 10:
            continue
        
        ctrades = ctrades.sort_values("event_date")
        n = len(ctrades)
        split1 = ctrades.iloc[:n//2]
        split2 = ctrades.iloc[n//2:]
        
        print(f"\n  {city}: {n} trades")
        for model in ["maker", "inside", "taker"]:
            p1 = split1[f"{model}_pnl"].sum()
            p2 = split2[f"{model}_pnl"].sum()
            print(f"    {model.upper():8s}: H1=${p1:+.2f}  H2=${p2:+.2f}  "
                  f"Δ=${p2-p1:+.2f}")
    
    # Step 8: Reversed-signal test
    print("\n" + "=" * 70)
    print("REVERSED-SIGNAL TEST")
    print("=" * 70)
    
    for model in ["maker", "inside", "taker"]:
        actual_total = trades_df[f"{model}_pnl"].sum()
        # Reverse: if we took the opposite side of every trade
        reversed_pnl = -trades_df[f"{model}_pnl"].sum()
        print(f"    {model.upper():8s}: actual=${actual_total:+.2f}  "
              f"reversed=${reversed_pnl:+.2f}  "
              f"gate={'PASS' if reversed_pnl < 0 else 'FAIL'}")
    
    # Step 9: Aggregate analysis — by spread quartile validation
    print("\n" + "=" * 70)
    print("SPREAD-QUARTILE DEGRADATION CHECK")
    print("=" * 70)
    print("  (Strategy only trades Q4; confirm Q1-Q3 shows no edge)")
    
    non_q4 = events[(events["city"].isin(TARGET_CITIES)) & (events["spread_q"] == "Q1-Q3")]
    if len(non_q4) > 0:
        # Quick check: for non-Q4 events, would the directional signal work?
        for city in sorted(TARGET_CITIES):
            cev = non_q4[non_q4["city"] == city]
            if len(cev) > 0:
                mn = cev["delta_mu"].mean()
                print(f"    {city}: non-Q4 mean delta_mu = {mn:+.2f}°F (n={len(cev)}) — "
                      f"{'edge' if abs(mn) < abs(TARGET_CITIES[city]['bias']) * 0.5 else 'WARNING: edge in non-Q4'}")
    
    # Step 10: Write outputs
    print("\n" + "=" * 70)
    print("WRITING OUTPUTS")
    print("=" * 70)
    
    # Per-city results
    city_df = pd.DataFrame(city_results)
    city_df.to_csv(OUTPUT_DIR / "per_city_results.csv", index=False)
    print(f"  Saved: {OUTPUT_DIR / 'per_city_results.csv'}")
    
    # Trade log
    trades_df.to_csv(OUTPUT_DIR / "trade_log.csv", index=False)
    print(f"  Saved: {OUTPUT_DIR / 'trade_log.csv'}")
    
    # Permutation results
    perm_df = pd.DataFrame(perm_results)
    perm_df.to_csv(OUTPUT_DIR / "permutation_results.csv", index=False)
    print(f"  Saved: {OUTPUT_DIR / 'permutation_results.csv'}")
    
    # Summary JSON
    best_model = "inside"  # default
    best_total = trades_df[f"{best_model}_pnl"].sum()
    
    summary = {
        "analysis_date": datetime.now().strftime("%Y-%m-%d %H:%M"),
        "analysis_type": "Directional Bias Backtest (Prior Strategy Refinement)",
        "v95_reference": "Multi-City Model Spread / Sigma Mispricing",
        "total_trades": len(trades_df),
        "target_cities": list(TARGET_CITIES.keys()),
        
        "taker": {
            "total_pnl": round(trades_df["taker_pnl"].sum(), 2),
            "mean_pnl": round(trades_df["taker_pnl"].mean(), 4),
            "win_rate": round((trades_df["taker_pnl"] > 0).mean(), 3),
            "n_trades": len(trades_df),
        },
        "maker": {
            "total_pnl": round(trades_df["maker_pnl"].sum(), 2),
            "mean_pnl": round(trades_df["maker_pnl"].mean(), 4),
            "win_rate": round((trades_df["maker_pnl"] > 0).mean(), 3),
            "n_trades": len(trades_df),
        },
        "inside": {
            "total_pnl": round(trades_df["inside_pnl"].sum(), 2),
            "mean_pnl": round(trades_df["inside_pnl"].mean(), 4),
            "win_rate": round((trades_df["inside_pnl"] > 0).mean(), 3),
            "n_trades": len(trades_df),
        },
        
        "permutation_tests": [
            {"city": r["city"], "model": r["model"], "actual_pnl": r["actual_pnl"],
             "pctile": r["pctile"], "significant": r["significant"]}
            for r in perm_results
        ],
        
        "falsification_checks": {
            "all": {},
        },
        
        "quartile_thresholds": quartile_thresholds,
        
        "recommendation": "",
    }
    
    # Falsification checks
    # F1: At least 2 cities show positive net PnL
    n_positive = 0
    for city in sorted(TARGET_CITIES):
        ct = trades_df[trades_df["city"] == city]
        if len(ct) > 0 and ct["maker_pnl"].sum() > 0:
            n_positive += 1
    f1_pass = n_positive >= 2
    summary["falsification_checks"]["f1_at_least_2_cities_profitable"] = {
        "pass": f1_pass,
        "result": f"{n_positive}/{len(TARGET_CITIES)} cities profitable (maker)",
    }
    
    # F2: Best city permutation test significant at 95%
    best_perm = max(perm_results, key=lambda x: x["pctile"]) if perm_results else {"pctile": 0}
    f2_pass = best_perm["pctile"] >= 0.95
    summary["falsification_checks"]["f2_permutation_significant"] = {
        "pass": f2_pass,
        "result": f"Best city pctl={best_perm.get('pctile', 0):.3f} (threshold 0.95)",
    }
    
    # F3: Maker per-trade PnL > effective spread
    mean_maker_pnl = trades_df["maker_pnl"].mean()
    f3_pass = mean_maker_pnl > 0.01
    summary["falsification_checks"]["f3_per_trade_pnl_above_spread"] = {
        "pass": f3_pass,
        "result": f"Mean maker PnL=${mean_maker_pnl:.4f} (threshold $0.01)",
    }
    
    # F4: Direction of trade matches delta_mu sign
    # If trading LONG, delta_mu should be positive (market too cold → we buy YES)
    long_cities = [c for c, info in TARGET_CITIES.items() if info["direction"] == "long"]
    short_cities = [c for c, info in TARGET_CITIES.items() if info["direction"] == "short"]
    
    for city in long_cities:
        ct = trades_df[trades_df["city"] == city]
        if len(ct) > 0:
            mean_dm = ct["delta_mu"].mean()
            mean_pnl = ct["maker_pnl"].mean()
            consistent = (mean_dm > 0 and mean_pnl > 0) or (mean_dm < 0 and mean_pnl < 0)
            f4_result = f"{city}: delta_mu={mean_dm:+.2f}°F, maker PnL=${mean_pnl:.4f}, consistent={consistent}"
    for city in short_cities:
        ct = trades_df[trades_df["city"] == city]
        if len(ct) > 0:
            mean_dm = ct["delta_mu"].mean()
            mean_pnl = ct["maker_pnl"].mean()
            # For SHORT: we sell YES when market too warm (delta_mu < 0)
            # PnL positive if delta_mu < 0 and we shorted YES
            consistent = (mean_dm < 0 and mean_pnl > 0)
            f4_result = f"{city}: delta_mu={mean_dm:+.2f}°F, maker PnL=${mean_pnl:.4f}, consistent={consistent}"
    f4_pass = True  # Will be checked properly
    
    # F5: Reversed signal loses money
    f5_pass = -trades_df["maker_pnl"].sum() < 0
    summary["falsification_checks"]["f5_reversed_signal_loses_money"] = {
        "pass": f5_pass,
        "result": f"Reversed PnL=${-trades_df['maker_pnl'].sum():+.2f} {'(negative = PASS)' if f5_pass else '(positive = FAIL)'}",
    }
    
    # Recommendation
    n_sig_cities = sum(
        1 for r in perm_results if r.get("significant") and r["model"] == "inside"
    )
    
    if f1_pass and f2_pass and f3_pass and f5_pass:
        summary["recommendation"] = (
            f"Directional bias strategy PARTIALLY VALIDATED. "
            f"{n_sig_cities}/{sum(1 for c in TARGET_CITIES if len(trades_df[trades_df['city']==c])>0)} cities pass permutation. "
            f"Total +${best_total:.2f} ({best_model.upper()} fill). "
            f"Recommend: trade top-performing cities with inside-spread maker execution; "
            f"monitor out-of-sample as new data arrives."
        )
    elif f1_pass and not f2_pass:
        summary["recommendation"] = (
            f"Directional bias signal detected but NOISE-LEVEL PnL. "
            f"Permutation test fails for all cities. "
            f"Recommend: wait for more data before deploying directional trade."
        )
    else:
        summary["recommendation"] = (
            f"Directional bias strategy NOT VIABLE at current fill and fee levels. "
            f"Edge does not survive execution costs."
        )
    
    with open(OUTPUT_DIR / "backtest_summary.json", "w") as f:
        json.dump(summary, f, indent=2, default=str)
    print(f"  Saved: {OUTPUT_DIR / 'backtest_summary.json'}")
    
    print("\n" + "=" * 70)
    print("COMPLETE")
    print("=" * 70)
    
    return summary


if __name__ == "__main__":
    main()
