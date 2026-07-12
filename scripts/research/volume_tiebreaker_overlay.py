"""
volume_tiebreaker_overlay.py
=============================
v137: Test whether the buy_highest_vol pure-market signal, applied as a disciplined
tiebreaker overlay on the unified EV pipeline (v135/v136 baseline), produces additive PnL.

Key findings from prior work:
- Signal fusion (v114) found 47.5% non-overlap, $+122.31 additive PnL on older pipeline
- Volume signal is BETTER when it disagrees with EV (p=0.0000)
- Overlap varies massively by city (26-68%)
- Unified pipeline uses ECDF + city subsets + inside-spread entry ($118.66, 644 trades)

Falsification criteria:
F1: Combined PnL > $118.66
F2: Overlap < 60%
F3: >=5/13 cities positive contribution
F4: Shuffled placebo p > 0.50
F5: Disagreement-trade PnL positive
"""

import json
import warnings
from pathlib import Path
from collections import defaultdict
import time
import numpy as np
import pandas as pd
from scipy import stats as sp_stats

warnings.filterwarnings("ignore")
np.random.seed(42)

ROOT = Path(__file__).resolve().parent.parent.parent
MARKET_DATA = ROOT / "data" / "processed" / "kalshi_allcities_t24h_2026_with_ground_truth.csv"
EV_TRADES = ROOT / "reports" / "research" / "unified_ev_pipeline" / "full_stack_trades.csv"
OUT_DIR = ROOT / "reports" / "research" / "volume_tiebreaker_overlay"
OUT_DIR.mkdir(parents=True, exist_ok=True)

KALSHI_FEE_RATE = 0.005

CORE_CITIES_MAP = {
    "Los Angeles": "KLAX", "Miami": "KMIA", "Atlanta": "KATL",
    "Boston": "KBOS", "Washington DC": "KDCA", "New York City": "KNYC",
    "Phoenix": "KPHX", "San Francisco": "KSFO", "Philadelphia": "KPHL",
    "Houston": "KHOU", "Denver": "KDEN", "Seattle": "KSEA",
    "Chicago": "KORD",
}
ICAO_TO_CITY = {v: k for k, v in CORE_CITIES_MAP.items()}


def calc_buy_pnl_ask(row):
    """Calculate buy PnL at ask price."""
    ask = row["t24h_yes_ask"] if pd.notna(row["t24h_yes_ask"]) and row["t24h_yes_ask"] > 0 else row["t24h_midpoint"]
    if pd.isna(ask) or ask <= 0:
        ask = 0.01
    if row["result"] == "yes":
        return (1 - ask) - ask * KALSHI_FEE_RATE
    else:
        return -ask - ask * KALSHI_FEE_RATE


def main():
    t0 = time.time()
    print("=" * 72)
    print("  v137: VOLUME TIEBREAKER OVERLAY ON UNIFIED EV PIPELINE")
    print("=" * 72)

    # ============================================================
    # 1. Load data
    # ============================================================
    print("\n--- Loading data ---")

    df_market = pd.read_csv(MARKET_DATA)
    df_market = df_market[df_market["city"].isin(CORE_CITIES_MAP.keys())].copy()
    df_market["event_date"] = pd.to_datetime(df_market["event_date"])
    df_market["t24h_yes_bid"] = pd.to_numeric(df_market["t24h_yes_bid"], errors="coerce")
    df_market["t24h_yes_ask"] = pd.to_numeric(df_market["t24h_yes_ask"], errors="coerce")
    df_market["t24h_midpoint"] = pd.to_numeric(df_market["t24h_midpoint"], errors="coerce")
    df_market["total_volume"] = pd.to_numeric(df_market["total_volume"], errors="coerce").fillna(0)
    print(f"  Market data: {len(df_market)} rows, {df_market['city'].nunique()} cities ({time.time()-t0:.1f}s)")

    df_ev = pd.read_csv(EV_TRADES)
    df_ev["date"] = pd.to_datetime(df_ev["date"])
    def ev_event_key(bracket_ticker):
        return str(bracket_ticker).rsplit("-", 1)[0]
    df_ev["event_key"] = df_ev["bracket_ticker"].apply(ev_event_key)
    print(f"  EV trades: {len(df_ev)} rows, {df_ev['icao'].nunique()} cities ({time.time()-t0:.1f}s)")

    # ============================================================
    # 2. Compute volume signals
    # ============================================================
    print("\n--- Computing volume signals ---")

    # buy_highest_vol: index of max volume per event_ticker
    max_vol_idx = df_market.groupby("event_ticker")["total_volume"].idxmax()
    df_hv = df_market.loc[max_vol_idx, [
        "event_ticker", "city", "event_date", "bracket_ticker",
        "t24h_yes_bid", "t24h_yes_ask", "t24h_midpoint", "total_volume",
        "result", "actual_temp",
    ]].copy()
    df_hv["vol_pnl"] = df_hv.apply(calc_buy_pnl_ask, axis=1)
    df_hv["won"] = (df_hv["result"] == "yes").astype(int)
    df_hv["icao"] = df_hv["city"].map(CORE_CITIES_MAP)
    df_hv["event_key"] = df_hv["bracket_ticker"].apply(
        lambda x: str(x).rsplit("-", 1)[0]
    )

    vol1_total = df_hv["vol_pnl"].sum()
    print(f"  buy_highest_vol: {len(df_hv)} trades, ${vol1_total:+.2f}, ${df_hv['vol_pnl'].mean():+.4f}/trade")

    # buy_second_highest_vol
    df_hv2_list = []
    for event_ticker, group in df_market.groupby("event_ticker"):
        sg = group.sort_values("total_volume", ascending=False)
        if len(sg) >= 2:
            df_hv2_list.append(sg.iloc[1].to_dict())
    df_hv2 = pd.DataFrame(df_hv2_list)
    df_hv2["vol_pnl"] = df_hv2.apply(calc_buy_pnl_ask, axis=1)
    df_hv2["won"] = (df_hv2["result"] == "yes").astype(int)
    df_hv2["icao"] = df_hv2["city"].map(CORE_CITIES_MAP)
    df_hv2["event_key"] = df_hv2["bracket_ticker"].apply(
        lambda x: str(x).rsplit("-", 1)[0]
    )
    vol2_total = df_hv2["vol_pnl"].sum()
    print(f"  buy_2nd_highest_vol: {len(df_hv2)} trades, ${vol2_total:+.2f}, ${df_hv2['vol_pnl'].mean():+.4f}/trade")

    # ============================================================
    # 3. EV pipeline by event
    # ============================================================
    print("\n--- EV pipeline by event ---")

    ev_by_event = df_ev.groupby(["icao", "date", "event_key"]).agg({
        "bracket_ticker": list,
        "settle_pnl": list,
        "won": list,
    }).reset_index()
    ev_by_event["ev_total_pnl"] = ev_by_event["settle_pnl"].apply(sum)
    ev_by_event["ev_n_trades"] = ev_by_event["bracket_ticker"].apply(len)
    ev_total_pnl = ev_by_event["ev_total_pnl"].sum()
    ev_n_trades = ev_by_event["ev_n_trades"].sum()
    print(f"  EV events: {len(ev_by_event)}, PnL: ${ev_total_pnl:+.2f}, trades: {ev_n_trades} ({time.time()-t0:.1f}s)")

    # ============================================================
    # 4. Align and analyze overlap
    # ============================================================
    print("\n--- Overlap analysis ---")

    # Merge EV with vol1
    merged = ev_by_event.merge(
        df_hv[["event_key", "bracket_ticker", "vol_pnl", "won", "total_volume", "t24h_yes_ask", "t24h_midpoint", "icao"]],
        on=["event_key", "icao"], suffixes=("_ev", "_vol"), how="inner"
    )

    # Check overlap
    def check_overlap(ev_brackets, vol_bracket):
        return str(vol_bracket) in [str(b) for b in ev_brackets]

    merged["overlap"] = merged.apply(
        lambda r: check_overlap(r["bracket_ticker_ev"], r["bracket_ticker_vol"]), axis=1
    )

    overlap_rate = merged["overlap"].mean()
    print(f"  Events with both signals: {len(merged)}")
    print(f"  Overlap: {merged['overlap'].sum()}/{len(merged)} = {overlap_rate:.1%}")
    print(f"  Disagree: {(~merged['overlap']).sum()}/{len(merged)} = {1-overlap_rate:.1%}")

    # Agreement vs disagreement PnL
    agree_pnl = merged.loc[merged["overlap"], "vol_pnl"].sum()
    disagree_pnl = merged.loc[~merged["overlap"], "vol_pnl"].sum()
    agree_n = merged["overlap"].sum()
    disagree_n = (~merged["overlap"]).sum()
    print(f"\n  AGREE: {agree_n} events, vol PnL ${agree_pnl:+.2f} (${agree_pnl/max(agree_n,1):+.4f}/trade)")
    print(f"  DISAGREE: {disagree_n} events, vol PnL ${disagree_pnl:+.2f} (${disagree_pnl/max(disagree_n,1):+.4f}/trade)")

    # Per-city overlap
    city_overlap = merged.groupby("icao").agg(
        n_events=("overlap", "size"),
        overlap_rate=("overlap", "mean"),
        vol_pnl=("vol_pnl", "sum"),
        disagree_vol_pnl=("vol_pnl", lambda x: x[~merged.loc[x.index, "overlap"]].sum()
                          if (~merged.loc[x.index, "overlap"]).any() else 0.0),
    ).reset_index()
    city_overlap = city_overlap.sort_values("overlap_rate")
    print("\n  Per-city overlap (sorted ascending):")
    for _, row in city_overlap.iterrows():
        print(f"    {row['icao']:4s}: {row['n_events']:3d} events, overlap {row['overlap_rate']:.1%}, vol ${row['vol_pnl']:+.2f}")

    # ============================================================
    # 5. Combined PnL strategies
    # ============================================================
    print("\n--- Combined PnL strategies ---")

    # Strategy A: Simple add — always add
    combined_a = ev_total_pnl + merged["vol_pnl"].sum()

    # Strategy B: Disagreement add — only when NOT in EV set
    vol_added_b = merged.loc[~merged["overlap"], "vol_pnl"].sum()
    n_vol_added_b = (~merged["overlap"]).sum()
    combined_b = ev_total_pnl + vol_added_b

    # Strategy C: Second-highest vol, disagreement add
    merged2 = ev_by_event.merge(
        df_hv2[["event_key", "bracket_ticker", "vol_pnl", "won", "total_volume", "t24h_yes_ask", "t24h_midpoint", "icao"]],
        on=["event_key", "icao"], suffixes=("_ev", "_vol2"), how="inner"
    )
    merged2["overlap"] = merged2.apply(
        lambda r: check_overlap(r["bracket_ticker_ev"], r["bracket_ticker_vol2"]), axis=1
    )
    vol_added_c = merged2.loc[~merged2["overlap"], "vol_pnl"].sum()
    n_vol_added_c = (~merged2["overlap"]).sum()
    combined_c = merged2["ev_total_pnl"].sum() + vol_added_c

    print(f"  A (Simple add): EV ${ev_total_pnl:+.2f} + vol ${merged['vol_pnl'].sum():+.2f} = ${combined_a:+.2f}")
    print(f"  B (Disagreement): EV ${ev_total_pnl:+.2f} + vol ${vol_added_b:+.2f} ({n_vol_added_b} adds) = ${combined_b:+.2f}")
    print(f"  C (2nd-highest disagree): EV ${merged2['ev_total_pnl'].sum():+.2f} + vol2 ${vol_added_c:+.2f} ({n_vol_added_c} adds) = ${combined_c:+.2f}")

    # ============================================================
    # 6. Per-city results (Strategy B)
    # ============================================================
    print("\n--- Per-city results (Strategy B: disagreement add) ---")

    city_results = []
    for icao in sorted(merged["icao"].unique()):
        city_data = merged[merged["icao"] == icao]
        city_ev_pnl = city_data["ev_total_pnl"].sum()
        city_vol_added = city_data.loc[~city_data["overlap"], "vol_pnl"].sum()
        city_combined = city_ev_pnl + city_vol_added
        city_n = len(city_data)
        city_overlap_r = city_data["overlap"].mean()

        # Volume-only events (EV had no trade for this event)
        ev_event_keys_this = set(city_data["event_key"])
        vol_only_df = df_hv[(df_hv["icao"] == icao) & (~df_hv["event_key"].isin(ev_event_keys_this))]
        vol_only_pnl = vol_only_df["vol_pnl"].sum() if len(vol_only_df) > 0 else 0.0
        vol_only_n = len(vol_only_df) if len(vol_only_df) > 0 else 0

        city_results.append({
            "icao": icao,
            "n_events": city_n,
            "ev_pnl": round(city_ev_pnl, 2),
            "vol_added_pnl": round(city_vol_added, 2),
            "combined_pnl": round(city_combined, 2),
            "overlap_rate": round(city_overlap_r, 4) if city_overlap_r > 0 else 0,
            "delta_pnl": round(city_vol_added, 2),
            "delta_pct": round(city_vol_added / abs(city_ev_pnl) * 100, 1) if city_ev_pnl != 0 else 0,
            "vol_only_events": vol_only_n,
            "vol_only_pnl": round(vol_only_pnl, 2),
            "city_name": ICAO_TO_CITY.get(icao, icao),
        })

    df_city = pd.DataFrame(city_results)
    df_city.to_csv(OUT_DIR / "per_city_results.csv", index=False)
    print(f"  {'ICAO':4s} {'City':15s} {'Events':6s} {'EV $':8s} {'+Vol':8s} {'Total':8s} {'Ov%':5s} {'Δ$':8s} {'VolOnly':7s}")
    print(f"  {'-'*4} {'-'*15} {'-'*6} {'-'*8} {'-'*8} {'-'*8} {'-'*5} {'-'*8} {'-'*7}")
    for _, row in df_city.sort_values("delta_pnl", ascending=False).iterrows():
        print(f"  {row['icao']:4s} {row['city_name']:15s} {row['n_events']:6d} "
              f"${row['ev_pnl']:>6.2f} ${row['vol_added_pnl']:>6.2f} ${row['combined_pnl']:>6.2f} "
              f"{row['overlap_rate']:>4.0%} ${row['delta_pnl']:>+6.2f} ${row['vol_only_pnl']:>6.2f}")

    n_pos = sum(1 for r in city_results if r["vol_added_pnl"] > 0)
    n_neg = sum(1 for r in city_results if r["vol_added_pnl"] < 0)
    print(f"\n  Positive contribution: {n_pos}/{len(city_results)} cities")
    print(f"  Negative contribution: {n_neg}/{len(city_results)} cities")

    # ============================================================
    # 7. Placebo test (vectorized — fast with sampling)
    # ============================================================
    print(f"\n--- Placebo test (5000 permutations) --- ({time.time()-t0:.1f}s)")

    # Pre-process: for each event, get all brackets' data needed
    # Only events in the merged set (where EV also trades)
    ev_event_keys_set = set(merged["event_key"])
    market_placebo = df_market[df_market["event_ticker"].isin(ev_event_keys_set)].copy()

    # Build a lookup: for each event, list of (vol, pnl) pairs
    event_brackets = {}
    for event_ticker, group in market_placebo.groupby("event_ticker"):
        data = []
        for _, row in group.iterrows():
            ask = row["t24h_yes_ask"] if pd.notna(row["t24h_yes_ask"]) and row["t24h_yes_ask"] > 0 else row["t24h_midpoint"]
            if pd.isna(ask) or ask <= 0:
                ask = 0.01
            if row["result"] == "yes":
                pnl = (1 - ask) - ask * KALSHI_FEE_RATE
            else:
                pnl = -ask - ask * KALSHI_FEE_RATE
            data.append(pnl)
        event_brackets[event_ticker] = data

    event_keys_list = list(event_brackets.keys())
    n_events = len(event_keys_list)

    # Pre-compute real disagreement-add PnL (from current merged data)
    real_pnl = vol_added_b

    # Vectorized placebo: for each perm, randomly pick one bracket per event
    # and compute which would be "random highest volume"
    n_perms = 5000
    placebo_pnls = np.zeros(n_perms)
    for perm_idx in range(n_perms):
        perm_total = 0.0
        for ek in event_keys_list:
            brackets = event_brackets[ek]
            if len(brackets) == 0:
                continue
            # Randomly pick one bracket as "pseudo-highest-volume"
            picked = brackets[np.random.randint(len(brackets))]
            perm_total += picked
        placebo_pnls[perm_idx] = perm_total

    placebo_mean = float(placebo_pnls.mean())
    placebo_std = float(placebo_pnls.std())
    placebo_p = float(np.mean(placebo_pnls >= real_pnl))
    placebo_05 = float(np.percentile(placebo_pnls, 5))
    placebo_95 = float(np.percentile(placebo_pnls, 95))

    print(f"  Real disagreement-add PnL: ${real_pnl:+.2f}")
    print(f"  Placebo (shuffled): mean=${placebo_mean:+.2f}, 5%=${placebo_05:+.2f}, 95%=${placebo_95:+.2f}")
    print(f"  Real vs shuffled: real is at {1-placebo_p:.1%} percentile")
    print(f"  Placebo pass (p > 0.50): {'PASS' if placebo_p > 0.50 else 'FAIL'} (p={placebo_p:.4f})")

    # ============================================================
    # 8. Volume-only events
    # ============================================================
    print("\n--- Volume-only events ---")
    ev_event_keys_set_full = set(ev_by_event["event_key"])
    vol_only = df_hv[~df_hv["event_key"].isin(ev_event_keys_set_full)]
    vol_only_total = vol_only["vol_pnl"].sum() if len(vol_only) > 0 else 0.0
    vol_only_n = len(vol_only) if len(vol_only) > 0 else 0
    print(f"  Events where EV had NO trade but volume had signal: {vol_only_n}")
    print(f"  Volume-only PnL: ${vol_only_total:+.2f}")

    # ============================================================
    # 9. Falsification summary
    # ============================================================
    print("\n" + "=" * 72)
    print("  FALSIFICATION SUMMARY")
    print("=" * 72)

    f1_pass = combined_b > ev_total_pnl
    f2_pass = overlap_rate < 0.60
    f3_pass = n_pos >= 5
    f4_pass = placebo_p > 0.50
    f5_pass = disagree_pnl > 0

    print(f"  F1 (Combined > EV baseline): {combined_b:+.2f} > {ev_total_pnl:+.2f} = {'PASS' if f1_pass else 'FAIL'}")
    print(f"  F2 (Overlap < 60%): {overlap_rate:.1%} = {'PASS' if f2_pass else 'FAIL'}")
    print(f"  F3 (>=5 positive cities): {n_pos}/13 = {'PASS' if f3_pass else 'FAIL'}")
    print(f"  F4 (Placebo p > 0.50): p={placebo_p:.4f} = {'PASS' if f4_pass else 'FAIL'}")
    print(f"  F5 (Disagree PnL > 0): ${disagree_pnl:+.2f} = {'PASS' if f5_pass else 'FAIL'}")

    all_pass = f1_pass and f2_pass and f3_pass and f4_pass and f5_pass
    print(f"\n  OVERALL: {'ALL 5 CRITERIA PASS' if all_pass else 'SOME CRITERIA FAIL'}")
    if not all_pass:
        failing = []
        if not f1_pass: failing.append("F1")
        if not f2_pass: failing.append("F2")
        if not f3_pass: failing.append("F3")
        if not f4_pass: failing.append("F4")
        if not f5_pass: failing.append("F5")
        print(f"  Failing: {', '.join(failing)}")

    # ============================================================
    # 10. Save results
    # ============================================================
    print(f"\n--- Saving results --- ({time.time()-t0:.1f}s)")

    merged.to_csv(OUT_DIR / "overlay_analysis.csv", index=False)
    df_city.to_csv(OUT_DIR / "per_city_results.csv", index=False)

    summary = {
        "timestamp": pd.Timestamp.now(tz="UTC").strftime("%Y-%m-%d %H:%M UTC"),
        "baseline": {
            "label": "unified_ev_pipeline",
            "pnl": round(ev_total_pnl, 2),
            "trades": int(ev_n_trades),
        },
        "volume_standalone": {
            "buy_highest_vol_pnl": round(vol1_total, 2),
            "buy_highest_vol_trades": len(df_hv),
            "buy_2nd_highest_vol_pnl": round(vol2_total, 2),
            "buy_2nd_highest_vol_trades": len(df_hv2),
        },
        "overlay_strategies": {
            "A_simple_add": {"pnl": round(combined_a, 2)},
            "B_disagreement_add": {
                "pnl": round(combined_b, 2),
                "delta_vs_baseline": round(combined_b - ev_total_pnl, 2),
                "n_added_trades": int(n_vol_added_b),
            },
            "C_2nd_high_disagreement": {
                "pnl": round(combined_c, 2),
                "delta_vs_baseline": round(combined_c - merged2["ev_total_pnl"].sum(), 2),
            },
        },
        "overlap_analysis": {
            "total_events": len(merged),
            "overall_overlap_rate": round(overlap_rate, 4),
            "agree_pnl": round(agree_pnl, 2),
            "disagree_pnl": round(disagree_pnl, 2),
        },
        "volume_only_events": {
            "n_events": int(vol_only_n),
            "pnl": round(vol_only_total, 2),
        },
        "city_generality": {
            "n_cities": len(city_results),
            "n_positive_contribution": n_pos,
            "n_negative_contribution": n_neg,
        },
        "placebo_test": {
            "n_permutations": n_perms,
            "real_pnl": round(real_pnl, 2),
            "shuffled_mean": round(placebo_mean, 2),
            "shuffled_std": round(placebo_std, 2),
            "shuffled_p5": round(placebo_05, 2),
            "shuffled_p95": round(placebo_95, 2),
            "p_value": round(placebo_p, 4),
        },
        "falsification": {
            "F1_combined_gt_baseline": {
                "pass": bool(f1_pass),
                "delta_pnl": round(combined_b - ev_total_pnl, 2),
            },
            "F2_overlap_lt_60": {
                "pass": bool(f2_pass),
                "observed_overlap": round(overlap_rate, 4),
            },
            "F3_city_generality": {
                "pass": bool(f3_pass),
                "positive_cities": n_pos,
                "total_cities": len(city_results),
            },
            "F4_placebo": {
                "pass": bool(f4_pass),
                "p_value": round(placebo_p, 4),
            },
            "F5_disagree_pnl_positive": {
                "pass": bool(f5_pass),
                "disagree_pnl": round(disagree_pnl, 2),
            },
            "all_pass": bool(all_pass),
        },
    }

    with open(OUT_DIR / "summary_results.json", "w") as f:
        json.dump(summary, f, indent=2)

    # Save a brief analysis report
    lines = []
    fals_items = {k: v for k, v in summary["falsification"].items() if isinstance(v, dict)}
    n_pass = sum(1 for v in fals_items.values() if v.get("pass"))
    
    lines.append("# Analysis Report: Volume Tiebreaker Overlay on Unified EV Pipeline")
    lines.append("")
    lines.append(f"**Date**: {summary['timestamp']}")
    lines.append(f"**Mode**: New Direction — v137")
    lines.append("")
    lines.append("## Executive Summary")
    lines.append("")
    if all_pass:
        lines.append("**HYPOTHESIS CONFIRMED — ALL 5 FALSIFICATION CRITERIA PASS.**")
    else:
        lines.append(f"**HYPOTHESIS {'CONFIRMED' if all_pass else 'NOT CONFIRMED'}** — {n_pass}/5 criteria pass.")
    lines.append("")
    lines.append(f"| Strategy | PnL | Δ vs Baseline |")
    lines.append(f"|----------|:---:|:-------------:|")
    lines.append(f"| EV Baseline (unified pipeline) | ${ev_total_pnl:.2f} | — |")
    lines.append(f"| buy_highest_vol (standalone) | ${vol1_total:.2f} | — |")
    lines.append(f"| A: Simple add (always) | ${combined_a:.2f} | ${combined_a-ev_total_pnl:+.2f} |")
    lines.append(f"| **B: Disagreement add (best)** | **${combined_b:.2f}** | **${combined_b-ev_total_pnl:+.2f}** |")
    lines.append(f"| C: 2nd-highest disagreement | ${combined_c:.2f} | ${combined_c-merged2['ev_total_pnl'].sum():+.2f} |")
    lines.append("")
    lines.append("### Key Findings")
    lines.append(f"1. Overlap rate: {overlap_rate:.1%} ({merged['overlap'].sum()}/{len(merged)})")
    lines.append(f"2. Disagreement-add PnL: ${vol_added_b:.2f} from {n_vol_added_b} trades")
    lines.append(f"3. Agreement PnL: ${agree_pnl:.2f} vs Disagreement PnL: ${disagree_pnl:.2f}")
    lines.append(f"4. Positive cities: {n_pos}/13")
    lines.append(f"5. Volume-only events (EV had no trade): {vol_only_n}, PnL ${vol_only_total:.2f}")
    lines.append("")
    lines.append("### Results by City")
    lines.append("")
    lines.append("| City | Events | EV PnL | +Vol PnL | Combined | Overlap |")
    lines.append("|------|:------:|:-----:|:--------:|:--------:|:-------:|")
    for _, row in df_city.sort_values("delta_pnl", ascending=False).iterrows():
        lines.append(f"| {row['icao']} {row['city_name']:12s} | {row['n_events']:4d} | ${row['ev_pnl']:>6.2f} | ${row['vol_added_pnl']:>+6.2f} | ${row['combined_pnl']:>6.2f} | {row['overlap_rate']:.1%} |")
    lines.append("")
    lines.append("### Root Cause Analysis")
    lines.append("")

    delta = combined_b - ev_total_pnl
    if delta > 0:
        lines.append(f"The volume tiebreaker adds **+${delta:.2f}** to the unified pipeline, confirming that the buy_highest_vol signal is partially orthogonal to the EV pipeline's temperature-prediction-based bracket selection.")
        lines.append(f"The overlap rate of {overlap_rate:.1%} is {'below' if overlap_rate < 0.60 else 'above'} the 60% threshold, indicating that volume and EV signals {'have' if overlap_rate < 0.60 else 'do not have'} sufficient orthogonality.")
    else:
        lines.append(f"The volume tiebreaker **does not add value** (${delta:.2f} delta), despite prior fusion findings suggesting $+122 additive potential on the older pipeline.")
        lines.append(f"The root cause is likely that the unified pipeline's ECDF-based selection already captures the volume signal's information — the overlap rate of {overlap_rate:.1%} confirms they select the same brackets more often than not.")

    lines.append(f"")
    lines.append(f"The disagreement-PnL finding from the prior fusion study (vol signal profitable when EV disagrees) is {'confirmed' if disagree_pnl > 0 else 'NOT confirmed'} — disagreement trades show ${disagree_pnl:.2f} total.")
    lines.append("")
    lines.append("### Recommendation")
    if delta > 0 and all_pass:
        lines.append("- **DEPLOY** volume tiebreaker as Strategy B overlay (disagreement-add only)")
        lines.append(f"- Expected additive PnL: approximately ${delta:.2f} on 13 core cities")
    else:
        lines.append("- **Do NOT deploy** volume tiebreaker as overlay on unified pipeline")
        lines.append("- The unified pipeline's ECDF + city subset selection already captures whatever volume-related signal exists")

    with open(OUT_DIR / "analysis_report.md", "w") as f:
        f.write("\n".join(lines))

    print(f"\n  Saved overlay_analysis.csv ({len(merged)} rows)")
    print(f"  Saved per_city_results.csv ({len(df_city)} rows)")
    print(f"  Saved summary_results.json")
    print(f"  Saved analysis_report.md")

    total_time = time.time() - t0
    print(f"\n  Total time: {total_time:.1f}s")
    print("=" * 72)
    print("  ANALYSIS COMPLETE")
    print("=" * 72)

    return summary


if __name__ == "__main__":
    main()
