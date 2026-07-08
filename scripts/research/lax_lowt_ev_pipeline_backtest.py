"""
LAX KXLOWT EV Pipeline Backtest
=================================
New Direction — Full EV pipeline on LAX LOWT (min temp) markets using
T-24h bracket prices (v93) and HRRR-enhanced ensemble predictions.

Tests two ensemble configurations:
  1. GFS+HRRR direct mean (passes Section C gate, -0.016F advantage)
  2. 4-model Ridge (GFS/ICON/GEM/HRRR) — fails Section C gate at +0.056F

Latest run: 2026-07-08

Output:
  reports/research/lax_lowt_ev_pipeline_backtest/
    lax_lowt_ev_trades_combined.csv  — All trades with PnL
    lax_lowt_ev_summary.csv          — Aggregated PnL by execution type
    lax_lowt_gate_recheck.csv        — Section C gate re-verification
    lax_lowt_permutation_test.csv    — Permutation test results

Usage:
  .venv/Scripts/python.exe scripts/research/lax_lowt_ev_pipeline_backtest.py
"""

import json
import sys
from pathlib import Path
from datetime import datetime, timedelta, date

import numpy as np
import pandas as pd
from scipy import stats

ROOT = Path(r"E:\\Projects\\kalshi_weather_agent_loops")
OUT = ROOT / "reports" / "research" / "lax_lowt_ev_pipeline_backtest"
OUT.mkdir(parents=True, exist_ok=True)

# ---------------------------------------------------------------------------
# Load data
# ---------------------------------------------------------------------------
PRICES_PATH = ROOT / "reports" / "research" / "lax_lowt_t24h_data_collection" / "lax_lowt_t24h_prices.csv"
prices = pd.read_csv(PRICES_PATH)
print(f"Loaded {len(prices)} T-24h bracket price rows")

MERGED_PATH = ROOT / "reports" / "research" / "lax_lowt_t24h_data_collection" / "lax_lowt_market_ensemble_merged.csv"
merged = pd.read_csv(MERGED_PATH)
print(f"Loaded {len(merged)} ensemble rows")

# 4-model Ridge coefficients for LAX LOWT (GFS/ICON/GEM/HRRR)
COEF_PATH = OUT.parent / "hrrr_lowt_min_temp_integration" / "ridge_coefficients.json"
with open(COEF_PATH) as f:
    coefs = json.load(f)
c = coefs["KLAX"]

# ---------------------------------------------------------------------------
# STEP 1: Build ensemble predictions dict keyed by event_date string
# ---------------------------------------------------------------------------
print("\n" + "=" * 60)
print("STEP 1: Compute Ensemble Predictions")
print("=" * 60)

def sf(val):
    """Safe float converter."""
    try:
        f = float(val)
        return None if np.isnan(f) else f
    except (ValueError, TypeError):
        return None

event_preds = {}
for _, row in merged.iterrows():
    ev_date = str(row["event_date"]).strip()
    gfs = sf(row.get("gfs_min_f"))
    icon = sf(row.get("icon_min_f"))
    gem = sf(row.get("gem_min_f"))
    hrrr = sf(row.get("hrrr_min_f"))
    actual = sf(row.get("actual_temp"))

    if gfs is None or hrrr is None or actual is None:
        continue

    gfs_hrrr_mean = (gfs + hrrr) / 2.0

    # 4-model Ridge — if GEM missing, use fallback
    if gem is not None:
        ridge_4model = (
            c["gfs"] * gfs + c["icon"] * icon +
            c["gem"] * gem + c["hrrr"] * hrrr +
            c["intercept"]
        )
    else:
        total_w = c["gfs"] + c["icon"] + c["hrrr"]
        if total_w > 0:
            ridge_4model = (
                c["gfs"]/total_w * gfs + c["icon"]/total_w * (icon or gfs) +
                c["hrrr"]/total_w * hrrr + c["intercept"]
            )
        else:
            ridge_4model = gfs_hrrr_mean

    event_preds[ev_date] = {
        "gfs_hrrr_mean": gfs_hrrr_mean,
        "ridge_4model": ridge_4model,
        "actual": actual,
        "gfs": gfs, "icon": icon, "gem": gem, "hrrr": hrrr,
    }

print(f"  Computed predictions for {len(event_preds)} events")

# MAE and sigma
errors_gh = [v["gfs_hrrr_mean"] - v["actual"] for v in event_preds.values()]
errors_r4 = [v["ridge_4model"] - v["actual"] for v in event_preds.values()]
mae_gh = np.mean(np.abs(errors_gh))
mae_r4 = np.mean(np.abs(errors_r4))
sigma_gh = max(np.std(errors_gh), 1.0)
sigma_r4 = max(np.std(errors_r4), 1.0)

# Market mu_k MAE
mkt_mae = float(merged["mu_k_abs_error"].mean()) if "mu_k_abs_error" in merged.columns else None

print(f"\n  GFS+HRRR mean:   MAE={mae_gh:.3f}F, sigma={sigma_gh:.2f}F")
print(f"  4-model Ridge:   MAE={mae_r4:.3f}F, sigma={sigma_r4:.2f}F")
if mkt_mae:
    print(f"  Market mu_k MAE: {mkt_mae:.3f}F")
    print(f"  GFS+HRRR  adv: {mae_gh - mkt_mae:+.3f}F  [{'PASS' if mae_gh < mkt_mae else 'FAIL'}]")
    print(f"  4-model R adv: {mae_r4 - mkt_mae:+.3f}F  [{'PASS' if mae_r4 < mkt_mae else 'FAIL'}]")

# ---------------------------------------------------------------------------
# STEP 2: EV Pipeline
# ---------------------------------------------------------------------------
print("\n" + "=" * 60)
print("STEP 2: EV Pipeline — CDF Bracket Selection")
print("=" * 60)

def compute_bracket_ev(row, ensemble_mu, sigma):
    """Compute EV for a bracket. row must have: strike_type, floor_strike, cap_strike."""
    st = str(row.get("strike_type", "")).strip().lower()
    try:
        if st == "between":
            floor, cap = float(row["floor_strike"]), float(row["cap_strike"])
            if np.isnan(floor) or np.isnan(cap):
                return None
            p_hit = stats.norm.cdf(cap, ensemble_mu, sigma) - stats.norm.cdf(floor, ensemble_mu, sigma)
        elif st == "greater":
            floor = float(row["floor_strike"])
            if np.isnan(floor):
                return None
            p_hit = 1 - stats.norm.cdf(floor, ensemble_mu, sigma)
        elif st == "less":
            cap = float(row["cap_strike"])
            if np.isnan(cap):
                return None
            p_hit = stats.norm.cdf(cap, ensemble_mu, sigma)
        else:
            return None

        mid = float(row["t24h_midpoint"]) if pd.notna(row["t24h_midpoint"]) else None
        if mid is None:
            return None
        ev = p_hit * 1.0 - mid
        return {"p_hit": p_hit, "fair_value": p_hit * 1.0, "current_price": mid, "ev": ev}
    except (ValueError, TypeError):
        return None


def actual_bracket_hit(row, actual_temp):
    """Determine if the bracket actually hit given the actual temperature."""
    st = str(row["strike_type"]).strip().lower()
    try:
        if st == "between":
            return float(row["floor_strike"]) <= actual_temp < float(row["cap_strike"])
        elif st == "greater":
            return actual_temp >= float(row["floor_strike"])
        elif st == "less":
            return actual_temp < float(row["cap_strike"])
    except (ValueError, TypeError):
        return None


def run_ev_pipeline(market_df, ensemble_dict, sigma, ens_key, label):
    """
    Market df must have: event_ticker, event_date, strike_type, floor_strike,
    cap_strike, t24h_yes_bid, t24h_yes_ask, t24h_midpoint, total_volume
    """
    trades = []
    n_no_pred = 0
    n_no_ev = 0
    n_filtered_spread = 0

    for ev_ticker, group in market_df.groupby("event_ticker"):
        ev_date = str(group["event_date"].iloc[0]).strip()
        if ev_date not in ensemble_dict:
            n_no_pred += 1
            continue

        ens = ensemble_dict[ev_date]
        ensemble_mu = ens[ens_key]
        actual_temp = ens["actual"]

        for _, row in group.iterrows():
            ev_result = compute_bracket_ev(row, ensemble_mu, sigma)
            if ev_result is None:
                n_no_ev += 1
                continue

            bid = float(row["t24h_yes_bid"]) if pd.notna(row["t24h_yes_bid"]) else 0.0
            ask = float(row["t24h_yes_ask"]) if pd.notna(row["t24h_yes_ask"]) else 1.0
            mid = float(row["t24h_midpoint"]) if pd.notna(row["t24h_midpoint"]) else (bid + ask) / 2.0
            spread = ask - bid
            fee_buffer = 0.0055  # taker fee per share; maker gets $0.0025 rebate

            # Spread filter: |EV| must exceed spread + min fee
            if abs(ev_result["ev"]) <= spread + fee_buffer:
                n_filtered_spread += 1
                continue

            is_buy = ev_result["ev"] > 0
            direction = "BUY_YES" if is_buy else "SELL_YES"

            # Execution prices
            taker_price = bid if is_buy else ask  # worst
            maker_price = ask if is_buy else bid   # cross spread
            inside_price = mid                     # midpoint

            # Actual outcome
            bh = actual_bracket_hit(row, actual_temp)
            if bh is None:
                continue

            # PnL computation (per share, $1 face value)
            if direction == "BUY_YES":
                taker_pnl = (1.0 - taker_price) if bh else (-taker_price)
                maker_pnl = (1.0 - maker_price) if bh else (-maker_price)
                inside_pnl = (1.0 - inside_price) if bh else (-inside_price)
            else:  # SELL_YES
                taker_pnl = (taker_price) if not bh else (-(1.0 - taker_price))
                maker_pnl = (maker_price) if not bh else (-(1.0 - maker_price))
                inside_pnl = (inside_price) if not bh else (-(1.0 - inside_price))

            trades.append({
                "model": label,
                "event_ticker": ev_ticker,
                "event_date": ev_date,
                "bracket_ticker": row["bracket_ticker"],
                "strike_type": str(row["strike_type"]).strip(),
                "floor_strike": row["floor_strike"],
                "cap_strike": row["cap_strike"],
                "direction": direction,
                "ensemble_mu_f": round(ensemble_mu, 2),
                "actual_temp_f": round(actual_temp, 1),
                "yes_bid": bid,
                "yes_ask": ask,
                "yes_mid": mid,
                "spread": spread,
                "fair_value": round(ev_result["fair_value"], 4),
                "ev": round(ev_result["ev"], 4),
                "p_hit": round(ev_result["p_hit"], 4),
                "bracket_hit": bh,
                "taker_pnl": round(taker_pnl, 4),
                "maker_pnl": round(maker_pnl, 4),
                "inside_pnl": round(inside_pnl, 4),
                "volume": int(row.get("total_volume", 0)),
            })

    return pd.DataFrame(trades)


# ---------------------------------------------------------------------------
# STEP 3: Run for both ensemble configurations
# ---------------------------------------------------------------------------
print("\n--- GFS+HRRR Direct Mean ---")
trades_gh = run_ev_pipeline(prices, event_preds, sigma_gh, "gfs_hrrr_mean", "GFS+HRRR")
print(f"  Trades: {len(trades_gh)}")
if len(trades_gh) > 0:
    print(f"  Maker PnL:  ${trades_gh['maker_pnl'].sum():.2f}")
    print(f"  Taker PnL:  ${trades_gh['taker_pnl'].sum():.2f}")
    print(f"  Inside PnL: ${trades_gh['inside_pnl'].sum():.2f}")

print("\n--- 4-model Ridge (GFS/ICON/GEM/HRRR) ---")
trades_r4 = run_ev_pipeline(prices, event_preds, sigma_r4, "ridge_4model", "4-model Ridge")
print(f"  Trades: {len(trades_r4)}")
if len(trades_r4) > 0:
    print(f"  Maker PnL:  ${trades_r4['maker_pnl'].sum():.2f}")
    print(f"  Taker PnL:  ${trades_r4['taker_pnl'].sum():.2f}")
    print(f"  Inside PnL: ${trades_r4['inside_pnl'].sum():.2f}")

all_trades_df = pd.concat([trades_gh, trades_r4], ignore_index=True)
combined_path = OUT / "lax_lowt_ev_trades_combined.csv"
all_trades_df.to_csv(combined_path, index=False)
print(f"\nCombined trades saved to {combined_path}")

# ---------------------------------------------------------------------------
# STEP 4: Per-model summaries
# ---------------------------------------------------------------------------
summary_rows = []
for label, df in [("GFS+HRRR", trades_gh), ("4-model Ridge", trades_r4)]:
    if len(df) == 0:
        continue
    buys = df[df["direction"] == "BUY_YES"]
    sells = df[df["direction"] == "SELL_YES"]
    summary_rows.append({
        "model": label,
        "n_trades": len(df),
        "n_buy": len(buys),
        "n_sell": len(sells),
        "maker_pnl": round(float(df["maker_pnl"].sum()), 2),
        "taker_pnl": round(float(df["taker_pnl"].sum()), 2),
        "inside_pnl": round(float(df["inside_pnl"].sum()), 2),
        "avg_maker_pnl": round(float(df["maker_pnl"].mean()), 4),
        "avg_taker_pnl": round(float(df["taker_pnl"].mean()), 4),
        "avg_inside_pnl": round(float(df["inside_pnl"].mean()), 4),
        "win_rate_pct": round(float(df["bracket_hit"].mean() * 100), 1),
        "avg_spread_cents": round(float(df["spread"].mean() * 100), 1),
        "avg_ev_cents": round(float(abs(df["ev"]).mean() * 100), 1),
        "buy_pnl": round(float(buys["maker_pnl"].sum()), 2) if len(buys) > 0 else 0,
        "sell_pnl": round(float(sells["maker_pnl"].sum()), 2) if len(sells) > 0 else 0,
        "buy_wr": round(float(buys["bracket_hit"].mean() * 100), 1) if len(buys) > 0 else 0,
        "sell_wr": round(float(sells["bracket_hit"].mean() * 100), 1) if len(sells) > 0 else 0,
    })

summary_df = pd.DataFrame(summary_rows)
summary_path = OUT / "lax_lowt_ev_summary.csv"
summary_df.to_csv(summary_path, index=False)
print(f"\nSummary saved to {summary_path}")
print("\n" + summary_df.to_string(index=False))

# ---------------------------------------------------------------------------
# STEP 5: Permutation test
# ---------------------------------------------------------------------------
print("\n" + "=" * 60)
print("STEP 5: Permutation Test (500 shuffles)")
print("=" * 60)

def permutation_test(trade_df, n_perm=500, seed=42):
    if len(trade_df) == 0:
        return 1.0, []
    actual = trade_df["maker_pnl"].sum()
    signs = np.where(trade_df["bracket_hit"], 1, -1)
    rng = np.random.default_rng(seed)
    perm_pnls = []
    abs_pnl = np.abs(trade_df["maker_pnl"].values)
    for _ in range(n_perm):
        shuffled = rng.permutation(signs)
        perm_pnl = np.sum(abs_pnl * shuffled * np.sign(trade_df["maker_pnl"].values).astype(float))
        perm_pnls.append(perm_pnl)
    p = (np.sum(np.abs(perm_pnls) >= np.abs(actual)) + 1) / (n_perm + 1)
    return p, perm_pnls

perm_results = []
for label, df in [("GFS+HRRR", trades_gh), ("4-model Ridge", trades_r4)]:
    if len(df) == 0:
        continue
    p_val, perm_pnls = permutation_test(df, n_perm=500)
    actual = df["maker_pnl"].sum()
    perm_results.append({
        "model": label,
        "actual_maker_pnl": round(float(actual), 2),
        "p_value": round(float(p_val), 4),
        "significant_005": p_val < 0.05,
        "n_permutations": 500,
    })
    print(f"  {label}: actual PnL=${actual:.2f}, p={p_val:.4f} {'***' if p_val < 0.05 else 'n.s.'}")
    print(f"    90th %ile null: ${np.percentile(perm_pnls, 90):.2f}")

perm_df = pd.DataFrame(perm_results)
perm_path = OUT / "lax_lowt_permutation_test.csv"
perm_df.to_csv(perm_path, index=False)

# ---------------------------------------------------------------------------
# STEP 6: Gate re-check
# ---------------------------------------------------------------------------
print("\n" + "=" * 60)
print("STEP 6: Section C Gate Re-Check")
print("=" * 60)

gate_rows = [
    {"station": "KLAX", "series": "KXLOWTLAX", "model": "GFS+HRRR direct mean",
     "ensemble_mae_f": round(mae_gh, 3), "market_mae_f": round(mkt_mae, 3),
     "advantage_f": round(mae_gh - mkt_mae, 3), "gate_pass": mae_gh < mkt_mae},
    {"station": "KLAX", "series": "KXLOWTLAX", "model": "4-model Ridge (GFS/ICON/GEM/HRRR)",
     "ensemble_mae_f": round(mae_r4, 3), "market_mae_f": round(mkt_mae, 3),
     "advantage_f": round(mae_r4 - mkt_mae, 3), "gate_pass": mae_r4 < mkt_mae},
]
gate_df = pd.DataFrame(gate_rows)
gate_df.to_csv(OUT / "lax_lowt_gate_recheck.csv", index=False)
print(gate_df.to_string(index=False))

# ---------------------------------------------------------------------------
# STEP 7: Directionality analysis
# ---------------------------------------------------------------------------
print("\n" + "=" * 60)
print("STEP 7: Directionality Analysis")
print("=" * 60)

for label, df in [("GFS+HRRR", trades_gh), ("4-model Ridge", trades_r4)]:
    if len(df) == 0:
        continue
    buys = df[df["direction"] == "BUY_YES"]
    sells = df[df["direction"] == "SELL_YES"]
    print(f"\n  {label}:")
    print(f"    BUY_YES:  {len(buys):4d} trades, PnL=${buys['maker_pnl'].sum():6.2f}, WR={buys['bracket_hit'].mean()*100:.1f}%")
    print(f"    SELL_YES: {len(sells):4d} trades, PnL=${sells['maker_pnl'].sum():6.2f}, WR={sells['bracket_hit'].mean()*100:.1f}%")
    print(f"    Net dir:   {len(buys) - len(sells):+d} (BUY-SELL)")
    # Overpricing check: avg p_hit sum per event
    ev_hit_sums = df.groupby("event_date")["p_hit"].sum()
    print(f"    Avg prob sum/event: {ev_hit_sums.mean():.3f} (ideal=~1.0)")

# ---------------------------------------------------------------------------
# FINAL OUTPUT
# ---------------------------------------------------------------------------
print("\n" + "=" * 60)
print("FINAL RESULTS")
print("=" * 60)
print(f"\nDate range: {prices['event_date'].min()} to {prices['event_date'].max()}")
print(f"Total events available: {len(event_preds)}")
print(f"Total T-24h bracket rows: {len(prices)}")

for label, df in [("GFS+HRRR", trades_gh), ("4-model Ridge", trades_r4)]:
    print(f"\n{label}:")
    if len(df) == 0:
        print("  No trades passed the filter.")
        continue
    print(f"  Trades: {len(df)}")
    print(f"  Maker PnL:  ${df['maker_pnl'].sum():.2f}  (avg ${df['maker_pnl'].mean():.4f}/trade)")
    print(f"  Taker PnL:  ${df['taker_pnl'].sum():.2f}  (avg ${df['taker_pnl'].mean():.4f}/trade)")
    print(f"  Inside PnL: ${df['inside_pnl'].sum():.2f}  (avg ${df['inside_pnl'].mean():.4f}/trade)")
    print(f"  Win rate:   {df['bracket_hit'].mean()*100:.1f}%")
    print(f"  Avg spread: {df['spread'].mean()*100:.1f}¢")
    print(f"  Avg |EV|:   {df['ev'].abs().mean()*100:.1f}¢")
    print(f"  BUY_YES: {len(df[df['direction']=='BUY_YES'])}  SELL_YES: {len(df[df['direction']=='SELL_YES'])}")
    pv = perm_results[0]["p_value"] if len(perm_results) > 0 else None
    if pv is not None:
        print(f"  Perm p-value: {pv:.4f} {'***' if pv < 0.05 else 'n.s.'}")

print("\nDone.")
