"""
kxhigh_adverse_selection_historical.py
========================================
Simulate maker limit order fills on KXHIGH using 1-minute merged OHLC data
across all 13 gate-passing cities to measure adverse selection at scale.

Method:
  1. For each 1-min candle with spread > $0.03 (3c -- minimum inside-room),
     simulate maker buy at bid_open+$0.01 and maker sell at ask_open-$0.01.
  2. Look forward N minutes (1, 5, 15, 60) to check whether the order would
     have filled (bid_close >= entry price for buys; ask_close <= entry for sells).
  3. For filled orders: measure midpoint change N minutes later.
  4. For unfilled orders: measure whether the market moved toward / away.
  5. Aggregate by city, spread tier, time-of-day, model-update proximity.

Usage:
  .venv/Scripts/python.exe scripts/research/kxhigh_adverse_selection_historical.py

Output:
  - reports/research/kxhigh_adverse_selection_historical/
"""

import sys
import json
import math
from pathlib import Path
from collections import defaultdict
from datetime import datetime, timezone

import pandas as pd
import numpy as np

ROOT = Path(__file__).resolve().parent.parent.parent
DATA_DIR = ROOT / "data" / "processed" / "merged_1min"
REPORT_DIR = ROOT / "reports" / "research" / "kxhigh_adverse_selection_historical"
REPORT_DIR.mkdir(parents=True, exist_ok=True)

# 13 gate-passing cities (same set as EV pipeline)
GATE_CITIES = [
    "KXHIGHLAX", "KXHIGHMIA", "KXHIGHTATL", "KXHIGHTBOS",
    "KXHIGHTHOU", "KXHIGHNY", "KXHIGHTDC",
    "KXHIGHTSFO", "KXHIGHTPHX", "KXHIGHTSEA",
    "KXHIGHPHIL", "KXHIGHCHI", "KXHIGHDEN",
]

MODEL_UPDATE_START_HOURS = [6, 12, 18]  # UTC hours when major models update
TICK_SIZE = 0.01  # $0.01 minimum price increment
MAKER_REBATE = 0.0025  # ~$0.0025/contract at mid=$0.50
TAKER_FEE = 0.0055    # ~$0.0055/contract at mid=$0.50
MIN_SPREAD_FOR_INSIDE = 0.03  # 3c spread minimum for inside-room


def load_city(city_series):
    """Load one city's merged 1-min data."""
    path = DATA_DIR / f"{city_series}_merged.csv"
    if not path.exists():
        print(f"  WARNING: {path} not found, skipping")
        return None
    
    dtypes = {
        "yes_bid_open": float, "yes_bid_high": float, "yes_bid_low": float, "yes_bid_close": float,
        "yes_ask_open": float, "yes_ask_high": float, "yes_ask_low": float, "yes_ask_close": float,
        "midpoint": float, "trade_volume": float, "ensemble_spread_f": float,
    }
    usecols = [
        "candle_ts_utc", "event_ticker", "bracket_ticker", "strike_type",
        "floor_strike", "cap_strike", "yes_bid_open", "yes_bid_high", "yes_bid_low", "yes_bid_close",
        "yes_ask_open", "yes_ask_high", "yes_ask_low", "yes_ask_close",
        "midpoint", "trade_volume",
        "ensemble_spread_f", "event_date",
    ]
    
    df = pd.read_csv(path, usecols=usecols, dtype=dtypes, low_memory=False)
    df["candle_ts_utc"] = pd.to_datetime(df["candle_ts_utc"])
    df = df.sort_values(["event_ticker", "bracket_ticker", "candle_ts_utc"]).reset_index(drop=True)
    
    # Compute quoted spread in dollars
    df["bid"] = df["yes_bid_close"]
    df["ask"] = df["yes_ask_close"]
    df["spread"] = df["ask"] - df["bid"]
    df["spread_bps"] = (df["spread"] / df["midpoint"].clip(lower=0.01)) * 10000
    
    # Hour of day for time analysis
    df["hour_utc"] = df["candle_ts_utc"].dt.hour
    
    return df


def simulate_maker_fill(group_df, lookahead_minutes=5):
    """
    Simulate maker fill decisions for one (event, bracket) group using OHLC data.
    
    Uses bid_high/ask_low to detect fills (level was touched during the candle).
    Uses bid_close vs entry price to measure adverse selection within the fill candle.
    Uses subsequent candle midpoints for post-fill adverse selection.
    
    Returns list of dicts with fill outcomes.
    """
    rows = group_df.to_dict("records")
    results = []
    
    for i, row in enumerate(rows):
        spread = row["spread"]
        if spread <= MIN_SPREAD_FOR_INSIDE:
            continue
        
        # Determine the lookahead window
        lookahead_ts = row["candle_ts_utc"] + pd.Timedelta(minutes=lookahead_minutes)
        
        # Find rows up to the lookahead cutoff (future bins for fill check AND post-fill)
        future = []
        j = i + 1
        while j < len(rows):
            if rows[j]["candle_ts_utc"] <= lookahead_ts:
                future.append(rows[j])
                j += 1
            else:
                break
        
        if not future:
            continue
        
        entry_bid = row["yes_bid_open"]
        entry_ask = row["yes_ask_open"]
        
        # Maker buy at bid_open + 1 tick
        maker_bid_price = entry_bid + TICK_SIZE
        # Maker sell at ask_open - 1 tick
        maker_ask_price = entry_ask - TICK_SIZE
        
        fill_buy_idx = None
        fill_sell_idx = None
        
        # Check if buy would fill: bid_high >= maker_bid_price at any point
        for idx, f in enumerate(future):
            if f["yes_bid_high"] >= maker_bid_price or (idx == 0 and f["yes_bid_open"] >= maker_bid_price):
                fill_buy_idx = idx
                break
        
        # Check if sell would fill: ask_low <= maker_ask_price at any point
        for idx, f in enumerate(future):
            if f["yes_ask_low"] <= maker_ask_price or (idx == 0 and f["yes_ask_open"] <= maker_ask_price):
                fill_sell_idx = idx
                break
        
        entry_mid = row["midpoint"]
        
        # ====== BUY SIDE ======
        if fill_buy_idx is not None:
            fill_row = future[fill_buy_idx]
            fill_mid = fill_row["midpoint"]
            
            # Adverse within fill candle: bid_close < entry_price means we filled but
            # the bid already pulled back (adverse fill)
            adv_within = fill_row["yes_bid_close"] - maker_bid_price
            
            # Post-fill candles
            future_after = future[fill_buy_idx + 1:] if fill_buy_idx + 1 < len(future) else []
            
            if len(future_after) >= 5:
                mid_5min = future_after[4]["midpoint"]
            elif future_after:
                mid_5min = future_after[-1]["midpoint"]
            else:
                mid_5min = fill_mid
            
            if len(future_after) >= 15:
                mid_15min = future_after[14]["midpoint"]
            elif future_after:
                mid_15min = future_after[-1]["midpoint"]
            else:
                mid_15min = fill_mid
            
            # Adverse selection: after fill, does midpoint continue in the wrong direction?
            # For buy: mid_5min < fill_mid means price went down after we bought (adverse)
            adv_5min = mid_5min - fill_mid
            adv_15min = mid_15min - fill_mid
            
            # Net PnL: maker entry at maker_bid_price, then we need to exit at mid_5min as a taker
            pnl_5min = mid_5min - maker_bid_price - TAKER_FEE + MAKER_REBATE
            pnl_15min = mid_15min - maker_bid_price - TAKER_FEE + MAKER_REBATE
            
            results.append({
                "event_ticker": row["event_ticker"],
                "bracket_ticker": row["bracket_ticker"],
                "entry_ts": str(row["candle_ts_utc"]),
                "entry_spread": spread,
                "entry_mid": entry_mid,
                "direction": "buy",
                "entry_price": maker_bid_price,
                "filled": True,
                "fill_ts": str(fill_row["candle_ts_utc"]),
                "fill_mid": fill_mid,
                "adv_within_candle": adv_within,
                "mid_5min_after_fill": mid_5min,
                "mid_15min_after_fill": mid_15min,
                "adv_5min": adv_5min,
                "adv_15min": adv_15min,
                "adverse_5min": adv_5min < -0.005,
                "adverse_15min": adv_15min < -0.005,
                "pnl_5min": pnl_5min,
                "pnl_15min": pnl_15min,
                "hour_utc": row["hour_utc"],
                "ensemble_spread_f": row["ensemble_spread_f"],
                "trade_volume": row["trade_volume"],
                "unfilled_mid_change": None,
            })
        else:
            # Did NOT fill the buy. Where did midpoint go?
            last_future = future[-1]
            mid_change = last_future["midpoint"] - entry_mid
            results.append({
                "event_ticker": row["event_ticker"],
                "bracket_ticker": row["bracket_ticker"],
                "entry_ts": str(row["candle_ts_utc"]),
                "entry_spread": spread,
                "entry_mid": entry_mid,
                "direction": "buy",
                "entry_price": maker_bid_price,
                "filled": False,
                "fill_ts": None,
                "fill_mid": None,
                "adv_within_candle": None,
                "mid_5min_after_fill": None,
                "mid_15min_after_fill": None,
                "adv_5min": None,
                "adv_15min": None,
                "adverse_5min": None,
                "adverse_15min": None,
                "pnl_5min": None,
                "pnl_15min": None,
                "hour_utc": row["hour_utc"],
                "ensemble_spread_f": row["ensemble_spread_f"],
                "trade_volume": row["trade_volume"],
                "unfilled_mid_change": mid_change,
            })
        
        # ====== SELL SIDE ======
        if fill_sell_idx is not None:
            fill_row = future[fill_sell_idx]
            fill_mid = fill_row["midpoint"]
            
            # Adverse within fill candle: ask_close > maker_ask_price means we sold but
            # the ask already rebounded
            adv_within = maker_ask_price - fill_row["yes_ask_close"]
            
            # Post-fill candles
            future_after = future[fill_sell_idx + 1:] if fill_sell_idx + 1 < len(future) else []
            
            if len(future_after) >= 5:
                mid_5min = future_after[4]["midpoint"]
            elif future_after:
                mid_5min = future_after[-1]["midpoint"]
            else:
                mid_5min = fill_mid
            
            if len(future_after) >= 15:
                mid_15min = future_after[14]["midpoint"]
            elif future_after:
                mid_15min = future_after[-1]["midpoint"]
            else:
                mid_15min = fill_mid
            
            # For sell: mid_5min > fill_mid means price went up after we sold (adverse)
            adv_5min = fill_mid - mid_5min
            adv_15min = fill_mid - mid_15min
            
            # Net PnL: sell at maker_ask_price, then exit at mid_5min as a taker (buy back)
            pnl_5min = maker_ask_price - mid_5min - TAKER_FEE + MAKER_REBATE
            pnl_15min = maker_ask_price - mid_15min - TAKER_FEE + MAKER_REBATE
            
            results.append({
                "event_ticker": row["event_ticker"],
                "bracket_ticker": row["bracket_ticker"],
                "entry_ts": str(row["candle_ts_utc"]),
                "entry_spread": spread,
                "entry_mid": entry_mid,
                "direction": "sell",
                "entry_price": maker_ask_price,
                "filled": True,
                "fill_ts": str(fill_row["candle_ts_utc"]),
                "fill_mid": fill_mid,
                "adv_within_candle": adv_within,
                "mid_5min_after_fill": mid_5min,
                "mid_15min_after_fill": mid_15min,
                "adv_5min": adv_5min,
                "adv_15min": adv_15min,
                "adverse_5min": adv_5min < -0.005,
                "adverse_15min": adv_15min < -0.005,
                "pnl_5min": pnl_5min,
                "pnl_15min": pnl_15min,
                "hour_utc": row["hour_utc"],
                "ensemble_spread_f": row["ensemble_spread_f"],
                "trade_volume": row["trade_volume"],
                "unfilled_mid_change": None,
            })
        else:
            last_future = future[-1]
            mid_change = last_future["midpoint"] - entry_mid
            results.append({
                "event_ticker": row["event_ticker"],
                "bracket_ticker": row["bracket_ticker"],
                "entry_ts": str(row["candle_ts_utc"]),
                "entry_spread": spread,
                "entry_mid": entry_mid,
                "direction": "sell",
                "entry_price": maker_ask_price,
                "filled": False,
                "fill_ts": None,
                "fill_mid": None,
                "adv_within_candle": None,
                "mid_5min_after_fill": None,
                "mid_15min_after_fill": None,
                "adv_5min": None,
                "adv_15min": None,
                "adverse_5min": None,
                "adverse_15min": None,
                "pnl_5min": None,
                "pnl_15min": None,
                "hour_utc": row["hour_utc"],
                "ensemble_spread_f": row["ensemble_spread_f"],
                "trade_volume": row["trade_volume"],
                "unfilled_mid_change": mid_change,
            })
    
    return results


class NpEncoder(json.JSONEncoder):
    def default(self, obj):
        if isinstance(obj, (np.integer,)):
            return int(obj)
        if isinstance(obj, (np.floating,)):
            return float(obj) if not np.isnan(obj) and not np.isinf(obj) else None
        if isinstance(obj, np.ndarray):
            return obj.tolist()
        return super().default(obj)


def analyze_city(city_series, lookahead=5):
    """Run adverse selection simulation for one city."""
    print(f"\n{'='*60}")
    print(f"Loading {city_series}...")
    
    df = load_city(city_series)
    if df is None:
        return None
    
    print(f"  {len(df):,} rows, {df['event_ticker'].nunique()} events, {df['bracket_ticker'].nunique()} brackets")
    
    # Filter to viable brackets only (spread > $0.03)
    viable = df[df["spread"] > MIN_SPREAD_FOR_INSIDE].copy()
    print(f"  Viable brackets (spread > $0.03): {len(viable):,} rows ({len(viable)/len(df)*100:.1f}%)")
    
    # Stratified sampling: limit total viable rows to 20K per city
    # to keep runtime manageable while preserving hour and bracket diversity
    if len(viable) > 20000:
        # Take a random sample of rows, preserving the overall distribution
        viable_sample = viable.sample(n=20000, random_state=42).reset_index(drop=True)
        print(f"  Sampling {len(viable_sample):,} rows for simulation (from {len(viable):,} viable)")
    else:
        viable_sample = viable
    
    all_results = []
    group_cols = ["event_ticker", "bracket_ticker"]
    
    for name, grp in viable_sample.groupby(group_cols, sort=False):
        grp = grp.sort_values("candle_ts_utc")
        try:
            results = simulate_maker_fill(grp, lookahead)
            all_results.extend(results)
        except Exception as e:
            print(f"  Error processing group {name}: {e}")
            continue
    
    print(f"  Simulated {len(all_results):,} maker order attempts")
    
    if not all_results:
        return city_series, {"error": "no viable brackets found"}
    
    results_df = pd.DataFrame(all_results)
    
    # === ANALYSIS METRICS ===
    filled = results_df[results_df["filled"] == True]
    unfilled = results_df[results_df["filled"] == False]
    
    stats = {}
    stats["total_simulations"] = len(results_df)
    stats["total_fills"] = len(filled)
    stats["fill_rate"] = len(filled) / len(results_df) if len(results_df) > 0 else 0
    stats["n_buy_fills"] = len(filled[filled["direction"] == "buy"])
    stats["n_sell_fills"] = len(filled[filled["direction"] == "sell"])
    
    # Adverse selection on filled trades
    if len(filled) > 0:
        stats["adv_5min_mean"] = filled["adv_5min"].mean()
        stats["adv_15min_mean"] = filled["adv_15min"].mean()
        stats["adv_5min_std"] = filled["adv_5min"].std()
        stats["adv_15min_std"] = filled["adv_15min"].std()
        stats["pct_adverse_5min"] = filled["adverse_5min"].mean()
        stats["pct_adverse_15min"] = filled["adverse_15min"].mean()
        stats["pnl_5min_mean"] = filled["pnl_5min"].mean()
        stats["pnl_15min_mean"] = filled["pnl_15min"].mean()
        stats["pnl_5min_pos_pct"] = (filled["pnl_5min"] > 0).mean()
        stats["pnl_15min_pos_pct"] = (filled["pnl_15min"] > 0).mean()
        
        # By direction
        for direction in ["buy", "sell"]:
            d = filled[filled["direction"] == direction]
            if len(d) > 0:
                stats[f"{direction}_adv_5min_mean"] = d["adv_5min"].mean()
                stats[f"{direction}_pct_adverse_5min"] = d["adverse_5min"].mean()
    else:
        stats["adv_5min_mean"] = None
        stats["adv_15min_mean"] = None
        stats["pct_adverse_5min"] = None
        stats["pct_adverse_15min"] = None
        stats["pnl_5min_mean"] = None
        stats["pnl_15min_mean"] = None
        stats["pnl_5min_pos_pct"] = None
    
    # Unfilled: did they avoid adverse moves?
    if len(unfilled) > 0:
        stats["unfilled_mid_change_mean"] = unfilled["unfilled_mid_change"].mean()
        stats["unfilled_mid_change_median"] = unfilled["unfilled_mid_change"].median()
        # Positive mid change on unfilled buy = maker missed profit (good for taker)
        # Negative mid change on unfilled buy = maker avoided loss (good for maker)
        buys_unfilled = unfilled[unfilled["direction"] == "buy"]
        sells_unfilled = unfilled[unfilled["direction"] == "sell"]
        if len(buys_unfilled) > 0:
            stats["unfilled_buy_mid_change_mean"] = buys_unfilled["unfilled_mid_change"].mean()
            stats["pct_unfilled_buy_missed_profit"] = (buys_unfilled["unfilled_mid_change"] > 0).mean()
        if len(sells_unfilled) > 0:
            stats["unfilled_sell_mid_change_mean"] = sells_unfilled["unfilled_mid_change"].mean()
    else:
        stats["unfilled_mid_change_mean"] = None
    
    # By spread tier
    stats["by_spread_tier"] = {}
    spread_tiers = [(0.03, 0.05, "3-5c"), (0.05, 0.10, "5-10c"), (0.10, 0.20, "10-20c"), (0.20, np.inf, ">20c")]
    for lo, hi, label in spread_tiers:
        tier = filled[(filled["entry_spread"] >= lo) & (filled["entry_spread"] < hi)]
        if len(tier) > 0:
            stats["by_spread_tier"][label] = {
                "n": len(tier),
                "fill_rate": len(tier) / len(results_df[(results_df["entry_spread"] >= lo) & (results_df["entry_spread"] < hi)]),
                "adv_5min_mean": tier["adv_5min"].mean(),
                "pct_adverse_5min": tier["adverse_5min"].mean(),
                "pnl_5min_mean": tier["pnl_5min"].mean(),
            }
    
    # By hour (model update windows vs non-update)
    stats["by_hour"] = {}
    for hour in sorted(filled["hour_utc"].unique()):
        h = filled[filled["hour_utc"] == hour]
        if len(h) >= 10:
            stats["by_hour"][int(hour)] = {
                "n": len(h),
                "adv_5min_mean": h["adv_5min"].mean(),
                "pct_adverse_5min": h["adverse_5min"].mean(),
            }
    
    # Model update windows
    is_update = filled["hour_utc"].isin(MODEL_UPDATE_START_HOURS)
    if is_update.sum() > 0:
        stats["model_update_windows"] = {
            "n_fills": int(is_update.sum()),
            "adv_5min_mean": filled.loc[is_update, "adv_5min"].mean(),
            "pct_adverse_5min": filled.loc[is_update, "adverse_5min"].mean(),
        }
    non_update = filled[~is_update]
    if len(non_update) > 0:
        stats["non_update_windows"] = {
            "n_fills": len(non_update),
            "adv_5min_mean": non_update["adv_5min"].mean(),
            "pct_adverse_5min": non_update["adverse_5min"].mean(),
        }
    
    return city_series, stats, results_df


def main():
    print("=" * 60)
    print("KXHIGH HISTORICAL ADVERSE SELECTION ANALYSIS")
    print("=" * 60)
    print(f"\nCities: {', '.join(GATE_CITIES)}")
    print(f"Data source: {DATA_DIR}")
    print(f"Lookahead: 5 minutes per fill check")
    print(f"Min spread for inside-room: ${MIN_SPREAD_FOR_INSIDE:.2f}")
    print(f"Maker rebate: ${MAKER_REBATE:.4f}")
    print(f"Taker fee: ${TAKER_FEE:.4f}")
    
    all_city_stats = {}
    all_results_list = []
    
    for city in GATE_CITIES:
        result = analyze_city(city, lookahead=5)
        if result is None:
            continue
        if len(result) == 2:  # Error
            all_city_stats[city] = result[1]
        else:
            city_name, stats, results_df = result
            all_city_stats[city_name] = stats
            results_df["city"] = city_name
            all_results_list.append(results_df)
    
    # === POOLED ANALYSIS ===
    if all_results_list:
        pooled = pd.concat(all_results_list, ignore_index=True)
        
        print("\n" + "=" * 60)
        print("POOLED ANALYSIS (ALL CITIES)")
        print("=" * 60)
        
        filled = pooled[pooled["filled"] == True]
        unfilled = pooled[pooled["filled"] == False]
        
        print(f"\nTotal maker attempts: {len(pooled):,}")
        print(f"Total fills: {len(filled):,} ({len(filled)/len(pooled)*100:.1f}%)")
        print(f"Total unfilled: {len(unfilled):,}")
        
        if len(filled) > 0:
            print(f"\n--- Adverse Selection on Filled Trades ---")
            print(f"Mean adv_5min: ${filled['adv_5min'].mean():+.4f}")
            print(f"Mean adv_15min: ${filled['adv_15min'].mean():+.4f}")
            print(f"Pct adverse 5min: {filled['adverse_5min'].mean()*100:.1f}%")
            print(f"Pct adverse 15min: {filled['adverse_15min'].mean()*100:.1f}%")
            print(f"Mean PnL 5min: ${filled['pnl_5min'].mean():+.4f}")
            print(f"Mean PnL 15min: ${filled['pnl_15min'].mean():+.4f}")
            print(f"PnL positive 5min: {(filled['pnl_5min'] > 0).mean()*100:.1f}%")
            print(f"PnL positive 15min: {(filled['pnl_15min'] > 0).mean()*100:.1f}%")
            
            # Buy vs sell
            buys = filled[filled["direction"] == "buy"]
            sells = filled[filled["direction"] == "sell"]
            print(f"\nBuy fills: {len(buys)}, adv_5min mean: ${buys['adv_5min'].mean():+.4f}, adverse: {buys['adverse_5min'].mean()*100:.1f}%")
            print(f"Sell fills: {len(sells)}, adv_5min mean: ${sells['adv_5min'].mean():+.4f}, adverse: {sells['adverse_5min'].mean()*100:.1f}%")
        
        if len(unfilled) > 0:
            print(f"\n--- Unfilled Trades ---")
            print(f"Mean mid change (unfilled): ${unfilled['unfilled_mid_change'].mean():+.4f}")
            buys_unfilled = unfilled[unfilled["direction"] == "buy"]
            sells_unfilled = unfilled[unfilled["direction"] == "sell"]
            if len(buys_unfilled) > 0:
                print(f"Unfilled buys: mean mid change ${buys_unfilled['unfilled_mid_change'].mean():+.4f}")
                print(f"  (positive = missed profit, negative = avoided loss)")
            if len(sells_unfilled) > 0:
                print(f"Unfilled sells: mean mid change ${sells_unfilled['unfilled_mid_change'].mean():+.4f}")
        
        # === FALSIFICATION CHECK ===
        print(f"\n{'='*60}")
        print("FALSIFICATION CRITERIA CHECK")
        print("=" * 60)
        
        # Criterion 1: Systematic adverse fills
        adv_pct = filled["adverse_5min"].mean() if len(filled) > 0 else 0
        crit1 = adv_pct < 0.40
        print(f"\n[1] Systematic adverse <40%? {adv_pct*100:.1f}% adverse {'✓' if crit1 else '✗ FAIL'}")
        
        # Criterion 2: Net positive EV after fees
        pnl_mean = filled["pnl_5min"].mean() if len(filled) > 0 else -999
        crit2 = pnl_mean > 0
        print(f"[2] Net PnL > $0? ${pnl_mean:+.4f} {'✓' if crit2 else '✗ FAIL'}")
        
        # Criterion 3: City concentration — more than 3 cities >40% adverse
        city_adv = {}
        for city in GATE_CITIES:
            cdata = pooled[pooled["city"] == city]
            cfilled = cdata[cdata["filled"] == True]
            if len(cfilled) >= 10:
                city_adv[city] = cfilled["adverse_5min"].mean()
        
        bad_cities = sum(1 for v in city_adv.values() if v is not None and v > 0.40)
        crit3 = bad_cities <= 3
        bad_city_list = [c for c, v in city_adv.items() if v is not None and v > 0.40]
        print(f"[3] ≤3 cities with >40% adverse? {bad_cities} bad cities: {bad_city_list} {'✓' if crit3 else '✗ FAIL'}")
        
        # Criterion 4: Model update windows
        is_update = filled["hour_utc"].isin(MODEL_UPDATE_START_HOURS) if len(filled) > 0 else pd.Series([], dtype=bool)
        if is_update.sum() > 0:
            update_adv = filled.loc[is_update, "adverse_5min"].mean()
            non_update_adv = filled.loc[~is_update, "adverse_5min"].mean()
            crit4 = update_adv < 0.60
            print(f"[4] Model update adverse <60%? {update_adv*100:.1f}% (non-update: {non_update_adv*100:.1f}%) {'✓' if crit4 else '✗ FAIL'}")
        else:
            crit4 = True
            print(f"[4] Model update windows: no data in update hours")
        
        # Criterion 5: Wide-spread brackets
        wide = filled[filled["entry_spread"] > 0.05] if len(filled) > 0 else pd.DataFrame()
        if len(wide) > 0:
            wide_adv = wide["adverse_5min"].mean()
            crit5 = wide_adv < 0.50
            print(f"[5] Wide-spread (>5c) adverse <50%? {wide_adv*100:.1f}% ({len(wide)} fills) {'✓' if crit5 else '✗ FAIL'}")
        else:
            crit5 = True
            print(f"[5] Wide-spread brackets: no data")
        
        passed = sum([crit1, crit2, crit3, crit4, crit5])
        print(f"\nFalsification: {passed}/5 criteria passed {'✓ HYPOTHESIS SURVIVES' if passed >= 3 else '✗ HYPOTHESIS WEAKENED'}")
    
    # Save results
    if all_results_list:
        all_df = pd.concat(all_results_list, ignore_index=True)
        all_df.to_csv(REPORT_DIR / "adverse_selection_results.csv", index=False)
        print(f"\nFull results saved to {REPORT_DIR / 'adverse_selection_results.csv'}")
        
        # Per-city summary
        city_summary = []
        for city, stats in all_city_stats.items():
            row = {
                "city": city,
                "total_simulations": stats.get("total_simulations", 0),
                "total_fills": stats.get("total_fills", 0),
                "fill_rate": stats.get("fill_rate", 0),
                "pct_adverse_5min": stats.get("pct_adverse_5min", None),
                "pct_adverse_15min": stats.get("pct_adverse_15min", None),
                "adv_5min_mean": stats.get("adv_5min_mean", None),
                "adv_15min_mean": stats.get("adv_15min_mean", None),
                "pnl_5min_mean": stats.get("pnl_5min_mean", None),
                "pnl_15min_mean": stats.get("pnl_15min_mean", None),
                "pnl_5min_pos_pct": stats.get("pnl_5min_pos_pct", None),
            }
            city_summary.append(row)
        
        city_df = pd.DataFrame(city_summary)
        city_df.to_csv(REPORT_DIR / "per_city_adverse_selection.csv", index=False)
        print(f"Per-city summary saved to {REPORT_DIR / 'per_city_adverse_selection.csv'}")
    
    # Save stats JSON
    with open(REPORT_DIR / "adverse_selection_stats.json", "w") as f:
        json.dump(all_city_stats, f, cls=NpEncoder, indent=2)
    print(f"Stats saved to {REPORT_DIR / 'adverse_selection_stats.json'}")
    
    print("\nDone.")


if __name__ == "__main__":
    main()
