"""
calibration_analysis.py
=======================
Analyze tail bracket mispricing in Kalshi LAX weather markets.

Key question: Are the 4-10% probability brackets systematically overpriced?
(Inspired by Polymarket trader 0xef98... who profits by selling overpriced tails)
"""

import pandas as pd
import numpy as np
from pathlib import Path

DATA = Path(__file__).parent.parent / "data" / "processed"
ROOT = Path(__file__).parent.parent


def load_all_brackets():
    """Load bracket-level data with T-24h prices and actual outcomes."""
    df_2025 = pd.read_csv(ROOT / "data" / "raw" / "kalshi_lax_t24h_prices.csv")
    df_2026 = pd.read_csv(ROOT / "data" / "raw" / "kalshi_lax_t24h_prices_2026.csv")
    df = pd.concat([df_2025[df_2025["event_date"] < "2026-01-01"], df_2026], ignore_index=True)

    # Load ACIS for ground truth
    acis = pd.read_csv(DATA / "acis_lax_daily.csv")
    acis["actual_temp"] = pd.to_numeric(acis["actual_temp"], errors="coerce")

    # Merge ground truth
    df["actual_temp"] = pd.to_numeric(df["actual_temp"], errors="coerce")
    df = df.merge(acis[["event_date", "actual_temp"]], on="event_date",
                  how="left", suffixes=("", "_acis"))
    df["actual_temp"] = df["actual_temp"].fillna(df["actual_temp_acis"])

    # Only keep rows with both T-24h prices and actual outcome
    df["t24h_midpoint"] = pd.to_numeric(df["t24h_midpoint"], errors="coerce")
    df["t24h_yes_bid"] = pd.to_numeric(df.get("t24h_yes_bid", 0), errors="coerce")
    df["t24h_yes_ask"] = pd.to_numeric(df.get("t24h_yes_ask", 0), errors="coerce")
    valid = df.dropna(subset=["t24h_midpoint", "actual_temp"]).copy()

    return valid


def determine_winners(df):
    """Determine if each bracket won (actual temp fell in that range)."""
    def bracket_won(row):
        t = row["actual_temp"]
        stype = row["strike_type"]
        floor_s = pd.to_numeric(row.get("floor_strike"), errors="coerce")
        cap_s = pd.to_numeric(row.get("cap_strike"), errors="coerce")

        if stype == "less":
            return 1 if t < cap_s else 0
        elif stype == "greater":
            return 1 if t >= floor_s else 0
        else:  # between
            return 1 if floor_s <= t < cap_s else 0

    df["won"] = df.apply(bracket_won, axis=1)
    df["market_prob"] = df["t24h_midpoint"]
    return df


def calibration_analysis(df):
    """Group by market-implied probability and check actual hit rate."""
    print("=" * 70)
    print("CALIBRATION ANALYSIS: Market Price vs Actual Hit Rate")
    print("=" * 70)

    bins = [0, 0.03, 0.05, 0.08, 0.10, 0.15, 0.20, 0.30, 0.40, 0.50, 1.0]
    labels = ["0-3%", "3-5%", "5-8%", "8-10%", "10-15%",
              "15-20%", "20-30%", "30-40%", "40-50%", "50-100%"]
    df["prob_bin"] = pd.cut(df["market_prob"], bins=bins, labels=labels, include_lowest=True)

    cal = df.groupby("prob_bin", observed=True).agg(
        n=("won", "count"),
        actual_hit_rate=("won", "mean"),
        mean_market_price=("market_prob", "mean"),
    ).reset_index()

    cal["edge"] = cal["mean_market_price"] - cal["actual_hit_rate"]
    cal["edge_pct"] = cal["edge"] / cal["mean_market_price"] * 100

    print(f"\n{'Bin':>10} {'N':>6} {'Market':>8} {'Actual':>8} {'Edge':>8} {'Edge%':>8}")
    print("-" * 52)
    for _, row in cal.iterrows():
        marker = " ***" if row["edge"] > 0.02 else ""
        marker = " <<<" if row["edge"] < -0.02 else marker
        print(f"{row['prob_bin']:>10} {row['n']:6.0f} {row['mean_market_price']:8.3f} "
              f"{row['actual_hit_rate']:8.3f} {row['edge']:+8.3f} {row['edge_pct']:+7.1f}%{marker}")

    print("\n*** = overpriced (sell these)")
    print("<<< = underpriced (buy these)")
    return cal


def tail_analysis(df):
    """Analyze tail brackets separately."""
    print("\n" + "=" * 70)
    print("TAIL BRACKET ANALYSIS: By Strike Type")
    print("=" * 70)

    for stype in ["less", "greater", "between"]:
        sub = df[df["strike_type"] == stype]
        if len(sub) == 0:
            continue
        avg_price = sub["market_prob"].mean()
        hit_rate = sub["won"].mean()
        edge = avg_price - hit_rate
        n = len(sub)
        # Binomial standard error
        se = np.sqrt(hit_rate * (1 - hit_rate) / n)
        z = edge / se if se > 0 else 0
        print(f"  {stype:>10}: N={n:4d}  avg_price={avg_price:.4f}  "
              f"hit_rate={hit_rate:.4f}  edge={edge:+.4f}  z={z:+.2f}")


def pnl_simulation(df):
    """Simulate P&L from systematically selling overpriced tails."""
    print("\n" + "=" * 70)
    print("P&L SIMULATION: Selling Tail Brackets at T-24h")
    print("=" * 70)

    strategies = [
        ("All tails (less + greater)", {"strike_type": ["less", "greater"]}, 0, 1),
        ("Tails priced 3-15%", {"strike_type": ["less", "greater"]}, 0.03, 0.15),
        ("Tails priced 3-10%", {"strike_type": ["less", "greater"]}, 0.03, 0.10),
        ("Tails priced 5-15%", {"strike_type": ["less", "greater"]}, 0.05, 0.15),
        ("All brackets priced 3-10%", None, 0.03, 0.10),
    ]

    for label, stype_filter, min_price, max_price in strategies:
        sub = df.copy()
        if stype_filter:
            sub = sub[sub["strike_type"].isin(stype_filter["strike_type"])]
        sub = sub[(sub["market_prob"] >= min_price) & (sub["market_prob"] <= max_price)]
        sub = sub.dropna(subset=["t24h_yes_bid"])

        if len(sub) == 0:
            print(f"\n  {label}: No trades")
            continue

        # P&L when SELLING YES:
        # Bracket loses (we win): collect bid price as profit
        # Bracket wins (we lose): pay (1 - bid_price) as loss
        sub = sub.copy()
        sub["pnl"] = sub.apply(
            lambda r: r["t24h_yes_bid"] if r["won"] == 0 else -(1 - r["t24h_yes_bid"]),
            axis=1,
        )

        cum_pnl = sub.sort_values("event_date")["pnl"].cumsum()
        win_rate = (sub["won"] == 0).mean()
        total_pnl = cum_pnl.iloc[-1]
        mean_pnl = sub["pnl"].mean()
        std_pnl = sub["pnl"].std()
        sharpe = mean_pnl / std_pnl * np.sqrt(365) if std_pnl > 0 else 0
        max_dd = (cum_pnl - cum_pnl.cummax()).min()

        print(f"\n  --- {label} ---")
        print(f"  Trades:         {len(sub)}")
        print(f"  Win rate:       {win_rate:.1%}")
        print(f"  Total P&L:      ${total_pnl * 100:.2f} (per $1 contracts)")
        print(f"  Mean P&L/trade: ${mean_pnl * 100:.4f}")
        print(f"  Sharpe (ann.):  {sharpe:.2f}")
        print(f"  Max drawdown:   ${max_dd * 100:.2f}")

        # Monthly breakdown
        sub_sorted = sub.sort_values("event_date").copy()
        sub_sorted["month"] = sub_sorted["event_date"].str[:7]
        monthly = sub_sorted.groupby("month").agg(
            trades=("pnl", "count"),
            pnl_sum=("pnl", "sum"),
            win_rate=("won", lambda x: (x == 0).mean()),
        )
        print(f"\n  Monthly P&L:")
        for month, row in monthly.iterrows():
            bar = "+" * int(max(0, row["pnl_sum"] * 100)) + "-" * int(max(0, -row["pnl_sum"] * 100))
            print(f"    {month}: ${row['pnl_sum']*100:+6.2f}  "
                  f"({row['trades']:.0f} trades, {row['win_rate']:.0%} win)  {bar}")


def main():
    print("Loading bracket data...")
    df = load_all_brackets()
    print(f"Total valid bracket-days: {len(df)}")
    print(f"Unique event dates: {df['event_date'].nunique()}")

    df = determine_winners(df)
    print(f"Overall win rate: {df['won'].mean():.3f} (expect ~0.167 for 6 brackets)")

    calibration_analysis(df)
    tail_analysis(df)
    pnl_simulation(df)


if __name__ == "__main__":
    main()



