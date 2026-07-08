"""
Diagnose: why did 0 trades pass the EV filter for LAX LOWT?
"""
import json
import numpy as np
import pandas as pd
from scipy import stats
from pathlib import Path
from datetime import datetime

ROOT = Path(r"E:\\Projects\\kalshi_weather_agent_loops")

prices = pd.read_csv(ROOT / "reports" / "research" / "lax_lowt_t24h_data_collection" / "lax_lowt_t24h_prices.csv")
merged = pd.read_csv(ROOT / "reports" / "research" / "lax_lowt_t24h_data_collection" / "lax_lowt_market_ensemble_merged.csv")

# GFS+HRRR mean predictions
event_preds = {}
for _, row in merged.iterrows():
    def sf(val):
        try:
            f = float(val)
            return None if np.isnan(f) else f
        except: return None
    gfs = sf(row.get("gfs_min_f"))
    hrrr = sf(row.get("hrrr_min_f"))
    actual = sf(row.get("actual_temp"))
    if gfs is None or hrrr is None or actual is None:
        continue
    event_preds[row["event_date"]] = {"mu": (gfs + hrrr) / 2.0, "actual": actual}

sigma = 1.94

rows = []
for ev_ticker, group in prices.groupby("event_ticker"):
    try:
        date_str = ev_ticker.split("-")[-1]
        ev_date = datetime.strptime(date_str, "%y%b%d").date()
    except:
        continue
    if str(ev_date) not in event_preds:
        continue
    mu = event_preds[str(ev_date)]["mu"]
    actual = event_preds[str(ev_date)]["actual"]

    for _, r in group.iterrows():
        st = str(r["strike_type"]).strip()
        try:
            if st == "between":
                floor = float(r["floor_strike"])
                cap = float(r["cap_strike"])
                p_hit = stats.norm.cdf(cap, mu, sigma) - stats.norm.cdf(floor, mu, sigma)
            elif st == "greater":
                floor = float(r["floor_strike"])
                p_hit = 1 - stats.norm.cdf(floor, mu, sigma)
            elif st == "less":
                cap = float(r["cap_strike"])
                p_hit = stats.norm.cdf(cap, mu, sigma)
            else:
                continue
        except:
            continue

        mid = r["t24h_midpoint"]
        bid = r["t24h_yes_bid"]
        ask = r["t24h_yes_ask"]
        spread = ask - bid
        ev = p_hit * 1.0 - mid

        rows.append({
            "ev_date": str(ev_date),
            "bracket_ticker": r["bracket_ticker"],
            "strike_type": st,
            "mid": mid,
            "bid": bid,
            "ask": ask,
            "spread": spread,
            "p_hit": p_hit,
            "fair": p_hit * 1.0,
            "ev": ev,
            "abs_ev": abs(ev),
            "threshold": spread + 0.01,
            "passes": abs(ev) > spread + 0.01,
            "actual_temp": actual,
            "volume": r["total_volume"],
        })

df = pd.DataFrame(rows)

print(f"Total bracket-rows: {len(df)}")
print(f"\nEV Distribution:")
for p in [50, 75, 90, 95, 99, 100]:
    print(f"  {p}th %ile |EV|: {df['abs_ev'].quantile(p/100)*100:.2f}¢")

print(f"\nSpread Distribution:")
for p in [50, 75, 90, 95, 99, 100]:
    print(f"  {p}th %ile spread: {df['spread'].quantile(p/100)*100:.2f}¢")

print(f"\nLow-spread brackets:")
for threshold_cent in [3, 5, 8, 10, 15, 20]:
    th = threshold_cent / 100
    subset = df[df["spread"] < th]
    avg_ev = subset["abs_ev"].mean()
    pass_count = (subset["abs_ev"] > subset["threshold"]).sum()
    print(f"  spread < {threshold_cent}¢: {len(subset)} brackets, mean |EV|={avg_ev*100:.2f}¢, passes={pass_count}")

print(f"\n=== Top 20 by |EV| ===")
top = df.nlargest(20, "abs_ev")
for _, r in top.iterrows():
    d = "BUY" if r["ev"] > 0 else "SELL"
    print(f"  {r['ev_date']} | {r['bracket_ticker']:45s} | spread={r['spread']*100:5.1f}¢ | |EV|={r['abs_ev']*100:6.2f}¢ | {d:4s} | p={r['p_hit']:.3f} | mid={r['mid']:.3f} | pass={r['passes']}")

events_with_trades = df[df["passes"]]["ev_date"].nunique()
print(f"\nEvents with ≥1 tradeable bracket: {events_with_trades} / {df['ev_date'].nunique()}")
print(f"Total passes: {df['passes'].sum()} / {len(df)} ({df['passes'].mean()*100:.1f}%)")

# Relaxed filter (no fee)
df["passes_rlx"] = df["abs_ev"] > df["spread"]
print(f"\nRelaxed pass (|EV| > spread, no fee): {df['passes_rlx'].sum()} / {len(df)}")
print(f"Events with ≥1 relaxed pass: {df[df['passes_rlx']]['ev_date'].nunique()}")
