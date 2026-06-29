"""
calibration_v2.py
=================
Fixed calibration analysis using Kalshi's own 'result' column as ground truth.
Includes full data verification, calibration table, and P&L backtest.
"""
import pandas as pd
import numpy as np
from pathlib import Path

DATA = Path(__file__).parent.parent / "data" / "processed"
ROOT = Path(__file__).parent.parent

# ============================================================
# STEP 1: Load and inspect raw data
# ============================================================
print("=" * 70)
print("STEP 1: LOADING AND INSPECTING DATA")
print("=" * 70)

df1 = pd.read_csv(ROOT / "data" / "raw" / "kalshi_lax_t24h_prices.csv")
df2 = pd.read_csv(ROOT / "data" / "raw" / "kalshi_lax_t24h_prices_2026.csv")
df = pd.concat([df1[df1["event_date"] < "2026-01-01"], df2], ignore_index=True)

print(f"Total rows: {len(df)}")
print(f"Columns: {list(df.columns)}")
print(f"\nresult value counts:")
print(df["result"].value_counts(dropna=False).to_string())
print(f"\nstrike_type value counts:")
print(df["strike_type"].value_counts(dropna=False).to_string())

# Numeric conversions
df["t24h_midpoint"] = pd.to_numeric(df["t24h_midpoint"], errors="coerce")
df["t24h_yes_bid"] = pd.to_numeric(df.get("t24h_yes_bid", pd.Series(dtype=float)), errors="coerce")
df["t24h_yes_ask"] = pd.to_numeric(df.get("t24h_yes_ask", pd.Series(dtype=float)), errors="coerce")
df["floor_strike"] = pd.to_numeric(df["floor_strike"], errors="coerce")
df["cap_strike"] = pd.to_numeric(df["cap_strike"], errors="coerce")

# Load ACIS for ground truth temps
acis = pd.read_csv(DATA / "acis_lax_daily.csv")
acis["actual_temp"] = pd.to_numeric(acis["actual_temp"], errors="coerce")
df = df.merge(acis[["event_date", "actual_temp"]], on="event_date", how="left", suffixes=("", "_acis"))
if "actual_temp_acis" in df.columns:
    df["actual_temp"] = pd.to_numeric(df["actual_temp"], errors="coerce")
    df["actual_temp"] = df["actual_temp"].fillna(df["actual_temp_acis"])

# ============================================================
# STEP 2: Determine winners using Kalshi 'result' column
# ============================================================
print("\n" + "=" * 70)
print("STEP 2: WINNER DETERMINATION")
print("=" * 70)

# Use Kalshi's own result column as primary source
df["won"] = (df["result"] == "yes").astype(float)

# For rows where result is missing, fall back to manual computation
missing_result = df["result"].isna() | ~df["result"].isin(["yes", "no"])
print(f"Rows with Kalshi result: {(~missing_result).sum()}")
print(f"Rows missing result:     {missing_result.sum()}")

if missing_result.sum() > 0:
    # Manual fallback for missing results
    def manual_bracket_won(row):
        t = row["actual_temp"]
        if pd.isna(t):
            return np.nan
        stype = str(row["strike_type"]).strip().lower()
        f = row["floor_strike"]
        c = row["cap_strike"]
        
        # Parse from ticker if strike_type is missing
        ticker = str(row.get("bracket_ticker", ""))
        if stype == "nan" or stype == "":
            if "-B" in ticker:  # between bracket
                stype = "between"
            elif "-T" in ticker:  # greater than
                stype = "greater"
            elif "-LO" in ticker or ticker.endswith("Lo"):
                stype = "less"
        
        if stype == "less":
            return 1.0 if t < c else 0.0
        elif stype == "greater":
            return 1.0 if t >= f else 0.0
        elif stype == "between":
            if pd.notna(f) and pd.notna(c):
                return 1.0 if f <= t < c else 0.0
        return np.nan
    
    df.loc[missing_result, "won"] = df.loc[missing_result].apply(manual_bracket_won, axis=1)

# Filter to rows with valid prices AND known outcome
valid = df.dropna(subset=["t24h_midpoint", "won"]).copy()
valid["market_prob"] = valid["t24h_midpoint"]

print(f"\nUsable rows (price + outcome): {len(valid)}")
print(f"Unique dates: {valid['event_date'].nunique()}")

# Verify exactly 1 winner per event
wins_per_event = valid.groupby("event_date")["won"].sum()
print(f"\nWinners per event:")
print(f"  Exactly 1: {(wins_per_event == 1).sum()}")
print(f"  Zero:      {(wins_per_event == 0).sum()}")
print(f"  2+:        {(wins_per_event > 1).sum()}")

# Drop events without exactly 1 winner (bad data)
good_events = wins_per_event[wins_per_event == 1].index
valid = valid[valid["event_date"].isin(good_events)].copy()
print(f"\nAfter filtering to clean events: {len(valid)} rows, {valid['event_date'].nunique()} events")

# ============================================================
# STEP 3: Classify brackets (handle nan strike_type)
# ============================================================
print("\n" + "=" * 70)
print("STEP 3: BRACKET CLASSIFICATION")
print("=" * 70)

# For rows with nan strike_type, infer from ticker
def classify_bracket(row):
    stype = str(row["strike_type"]).strip().lower()
    if stype in ["less", "greater", "between"]:
        return stype
    ticker = str(row.get("bracket_ticker", ""))
    if "-B" in ticker:
        return "between"
    elif "-T" in ticker:
        return "greater"
    elif "-Lo" in ticker or "-LO" in ticker:
        return "less"
    # If floor and cap both present, it's between
    if pd.notna(row["floor_strike"]) and pd.notna(row["cap_strike"]):
        return "between"
    elif pd.notna(row["floor_strike"]) and pd.isna(row["cap_strike"]):
        return "greater"
    elif pd.isna(row["floor_strike"]) and pd.notna(row["cap_strike"]):
        return "less"
    return "unknown"

valid["bracket_type"] = valid.apply(classify_bracket, axis=1)
print(valid["bracket_type"].value_counts().to_string())

# ============================================================
# STEP 4: CALIBRATION TABLE
# ============================================================
print("\n" + "=" * 70)
print("STEP 4: CALIBRATION TABLE")
print("=" * 70)

bins = [0, 0.03, 0.05, 0.08, 0.10, 0.15, 0.20, 0.30, 0.40, 0.50, 1.0]
labels = ["0-3%", "3-5%", "5-8%", "8-10%", "10-15%",
          "15-20%", "20-30%", "30-40%", "40-50%", "50-100%"]
valid["prob_bin"] = pd.cut(valid["market_prob"], bins=bins, labels=labels, include_lowest=True)

cal = valid.groupby("prob_bin", observed=True).agg(
    n=("won", "count"),
    actual_hit_rate=("won", "mean"),
    mean_market_price=("market_prob", "mean"),
).reset_index()
cal["edge"] = cal["mean_market_price"] - cal["actual_hit_rate"]

print(f"\n{'Bin':>10} {'N':>6} {'Mkt Price':>10} {'Hit Rate':>10} {'Edge':>10} {'Signal':>10}")
print("-" * 60)
for _, row in cal.iterrows():
    if row["edge"] > 0.02:
        sig = "SELL YES"
    elif row["edge"] < -0.02:
        sig = "BUY YES"
    else:
        sig = "-"
    print(f"{row['prob_bin']:>10} {row['n']:6.0f} {row['mean_market_price']:10.4f} "
          f"{row['actual_hit_rate']:10.4f} {row['edge']:+10.4f} {sig:>10}")

# By bracket type
print("\nBy bracket type:")
for btype in ["less", "greater", "between", "unknown"]:
    sub = valid[valid["bracket_type"] == btype]
    if len(sub) == 0:
        continue
    e = sub["market_prob"].mean() - sub["won"].mean()
    print(f"  {btype:>10}: price={sub['market_prob'].mean():.4f}  "
          f"hit={sub['won'].mean():.4f}  edge={e:+.4f}  N={len(sub)}")

# ============================================================
# STEP 5: BUY NO BACKTEST â€” between brackets
# ============================================================
print("\n" + "=" * 70)
print("STEP 5: P&L BACKTEST â€” BUY NO ON BETWEEN BRACKETS")
print("=" * 70)

between = valid[valid["bracket_type"] == "between"].copy()
between = between.dropna(subset=["t24h_yes_bid"])

# P&L when buying NO (= selling YES at the bid):
# If bracket loses (NO wins): profit = yes_bid (we collected the premium)
# If bracket wins (NO loses): loss = (1 - yes_bid) (we pay the settlement)
between["pnl"] = between.apply(
    lambda r: r["t24h_yes_bid"] if r["won"] == 0 else -(1 - r["t24h_yes_bid"]),
    axis=1,
)

for name, sub in [
    ("2025 (In-sample)", between[between["event_date"] < "2026-01-01"]),
    ("2026 (Out-of-sample)", between[between["event_date"] >= "2026-01-01"]),
    ("Full dataset", between),
]:
    sub = sub.dropna(subset=["pnl"])
    if len(sub) == 0:
        print(f"\n  {name}: No data")
        continue

    n = len(sub)
    win_rate = (sub["won"] == 0).mean()
    total_pnl = sub["pnl"].sum()
    mean_pnl = sub["pnl"].mean()
    std_pnl = sub["pnl"].std()
    sharpe = mean_pnl / std_pnl * np.sqrt(365) if std_pnl > 0 else 0
    cum = sub.sort_values("event_date")["pnl"].cumsum()
    max_dd = (cum - cum.cummax()).min()

    print(f"\n  --- {name} ---")
    print(f"  Trades:           {n}")
    print(f"  Avg YES price:    {sub['market_prob'].mean():.4f} ({sub['market_prob'].mean()*100:.1f}%)")
    print(f"  Actual hit rate:  {sub['won'].mean():.4f} ({sub['won'].mean()*100:.1f}%)")
    print(f"  Edge:             {(sub['market_prob'].mean() - sub['won'].mean())*100:+.1f}pp")
    print(f"  NO win rate:      {win_rate:.1%}")
    print(f"  Total P&L:        ${total_pnl * 100:.2f}")
    print(f"  Mean P&L/trade:   ${mean_pnl * 100:.4f}")
    print(f"  Sharpe (ann.):    {sharpe:.2f}")
    print(f"  Max drawdown:     ${max_dd * 100:.2f}")

    # Monthly P&L
    sub_s = sub.sort_values("event_date").copy()
    sub_s["month"] = sub_s["event_date"].str[:7]
    monthly = sub_s.groupby("month")["pnl"].agg(["sum", "count"])
    print(f"\n  Monthly P&L:")
    for month, row in monthly.iterrows():
        pnl_dollars = row["sum"] * 100
        bar = "+" * min(int(max(0, pnl_dollars / 5)), 40) + \
              "-" * min(int(max(0, -pnl_dollars / 5)), 40)
        print(f"    {month}: ${pnl_dollars:+8.2f} ({int(row['count']):3d} trades) {bar}")

# ============================================================
# STEP 6: SELL TAIL BRACKETS (for comparison)
# ============================================================
print("\n" + "=" * 70)
print("STEP 6: P&L BACKTEST â€” SELL YES ON TAILS (less + greater)")
print("=" * 70)

tails = valid[valid["bracket_type"].isin(["less", "greater"])].copy()
tails = tails.dropna(subset=["t24h_yes_bid"])
tails["pnl"] = tails.apply(
    lambda r: r["t24h_yes_bid"] if r["won"] == 0 else -(1 - r["t24h_yes_bid"]),
    axis=1,
)

for name, sub in [
    ("2025 (In-sample)", tails[tails["event_date"] < "2026-01-01"]),
    ("2026 (Out-of-sample)", tails[tails["event_date"] >= "2026-01-01"]),
]:
    sub = sub.dropna(subset=["pnl"])
    if len(sub) == 0:
        continue
    print(f"\n  --- {name} ---")
    print(f"  Trades:           {len(sub)}")
    print(f"  Avg YES price:    {sub['market_prob'].mean():.4f}")
    print(f"  Actual hit rate:  {sub['won'].mean():.4f}")
    print(f"  Edge:             {(sub['market_prob'].mean() - sub['won'].mean())*100:+.1f}pp")
    print(f"  Total P&L:        ${sub['pnl'].sum() * 100:.2f}")
    sharpe = sub["pnl"].mean() / sub["pnl"].std() * np.sqrt(365) if sub["pnl"].std() > 0 else 0
    print(f"  Sharpe (ann.):    {sharpe:.2f}")

# ============================================================
# STEP 7: OVERALL SUMMARY
# ============================================================
print("\n" + "=" * 70)
print("SUMMARY")
print("=" * 70)
print(f"\n  Clean events:     {valid['event_date'].nunique()}")
print(f"  Total brackets:   {len(valid)}")
print(f"  Overall win rate: {valid['won'].mean():.4f} (expect 1/6 = {1/6:.4f})")
prob_sum = valid.groupby("event_date")["market_prob"].sum().mean()
print(f"  Avg prob sum:     {prob_sum:.4f} (expect ~1.0)")





