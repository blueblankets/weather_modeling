import pandas as pd
import numpy as np
from pathlib import Path
from scipy.stats import norm

ROOT = Path("E:/Projects/kalshi_weather_agent_loops")

print("=" * 70)
print("LOWT MIN-TEMP EV PIPELINE (Hourly Ensemble — Section C Gate Pass)")
print("=" * 70)

CITIES = {
    "KMDW": {"city": "Chicago", "lowt_ticker": "KXLOWTCHI", "acis_station": "KORD"},
    "KSFO": {"city": "San Francisco", "lowt_ticker": "KXLOWTSFO", "acis_station": "KSFO"},
    "KLAX": {"city": "Los Angeles", "lowt_ticker": "KXLOWTLAX", "acis_station": "KLAX"},
}

SIGMA_LOWT = 1.5
all_trades = []
city_summaries = []

for station, info in CITIES.items():
    city = info["city"]
    print(f"\n--- {city} ({station}) ---")
    
    hf = pd.read_csv(ROOT / f"data/external/ensemble_hourly/ensemble_{station}_hourly.csv")
    daily_ens = hf.groupby("date").agg(ens_min=("ensemble_mean_f", "min")).reset_index()
    daily_ens["date"] = daily_ens["date"].astype(str)
    
    lf = pd.read_csv(ROOT / f"data/processed/{info['lowt_ticker']}_normalized.csv")
    lf["event_date"] = lf["event_date"].astype(str)
    lf = lf.merge(daily_ens, left_on="event_date", right_on="date", how="inner")
    
    trades = []
    for (ev_date, ct), grp in lf.groupby(["event_date", "close_time"]):
        ens_min = grp["ens_min"].iloc[0]
        if pd.isna(ens_min):
            continue
        
        for _, bracket in grp.iterrows():
            yes_ask = bracket["yes_ask"]
            yes_bid = bracket["yes_bid"]
            if pd.isna(yes_ask) or pd.isna(yes_bid):
                continue
            mid = (yes_bid + yes_ask) / 2
            spread = yes_ask - yes_bid
            
            st = bracket["strike_type"]
            floor_st = bracket["floor_strike"]
            cap_st = bracket["cap_strike"]
            
            prob = 0.0
            if st == "greater":
                prob = 1 - norm.cdf(floor_st, loc=ens_min, scale=SIGMA_LOWT)
            elif st == "less":
                prob = norm.cdf(cap_st, loc=ens_min, scale=SIGMA_LOWT)
            elif st == "between":
                prob = norm.cdf(cap_st, loc=ens_min, scale=SIGMA_LOWT) - norm.cdf(floor_st, loc=ens_min, scale=SIGMA_LOWT)
            
            ev = prob * 1.0 - mid
            result = bracket["result"]
            
            if abs(ev) > spread / 2 + 0.01:
                direction = "BUY" if ev > 0 else "SELL"
                won = result == "yes"
                if direction == "BUY":
                    pnl = (1 - yes_ask) if won else (-yes_ask)
                else:
                    pnl = yes_bid if not won else (yes_bid - 1)
                
                trades.append({
                    "date": ev_date, "city": city, "station": station,
                    "direction": direction, "bracket": bracket["bracket_ticker"],
                    "ev": round(ev, 4), "ens_min": round(ens_min, 1),
                    "yes_ask": yes_ask, "yes_bid": yes_bid,
                    "actual_temp": bracket["actual_temp"], "result": result,
                    "pnl_maker": round(pnl, 4),
                })
    
    if not trades:
        print("  No trades generated")
        continue
    
    tdf = pd.DataFrame(trades)
    total_pnl = tdf["pnl_maker"].sum()
    wr = tdf["pnl_maker"].gt(0).mean() * 100
    n = len(tdf)
    avg = tdf["pnl_maker"].mean()
    
    buys = tdf[tdf["direction"] == "BUY"]
    sells = tdf[tdf["direction"] == "SELL"]
    
    print(f"  Trades: {n}")
    print(f"  PnL: ${total_pnl:+.2f}")
    print(f"  WR: {wr:.1f}%")
    print(f"  Avg/trade: ${avg:+.4f}")
    print(f"  BUY {len(buys)}: ${buys['pnl_maker'].sum():+.2f} (WR={buys['pnl_maker'].gt(0).mean()*100:.1f}%)")
    print(f"  SELL {len(sells)}: ${sells['pnl_maker'].sum():+.2f} (WR={sells['pnl_maker'].gt(0).mean()*100:.1f}%)")
    
    tdf.to_csv(ROOT / f"strategies/diurnal_range_arbitrage/lowt_ev_trades_{station}.csv", index=False)
    all_trades.append(tdf)
    city_summaries.append({
        "city": city, "n_trades": n, "pnl": round(total_pnl, 2),
        "wr": round(wr, 1), "avg_trade": round(avg, 4),
    })

print("\n" + "=" * 70)
print("COMBINED LOWT EV PIPELINE SUMMARY")
print("=" * 70)
total_pnl = sum(s["pnl"] for s in city_summaries)
total_n = sum(s["n_trades"] for s in city_summaries)
print(f"Total PnL:  ${total_pnl:+.2f}")
print(f"Total trades: {total_n}")
for s in city_summaries:
    print(f"  {s['city']:20s}: {s['n_trades']:4d} trades, ${s['pnl']:+7.2f} PnL, {s['wr']:5.1f}% WR, ${s['avg_trade']:+8.4f}/trade")

if all_trades:
    combined = pd.concat(all_trades, ignore_index=True)
    combined.to_csv(ROOT / "strategies/diurnal_range_arbitrage/lowt_ev_trades_combined.csv", index=False)
    print(f"\nCombined trade log saved")

print("\n" + "=" * 70)
print("DONE")
print("=" * 70)
