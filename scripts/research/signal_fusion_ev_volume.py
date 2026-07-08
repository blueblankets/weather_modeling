"""
signal_fusion_ev_volume.py
==========================
New Direction experiment: Test whether the rolling Ridge EV pipeline and
pure-market buy_highest_vol bracket selection produce ORTHOGONAL signals.
"""

import json
import sys
import warnings
from pathlib import Path
from collections import defaultdict
import numpy as np
import pandas as pd
from scipy import stats as sp_stats

warnings.filterwarnings("ignore")
np.random.seed(42)

ROOT = Path(__file__).resolve().parent.parent.parent
MARKET_DATA = ROOT / "data" / "processed" / "kalshi_allcities_t24h_2026_with_ground_truth.csv"
EV_DATA = ROOT / "reports" / "research" / "rolling_ridge_ev_backtest" / "rolling_ridge_ev_latest.csv"
OUT_DIR = ROOT / "reports" / "research" / "signal_fusion_ev_volume"
OUT_DIR.mkdir(parents=True, exist_ok=True)

KALSHI_FEE_RATE = 0.005
CORE_13_CITIES = {
    "Los Angeles": "KLAX", "Miami": "KMIA", "Atlanta": "KATL",
    "Boston": "KBOS", "Washington DC": "KDCA", "New York City": "KNYC",
    "Phoenix": "KPHX", "San Francisco": "KSFO", "Philadelphia": "KPHL",
    "Houston": "KHOU", "Denver": "KDEN", "Seattle": "KSEA",
    "Chicago": "KORD",
}
STATION_TO_CITY = {v: k for k, v in CORE_13_CITIES.items()}


def main():
    print("=" * 70)
    print("SIGNAL FUSION: EV PIPELINE + PURE-MARKET BRACKET SELECTION")
    print("=" * 70)

    # === Load data ===
    print("\n--- Loading market data ---")
    df_market = pd.read_csv(MARKET_DATA)
    df_market = df_market[df_market["city"].isin(CORE_13_CITIES.keys())].copy()
    df_market["event_date"] = pd.to_datetime(df_market["event_date"])
    df_market["t24h_yes_bid"] = pd.to_numeric(df_market["t24h_yes_bid"], errors="coerce")
    df_market["t24h_yes_ask"] = pd.to_numeric(df_market["t24h_yes_ask"], errors="coerce")
    df_market["t24h_midpoint"] = pd.to_numeric(df_market["t24h_midpoint"], errors="coerce")
    df_market["total_volume"] = pd.to_numeric(df_market["total_volume"], errors="coerce").fillna(0)
    df_market["spread"] = df_market["t24h_yes_ask"] - df_market["t24h_yes_bid"]
    print(f"  Market data: {len(df_market)} rows for {df_market['city'].nunique()} cities")

    print("\n--- Loading EV pipeline data ---")
    df_ev = pd.read_csv(EV_DATA)
    df_ev["event_date"] = pd.to_datetime(df_ev["event_date"])
    df_ev_trades = df_ev[df_ev["tradable"] == True].copy()
    print(f"  EV trades: {len(df_ev_trades)} rows")

    # === Compute buy_highest_vol signal ===
    print("\n--- Computing buy_highest_vol ---")
    max_vol_idx = df_market.groupby("event_ticker")["total_volume"].idxmax()
    df_hv = df_market.loc[max_vol_idx, [
        "event_ticker", "city", "event_date", "bracket_ticker",
        "t24h_yes_bid", "t24h_yes_ask", "t24h_midpoint", "total_volume",
        "spread", "result", "actual_temp",
    ]].copy()
    
    maker_pnls = []
    for _, row in df_hv.iterrows():
        entry_price = row["t24h_yes_ask"] if pd.notna(row["t24h_yes_ask"]) and row["t24h_yes_ask"] > 0 else row["t24h_midpoint"]
        if pd.isna(entry_price) or entry_price <= 0:
            entry_price = 0.01
        if row["result"] == "yes":
            pnl = (1 - entry_price) - entry_price * KALSHI_FEE_RATE
        else:
            pnl = -entry_price - entry_price * KALSHI_FEE_RATE
        maker_pnls.append(pnl)
    
    df_hv["volume_maker_pnl"] = maker_pnls
    df_hv["won"] = (df_hv["result"] == "yes").astype(int)
    
    volume_total_pnl = df_hv["volume_maker_pnl"].sum()
    volume_n_trades = len(df_hv)
    volume_avg_pnl = df_hv["volume_maker_pnl"].mean()
    volume_wr = df_hv["won"].mean()
    print(f"  Trades: {volume_n_trades}, PnL: ${volume_total_pnl:+.2f}, Avg: ${volume_avg_pnl:+.4f}, WR: {volume_wr:.1%}")

    # === Compute EV pipeline summary by event ===
    print("\n--- Computing EV pipeline event summary ---")
    ev_by_event = df_ev_trades.groupby(["city", "event_date", "event_ticker"]).agg({
        "bracket_ticker": list,
        "maker_pnl": list,
        "midpoint": list,
        "spread": list,
        "ridge_pred_f": "first",
        "actual_temp": "first",
    }).reset_index()
    ev_by_event["ev_total_pnl"] = ev_by_event["maker_pnl"].apply(sum)
    ev_by_event["ev_n_trades"] = ev_by_event["bracket_ticker"].apply(len)
    ev_total_pnl_all = ev_by_event["ev_total_pnl"].sum()
    print(f"  Events with EV trades: {len(ev_by_event)}")
    print(f"  Total EV PnL: ${ev_total_pnl_all:+.2f}")
    print(f"  Total EV trades: {ev_by_event['ev_n_trades'].sum()}")

    # === Merge: both signals ===
    print("\n--- Signal overlap analysis ---")
    df_hv["city_code"] = df_hv["city"].map(CORE_13_CITIES)
    
    merged = pd.merge(
        df_hv[["event_ticker", "city_code", "bracket_ticker", "volume_maker_pnl", "won"]],
        ev_by_event[["event_ticker", "bracket_ticker", "ev_total_pnl", "ev_n_trades", "maker_pnl"]],
        on="event_ticker", how="inner", suffixes=("_vol", "_ev")
    )
    print(f"  Events where BOTH signals fire: {len(merged)}")
    
    overlap_flags = []
    for _, row in merged.iterrows():
        overlap_flags.append(row["bracket_ticker_vol"] in row["bracket_ticker_ev"])
    merged["overlap"] = overlap_flags
    overlap_rate = merged["overlap"].mean()
    print(f"  Overlap rate: {merged['overlap'].sum()}/{len(merged)} = {overlap_rate:.1%}")
    
    # Per-city overlap
    print(f"\n  Per-city overlap:")
    city_grp = merged.groupby("city_code")
    for city_code, grp in sorted(city_grp):
        ov = grp["overlap"].mean()
        n = len(grp)
        v_pnl = grp["volume_maker_pnl"].sum()
        e_pnl = grp["ev_total_pnl"].sum()
        print(f"    {STATION_TO_CITY.get(city_code, city_code):15s} ({city_code}): "
              f"overlap={ov:.1%} ({n} events), vol=${v_pnl:+.2f}, ev=${e_pnl:+.2f}")

    # === Events where ONLY one signal fires ===
    vol_only = df_hv[~df_hv["event_ticker"].isin(ev_by_event["event_ticker"])]
    ev_only = ev_by_event[~ev_by_event["event_ticker"].isin(df_hv["event_ticker"])]
    
    vol_only_pnl = vol_only["volume_maker_pnl"].sum() if len(vol_only) > 0 else 0
    ev_only_pnl = ev_only["ev_total_pnl"].sum() if len(ev_only) > 0 else 0
    
    # === Combined PnL ===
    print(f"\n  {'='*50}")
    print(f"  PnL BREAKDOWN")
    print(f"  {'='*50}")
    print(f"  Volume-only events: {len(vol_only)} × ${vol_only_pnl:+.2f}")
    print(f"  EV-only events:     {len(ev_only)} × ${ev_only_pnl:+.2f}")
    
    # Combined: for each both-signal event, add volume PnL only if NOT overlapping with EV
    combined_pnls = []
    for _, row in merged.iterrows():
        if row["overlap"]:
            combined = sum(row["maker_pnl"])  # volume bracket already in EV list
        else:
            combined = sum(row["maker_pnl"]) + row["volume_maker_pnl"]
        combined_pnls.append(combined)
    
    both_combined = sum(combined_pnls)
    both_vol_pnl = merged["volume_maker_pnl"].sum()
    both_ev_pnl = merged["ev_total_pnl"].sum()
    
    total_combined = vol_only_pnl + ev_only_pnl + both_combined
    total_vol_standalone = vol_only_pnl + both_vol_pnl
    total_ev_standalone = ev_only_pnl + both_ev_pnl
    
    print(f"  Both-signal events: {len(merged)}")
    print(f"    Volume PnL:   ${both_vol_pnl:+.2f}")
    print(f"    EV PnL:       ${both_ev_pnl:+.2f}")
    print(f"    Combined:     ${both_combined:+.2f}")
    print(f"  ─────────────────────────────────────")
    print(f"  TOTAL COMBINED PnL: ${total_combined:+.2f}")
    print(f"  ─────────────────────────────────────")
    print(f"  buy_highest_vol alone: ${total_vol_standalone:+.2f}")
    print(f"  EV pipeline alone:     ${total_ev_standalone:+.2f}")
    print(f"  Combined:              ${total_combined:+.2f}")
    best = max(total_vol_standalone, total_ev_standalone)
    delta = total_combined - best
    print(f"  Δ vs best:             ${delta:+.2f} ({delta/best*100:+.1f}%)")

    # === Agreement analysis ===
    print(f"\n  {'='*50}")
    print(f"  AGREEMENT ANALYSIS")
    print(f"  {'='*50}")
    overlapping = merged[merged["overlap"]]
    non_overlapping = merged[~merged["overlap"]]
    
    if len(overlapping) > 0 and len(non_overlapping) > 0:
        for group_name, grp in [("Agree (same bracket)", overlapping), ("Disagree (diff bracket)", non_overlapping)]:
            print(f"  {group_name}: {len(grp)} events")
            print(f"    Volume avg PnL: ${grp['volume_maker_pnl'].mean():+.4f}")
            print(f"    EV avg PnL:     ${grp['ev_total_pnl'].mean():+.4f}")
        
        t_stat, p_val = sp_stats.ttest_ind(
            overlapping["volume_maker_pnl"], non_overlapping["volume_maker_pnl"], equal_var=False
        )
        print(f"  Volume PnL t-test: t={t_stat:.3f}, p={p_val:.4f}")
        
        t_stat2, p_val2 = sp_stats.ttest_ind(
            overlapping["ev_total_pnl"], non_overlapping["ev_total_pnl"], equal_var=False
        )
        print(f"  EV PnL t-test: t={t_stat2:.3f}, p={p_val2:.4f}")
    
    # === Which bracket type does each signal select? ===
    print(f"\n  {'='*50}")
    print(f"  BRACKET TYPE ANALYSIS")
    print(f"  {'='*50}")
    
    # For buy_highest_vol, what rank bracket does it tend to pick?
    def get_strike(ticker):
        try:
            parts = ticker.split("-")
            for p in parts:
                if p.startswith("T") and not any(c.isalpha() for c in p[1:]):
                    return float(p[1:])
            for p in parts:
                if p.startswith("B"):
                    temp_part = p[1:].split(".")[0]
                    if temp_part.replace("-","").isdigit():
                        return float(".".join(p[1:].split(".")[:2]))
        except:
            return None
    
    # Get bracket rank within event for volume-selected brackets
    df_market["strike_temp"] = df_market["bracket_ticker"].apply(get_strike)
    df_market = df_market.sort_values(["event_ticker", "strike_temp"])
    
    # Rank brackets within event
    df_market["bracket_rank"] = df_market.groupby("event_ticker").cumcount() + 1
    df_market["n_brackets"] = df_market.groupby("event_ticker")["bracket_ticker"].transform("count")
    df_market["bracket_rank_norm"] = df_market["bracket_rank"] / df_market["n_brackets"]
    
    # For volume-selected brackets, what rank?
    hv_ranks = df_hv.merge(
        df_market[["event_ticker", "bracket_ticker", "bracket_rank", "n_brackets", "bracket_rank_norm"]],
        on=["event_ticker", "bracket_ticker"]
    )
    print(f"\n  buy_highest_vol bracket rank distribution:")
    print(f"    Mean rank: {hv_ranks['bracket_rank'].mean():.1f}/{hv_ranks['n_brackets'].mean():.0f}")
    print(f"    Top 2 (closest to center): {(hv_ranks['bracket_rank'] <= 2).mean():.1%}")
    print(f"    Bottom 2 (tails): {(hv_ranks['bracket_rank'] >= hv_ranks['n_brackets'] - 1).mean():.1%}")
    
    # For EV pipeline brackets, what rank?
    ev_ranks = df_ev_trades.merge(
        df_market[["event_ticker", "bracket_ticker", "bracket_rank", "n_brackets", "bracket_rank_norm"]],
        on=["event_ticker", "bracket_ticker"]
    )
    if len(ev_ranks) > 0:
        print(f"\n  EV pipeline bracket rank distribution:")
        print(f"    Mean rank: {ev_ranks['bracket_rank'].mean():.1f}/{ev_ranks['n_brackets'].mean():.0f}")
        print(f"    Top 2 (closest to center): {(ev_ranks['bracket_rank'] <= 2).mean():.1%}")
        print(f"    Bottom 2 (tails): {(ev_ranks['bracket_rank'] >= ev_ranks['n_brackets'] - 1).mean():.1%}")
    
    # === Save outputs ===
    print(f"\n  {'='*50}")
    print(f"  SAVING OUTPUTS")
    print(f"  {'='*50}")
    
    # Combined PnL per event
    results_df = merged[["event_ticker", "city_code", "bracket_ticker_vol", "bracket_ticker_ev",
                          "volume_maker_pnl", "ev_total_pnl", "overlap"]].copy()
    results_df["combined_pnl"] = combined_pnls
    results_df.to_csv(OUT_DIR / "combined_pnl.csv", index=False)
    print(f"  Saved combined_pnl.csv ({len(results_df)} rows)")
    
    # City overlap summary
    city_summary = city_grp.agg(
        n_events=("overlap", "count"),
        overlap_count=("overlap", "sum"),
        volume_pnl=("volume_maker_pnl", "sum"),
        ev_pnl=("ev_total_pnl", "sum"),
    )
    city_summary["overlap_rate"] = city_summary["overlap_count"] / city_summary["n_events"]
    city_summary.to_csv(OUT_DIR / "city_overlap.csv")
    print(f"  Saved city_overlap.csv")
    
    # Top-level summary
    summary = {
        "standalone_volume_pnl": round(total_vol_standalone, 2),
        "standalone_ev_pnl": round(total_ev_standalone, 2),
        "combined_pnl": round(total_combined, 2),
        "improvement_vs_best": round(delta, 2),
        "improvement_pct": round((total_combined / best - 1) * 100, 1),
        "n_both_events": len(merged),
        "overlap_rate": round(overlap_rate, 4),
        "n_overlap_events": int(merged["overlap"].sum()),
        "n_volume_only_events": len(vol_only),
        "n_ev_only_events": len(ev_only),
        "overlap_vol_avg_pnl": round(overlapping["volume_maker_pnl"].mean(), 4) if len(overlapping) > 0 else 0,
        "overlap_ev_avg_pnl": round(overlapping["ev_total_pnl"].mean(), 4) if len(overlapping) > 0 else 0,
        "non_overlap_vol_avg_pnl": round(non_overlapping["volume_maker_pnl"].mean(), 4) if len(non_overlapping) > 0 else 0,
        "non_overlap_ev_avg_pnl": round(non_overlapping["ev_total_pnl"].mean(), 4) if len(non_overlapping) > 0 else 0,
    }
    with open(OUT_DIR / "summary.json", "w") as f:
        json.dump(summary, f, indent=2)
    print(f"  Saved summary.json")
    
    # === Falsification assessment ===
    print(f"\n  {'='*50}")
    print(f"  FALSIFICATION ASSESSMENT")
    print(f"  {'='*50}")
    print(f"  F1: Overlap < 30%? {overlap_rate:.1%} {'✅ PASS' if overlap_rate < 0.30 else '❌ FAIL'} (target: < 30%)")
    print(f"  F2: Combined > best +$15? Δ=${delta:+.2f} {'✅ PASS' if delta > 15 else '❌ FAIL'} (target: +$15)")
    print(f"  F3: Combined >= EV alone? ${total_combined:.2f} >= ${total_ev_standalone:.2f} {'✅ PASS' if total_combined >= total_ev_standalone else '❌ FAIL'}")
    print(f"  F4: Per-city overlap varies? std={city_summary['overlap_rate'].std():.3f} {'✅ PASS' if city_summary['overlap_rate'].std() > 0.10 else '⚠️ MARGINAL'} (target: std > 0.10)")
    if len(overlapping) > 0 and len(non_overlapping) > 0:
        print(f"  F5: Agreement events have higher PnL? p={p_val:.4f} {'✅ CONFIRMED' if p_val < 0.05 else '❌ NOT CONFIRMED'} (target: p < 0.05)")
    
    print(f"\n  {'='*70}")
    print(f"  ANALYSIS COMPLETE")
    print(f"  {'='*70}")


if __name__ == "__main__":
    main()
