import pandas as pd
import numpy as np
from pathlib import Path

ROOT = Path("E:/Projects/kalshi_weather_agent_loops")

print("=" * 70)
print("DIURNAL RANGE ARBITRAGE — FULL ANALYSIS")
print("Phase A: Min-Temp Section C Gate + Phase B/C: Diurnal Range + Cross-Market Trades")
print("=" * 70)

# =====================================================================
# PHASE A — Min-Temp Ensemble Section C Gate
# =====================================================================
print("\n" + "=" * 70)
print("PHASE A: Min-Temp Ensemble Section C Gate (Hourly GFS+ICON Ensemble)")
print("=" * 70)

CITIES = {
    "KMDW": {"city": "Chicago", "lowt_ticker": "KXLOWTCHI", "acis_station": "KORD"},
    "KSFO": {"city": "San Francisco", "lowt_ticker": "KXLOWTSFO", "acis_station": "KSFO"},
    "KLAX": {"city": "Los Angeles", "lowt_ticker": "KXLOWTLAX", "acis_station": "KLAX"},
}

def estimate_lowt_mu_k(df_snapshot):
    sorted_g = df_snapshot.sort_values("yes_mid", ascending=False)
    if not len(sorted_g):
        return None
    r1 = sorted_g.iloc[0]
    ticker = r1["bracket_ticker"]
    try:
        suffix = ticker.rsplit("-", 1)[-1]
        if suffix.startswith("B"):
            return float(suffix[1:])
        elif suffix.startswith("T"):
            return float(suffix[1:]) - 0.5
        return None
    except (ValueError, IndexError):
        return None

results_gate = []
for station, info in CITIES.items():
    hf = pd.read_csv(ROOT / f"data/external/ensemble_hourly/ensemble_{station}_hourly.csv")
    daily_ens = hf.groupby("date").agg(ens_min_f=("ensemble_mean_f", "min"),).reset_index()
    daily_ens["date"] = daily_ens["date"].astype(str)

    lf = pd.read_csv(ROOT / f"data/processed/{info['lowt_ticker']}_normalized.csv")
    lf["event_date"] = lf["event_date"].astype(str)

    mu_ks = {}
    for (ev_date, ct), grp in lf.groupby(["event_date", "close_time"]):
        mu_k = estimate_lowt_mu_k(grp)
        if mu_k is not None:
            actual = grp["actual_temp"].iloc[0]
            if pd.notna(actual):
                if ev_date not in mu_ks:
                    mu_ks[ev_date] = {"mu_k": mu_k, "actual_temp": float(actual)}
    
    mu_df = pd.DataFrame.from_dict(mu_ks, orient="index").reset_index()
    mu_df.columns = ["date", "mu_k", "actual_temp"]
    mu_df["date"] = mu_df["date"].astype(str)

    merged = mu_df.merge(daily_ens, on="date", how="inner")
    if len(merged) < 5:
        continue

    mu_mae = (merged["actual_temp"] - merged["mu_k"]).abs().mean()
    ens_mae = (merged["actual_temp"] - merged["ens_min_f"]).abs().mean()
    adv = mu_mae - ens_mae
    gate_pass = ens_mae < mu_mae

    print(f"\n{station} ({info['city']}): {len(merged)} events")
    print(f"  Market mu_k MAE:        {mu_mae:.3f}F")
    print(f"  Hourly ensemble min MAE: {ens_mae:.3f}F")
    print(f"  Ensemble advantage:      {adv:+.3f}F")
    print(f"  Section C Gate:          {'PASS ✓' if gate_pass else 'FAIL ✗'}")

    results_gate.append({"station": station, "city": info["city"], "n_events": len(merged),
                         "market_mae": round(mu_mae, 3), "ensemble_mae": round(ens_mae, 3),
                         "advantage": round(adv, 3), "gate_pass": gate_pass})

print("\n--- GATE PASS SUMMARY ---")
for r in results_gate:
    print(f"  {r['station']} ({r['city']}): {'PASS ✓' if r['gate_pass'] else 'FAIL ✗'} — "
          f"ensemble={r['ensemble_mae']:.2f}F vs market={r['market_mae']:.2f}F (adv={r['advantage']:+.2f}F)")

# =====================================================================
# PHASE B — Diurnal Range Characterization
# =====================================================================
print("\n" + "=" * 70)
print("PHASE B: Diurnal Range — Ensemble vs ACIS Ground Truth")
print("=" * 70)

for station, info in CITIES.items():
    acis = pd.read_csv(ROOT / f"data/external/acis_{info['acis_station']}_daily.csv")
    acis["date"] = acis["date"].astype(str)
    acis = acis.dropna(subset=["maxt", "mint"])
    acis["actual_range"] = acis["maxt"] - acis["mint"]

    hf = pd.read_csv(ROOT / f"data/external/ensemble_hourly/ensemble_{station}_hourly.csv")
    daily_ens = hf.groupby("date").agg(
        ens_min_f=("ensemble_mean_f", "min"),
        ens_max_f=("ensemble_mean_f", "max"),
        ens_range_f=("ensemble_mean_f", lambda x: x.max() - x.min()),
    ).reset_index()
    daily_ens["date"] = daily_ens["date"].astype(str)

    merged = daily_ens.merge(acis, on="date", how="inner")
    range_mae = (merged["ens_range_f"] - merged["actual_range"]).abs().mean()
    range_bias = (merged["ens_range_f"] - merged["actual_range"]).mean()
    range_corr = merged["ens_range_f"].corr(merged["actual_range"])
    min_mae = (merged["ens_min_f"] - merged["mint"]).abs().mean()
    max_mae = (merged["ens_max_f"] - merged["maxt"]).abs().mean()

    print(f"\n{station} ({info['city']}): {len(merged)} dates")
    print(f"  Ensemble range: {merged['ens_range_f'].mean():.1f}F ±{merged['ens_range_f'].std():.1f}F")
    print(f"  Actual range:   {merged['actual_range'].mean():.1f}F ±{merged['actual_range'].std():.1f}F")
    print(f"  Range MAE:      {range_mae:.3f}F")
    print(f"  Range bias:     {range_bias:+.3f}F")
    print(f"  Range corr:     {range_corr:.3f}")
    print(f"  Min MAE:        {min_mae:.3f}F")
    print(f"  Max MAE:        {max_mae:.3f}F")

# =====================================================================
# PHASE C — Cross-Market EV Pipeline (KXHIGH only, range-filtered)
# =====================================================================
print("\n" + "=" * 70)
print("PHASE C: Cross-Market Diurnal Range EV Pipeline (KXHIGH max-temp)")
print("=" * 70)

kxhigh = pd.read_csv(ROOT / "data/processed/kalshi_allcities_t24h_2026_with_ground_truth.csv")
kxhigh["event_date"] = kxhigh["event_date"].astype(str)

from scipy.stats import norm

SIGMA_F = 1.8

for station, info in CITIES.items():
    city_name = info["city"]
    print(f"\n--- {city_name} ({station}) ---")

    acis = pd.read_csv(ROOT / f"data/external/acis_{info['acis_station']}_daily.csv")
    acis["date"] = acis["date"].astype(str)
    acis = acis.dropna(subset=["maxt", "mint"])
    acis["actual_range"] = acis["maxt"] - acis["mint"]
    acis_cols = acis[["date", "maxt", "mint", "actual_range"]].copy()

    # KXHIGH mu_k
    kh = kxhigh[kxhigh["city"] == city_name].copy()
    def estimate_kxhigh_mu_k(grp):
        total_mid = grp["t24h_midpoint"].sum()
        if total_mid <= 0:
            return None
        centers = []
        for _, row in grp.iterrows():
            st = row["strike_type"]
            if st == "greater":
                centers.append(row["floor_strike"] + 0.5)
            elif st == "less":
                centers.append(row["cap_strike"] - 0.5)
            elif st == "between":
                centers.append((row["floor_strike"] + row["cap_strike"]) / 2)
            else:
                centers.append(0)
        grp = grp.copy()
        grp["center"] = centers
        if grp["center"].sum() == 0:
            return None
        mu_k = (grp["center"] * grp["t24h_midpoint"]).sum() / total_mid
        return round(mu_k, 2)
    
    kx_mu = kh.groupby("event_date").apply(lambda g: pd.Series({
        "kxhigh_mu_k": estimate_kxhigh_mu_k(g),
        "kxhigh_actual": g["actual_temp"].iloc[0],
    })).reset_index()
    kx_mu.columns = ["date", "kxhigh_mu_k", "kxhigh_actual"]
    kx_mu = kx_mu.dropna()

    # KXLOWT mu_k
    lf = pd.read_csv(ROOT / f"data/processed/{info['lowt_ticker']}_normalized.csv")
    lf["event_date"] = lf["event_date"].astype(str)
    lowt_mu = {}
    for (ev_date, ct), grp in lf.groupby(["event_date", "close_time"]):
        mu_k = estimate_lowt_mu_k(grp)
        if mu_k is not None:
            actual = grp["actual_temp"].iloc[0]
            if pd.notna(actual):
                if ev_date not in lowt_mu:
                    lowt_mu[ev_date] = {"kxl_mu_k": mu_k, "kxl_actual": float(actual)}
    lx_mu_df = pd.DataFrame.from_dict(lowt_mu, orient="index").reset_index()
    lx_mu_df.columns = ["date", "kxl_mu_k", "kxl_actual"]

    # Hourly ensemble
    hf = pd.read_csv(ROOT / f"data/external/ensemble_hourly/ensemble_{station}_hourly.csv")
    daily_ens = hf.groupby("date").agg(
        ens_min_f=("ensemble_mean_f", "min"),
        ens_max_f=("ensemble_mean_f", "max"),
        ens_range_f=("ensemble_mean_f", lambda x: x.max() - x.min()),
    ).reset_index()
    daily_ens["date"] = daily_ens["date"].astype(str)

    merged = kx_mu.merge(lx_mu_df, on="date", how="inner")
    merged = merged.merge(daily_ens, on="date", how="inner")
    merged = merged.merge(acis_cols, on="date", how="inner")

    if len(merged) < 3:
        print(f"  Only {len(merged)} overlapping events — skipping")
        continue

    merged["market_range"] = merged["kxhigh_mu_k"] - merged["kxl_mu_k"]
    merged["range_delta"] = merged["ens_range_f"] - merged["market_range"]
    merged["abs_range_delta"] = merged["range_delta"].abs()

    print(f"  Overlapping dates: {len(merged)}")
    print(f"  Market range:      {merged['market_range'].mean():.1f}F ±{merged['market_range'].std():.1f}F")
    print(f"  Ensemble range:    {merged['ens_range_f'].mean():.1f}F ±{merged['ens_range_f'].std():.1f}F")
    print(f"  Actual range:      {merged['actual_range'].mean():.1f}F ±{merged['actual_range'].std():.1f}F")
    print(f"  Range delta:       {merged['range_delta'].mean():+.2f}F ±{merged['range_delta'].std():.2f}F")

    # EV Pipeline: KXHIGH max-temp trade with diurnal range filter
    trades = []
    for _, ev in merged.iterrows():
        date = ev["date"]
        ens_mu_max = ev["ens_max_f"]
        delta = ev["range_delta"]

        kh_date = kh[kh["event_date"] == date]
        if len(kh_date) == 0:
            continue

        for _, bracket in kh_date.iterrows():
            yes_ask = bracket["t24h_yes_ask"]
            yes_bid = bracket["t24h_yes_bid"]
            if pd.isna(yes_ask) or pd.isna(yes_bid):
                continue
            mid = (yes_bid + yes_ask) / 2

            st = bracket["strike_type"]
            floor_st = bracket["floor_strike"]
            cap_st = bracket["cap_strike"]

            prob = 0.0
            if st == "greater":
                prob = 1 - norm.cdf(floor_st, loc=ens_mu_max, scale=SIGMA_F)
            elif st == "less":
                prob = norm.cdf(cap_st, loc=ens_mu_max, scale=SIGMA_F)
            elif st == "between":
                prob = norm.cdf(cap_st, loc=ens_mu_max, scale=SIGMA_F) - norm.cdf(floor_st, loc=ens_mu_max, scale=SIGMA_F)

            ev_val = prob * 1.0 - mid
            spread = yes_ask - yes_bid

            if abs(ev_val) > spread / 2 + 0.01:
                direction = "BUY" if ev_val > 0 else "SELL"
                won = bracket["result"] == "yes"
                if direction == "BUY":
                    pnl = (1 - yes_ask) if won else (-yes_ask)
                else:
                    pnl = yes_bid if not won else (yes_bid - 1)

                trades.append({
                    "date": date, "city": city_name, "direction": direction,
                    "bracket": bracket["bracket_ticker"], "ev": round(ev_val, 4),
                    "yes_ask": yes_ask, "yes_bid": yes_bid,
                    "result": bracket["result"], "pnl_maker": round(pnl, 4),
                    "range_delta": round(delta, 2), "abs_range_delta": round(abs(delta), 2),
                    "ens_max": round(ens_mu_max, 1),
                    "market_mu_k": round(ev["kxhigh_mu_k"], 1),
                })

    if not trades:
        print("  No trades generated")
        continue

    tdf = pd.DataFrame(trades)
    median_delta = tdf["abs_range_delta"].median()
    high_delta = tdf[tdf["abs_range_delta"] > median_delta]
    low_delta = tdf[tdf["abs_range_delta"] <= median_delta]

    print(f"\n  KXHIGH EV Trades: {len(tdf)}")
    print(f"    All:          PnL=${tdf['pnl_maker'].sum():+.2f}, "
          f"WR={tdf['pnl_maker'].gt(0).mean()*100:.1f}%, "
          f"avg=${tdf['pnl_maker'].mean():+.4f}")
    print(f"    High range Δ: {len(high_delta)} trades, "
          f"PnL=${high_delta['pnl_maker'].sum():+.2f}, "
          f"WR={high_delta['pnl_maker'].gt(0).mean()*100:.1f}%")
    print(f"    Low range Δ:  {len(low_delta)} trades, "
          f"PnL=${low_delta['pnl_maker'].sum():+.2f}, "
          f"WR={low_delta['pnl_maker'].gt(0).mean()*100:.1f}%")
    
    # Direction breakdown (BUY vs SELL)
    buys = tdf[tdf["direction"] == "BUY"]
    sells = tdf[tdf["direction"] == "SELL"]
    print(f"    BUY side:     {len(buys)} trades, PnL=${buys['pnl_maker'].sum():+.2f}")
    print(f"    SELL side:    {len(sells)} trades, PnL=${sells['pnl_maker'].sum():+.2f}")

    # Range delta direction (positive vs negative)
    pos_delta = tdf[tdf["range_delta"] > 0]
    neg_delta = tdf[tdf["range_delta"] < 0]
    print(f"    Positive Δ:   {len(pos_delta)} trades, PnL=${pos_delta['pnl_maker'].sum():+.2f}")
    print(f"    Negative Δ:   {len(neg_delta)} trades, PnL=${neg_delta['pnl_maker'].sum():+.2f}")

    tdf.to_csv(ROOT / f"strategies/diurnal_range_arbitrage/trade_log_{station}.csv", index=False)
    print(f"  Trade log saved to strategies/diurnal_range_arbitrage/trade_log_{station}.csv")

print("\n" + "=" * 70)
print("ANALYSIS COMPLETE")
print("=" * 70)
