"""
limit_order_pnl.py
==================
P&L simulation for buying NO on between brackets using limit orders
at various fill levels, plus regime-filtered strategies.

Fill levels:
  - Market order: sell YES at bid (worst execution)
  - Midpoint: sell YES at (bid+ask)/2
  - Limit order: sell YES at ask (best execution, may not always fill)
"""
import pandas as pd
import numpy as np
from pathlib import Path

DATA = Path(__file__).parent.parent / "data" / "processed"
ROOT = Path(__file__).parent.parent

# ============================================================
# Load and prepare data
# ============================================================
df1 = pd.read_csv(ROOT / "data" / "raw" / "kalshi_lax_t24h_prices.csv")
df2 = pd.read_csv(ROOT / "data" / "raw" / "kalshi_lax_t24h_prices_2026.csv")
df = pd.concat([df1[df1["event_date"] < "2026-01-01"], df2], ignore_index=True)

acis = pd.read_csv(DATA / "acis_lax_daily.csv")
acis["actual_temp"] = pd.to_numeric(acis["actual_temp"], errors="coerce")
df = df.merge(acis[["event_date", "actual_temp"]], on="event_date", how="left", suffixes=("", "_acis"))
df["actual_temp"] = pd.to_numeric(df["actual_temp"], errors="coerce").fillna(
    pd.to_numeric(df.get("actual_temp_acis", pd.Series(dtype=float)), errors="coerce")
)

for col in ["t24h_midpoint", "t24h_yes_bid", "t24h_yes_ask", "floor_strike", "cap_strike"]:
    df[col] = pd.to_numeric(df[col], errors="coerce")

# Use Kalshi result as ground truth
df["won"] = (df["result"] == "yes").astype(float)
valid = df.dropna(subset=["t24h_midpoint", "won", "t24h_yes_bid", "t24h_yes_ask"]).copy()

# Keep only events with exactly 1 winner
wins_per = valid.groupby("event_date")["won"].sum()
good = wins_per[wins_per == 1].index
valid = valid[valid["event_date"].isin(good)].copy()

# Classify bracket type
def classify(row):
    s = str(row["strike_type"]).strip().lower()
    if s in ["less", "greater", "between"]:
        return s
    t = str(row.get("bracket_ticker", ""))
    if "-B" in t: return "between"
    if "-T" in t: return "greater"
    if pd.notna(row["floor_strike"]) and pd.notna(row["cap_strike"]): return "between"
    if pd.notna(row["floor_strike"]) and pd.isna(row["cap_strike"]): return "greater"
    if pd.isna(row["floor_strike"]) and pd.notna(row["cap_strike"]): return "less"
    return "unknown"

valid["bracket_type"] = valid.apply(classify, axis=1)

# Load features for regime filtering
ml = pd.read_csv(DATA / "ml_dataset.csv")
ml_features = ml[["event_date", "days_since_rain", "eddy_flag", "lts_anomaly", "model_spread_24h"]].copy()
valid = valid.merge(ml_features, on="event_date", how="left")

# Compute spread
valid["spread"] = valid["t24h_yes_ask"] - valid["t24h_yes_bid"]

print("=" * 70)
print("DATA SUMMARY")
print("=" * 70)
print(f"Total brackets: {len(valid)}")
print(f"Between:        {(valid['bracket_type']=='between').sum()}")
print(f"Events:         {valid['event_date'].nunique()}")
print(f"Avg spread:     {valid['spread'].mean():.4f} ({valid['spread'].mean()*100:.1f} cents)")

between = valid[valid["bracket_type"] == "between"].copy()

# ============================================================
# P&L at different fill levels
# ============================================================
def compute_pnl(sub, sell_price_col, label):
    """Compute P&L for selling YES (= buying NO) at given price column."""
    sub = sub.dropna(subset=[sell_price_col]).copy()
    # Selling YES: if bracket loses, profit = sell_price; if wins, loss = (1 - sell_price)
    sub["pnl"] = sub.apply(
        lambda r: r[sell_price_col] if r["won"] == 0 else -(1 - r[sell_price_col]),
        axis=1,
    )
    return sub


def report(sub, label):
    if len(sub) == 0:
        print(f"\n  {label}: No trades")
        return

    n = len(sub)
    win_rate = (sub["won"] == 0).mean()
    total = sub["pnl"].sum()
    mean = sub["pnl"].mean()
    std = sub["pnl"].std()
    sharpe = mean / std * np.sqrt(365) if std > 0 else 0
    cum = sub.sort_values("event_date")["pnl"].cumsum()
    max_dd = (cum - cum.cummax()).min()

    print(f"\n  --- {label} ---")
    print(f"  Trades:         {n}")
    print(f"  Win rate:       {win_rate:.1%}")
    print(f"  Total P&L:      ${total * 100:+.2f}")
    print(f"  Mean P&L/trade: ${mean * 100:+.4f}")
    print(f"  Sharpe (ann.):  {sharpe:+.2f}")
    print(f"  Max drawdown:   ${max_dd * 100:.2f}")
    return sub


# ============================================================
# Strategy 1: Buy NO on ALL between brackets
# ============================================================
print("\n" + "=" * 70)
print("STRATEGY 1: BUY NO ON ALL BETWEEN BRACKETS")
print("=" * 70)

for fill_label, price_col in [
    ("Market Order (sell at bid)", "t24h_yes_bid"),
    ("Midpoint Fill", "t24h_midpoint"),
    ("Limit Order (sell at ask)", "t24h_yes_ask"),
]:
    sub = compute_pnl(between, price_col, fill_label)
    report(sub, fill_label)

# ============================================================
# Strategy 2: Buy NO on between, ONLY after rain (z^2 lowest)
# ============================================================
print("\n" + "=" * 70)
print("STRATEGY 2: BUY NO ON BETWEEN â€” ONLY AFTER RAIN (days_since_rain <= 2)")
print("=" * 70)

rain = between[between["days_since_rain"] <= 2].copy()
print(f"Filtered to {len(rain)} trades (from {len(between)})")

for fill_label, price_col in [
    ("Market Order (sell at bid)", "t24h_yes_bid"),
    ("Midpoint Fill", "t24h_midpoint"),
    ("Limit Order (sell at ask)", "t24h_yes_ask"),
]:
    sub = compute_pnl(rain, price_col, fill_label)
    report(sub, fill_label)

# ============================================================
# Strategy 3: Buy NO on between, ONLY during Catalina Eddy
# ============================================================
print("\n" + "=" * 70)
print("STRATEGY 3: BUY NO ON BETWEEN â€” ONLY DURING CATALINA EDDY")
print("=" * 70)

eddy = between[between["eddy_flag"] == 1].copy()
print(f"Filtered to {len(eddy)} trades (from {len(between)})")

for fill_label, price_col in [
    ("Market Order (sell at bid)", "t24h_yes_bid"),
    ("Midpoint Fill", "t24h_midpoint"),
    ("Limit Order (sell at ask)", "t24h_yes_ask"),
]:
    sub = compute_pnl(eddy, price_col, fill_label)
    report(sub, fill_label)

# ============================================================
# Strategy 4: Combined regime â€” rain OR eddy
# ============================================================
print("\n" + "=" * 70)
print("STRATEGY 4: BUY NO ON BETWEEN â€” RAIN OR EDDY")
print("=" * 70)

regime = between[(between["days_since_rain"] <= 2) | (between["eddy_flag"] == 1)].copy()
print(f"Filtered to {len(regime)} trades (from {len(between)})")

for fill_label, price_col in [
    ("Market Order (sell at bid)", "t24h_yes_bid"),
    ("Midpoint Fill", "t24h_midpoint"),
    ("Limit Order (sell at ask)", "t24h_yes_ask"),
]:
    sub = compute_pnl(regime, price_col, fill_label)
    report(sub, fill_label)

# ============================================================
# Strategy 5: Opposite â€” sell NO (buy YES) on between when
#              z^2 is closest to 1.0 (weak inversion / high spread)
# ============================================================
print("\n" + "=" * 70)
print("STRATEGY 5: BUY YES ON BETWEEN â€” HIGH SPREAD + WEAK INVERSION")
print("(Market is closest to well-calibrated here)")
print("=" * 70)

confident = between[
    (between["model_spread_24h"] > 5) & 
    (between["lts_anomaly"] > 3)
].copy()
print(f"Filtered to {len(confident)} trades")

if len(confident) > 0:
    # Buying YES: pay ask, win if bracket hits
    confident["pnl_buy_yes"] = confident.apply(
        lambda r: (1 - r["t24h_yes_ask"]) if r["won"] == 1 else -r["t24h_yes_ask"],
        axis=1,
    )
    n = len(confident)
    hit = confident["won"].mean()
    total = confident["pnl_buy_yes"].sum()
    print(f"  Hit rate: {hit:.1%}")
    print(f"  Total P&L: ${total * 100:+.2f}")

# ============================================================
# Train/Holdout split for best strategy
# ============================================================
print("\n" + "=" * 70)
print("OUT-OF-SAMPLE CHECK: Strategy 4 (Rain or Eddy) at Midpoint")
print("=" * 70)

regime = between[(between["days_since_rain"] <= 2) | (between["eddy_flag"] == 1)].copy()
regime = compute_pnl(regime, "t24h_midpoint", "regime-mid")

for period_name, mask in [
    ("2025 (In-sample)", regime["event_date"] < "2026-01-01"),
    ("2026 (Out-of-sample)", regime["event_date"] >= "2026-01-01"),
]:
    sub = regime[mask]
    if len(sub) == 0:
        print(f"\n  {period_name}: No trades")
        continue
    report(sub, period_name)

    # Monthly
    sub_s = sub.sort_values("event_date").copy()
    sub_s["month"] = sub_s["event_date"].str[:7]
    monthly = sub_s.groupby("month")["pnl"].agg(["sum", "count"])
    print(f"\n  Monthly:")
    for month, row in monthly.iterrows():
        d = row["sum"] * 100
        bar = "+" * min(int(max(0, d / 3)), 30) + "-" * min(int(max(0, -d / 3)), 30)
        print(f"    {month}: ${d:+7.2f} ({int(row['count']):3d} trades) {bar}")





