import pandas as pd, numpy as np
from pathlib import Path
ROOT = Path(__file__).parent.parent
DATA = ROOT / "data" / "processed"

df_2025 = pd.read_csv(ROOT / "data" / "raw" / "kalshi_lax_t24h_prices.csv")
df_2026 = pd.read_csv(ROOT / "data" / "raw" / "kalshi_lax_t24h_prices_2026.csv")
df = pd.concat([df_2025[df_2025["event_date"] < "2026-01-01"], df_2026], ignore_index=True)
acis = pd.read_csv(DATA / "acis_lax_daily.csv")
acis["actual_temp"] = pd.to_numeric(acis["actual_temp"], errors="coerce")
df["actual_temp"] = pd.to_numeric(df["actual_temp"], errors="coerce")
df = df.merge(acis[["event_date","actual_temp"]], on="event_date", how="left", suffixes=("","_acis"))
df["actual_temp"] = df["actual_temp"].fillna(df["actual_temp_acis"])
df["t24h_midpoint"] = pd.to_numeric(df["t24h_midpoint"], errors="coerce")
valid = df.dropna(subset=["t24h_midpoint","actual_temp"]).copy()

def bracket_won(row):
    t = row["actual_temp"]
    stype = row["strike_type"]
    floor_s = pd.to_numeric(row.get("floor_strike"), errors="coerce")
    cap_s = pd.to_numeric(row.get("cap_strike"), errors="coerce")
    if stype == "less": return 1 if t < cap_s else 0
    elif stype == "greater": return 1 if t >= floor_s else 0
    else: return 1 if floor_s <= t < cap_s else 0

valid["won"] = valid.apply(bracket_won, axis=1)
valid["market_prob"] = valid["t24h_midpoint"]

bins = [0, 0.03, 0.05, 0.08, 0.10, 0.15, 0.20, 0.30, 0.40, 0.50, 1.0]
labels = ["0-3%","3-5%","5-8%","8-10%","10-15%","15-20%","20-30%","30-40%","40-50%","50-100%"]
valid["prob_bin"] = pd.cut(valid["market_prob"], bins=bins, labels=labels, include_lowest=True)

cal = valid.groupby("prob_bin", observed=True).agg(
    n=("won","count"),
    actual_hit_rate=("won","mean"),
    mean_market_price=("market_prob","mean"),
).reset_index()
cal["edge"] = cal["mean_market_price"] - cal["actual_hit_rate"]

print("CALIBRATION TABLE")
print("-"*65)
print(f"{'Bin':>10} {'N':>6} {'Mkt Price':>10} {'Hit Rate':>10} {'Edge':>10} {'Signal':>10}")
print("-"*65)
for _, row in cal.iterrows():
    if row["edge"] > 0.02: sig = "SELL"
    elif row["edge"] < -0.02: sig = "BUY"
    else: sig = "-"
    print(f"{row['prob_bin']:>10} {row['n']:6.0f} {row['mean_market_price']:10.4f} "
          f"{row['actual_hit_rate']:10.4f} {row['edge']:+10.4f} {sig:>10}")

print()
for stype in ["less","greater","between"]:
    sub = valid[valid["strike_type"]==stype]
    e = sub["market_prob"].mean()-sub["won"].mean()
    print(f"  {stype:>10}: price={sub['market_prob'].mean():.4f}  hit={sub['won'].mean():.4f}  edge={e:+.4f}  N={len(sub)}")




