"""
Verify bracket_won logic and simulate buying NO on all between brackets.
Split into 2025 (train) and 2026 (holdout) to check if edge persists OOS.
"""
import pandas as pd
import numpy as np
from pathlib import Path

ROOT = Path(__file__).parent.parent
DATA = ROOT / "data" / "processed"

# Load data
df_2025 = pd.read_csv(ROOT / "data" / "raw" / "kalshi_lax_t24h_prices.csv")
df_2026 = pd.read_csv(ROOT / "data" / "raw" / "kalshi_lax_t24h_prices_2026.csv")
df = pd.concat([df_2025[df_2025["event_date"] < "2026-01-01"], df_2026], ignore_index=True)

acis = pd.read_csv(DATA / "acis_lax_daily.csv")
acis["actual_temp"] = pd.to_numeric(acis["actual_temp"], errors="coerce")
df["actual_temp"] = pd.to_numeric(df["actual_temp"], errors="coerce")
df = df.merge(acis[["event_date","actual_temp"]], on="event_date", how="left", suffixes=("","_acis"))
df["actual_temp"] = df["actual_temp"].fillna(df["actual_temp_acis"])
df["t24h_midpoint"] = pd.to_numeric(df["t24h_midpoint"], errors="coerce")
df["t24h_yes_bid"] = pd.to_numeric(df.get("t24h_yes_bid", pd.Series(dtype=float)), errors="coerce")
df["t24h_yes_ask"] = pd.to_numeric(df.get("t24h_yes_ask", pd.Series(dtype=float)), errors="coerce")
df["floor_strike"] = pd.to_numeric(df["floor_strike"], errors="coerce")
df["cap_strike"] = pd.to_numeric(df["cap_strike"], errors="coerce")

valid = df.dropna(subset=["t24h_midpoint","actual_temp"]).copy()

# ============================================================
# STEP 1: Verify bracket logic by checking that exactly 1 bracket
#          wins per event
# ============================================================
def bracket_won(row):
    t = row["actual_temp"]
    stype = row["strike_type"]
    f = row["floor_strike"]
    c = row["cap_strike"]
    if stype == "less":
        return 1 if t < c else 0
    elif stype == "greater":
        return 1 if t >= f else 0
    else:
        return 1 if f <= t < c else 0

valid["won"] = valid.apply(bracket_won, axis=1)

# Check: does exactly 1 bracket win per event?
wins_per_event = valid.groupby("event_date")["won"].sum()
print("=== BRACKET LOGIC VERIFICATION ===")
print(f"Events with exactly 1 winner: {(wins_per_event == 1).sum()}")
print(f"Events with 0 winners:        {(wins_per_event == 0).sum()}")
print(f"Events with 2+ winners:       {(wins_per_event > 1).sum()}")

# Show the 0-winner events to debug
if (wins_per_event == 0).sum() > 0:
    bad_dates = wins_per_event[wins_per_event == 0].index[:5]
    print(f"\nSample 0-winner events:")
    for d in bad_dates:
        sub = valid[valid["event_date"] == d]
        print(f"\n  Date: {d}  actual_temp: {sub['actual_temp'].iloc[0]}")
        for _, r in sub.iterrows():
            print(f"    {r['strike_type']:>10}  floor={r['floor_strike']}  cap={r['cap_strike']}  "
                  f"won={r['won']}  price={r['t24h_midpoint']:.4f}")

# Also check the Kalshi "result" column to cross-validate
if "result" in valid.columns:
    valid["kalshi_won"] = valid["result"].apply(lambda x: 1 if x == "yes" else (0 if x == "no" else np.nan))
    both_valid = valid.dropna(subset=["kalshi_won"])
    if len(both_valid) > 0:
        agree = (both_valid["won"] == both_valid["kalshi_won"]).mean()
        print(f"\nCross-check with Kalshi 'result' column: {agree:.1%} agreement ({len(both_valid)} rows)")

# ============================================================
# STEP 2: Buy NO on ALL between brackets â€” train vs holdout
# ============================================================
print("\n" + "="*60)
print("BUY NO ON BETWEEN BRACKETS: Train vs Holdout")
print("="*60)

between = valid[valid["strike_type"] == "between"].copy()

# When buying NO at T-24h:
# NO price = 1 - yes_bid (you buy NO at the ask, which is 1 - yes_bid in Kalshi's system)
# Actually: on Kalshi, to buy NO you pay (1 - yes_bid). If bracket loses you get $1.
# Profit if bracket loses: yes_bid
# Loss if bracket wins: (1 - yes_bid)
between["no_price"] = 1 - between["t24h_yes_bid"]
between["pnl"] = between.apply(
    lambda r: r["t24h_yes_bid"] if r["won"] == 0 else -r["no_price"],
    axis=1
)

for period_name, period_df in [
    ("2025 (Train)", between[between["event_date"] < "2026-01-01"]),
    ("2026 (Holdout)", between[between["event_date"] >= "2026-01-01"]),
    ("Full Dataset", between),
]:
    period_df = period_df.dropna(subset=["pnl"])
    if len(period_df) == 0:
        print(f"\n  {period_name}: No data")
        continue
    
    n = len(period_df)
    win_rate = (period_df["won"] == 0).mean()
    tot_pnl = period_df["pnl"].sum()
    mean_pnl = period_df["pnl"].mean()
    std_pnl = period_df["pnl"].std()
    sharpe = mean_pnl / std_pnl * np.sqrt(365) if std_pnl > 0 else 0
    
    avg_mkt = period_df["t24h_midpoint"].mean()
    actual_hit = period_df["won"].mean()
    
    print(f"\n  --- {period_name} ---")
    print(f"  Trades:          {n}")
    print(f"  Avg mkt price:   {avg_mkt:.4f} ({avg_mkt*100:.1f}%)")
    print(f"  Actual hit rate: {actual_hit:.4f} ({actual_hit*100:.1f}%)")
    print(f"  Edge:            {(avg_mkt - actual_hit)*100:+.1f}pp")
    print(f"  Win rate:        {win_rate:.1%}")
    print(f"  Total P&L:       ${tot_pnl*100:.2f}")
    print(f"  Mean P&L/trade:  ${mean_pnl*100:.4f}")
    print(f"  Sharpe (ann.):   {sharpe:.2f}")

# ============================================================
# STEP 3: By bracket position (center vs edge of interior)
# ============================================================
print("\n" + "="*60)
print("BY BRACKET POSITION")
print("="*60)

# For each event, rank the between brackets by price (highest = center)
def rank_brackets(group):
    group = group.sort_values("t24h_midpoint", ascending=False)
    group["bracket_rank"] = range(1, len(group) + 1)
    return group

between_ranked = between.groupby("event_date", group_keys=False).apply(rank_brackets)

for rank in [1, 2, 3, 4]:
    sub = between_ranked[between_ranked["bracket_rank"] == rank].dropna(subset=["pnl"])
    if len(sub) == 0:
        continue
    label = {1: "Most likely", 2: "2nd likely", 3: "3rd likely", 4: "Least likely"}
    print(f"\n  Rank {rank} ({label.get(rank, '')}): N={len(sub)}  "
          f"avg_price={sub['t24h_midpoint'].mean():.3f}  "
          f"hit={sub['won'].mean():.3f}  "
          f"edge={sub['t24h_midpoint'].mean() - sub['won'].mean():+.3f}  "
          f"P&L=${sub['pnl'].sum()*100:.2f}")




