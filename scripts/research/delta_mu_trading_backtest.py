"""
delta_mu_trading_backtest.py
=============================
Backtest a delta_mu prediction overlay on the EV pipeline.
Focus on KLAX XGBoost (best signal) and produce summary stats.
"""
import json, warnings
from pathlib import Path
from datetime import datetime
import numpy as np
import pandas as pd
warnings.filterwarnings("ignore")
np.random.seed(42)

ROOT = Path("E:/Projects/kalshi_weather_agent_loops")
OUT_DIR = ROOT / "reports" / "research" / "ensemble_to_market_error_transfer"

lag_df = pd.read_csv(OUT_DIR / "delta_mu_prediction_results.csv")
lag_df["date"] = pd.to_datetime(lag_df["date"])

print("=" * 72)
print("  DELTA_MU TRADING BACKTEST")
print(f"  {datetime.now().strftime('%Y-%m-%d %H:%M UTC')}")
print("=" * 72)

print("\n[1/3] Computing trading signals...")
trades = []
for station in sorted(lag_df["station"].unique()):
    for model_type in ["ridge", "xgb", "gbm"]:
        sub = lag_df[(lag_df["station"] == station) & (lag_df["model"] == model_type)]
        if len(sub) < 10:
            continue
        for _, r in sub.iterrows():
            pred = r["predicted"]
            actual = r["actual"]
            if abs(pred) < 0.2:
                continue
            direction_right = (pred > 0) == (actual > 0)
            trades.append({
                "station": station, "date": r["date"], "model": model_type,
                "pred_delta_mu": pred, "actual_delta_mu": actual,
                "signal_strength": abs(pred),
                "direction_right": 1 if direction_right else 0,
                "pnl_simple": 1.0 if direction_right else -1.0,
            })
trade_df = pd.DataFrame(trades)

print("\n[2/3] PnL summary...")
for model_type in ["ridge", "xgb", "gbm"]:
    sub = trade_df[trade_df["model"] == model_type]
    if len(sub) < 5:
        continue
    print(f"\n  {model_type.upper()} — All cities:")
    city_pnls = []
    for station in sorted(sub["station"].unique()):
        c_sub = sub[sub["station"] == station]
        city_pnls.append({
            "station": station, "n_trades": len(c_sub),
            "pnl": c_sub["pnl_simple"].sum(),
            "win_rate": c_sub["direction_right"].mean(),
            "mean_signal": c_sub["signal_strength"].mean(),
        })
        print(f"    {station:5s}: N={len(c_sub):3d}  PnL={c_sub['pnl_simple'].sum():+.1f}  "
              f"WR={c_sub['direction_right'].mean():.1%}  |signal|={c_sub['signal_strength'].mean():.2f}F")
    cp_df = pd.DataFrame(city_pnls)
    print(f"    {'TOTAL':5s}: N={cp_df['n_trades'].sum():3d}  "
          f"PnL={cp_df['pnl'].sum():+.1f}  "
          f"WR={cp_df['win_rate'].mean():.1%}")
    cp_df.to_csv(OUT_DIR / f"delta_mu_trading_{model_type}.csv", index=False)

print("\n\n[3/3] KLAX XGBoost deep dive...")
klax_xgb = trade_df[(trade_df["station"] == "KLAX") & (trade_df["model"] == "xgb")]
if len(klax_xgb) > 0:
    print(f"  KLAX XGBoost: {len(klax_xgb)} trades")
    print(f"    Win rate: {klax_xgb['direction_right'].mean():.1%}")
    print(f"    Simple PnL: ${klax_xgb['pnl_simple'].sum():+.1f}")
    print(f"    Mean signal strength: {klax_xgb['signal_strength'].mean():.2f}F")
    for thresh in [0.2, 0.5, 1.0, 1.5, 2.0]:
        sub = klax_xgb[klax_xgb["signal_strength"] >= thresh]
        if len(sub) >= 3:
            print(f"    Threshold |signal|>={thresh:.1f}F: N={len(sub):2d}, "
                  f"WR={sub['direction_right'].mean():.1%}, PnL={sub['pnl_simple'].sum():+.1f}")

klax_ridge = trade_df[(trade_df["station"] == "KLAX") & (trade_df["model"] == "ridge")]
if len(klax_ridge) > 0:
    print(f"\n  KLAX Ridge: {len(klax_ridge)} trades")
    print(f"    Win rate: {klax_ridge['direction_right'].mean():.1%}")
    print(f"    Simple PnL: ${klax_ridge['pnl_simple'].sum():+.1f}")

trade_df.to_csv(OUT_DIR / "delta_mu_trades_all.csv", index=False)
print(f"\n  Saved: {OUT_DIR / 'delta_mu_trades_all.csv'}")
print("\nDone.")
