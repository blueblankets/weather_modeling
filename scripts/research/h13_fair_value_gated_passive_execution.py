"""
H13: Fair-Value-Gated Passive Execution — Maker Microstructure Strategy

Builds on H11's finding that spread dynamics predict KXHIGH direction
(13/19 cities, 9/19 significant) but taker execution destroys edge.

Hypothesis: A maker (limit-order) strategy that posts bids/asks around
a fair-value anchor (ensemble probability) can monetize the microstructure
signal by earning the spread instead of paying it.

Key innovation: Replace H11's taker execution (buy at ask, sell at bid = lose spread)
with maker execution (post bid when microstructure + fair-value align = earn spread).
"""

import pandas as pd
import numpy as np
import os
import json
import time
from datetime import datetime, timezone
from scipy import stats

OUTPUT_DIR = "reports/research/h13_fair_value_gated_passive_execution"
os.makedirs(OUTPUT_DIR, exist_ok=True)

TAKER_FEE = 0.007  # 0.7 cents per side
MAKER_FEE = 0.0

CITIES = [
    "KXHIGHAUS", "KXHIGHCHI", "KXHIGHDEN", "KXHIGHLAX", "KXHIGHMIA",
    "KXHIGHNY", "KXHIGHPHIL", "KXHIGHTATL", "KXHIGHTBOS", "KXHIGHTDAL",
    "KXHIGHTDC", "KXHIGHTHOU", "KXHIGHTLV", "KXHIGHTMIN", "KXHIGHTNOLA",
    "KXHIGHTOKC", "KXHIGHTSEA", "KXHIGHTSFO", "KXHIGHTPHX",
]

USECOLS = [
    "bracket_ticker", "candle_ts_utc", "event_date",
    "yes_bid_open", "yes_ask_open", "midpoint", "trade_volume",
    "ensemble_mean_f", "ensemble_spread_f",
    "floor_strike", "cap_strike", "strike_type",
]


def load_city(fp):
    """Load one city's merged 1-minute data."""
    df = pd.read_csv(fp, usecols=USECOLS, parse_dates=["candle_ts_utc", "event_date"],
                     low_memory=False)
    df = df[
        (df["yes_bid_open"] > 0) & (df["yes_ask_open"] > 0)
        & (df["midpoint"] > 0) & (df["yes_ask_open"] > df["yes_bid_open"])
        & (df["ensemble_mean_f"].notna()) & (df["ensemble_spread_f"].notna())
        & (df["ensemble_spread_f"] > 0)
    ]
    df = df.sort_values(["bracket_ticker", "candle_ts_utc"]).reset_index(drop=True)
    return df


def compute_fair_price_series(ensemble_mean_f, ensemble_spread_f, floor_strike):
    """
    Vectorized computation of fair bracket price from ensemble temperature distribution.

    For a "greater than" bracket (floor_strike = X):
      P(T > X) = 1 - Phi((X - mean) / sigma)
    where sigma = ensemble_spread_f (model spread as proxy for uncertainty).

    Returns a probability in [0, 1] representing the fair YES price.
    Returns NaN where inputs are invalid.
    """
    valid = (
        ensemble_mean_f.notna()
        & ensemble_spread_f.notna()
        & (ensemble_spread_f > 0)
        & floor_strike.notna()
    )
    out = pd.Series(np.nan, index=ensemble_mean_f.index)
    if valid.sum() == 0:
        return out

    z = (floor_strike[valid] - ensemble_mean_f[valid]) / ensemble_spread_f[valid]
    p = 1.0 - stats.norm.cdf(z)
    out.loc[valid] = np.clip(p, 0.01, 0.99)
    return out


def compute_features(df):
    """Compute microstructure features + fair-value features."""
    out = pd.DataFrame(index=df.index)
    out["event_date"] = df["event_date"]
    out["bracket_ticker"] = df["bracket_ticker"]
    out["candle_ts_utc"] = df["candle_ts_utc"]
    out["bid"] = df["yes_bid_open"]
    out["ask"] = df["yes_ask_open"]
    out["midpoint"] = df["midpoint"]
    out["trade_volume"] = df["trade_volume"]

    # Spread
    out["spread"] = out["ask"] - out["bid"]

    # Per-bracket diffs
    gb = out.groupby("bracket_ticker")
    out["spread_change"] = gb["spread"].diff()

    # 5-min forward return
    out["mid_next_5m"] = gb["midpoint"].shift(-5)
    out["ret_5m"] = np.where(
        out["midpoint"] > 0,
        (out["mid_next_5m"] - out["midpoint"]) / out["midpoint"],
        np.nan,
    )

    # Fair value from ensemble
    out["fair_prob"] = compute_fair_price_series(
        df["ensemble_mean_f"],
        df["ensemble_spread_f"],
        df["floor_strike"],
    )
    out["fair_price"] = out["fair_prob"]  # YES price = probability

    # Mispricing: how far is market midpoint from fair?
    out["mispricing"] = out["midpoint"] - out["fair_price"]

    # 1-min forward return (for maker fill timing)
    out["mid_next_1m"] = gb["midpoint"].shift(-1)
    out["ret_1m"] = np.where(
        out["midpoint"] > 0,
        (out["mid_next_1m"] - out["midpoint"]) / out["midpoint"],
        np.nan,
    )

    return out


def simulate_maker_strategy(test, comp_threshold, exp_threshold, fair_margin=0.03, hold_minutes=5):
    """
    Simulate a maker (passive) execution strategy.

    Entry rules:
      - BUY signal: spread compression (spread_change <= comp_threshold)
          AND fair_price > midpoint + fair_margin (market undervalued)
          → Post limit order at the bid to buy YES → earn spread when filled
      - SELL signal: spread expansion (spread_change >= exp_threshold)
          AND fair_price < midpoint - fair_margin (market overvalued)
          → Post limit order at the ask to sell YES → earn spread when filled

    Exit: Close after hold_minutes by taking the opposite side (taker).
      - Long position → sell at bid (pay spread)
      - Short position → buy at ask (pay spread)

    PnL:
      - Buy YES at BID (earn spread) → Sell YES at BID - fee (exit taker)
        PnL_entry = 0 (maker, no fee), PnL_exit = -(bid - entry_bid) - fee?
        Actually: entry cost = 0 (limit order at bid filled), exit = sell at bid,
        If bought at bid price B, then sell at exit_bid price.
        Net = exit_bid - entry_bid - exit_fee = (exit_bid - B) - 0.007 (taker exit)

      Simpler model: We buy at bid (B), sell X minutes later at midpoint * (1 + ret_Xmin)
        minus half spread + taker fee.
        More conservatively: exit at bid price = min(mid_next_{hold}, bid_price - epsilon)?
        Standard approach: exit at the bid price available at exit time.

    For this simulation, use a simplified approach:
      - Entry at BID (maker): pay 0 fee, buy at bid price
      - Exit at BID price after hold_minutes: sell at bid, pay taker fee
      - Profit = exit_bid - entry_bid - taker_fee
      - If exit_bid is not available (no quote), use midpoint * (1 - spread_ratio/2)
    """
    trades = []

    for direction, condition_mask, fair_mask in [
        ("BUY",
         test["spread_change"] <= comp_threshold,
         test["fair_price"] > test["midpoint"] + fair_margin),
        ("SELL",
         test["spread_change"] >= exp_threshold,
         test["fair_price"] < test["midpoint"] - fair_margin),
    ]:
        entries = test[condition_mask & fair_mask].copy()
        if len(entries) == 0:
            continue

        for idx, row in entries.iterrows():
            entry_bid = row["bid"]
            entry_ask = row["ask"]
            bracket = row["bracket_ticker"]
            entry_ts = row["candle_ts_utc"]

            # Find the exit row: same bracket, hold_minutes later
            exit_idx = idx + hold_minutes
            if exit_idx >= len(test):
                continue
            exit_row = test.iloc[exit_idx]
            if exit_row["bracket_ticker"] != bracket:
                continue
            if exit_row["event_date"] != row["event_date"]:
                continue

            exit_bid = exit_row["bid"]
            exit_ask = exit_row["ask"]
            exit_mid = exit_row["midpoint"]

            if direction == "BUY":
                # Enter at bid (maker), exit at bid (taker)
                entry_price = entry_bid
                exit_price = exit_bid
                pnl = (exit_price - entry_price) - TAKER_FEE  # taker fee on exit only
            else:  # SELL
                # Enter at ask (maker), exit at ask (taker) — sell YES at ask, buy back at ask
                entry_price = entry_ask
                exit_price = exit_ask
                pnl = (entry_price - exit_price) - TAKER_FEE  # taker fee on exit

            trades.append({
                "direction": direction,
                "bracket_ticker": bracket,
                "entry_ts": str(entry_ts),
                "exit_ts": str(exit_row["candle_ts_utc"]),
                "entry_price": entry_price,
                "exit_price": exit_price,
                "pnl": round(pnl, 4),
                "spread_change": row["spread_change"],
                "fair_price": row["fair_price"],
                "midpoint": row["midpoint"],
                "mispricing": row["mispricing"],
                "event_date": str(row["event_date"].date()) if hasattr(row["event_date"], "date") else "",
            })

    return trades


def analyze_city_v1(city_name, fp, date_split="2026-02-14", fair_margin=0.03, hold_minutes=5):
    """Analyze one city with the fair-value gated maker strategy."""
    t0 = time.time()
    print(f"  [{city_name}] Loading...", end=" ", flush=True)
    df = load_city(fp)
    print(f"{len(df):,} rows, {df['bracket_ticker'].nunique()} brackets")

    print(f"  [{city_name}] Computing features...", end=" ", flush=True)
    feats = compute_features(df)
    del df
    print(f"done ({len(feats):,} rows)")

    # Train/test split
    train = feats[feats["event_date"] <= date_split].copy()
    test = feats[feats["event_date"] > date_split].copy()
    del feats

    print(f"  [{city_name}] Train: {len(train):,}, Test: {len(test):,}")

    # --- Phase 1: On TRAIN data, find spread-change thresholds ---
    train_valid = train.dropna(subset=["spread_change", "ret_5m", "fair_price"])

    # Spread change percentiles from train
    comp_threshold = train_valid["spread_change"].quantile(0.05)
    exp_threshold = train_valid["spread_change"].quantile(0.95)

    # --- Phase 2: On TEST data, simulate maker strategy ---
    test_valid = test.dropna(subset=["spread_change", "ret_5m", "spread",
                                      "bid", "ask", "midpoint", "fair_price"])
    n_total = len(test_valid)

    # Extreme spread events
    extreme_comp = test_valid[test_valid["spread_change"] <= comp_threshold].copy()
    extreme_exp = test_valid[test_valid["spread_change"] >= exp_threshold].copy()
    baseline = test_valid.sample(min(100000, n_total), random_state=42).copy()

    results = {
        "city": city_name,
        "test_period": f"{test['event_date'].min().date()} to {test['event_date'].max().date()}",
        "test_rows": n_total,
        "train_date_cutoff": date_split,
        "comp_threshold": round(float(comp_threshold), 6),
        "exp_threshold": round(float(exp_threshold), 6),
        "n_compression_events": len(extreme_comp),
        "n_expansion_events": len(extreme_exp),
        "fair_margin": fair_margin,
        "hold_minutes": hold_minutes,
    }

    # --- Return statistics (classic H11 comparison) ---
    for label, dataset in [
        ("compression", extreme_comp),
        ("expansion", extreme_exp),
        ("baseline", baseline),
    ]:
        rets = dataset["ret_5m"].dropna()
        results[f"{label}_n"] = len(rets)
        results[f"{label}_mean_ret"] = round(float(rets.mean()), 6)
        results[f"{label}_median_ret"] = round(float(rets.median()), 6)
        results[f"{label}_pct_positive"] = round(float((rets > 0).mean()), 4)

    # --- Maker Strategy Simulation ---
    trades = simulate_maker_strategy(
        test_valid, comp_threshold, exp_threshold,
        fair_margin=fair_margin, hold_minutes=hold_minutes
    )

    results["maker_trades"] = len(trades)
    if trades:
        pnls = [t["pnl"] for t in trades]
        results["maker_total_pnl"] = round(float(sum(pnls)), 4)
        results["maker_mean_pnl"] = round(float(np.mean(pnls)), 6)
        results["maker_median_pnl"] = round(float(np.median(pnls)), 6)
        results["maker_win_rate"] = round(float(sum(1 for p in pnls if p > 0) / len(pnls)), 4)
        results["maker_pnl_std"] = round(float(np.std(pnls)), 6)
        results["maker_sharpe"] = round(float(np.mean(pnls) / np.std(pnls) * np.sqrt(252 * 400)), 4) if np.std(pnls) > 0 else 0.0
    else:
        results["maker_total_pnl"] = 0.0
        results["maker_mean_pnl"] = 0.0
        results["maker_median_pnl"] = 0.0
        results["maker_win_rate"] = 0.0
        results["maker_pnl_std"] = 0.0
        results["maker_sharpe"] = 0.0

    # --- By direction ---
    for direction in ["BUY", "SELL"]:
        dir_trades = [t for t in trades if t["direction"] == direction]
        results[f"maker_{direction.lower()}_trades"] = len(dir_trades)
        if dir_trades:
            dir_pnls = [t["pnl"] for t in dir_trades]
            results[f"maker_{direction.lower()}_total_pnl"] = round(float(sum(dir_pnls)), 4)
            results[f"maker_{direction.lower()}_mean_pnl"] = round(float(np.mean(dir_pnls)), 6)
            results[f"maker_{direction.lower()}_win_rate"] = round(float(sum(1 for p in dir_pnls if p > 0) / len(dir_pnls)), 4)

    results["elapsed_seconds"] = round(time.time() - t0, 1)
    print(f"  [{city_name}] Maker trades: {results['maker_trades']}, "
          f"Total PnL: ${results['maker_total_pnl']:.2f}, "
          f"Mean: ${results['maker_mean_pnl']:.4f}, "
          f"WR: {results['maker_win_rate']:.2%}")
    return results


def run(fair_margin=0.03, hold_minutes=5):
    """Run H13 analysis across all cities."""
    all_results = {}
    data_dir = "data/processed/merged_1min"
    overall_t0 = time.time()

    for city in CITIES:
        fp = os.path.join(data_dir, f"{city}_merged.csv")
        if not os.path.exists(fp):
            print(f"  [{city}] SKIP — file not found")
            continue
        try:
            r = analyze_city_v1(city, fp, fair_margin=fair_margin, hold_minutes=hold_minutes)
            if r is not None:
                all_results[city] = r
        except Exception as e:
            print(f"  [{city}] ERROR: {e}")
            import traceback; traceback.print_exc()

    print(f"\nTotal: {len(all_results)} cities, {time.time()-overall_t0:.0f}s")
    return all_results


def summarize(all_results):
    """Print summary across all cities."""
    print("\n" + "=" * 80)
    print("H13: FAIR-VALUE-GATED PASSIVE EXECUTION — MAKER MICROSTRUCTURE RESULTS")
    print("=" * 80)

    active = {c: r for c, r in all_results.items() if r is not None}
    if not active:
        print("No results.")
        return

    print(f"\nCities analyzed: {len(active)}")

    # Maker PnL aggregation
    total_pnl = sum(r["maker_total_pnl"] for r in active.values())
    total_trades = sum(r["maker_trades"] for r in active.values())
    n_cities_pos = sum(1 for r in active.values() if r["maker_total_pnl"] > 0)
    n_cities_neg = sum(1 for r in active.values() if r["maker_total_pnl"] < 0)

    mean_pnls = [r["maker_mean_pnl"] for r in active.values() if r["maker_trades"] > 0]
    win_rates = [r["maker_win_rate"] for r in active.values() if r["maker_trades"] > 0]

    print(f"\n--- Maker Strategy Results ---")
    print(f"  Total PnL:             ${total_pnl:.2f}")
    print(f"  Total trades:          {total_trades:,}")
    print(f"  PnL/trade:             ${total_pnl / total_trades:.4f}" if total_trades > 0 else "  N/A")
    print(f"  Cities positive PnL:   {n_cities_pos}/{len(active)}")
    print(f"  Cities negative PnL:   {n_cities_neg}/{len(active)}")
    print(f"  Mean per-trade PnL:    ${np.mean(mean_pnls):.6f}" if mean_pnls else "  N/A")
    print(f"  Median per-trade PnL:  ${np.median(mean_pnls):.6f}" if mean_pnls else "  N/A")
    print(f"  Mean win rate:         {np.mean(win_rates):.2%}" if win_rates else "  N/A")

    # F1: Positive total PnL
    print(f"\n  F1 (Positive total PnL): {'PASS ✓' if total_pnl > 0 else 'FAIL ✗'} (${total_pnl:.2f})")

    # F2: City generality
    pct_pos = n_cities_pos / len(active)
    print(f"  F2 (≥60% cities positive): {'PASS ✓' if pct_pos >= 0.6 else 'FAIL ✗'} "
          f"({n_cities_pos}/{len(active)} = {pct_pos:.0%})")

    # F3: Positive EV per trade
    mean_ev = total_pnl / total_trades if total_trades > 0 else 0
    print(f"  F3 (Positive EV/trade): {'PASS ✓' if mean_ev > 0 else 'FAIL ✗'} (${mean_ev:.4f})")

    # Direction breakdowns
    buy_trades = sum(r.get("maker_buy_trades", 0) for r in active.values())
    sell_trades = sum(r.get("maker_sell_trades", 0) for r in active.values())
    buy_pnl = sum(r.get("maker_buy_total_pnl", 0) for r in active.values())
    sell_pnl = sum(r.get("maker_sell_total_pnl", 0) for r in active.values())

    print(f"\n--- Direction Breakdown ---")
    print(f"  BUY trades:  {buy_trades}, PnL: ${buy_pnl:.2f}")
    print(f"  SELL trades: {sell_trades}, PnL: ${sell_pnl:.2f}")

    # Per-city detail
    print(f"\n--- Per-City Results ---")
    print(f"{'City':<15} {'Trades':<8} {'Total PnL':<12} {'Per Trade':<12} {'Win Rate':<10}")
    print("-" * 60)
    for city in sorted(active.keys()):
        r = active[city]
        print(f"{city:<15} {r['maker_trades']:<8} ${r['maker_total_pnl']:<8.2f} "
              f"${r['maker_mean_pnl']:<+8.4f} {r['maker_win_rate']:<8.2%}")

    return {
        "total_pnl": total_pnl,
        "total_trades": total_trades,
        "n_cities": len(active),
        "n_cities_pos": n_cities_pos,
        "mean_per_trade_pnl": mean_ev,
        "f1_pass": total_pnl > 0,
        "f2_pass": pct_pos >= 0.6,
        "f3_pass": mean_ev > 0,
        "buy_trades": buy_trades,
        "sell_trades": sell_trades,
        "buy_pnl": buy_pnl,
        "sell_pnl": sell_pnl,
    }


def run_with_params(fair_margin, hold_minutes):
    """Run with specific parameters and return summary."""
    print(f"\n{'=' * 60}")
    print(f"PARAMETER SEARCH: fair_margin={fair_margin}, hold_minutes={hold_minutes}")
    print(f"{'=' * 60}")
    results = run(fair_margin=fair_margin, hold_minutes=hold_minutes)
    summary = summarize(results)
    return results, summary


if __name__ == "__main__":
    # Default run
    print("H13: Fair-Value-Gated Passive Execution")
    print(f"Started: {datetime.now(timezone.utc)}")
    print(f"TAKER_FEE = ${TAKER_FEE:.3f}, MAKER_FEE = ${MAKER_FEE:.3f}")
    print()

    results = run(fair_margin=0.03, hold_minutes=5)
    summary = summarize(results)

    # Save results
    all_data = {"parameters": {"taker_fee": TAKER_FEE, "maker_fee": MAKER_FEE,
                                "fair_margin": 0.03, "hold_minutes": 5},
                 "city_results": results,
                 "summary": summary}

    out_path = os.path.join(OUTPUT_DIR, "h13_results.json")
    with open(out_path, "w") as f:
        json.dump(all_data, f, indent=2, default=str)
    print(f"\nResults saved to {out_path}")
