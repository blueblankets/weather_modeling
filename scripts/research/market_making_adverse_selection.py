"""
market_making_adverse_selection.py
===================================
Analyze collected fill-tracking data for adverse selection patterns.

Adverse selection definition: After a virtual maker fill, does the
market price move against us (i.e. the filled level disappears,
spread widens, or the price continues past our fill)?

Data sources: data/market_making/*_fill_tracking_*.csv

Usage:
  .venv/Scripts/python.exe scripts/research/market_making_adverse_selection.py

Output:
  - Console summary with adverse selection metrics
  - Full report saved to reports/research/market_making/
"""

import json
import sys
from pathlib import Path
from collections import defaultdict

import pandas as pd
import numpy as np

ROOT = Path(__file__).parent.parent.parent
MM_DIR = ROOT / "data" / "market_making"
REPORT_DIR = ROOT / "reports" / "research" / "market_making"
REPORT_DIR.mkdir(parents=True, exist_ok=True)


def load_all_fill_tracking():
    """Load and concatenate all fill_tracking CSV files."""
    dfs = []
    for f in sorted(MM_DIR.glob("*fill_tracking*.csv")):
        try:
            df = pd.read_csv(f)
            df["_source_file"] = f.name
            dfs.append(df)
        except Exception as e:
            print(f"  Skipping {f.name}: {e}", file=sys.stderr)
    if not dfs:
        print("No fill_tracking CSV files found.", file=sys.stderr)
        return pd.DataFrame()
    return pd.concat(dfs, ignore_index=True)


def analyze_fills(df):
    """Comprehensive adverse selection analysis."""
    print("=" * 60)
    print("MARKET MAKING — ADVERSE SELECTION ANALYSIS")
    print("=" * 60)

    print(f"\nTotal fill tracking observations: {len(df)}")

    # Basic stats
    fill_count = df["filled"].sum() if "filled" in df.columns else 0
    total = len(df)
    fill_rate = fill_count / total if total > 0 else 0
    print(f"  Fills: {fill_count}/{total} ({fill_rate*100:.1f}%)")

    # By series
    if "series_ticker" in df.columns:
        print("\n--- By Series ---")
        for series, grp in df.groupby("series_ticker"):
            fills = grp["filled"].sum() if "filled" in grp.columns else 0
            print(f"  {series}: {fills}/{len(grp)} fills ({fills/len(grp)*100:.1f}%)")

    # Adverse selection: spread change after fill
    print("\n--- Spread Changes After Potential Fill ---")
    if "spread_change_bps" in df.columns:
        spread_col = "spread_change_bps"

        # Overall stats
        mean_change = df[spread_col].mean()
        median_change = df[spread_col].median()
        widening_pct = (df[spread_col] > 0).mean() * 100
        narrowing_pct = (df[spread_col] < 0).mean() * 100
        print(f"  Mean spread change: {mean_change:+.1f} bps")
        print(f"  Median spread change: {median_change:+.1f} bps")
        print(f"  Spread widened: {widening_pct:.1f}%")
        print(f"  Spread narrowed: {narrowing_pct:.1f}%")

        # Fills only (where level disappeared or bid crossed)
        if "level_disappeared" in df.columns:
            fills_only = df[df["level_disappeared"] == True]
            if len(fills_only) > 0:
                mean_fill = fills_only[spread_col].mean()
                print(f"\n  Where level DISAPPEARED ({len(fills_only)} obs):")
                print(f"    Mean spread change: {mean_fill:+.1f} bps")
                print(f"    Widening: {(fills_only[spread_col] > 0).mean()*100:.1f}%")

        if "bid_crossed" in df.columns:
            bid_cross = df[df["bid_crossed"] == True]
            if len(bid_cross) > 0:
                mean_bid = bid_cross[spread_col].mean()
                print(f"\n  Where BID CROSSED ({len(bid_cross)} obs):")
                print(f"    Mean spread change: {mean_bid:+.1f} bps")

    # Price impact analysis
    print("\n--- Price Impact After Fill ---")
    if "prior_bid" in df.columns and "current_bid" in df.columns:
        df["bid_change"] = (df["current_bid"] - df["prior_bid"]).astype(float)
        df["ask_change"] = (df["current_ask"] - df["prior_ask"]).astype(float)

        mean_bid_change = df["bid_change"].mean()
        mean_ask_change = df["ask_change"].mean()
        print(f"  Mean bid change: {mean_bid_change:+.3f}")
        print(f"  Mean ask change: {mean_ask_change:+.3f}")

        adverse_bid = (df["bid_change"] < -0.01).sum()
        adverse_ask = (df["ask_change"] > 0.01).sum()
        print(f"  Bid moved down >1¢: {adverse_bid}/{len(df)} ({adverse_bid/len(df)*100:.1f}%)")
        print(f"  Ask moved up >1¢: {adverse_ask}/{len(df)} ({adverse_ask/len(df)*100:.1f}%)")

    # Simulated PnL
    print("\n--- Simulated PnL Summary ---")
    pnl_cols = [c for c in df.columns if "pnl" in c.lower() or "pnl" in c.lower()]
    if pnl_cols:
        for c in pnl_cols:
            if df[c].dtype in (np.float64, np.int64, np.float32):
                valid = df[c].dropna()
                if len(valid) > 0:
                    print(f"  {c}: mean={valid.mean():+.3f}, median={valid.median():+.3f}, "
                          f"min={valid.min():+.3f}, max={valid.max():+.3f}, "
                          f"pos={(valid>0).sum()}/{len(valid)} ({(valid>0).mean()*100:.1f}%)")

    # Time-of-day patterns
    if "timestamp" in df.columns:
        print("\n--- Time-of-Day Patterns ---")
        try:
            df["ts"] = pd.to_datetime(df["timestamp"])
            df["hour"] = df["ts"].dt.hour
            for hour, grp in sorted(df.groupby("hour")):
                print(f"  Hour {hour:02d}Z: {len(grp)} obs")
        except Exception:
            pass

    # Generate summary JSON
    summary = {
        "total_observations": len(df),
        "fill_count": int(fill_count),
        "fill_rate_pct": round(fill_rate * 100, 1),
        "mean_spread_change_bps": round(float(mean_change), 2) if "spread_change_bps" in df.columns else None,
        "pct_spread_widened": round(float(widening_pct), 1) if "spread_change_bps" in df.columns else None,
        "mean_bid_change": round(float(mean_bid_change), 4) if "prior_bid" in df.columns else None,
        "mean_ask_change": round(float(mean_ask_change), 4) if "prior_ask" in df.columns else None,
    }

    # Save
    ts = pd.Timestamp.now().strftime("%Y%m%d_%H%M%S")
    report_path = REPORT_DIR / f"adverse_selection_{ts}.json"
    with open(report_path, "w") as f:
        json.dump(summary, f, indent=2)
    print(f"\nReport saved: {report_path}")

    # Save full analysis
    analysis_path = REPORT_DIR / f"adverse_selection_{ts}.csv"
    df.to_csv(analysis_path, index=False)
    print(f"Full data: {analysis_path}")

    return summary


def main():
    df = load_all_fill_tracking()
    if df.empty:
        print("No fill tracking data found. Run market_making_simulator.py first.")
        return

    # Also load simulator CSV output
    sim_files = sorted(MM_DIR.glob("mm_sim_*.csv"))
    if sim_files:
        latest_sim = sim_files[-1]
        sim_df = pd.read_csv(latest_sim)
        print(f"\nLoaded simulator output: {latest_sim.name} ({len(sim_df)} rows)")

        # Inside-spread analysis from sim
        if "is_entry" in sim_df.columns:
            is_trades = sim_df[sim_df["is_entry"].notna() & (sim_df["is_entry"] > 0)]
            print(f"\nInside-spread trades in sim: {len(is_trades)}")
            if len(is_trades) > 0 and "is_net_pnl" in sim_df.columns:
                print(f"  Mean net PnL: ${sim_df['is_net_pnl'].mean():+.3f}")
                print(f"  Win rate: {(sim_df['is_net_pnl'] > 0).mean()*100:.1f}%")

    analyze_fills(df)


if __name__ == "__main__":
    main()
