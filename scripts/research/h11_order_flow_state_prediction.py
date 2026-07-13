"""
H11: Order-Flow State Prediction v2 — Statistical Microstructure Test

Instead of a rule-based signal (which FAILED in v1 by producing 60K+ false signals
and massive negative PnL), this version uses an honest statistical test:

1. Compute spread changes from 1-min KXHIGH candles across all brackets
2. Sort by spread_change magnitude → pick top/bottom 5% as "extreme events"
3. Test whether extreme spread compression (widest negative spread_change)
   predicts positive 5-min midpoint returns (spread narrowing → price increase)
4. Test whether extreme spread expansion (widest positive spread_change)
   predicts negative 5-min returns (spread widening → price decrease)
5. If the mean 5-min return after extreme spread events differs significantly
   from random-minute returns, microstructure signal exists.

This avoids the "arbitrary threshold" problem of v1.
"""

import pandas as pd
import numpy as np
import os
import json
import time
from datetime import datetime, timezone
from scipy import stats

OUTPUT_DIR = "reports/research/h11_order_flow_state_prediction"
os.makedirs(OUTPUT_DIR, exist_ok=True)

FEE = 0.007

CITIES = [
    "KXHIGHAUS", "KXHIGHCHI", "KXHIGHDEN", "KXHIGHLAX", "KXHIGHMIA",
    "KXHIGHNY", "KXHIGHPHIL", "KXHIGHTATL", "KXHIGHTBOS", "KXHIGHTDAL",
    "KXHIGHTDC", "KXHIGHTHOU", "KXHIGHTLV", "KXHIGHTMIN", "KXHIGHTNOLA",
    "KXHIGHTOKC", "KXHIGHTSEA", "KXHIGHTSFO", "KXHIGHTPHX",
]

USECOLS = [
    "bracket_ticker", "candle_ts_utc", "event_date",
    "yes_bid_open", "yes_ask_open", "midpoint", "trade_volume",
]


def load_city(fp):
    df = pd.read_csv(fp, usecols=USECOLS, parse_dates=["candle_ts_utc", "event_date"],
                     low_memory=False)
    # Filter valid quotes
    df = df[
        (df["yes_bid_open"] > 0) & (df["yes_ask_open"] > 0)
        & (df["midpoint"] > 0) & (df["yes_ask_open"] > df["yes_bid_open"])
    ]
    df = df.sort_values(["bracket_ticker", "candle_ts_utc"]).reset_index(drop=True)
    return df


def compute_features(df):
    """Compute spread features + 5-min forward returns, all per-bracket."""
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
    out["bid_change"] = gb["bid"].diff().clip(-0.5, 0.5)
    out["ask_change"] = gb["ask"].diff().clip(-0.5, 0.5)
    out["mid_change"] = gb["midpoint"].diff()
    out["mid_pct_change"] = gb["midpoint"].pct_change()

    # Bid-ask imbalance
    out["imbalance"] = out["bid_change"] - out["ask_change"]

    # 5-min forward return
    out["mid_next_5m"] = gb["midpoint"].shift(-5)
    out["ret_5m"] = np.where(
        out["midpoint"] > 0,
        (out["mid_next_5m"] - out["midpoint"]) / out["midpoint"],
        np.nan,
    )

    return out


def analyze_city_v2(city_name, fp, date_split="2026-02-14"):
    """Analyze one city with the statistical test."""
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

    # --- Phase 1: On TRAIN data, find the spread-change threshold ---
    train_valid = train.dropna(subset=["spread_change", "ret_5m"])

    # Look at percentile thresholds
    comp_threshold = train_valid["spread_change"].quantile(0.05)  # bottom 5% (compression)
    exp_threshold = train_valid["spread_change"].quantile(0.95)   # top 5% (expansion)

    # --- Phase 2: On TEST data, apply thresholds ---
    test_valid = test.dropna(subset=["spread_change", "ret_5m", "spread",
                                      "bid", "ask", "mid_next_5m"])
    n_total = len(test_valid)

    # Extreme spread compression (spread narrows a lot)
    extreme_comp = test_valid[test_valid["spread_change"] <= comp_threshold].copy()
    # Extreme spread expansion (spread widens a lot)
    extreme_exp = test_valid[test_valid["spread_change"] >= exp_threshold].copy()
    # Baseline: random sampling (for comparison)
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
    }

    # --- Compare returns ---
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
        results[f"{label}_std_ret"] = round(float(rets.std()), 6) if len(rets) > 2 else 0.0

    # --- Statistical test: Is compression return different from baseline? ---
    comp_rets = extreme_comp["ret_5m"].dropna()
    exp_rets = extreme_exp["ret_5m"].dropna()
    base_rets = baseline["ret_5m"].dropna()

    if len(comp_rets) > 10 and len(base_rets) > 10:
        t_stat, p_val = stats.ttest_ind(comp_rets, base_rets, equal_var=False)
        results["comp_vs_baseline_tstat"] = round(float(t_stat), 4)
        results["comp_vs_baseline_pval"] = round(float(p_val), 6)
    else:
        results["comp_vs_baseline_tstat"] = None
        results["comp_vs_baseline_pval"] = None

    if len(exp_rets) > 10 and len(base_rets) > 10:
        t_stat, p_val = stats.ttest_ind(exp_rets, base_rets, equal_var=False)
        results["exp_vs_baseline_tstat"] = round(float(t_stat), 4)
        results["exp_vs_baseline_pval"] = round(float(p_val), 6)
    else:
        results["exp_vs_baseline_tstat"] = None
        results["exp_vs_baseline_pval"] = None

    # --- Trading simulation on compression events ---
    # Hypothesis: spread compression → price should rise → buy YES at ask, exit at bid+5
    # Use mid_next_5m minus half-spread as proxy for exit bid
    comp_pnls = []
    for _, row in extreme_comp.iterrows():
        entry_ask = row["ask"]
        exit_mid = row["mid_next_5m"]
        if any(pd.isna(x) or x <= 0 for x in [entry_ask, exit_mid]):
            continue
        # Conservative: assume exit at mid - half median spread (taker exit)
        # Use row's own spread an estimate
        spread_est = row["spread"]
        exit_bid_est = exit_mid - spread_est / 2
        pnl = (exit_bid_est - FEE) - (entry_ask + FEE)
        comp_pnls.append(pnl)

    comp_pnls = np.array(comp_pnls)
    results["trading_n"] = len(comp_pnls)
    if len(comp_pnls) > 0:
        results["trading_pnl"] = round(float(comp_pnls.sum()), 4)
        results["trading_pnl_per_trade"] = round(float(comp_pnls.mean()), 6)
        results["trading_win_rate"] = round(float((comp_pnls > 0).mean()), 4)
    else:
        results["trading_pnl"] = 0.0
        results["trading_pnl_per_trade"] = 0.0
        results["trading_win_rate"] = 0.0

    # --- Volume-based feature test ---
    # On rows WITH nonzero volume, does high volume predict returns?
    vol_rows = test_valid[test_valid["trade_volume"] > 0].copy()
    if len(vol_rows) > 100:
        vol_rows["volume_z"] = (vol_rows["trade_volume"] - vol_rows["trade_volume"].mean()) / vol_rows["trade_volume"].std()
        high_vol = vol_rows[vol_rows["volume_z"] > 1.0]
        low_vol = vol_rows[vol_rows["volume_z"] < -0.5]
        results["high_vol_n"] = len(high_vol)
        results["low_vol_n"] = len(low_vol)
        results["high_vol_mean_ret"] = round(float(high_vol["ret_5m"].mean()), 6) if len(high_vol) > 0 else 0
        results["low_vol_mean_ret"] = round(float(low_vol["ret_5m"].mean()), 6) if len(low_vol) > 0 else 0
    else:
        results["high_vol_n"] = 0
        results["low_vol_n"] = 0
        results["high_vol_mean_ret"] = 0
        results["low_vol_mean_ret"] = 0

    results["elapsed_seconds"] = round(time.time() - t0, 1)

    print(f"  [{city_name}] Thresholds: comp<={comp_threshold:.4f}, exp>={exp_threshold:.4f}")
    print(f"      Compression events: {len(comp_rets)}, mean ret={results['compression_mean_ret']:.6f}")
    print(f"      Expansion events:  {len(exp_rets)}, mean ret={results['expansion_mean_ret']:.6f}")
    print(f"      Baseline:          {len(base_rets)}, mean ret={results['baseline_mean_ret']:.6f}")
    if results.get("comp_vs_baseline_pval") is not None:
        print(f"      Compression vs baseline: p={results['comp_vs_baseline_pval']:.4f}")
    print(f"      Trading PnL: ${results['trading_pnl']:.2f} on {results['trading_n']} trades")
    return results


def run():
    all_results = {}
    data_dir = "data/processed/merged_1min"
    overall_t0 = time.time()

    for city in CITIES:
        fp = os.path.join(data_dir, f"{city}_merged.csv")
        if not os.path.exists(fp):
            print(f"  [{city}] SKIP")
            continue
        try:
            r = analyze_city_v2(city, fp)
            if r is not None:
                all_results[city] = r
        except Exception as e:
            print(f"  [{city}] ERROR: {e}")
            import traceback; traceback.print_exc()

    print(f"\nTotal: {len(all_results)} cities, {time.time()-overall_t0:.0f}s")
    return all_results


def summarize(all_results):
    print("\n" + "=" * 80)
    print("H11: ORDER-FLOW STATE PREDICTION (v2) — STATISTICAL TEST RESULTS")
    print("=" * 80)

    active = {c: r for c, r in all_results.items() if r is not None}
    if not active:
        print("No results.")
        return

    # Aggregate compression vs baseline
    comp_means = [r["compression_mean_ret"] for r in active.values()]
    exp_means = [r["expansion_mean_ret"] for r in active.values()]
    base_means = [r["baseline_mean_ret"] for r in active.values()]
    pvals_comp = [r.get("comp_vs_baseline_pval") for r in active.values() if r.get("comp_vs_baseline_pval") is not None]
    pvals_exp = [r.get("exp_vs_baseline_pval") for r in active.values() if r.get("exp_vs_baseline_pval") is not None]

    print(f"\nCities analyzed: {len(active)}")
    print(f"Compression events per city (avg): {np.mean([r['n_compression_events'] for r in active.values()]):.0f}")
    print(f"Expansion events per city (avg): {np.mean([r['n_expansion_events'] for r in active.values()]):.0f}")
    print(f"\n--- Mean 5-min returns ---")
    print(f"  After compression: {np.mean(comp_means):.6f} (median across cities: {np.median(comp_means):.6f})")
    print(f"  After expansion:   {np.mean(exp_means):.6f} (median across cities: {np.median(exp_means):.6f})")
    print(f"  Baseline:          {np.mean(base_means):.6f} (median across cities: {np.median(base_means):.6f})")

    # How many cities show compression→positive return?
    n_comp_pos = sum(1 for r in active.values() if r["compression_mean_ret"] > r["baseline_mean_ret"])
    n_comp_significant = sum(1 for p in pvals_comp if p < 0.05) if pvals_comp else 0
    n_exp_neg = sum(1 for r in active.values() if r["expansion_mean_ret"] < r["baseline_mean_ret"])
    n_exp_significant = sum(1 for p in pvals_exp if p < 0.05) if pvals_exp else 0

    print(f"\n  Compression > baseline: {n_comp_pos}/{len(active)}")
    print(f"  Expansion < baseline:  {n_exp_neg}/{len(active)}")
    print(f"  Compression p<0.05:    {n_comp_significant}/{len(pvals_comp)}")
    print(f"  Expansion p<0.05:     {n_exp_significant}/{len(pvals_exp)}")

    # Trading PnL
    total_pnl = sum(r["trading_pnl"] for r in active.values())
    total_trades = sum(r["trading_n"] for r in active.values())
    n_cities_pos_pnl = sum(1 for r in active.values() if r["trading_pnl"] > 0)

    print(f"\n--- Trading Simulation (buy on spread compression at ask, sell +5min at bid) ---")
    print(f"  Total PnL: ${total_pnl:.2f}")
    print(f"  Total trades: {total_trades:,}")
    print(f"  PnL/trade: ${total_pnl / total_trades:.4f}" if total_trades > 0 else "  N/A")
    print(f"  Cities positive PnL: {n_cities_pos_pnl}/{len(active)}")

    # Per-city table
    print(f"\n{'City':<12} {'Comp n':>7} {'Comp ret':>10} {'Exp n':>7} {'Exp ret':>10} {'Base ret':>10} {'Trades':>7} {'PnL':>9}")
    print("-" * 75)
    for city in sorted(active, key=lambda c: active[c]["trading_pnl"], reverse=True):
        r = active[city]
        print(f"{city:<12} {r['n_compression_events']:>7} {r['compression_mean_ret']:>10.6f} {r['n_expansion_events']:>7} {r['expansion_mean_ret']:>10.6f} {r['baseline_mean_ret']:>10.6f} {r['trading_n']:>7} ${r['trading_pnl']:>7.2f}")

    # Falsification
    print("\n" + "=" * 80)
    print("FALSIFICATION CHECK")
    print("=" * 80)

    # F1: Microstructure feature predicts 5-min direction
    # (spread compression → positive return, expansion → negative return)
    f1a = n_comp_pos >= 0.5 * len(active)
    f1b = n_exp_neg >= 0.5 * len(active)
    f1c = n_comp_significant >= 2  # at least 2 cities with p<0.05
    print(f"\nF1a: Compression → positive return in ≥50% cities? {'PASS' if f1a else 'FAIL'} ({n_comp_pos}/{len(active)})")
    print(f"F1b: Expansion → negative return in ≥50% cities? {'PASS' if f1b else 'FAIL'} ({n_exp_neg}/{len(active)})")
    print(f"F1c: ≥2 cities with p<0.05 for compression? {'PASS' if f1c else 'FAIL'} ({n_comp_significant})")

    # F2: Positive PnL after fees
    per_trade = total_pnl / total_trades if total_trades > 0 else 0
    f2 = total_pnl > 0 and per_trade > 0
    print(f"\nF2: Positive total PnL after fees? {'PASS' if f2 else 'FAIL'} (${total_pnl:.2f}, ${per_trade:.4f}/trade)")

    # F3: ≥60% cities positive PnL
    f3_ratio = n_cities_pos_pnl / len(active)
    f3 = f3_ratio >= 0.6
    print(f"\nF3: ≥60% cities positive PnL? {'PASS' if f3 else 'FAIL'} ({n_cities_pos_pnl}/{len(active)} = {f3_ratio:.1%})")

    # F5: 2x fees
    pnl_2x = total_pnl - total_trades * FEE
    f5 = pnl_2x > 0
    print(f"\nF5: Profitable at 200% fees? {'PASS' if f5 else 'FAIL'} (${pnl_2x:.2f})")

    passed = sum([f1a or f1b or f1c, f2, f3, f5])
    print(f"\nCriteria passed: {passed}/4")
    verdict = "HYPOTHESIS CONFIRMED" if (f2 and f3 and f5) else "HYPOTHESIS NOT CONFIRMED"
    print(f"VERDICT: {verdict}")

    # Save
    summary = {
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "total_cities": len(active),
        "n_compression_gt_baseline": n_comp_pos,
        "n_expansion_lt_baseline": n_exp_neg,
        "n_significant_compression": n_comp_significant,
        "mean_compression_return": round(float(np.mean(comp_means)), 6),
        "mean_expansion_return": round(float(np.mean(exp_means)), 6),
        "mean_baseline_return": round(float(np.mean(base_means)), 6),
        "total_pnl": round(total_pnl, 4),
        "total_trades": total_trades,
        "pnl_per_trade": round(per_trade, 6),
        "n_cities_positive_pnl": n_cities_pos_pnl,
        "f1a_pass": f1a,
        "f1b_pass": f1b,
        "f1c_pass": f1c,
        "f2_pass": f2,
        "f3_pass": f3,
        "f5_pass": f5,
        "verdict": verdict,
        "per_city": {c: {k: v for k, v in r.items() if k != "city"} for c, r in active.items()},
    }
    sp = os.path.join(OUTPUT_DIR, "h11_results_summary.json")
    with open(sp, "w") as f:
        json.dump(summary, f, indent=2)
    print(f"\nSaved to {sp}")


if __name__ == "__main__":
    print("=" * 80)
    print("H11: ORDER-FLOW STATE PREDICTION (v2)")
    print("Statistical test: do extreme spread events predict 5-min returns?")
    print("=" * 80)
    r = run()
    if r:
        summarize(r)
    print("\nDone.")
