"""
information_void_market_making.py
====================================
First systematic test of H4: Information-Void Market Making for KXHIGH.

Theory: During periods when no new weather information can arrive (no new model
run, overnight hours, between-METAR gaps), the market is in an "information void."
Nobody has an information advantage. Market makers quoting inside the spread
should experience:
  - Higher fill rates (less competition from informed participants)
  - Lower adverse selection (nobody can pick you off with new info)
  - Better PnL per trade

Void definitions tested:
  1. OVERNIGHT: 06Z-12Z UTC (2am-8am ET / 11pm-5am PT) — lowest information density
     period. No new GFS run available (last run was 00Z+4h=04Z, next at 12Z+4h=16Z).
     No new ECMWF. Daily max usually not yet happening in eastern US.
  2. BETWEEN_GFS: Windows where no GFS run has been available for >3h.
     GFS runs at 00/06/12/18Z, available ~3-4h later.
     After 04Z (00Z+4h), next at 10Z (06Z+4h) → 04Z-10Z void.
     After 10Z, next at 16Z → 10Z-16Z void.
     After 16Z, next at 22Z → 16Z-22Z void.
     After 22Z, next at 04Z → 22Z-04Z void (overnight, overlaps with OVERNIGHT).
  3. COMBINED: Overnight + between GFS gaps, with deduplication.
  4. HRRR_GAP: Windows >60 min after hourly HRRR run availability.
     HRRR hourly, available ~30-60 min after run time.
     After T+1h availability, void until T+2h.
  5. VOID_ANY: Any of the above void definitions.

Falsification criteria:
  C1: Void-period fill rate > non-void fill rate (p < 0.05, one-sided)
  C2: Void-period adverse selection < non-void adverse selection (p < 0.05)
  C3: Void-period inside-spread PnL > $0 (p < 0.05 one-sided)
  C4: At least one void definition produces measurable effect on ≥2 of C1-C3
  C5: At least 3 of 13 core cities show void effect

Usage:
  .venv/Scripts/python.exe scripts/research/information_void_market_making.py

Output:
  - reports/research/information_void_market_making/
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
REPORT_DIR = ROOT / "reports" / "research" / "information_void_market_making"
REPORT_DIR.mkdir(parents=True, exist_ok=True)

# 13 core gate-passing cities
GATE_CITIES = [
    "KXHIGHLAX", "KXHIGHMIA", "KXHIGHTATL", "KXHIGHTBOS",
    "KXHIGHTHOU", "KXHIGHNY", "KXHIGHTDC",
    "KXHIGHTSFO", "KXHIGHTPHX", "KXHIGHTSEA",
    "KXHIGHPHIL", "KXHIGHCHI", "KXHIGHDEN",
]

TICK_SIZE = 0.01  # $0.01 minimum price increment
MAKER_REBATE = 0.0025  # ~$0.0025/contract at mid=$0.50
TAKER_FEE = 0.0055    # ~$0.0055/contract at mid=$0.50
MIN_SPREAD_FOR_INSIDE = 0.03  # 3c spread minimum for inside-room

# ============================================================
# VOID DEFINITIONS (UTC hours)
# ============================================================

# Overnight void: 06Z-12Z. No new GFS or ECMWF available.
# GFS 00Z available ~04Z, GFS 06Z available ~10Z
# Between 04Z and 10Z = GFS void
# Overnight is the window from 06Z (after daily max likely passed for most US cities)
# to 12Z (when new data assimilation cycle begins).
OVERNIGHT_VOID_START = 6   # 06Z
OVERNIGHT_VOID_END = 12    # 12Z

# GFS-based void: after the 2h "fresh" window following each run becomes stale.
# GFS 00Z → available ~04Z. Fresh: 04Z-06Z. Void (stale): 06Z-10Z.
# GFS 06Z → available ~10Z. Fresh: 10Z-12Z. Void (stale): 12Z-16Z.
# GFS 12Z → available ~16Z. Fresh: 16Z-18Z. Void (stale): 18Z-22Z.
# GFS 18Z → available ~22Z. Fresh: 22Z-00Z. Void (stale): 00Z-04Z.
GFS_VOID_WINDOWS = [
    (0, 4),    # 00Z-04Z (stale GFS data)
    (6, 10),   # 06Z-10Z
    (12, 16),  # 12Z-16Z
    (18, 22),  # 18Z-22Z
]

# ECMWF-based void: longer gaps between runs
# ECMWF 00Z → available ~08Z. Fresh: 08Z-12Z. Void: 12Z-20Z.
# ECMWF 12Z → available ~20Z. Fresh: 20Z-00Z. Void: 00Z-08Z.
ECMWF_VOID_WINDOWS = [
    (0, 8),    # 00Z-08Z (stale ECMWF data)
    (12, 20),  # 12Z-20Z
]


def is_in_void_window(hour, windows):
    """Check if a UTC hour falls within any (start, end) void window.
    Handles wrap-around: start > end means overnight (e.g., 22-4)."""
    for start, end in windows:
        if start <= end:
            if start <= hour < end:
                return True
        else:  # wraps around midnight
            if hour >= start or hour < end:
                return True
    return False


def is_void_overnight(hour):
    """Overnight void: 06Z-12Z."""
    return OVERNIGHT_VOID_START <= hour < OVERNIGHT_VOID_END


def is_void_gfs(hour):
    """GFS-based: between GFS availability windows."""
    return is_in_void_window(hour, GFS_VOID_WINDOWS)


def is_void_ecmwf(hour):
    """ECMWF-based: between ECMWF availability windows."""
    return is_in_void_window(hour, ECMWF_VOID_WINDOWS)


def is_void_combined(hour):
    """Any of overnight, GFS void, or ECMWF void."""
    return is_void_overnight(hour) or is_void_gfs(hour)


def _fmt(val, fmt_spec):
    """Safely format a value that might be None."""
    if val is None:
        return "N/A"
    try:
        return f"{val:{fmt_spec}}"
    except (ValueError, TypeError):
        return str(val)


def load_city(city_series):
    """Load one city's merged 1-min data."""
    path = DATA_DIR / f"{city_series}_merged.csv"
    if not path.exists():
        print(f"  WARNING: {path} not found, skipping")
        return None

    dtypes = {
        "yes_bid_open": float, "yes_bid_high": float, "yes_bid_low": float,
        "yes_bid_close": float,
        "yes_ask_open": float, "yes_ask_high": float, "yes_ask_low": float,
        "yes_ask_close": float,
        "midpoint": float, "trade_volume": float, "ensemble_spread_f": float,
    }
    usecols = [
        "candle_ts_utc", "event_ticker", "bracket_ticker", "strike_type",
        "floor_strike", "cap_strike",
        "yes_bid_open", "yes_bid_high", "yes_bid_low", "yes_bid_close",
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

    # Hour of day for void analysis
    df["hour_utc"] = df["candle_ts_utc"].dt.hour

    # Tag void periods
    df["void_overnight"] = df["hour_utc"].apply(is_void_overnight)
    df["void_gfs"] = df["hour_utc"].apply(is_void_gfs)
    df["void_ecmwf"] = df["hour_utc"].apply(is_void_ecmwf)
    df["void_combined"] = df["hour_utc"].apply(is_void_combined)

    return df


def simulate_maker_fill(group_df, lookahead_minutes=5):
    """
    Simulate maker fill decisions for one (event, bracket) group using OHLC data.
    Same methodology as kxhigh_adverse_selection_historical.py.
    """
    rows = group_df.to_dict("records")
    results = []

    for i, row in enumerate(rows):
        spread = row["spread"]
        if spread <= MIN_SPREAD_FOR_INSIDE:
            continue

        lookahead_ts = row["candle_ts_utc"] + pd.Timedelta(minutes=lookahead_minutes)

        # Find future rows up to lookahead cutoff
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

        maker_bid_price = entry_bid + TICK_SIZE
        maker_ask_price = entry_ask - TICK_SIZE

        fill_buy_idx = None
        fill_sell_idx = None

        for idx, f in enumerate(future):
            if f["yes_bid_high"] >= maker_bid_price or (idx == 0 and f["yes_bid_open"] >= maker_bid_price):
                fill_buy_idx = idx
                break

        for idx, f in enumerate(future):
            if f["yes_ask_low"] <= maker_ask_price or (idx == 0 and f["yes_ask_open"] <= maker_ask_price):
                fill_sell_idx = idx
                break

        entry_mid = row["midpoint"]
        void_info = {
            "void_overnight": row["void_overnight"],
            "void_gfs": row["void_gfs"],
            "void_ecmwf": row["void_ecmwf"],
            "void_combined": row["void_combined"],
        }

        # ====== BUY SIDE ======
        if fill_buy_idx is not None:
            fill_row = future[fill_buy_idx]
            fill_mid = fill_row["midpoint"]
            adv_within = fill_row["yes_bid_close"] - maker_bid_price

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

            adv_5min = mid_5min - fill_mid
            adv_15min = mid_15min - fill_mid

            pnl_5min = mid_5min - maker_bid_price - TAKER_FEE + MAKER_REBATE
            pnl_15min = mid_15min - maker_bid_price - TAKER_FEE + MAKER_REBATE

            results.append({
                **void_info,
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
            last_future = future[-1]
            mid_change = last_future["midpoint"] - entry_mid
            results.append({
                **void_info,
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
            adv_within = maker_ask_price - fill_row["yes_ask_close"]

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

            adv_5min = fill_mid - mid_5min
            adv_15min = fill_mid - mid_15min

            pnl_5min = maker_ask_price - mid_5min - TAKER_FEE + MAKER_REBATE
            pnl_15min = maker_ask_price - mid_15min - TAKER_FEE + MAKER_REBATE

            results.append({
                **void_info,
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
                **void_info,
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


def compute_void_nonvoid_stats(results_df, void_col):
    """
    For a given void column, compute stats comparing void vs non-void periods.
    """
    filled = results_df[results_df["filled"] == True].copy()
    all_attempts = results_df.copy()

    void_filled = filled[filled[void_col] == True]
    nonvoid_filled = filled[filled[void_col] == False]
    void_all = all_attempts[all_attempts[void_col] == True]
    nonvoid_all = all_attempts[all_attempts[void_col] == False]

    stats = {}

    # Fill rates
    stats["void_fill_rate"] = len(void_filled) / len(void_all) if len(void_all) > 0 else None
    stats["nonvoid_fill_rate"] = len(nonvoid_filled) / len(nonvoid_all) if len(nonvoid_all) > 0 else None
    stats["n_void_attempts"] = len(void_all)
    stats["n_nonvoid_attempts"] = len(nonvoid_all)
    stats["n_void_fills"] = len(void_filled)
    stats["n_nonvoid_fills"] = len(nonvoid_filled)

    # Adverse selection
    if len(void_filled) > 0:
        stats["void_adv_5min_mean"] = void_filled["adv_5min"].mean()
        stats["void_pct_adverse_5min"] = void_filled["adverse_5min"].mean()
        stats["void_pnl_5min_mean"] = void_filled["pnl_5min"].mean()
        stats["void_pnl_5min_pos_pct"] = (void_filled["pnl_5min"] > 0).mean()
    else:
        stats["void_adv_5min_mean"] = None
        stats["void_pct_adverse_5min"] = None
        stats["void_pnl_5min_mean"] = None
        stats["void_pnl_5min_pos_pct"] = None

    if len(nonvoid_filled) > 0:
        stats["nonvoid_adv_5min_mean"] = nonvoid_filled["adv_5min"].mean()
        stats["nonvoid_pct_adverse_5min"] = nonvoid_filled["adverse_5min"].mean()
        stats["nonvoid_pnl_5min_mean"] = nonvoid_filled["pnl_5min"].mean()
        stats["nonvoid_pnl_5min_pos_pct"] = (nonvoid_filled["pnl_5min"] > 0).mean()
    else:
        stats["nonvoid_adv_5min_mean"] = None
        stats["nonvoid_pct_adverse_5min"] = None
        stats["nonvoid_pnl_5min_mean"] = None
        stats["nonvoid_pnl_5min_pos_pct"] = None

    # Permutation test for fill rate difference (void - nonvoid)
    if len(void_all) > 50 and len(nonvoid_all) > 50:
        obs_diff = stats["void_fill_rate"] - stats["nonvoid_fill_rate"]
        combined = pd.concat([
            void_all[["filled"]].assign(group="void"),
            nonvoid_all[["filled"]].assign(group="nonvoid"),
        ])
        n_void = len(void_all)
        n_nonvoid = len(nonvoid_all)
        np.random.seed(42)
        perm_diffs = []
        for _ in range(1000):
            shuffled = combined["filled"].sample(frac=1, random_state=np.random.randint(0, 999999)).values
            perm_void = shuffled[:n_void].mean()
            perm_nonvoid = shuffled[n_void:].mean()
            perm_diffs.append(perm_void - perm_nonvoid)
        perm_diffs = np.array(perm_diffs)
        stats["fill_rate_diff"] = float(obs_diff)
        stats["fill_rate_perm_p"] = float((perm_diffs >= obs_diff).mean())

    # Permutation test for adverse selection difference (void adv - nonvoid adv)
    if len(void_filled) > 50 and len(nonvoid_filled) > 50:
        obs_adv_diff = stats["void_pct_adverse_5min"] - stats["nonvoid_pct_adverse_5min"]
        combined_adv = pd.concat([
            void_filled[["adverse_5min"]].assign(group="void"),
            nonvoid_filled[["adverse_5min"]].assign(group="nonvoid"),
        ])
        n_void_adv = len(void_filled)
        n_nonvoid_adv = len(nonvoid_filled)
        np.random.seed(43)
        perm_advs = []
        for _ in range(1000):
            shuffled = combined_adv["adverse_5min"].sample(frac=1, random_state=np.random.randint(0, 999999)).values
            perm_v = shuffled[:n_void_adv].mean()
            perm_nv = shuffled[n_void_adv:].mean()
            perm_advs.append(perm_v - perm_nv)
        perm_advs = np.array(perm_advs)
        stats["adv_diff"] = float(obs_adv_diff)
        stats["adv_perm_p"] = float((perm_advs <= obs_adv_diff).mean())

    # Permutation test for PnL > 0 in void
    if len(void_filled) >= 10:
        obs_pnl = void_filled["pnl_5min"].mean()
        np.random.seed(44)
        perm_pnls = []
        for _ in range(1000):
            sample = void_filled["pnl_5min"].sample(frac=1, random_state=np.random.randint(0, 999999)).values
            # Randomly flip signs to create null distribution centered at 0
            flips = np.random.choice([-1, 1], size=len(sample))
            perm_pnls.append((flips * sample).mean())
        perm_pnls = np.array(perm_pnls)
        stats["void_pnl_mean"] = float(obs_pnl)
        stats["void_pnl_perm_p"] = float((perm_pnls >= obs_pnl).mean())

    # PnL per trade comparison
    if len(void_filled) > 0 and len(nonvoid_filled) > 0:
        stats["pnl_ratio"] = float(stats["void_pnl_5min_mean"] / stats["nonvoid_pnl_5min_mean"]) if stats["nonvoid_pnl_5min_mean"] and stats["nonvoid_pnl_5min_mean"] != 0 else None

    return stats


def analyze_city(city_series, lookahead=5):
    """Run information-void analysis for one city."""
    print(f"\n{'='*60}")
    print(f"Loading {city_series}...")

    df = load_city(city_series)
    if df is None:
        return None

    print(f"  {len(df):,} rows, {df['event_ticker'].nunique()} events, {df['bracket_ticker'].nunique()} brackets")

    # Print void labeling stats
    for void_col in ["void_overnight", "void_gfs", "void_ecmwf", "void_combined"]:
        pct = df[void_col].mean() * 100
        print(f"  {void_col}: {pct:.1f}% of rows are void")

    # Filter to viable brackets only
    viable = df[df["spread"] > MIN_SPREAD_FOR_INSIDE].copy()
    print(f"  Viable brackets (spread > $0.03): {len(viable):,} rows ({len(viable)/len(df)*100:.1f}%)")

    # Stratified sampling to manage runtime
    if len(viable) > 20000:
        viable_sample = viable.sample(n=20000, random_state=42).reset_index(drop=True)
        print(f"  Sampling {len(viable_sample):,} rows for simulation")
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

    # === ANALYSIS BY VOID DEFINITION ===
    void_defs = ["void_overnight", "void_gfs", "void_ecmwf", "void_combined"]
    city_stats = {}

    for void_col in void_defs:
        city_stats[void_col] = compute_void_nonvoid_stats(results_df, void_col)

    # Also compute overall stats for reference
    filled = results_df[results_df["filled"] == True]
    city_stats["overall"] = {
        "total_simulations": len(results_df),
        "total_fills": len(filled),
        "fill_rate": len(filled) / len(results_df) if len(results_df) > 0 else 0,
        "n_buy_fills": len(filled[filled["direction"] == "buy"]),
        "n_sell_fills": len(filled[filled["direction"] == "sell"]),
        "pct_adverse_5min": filled["adverse_5min"].mean() if len(filled) > 0 else None,
        "pnl_5min_mean": filled["pnl_5min"].mean() if len(filled) > 0 else None,
    }

    print(f"  Overall: {city_stats['overall']['total_fills']} fills, "
          f"fill rate {city_stats['overall']['fill_rate']*100:.1f}%, "
          f"adverse {city_stats['overall']['pct_adverse_5min']*100:.1f}%, "
          f"PnL ${city_stats['overall']['pnl_5min_mean']:+.4f}")

    # Print key void vs non-void comparisons
    for void_col in void_defs:
        vs = city_stats[void_col]
        print(f"  {void_col}: void fill {_fmt(vs.get('void_fill_rate', 0)*100, '.1f')}% vs "
              f"non-void {_fmt(vs.get('nonvoid_fill_rate', 0)*100, '.1f')}%, "
              f"void adv {_fmt(vs.get('void_pct_adverse_5min', 0)*100, '.1f')}% vs "
              f"non-void {_fmt(vs.get('nonvoid_pct_adverse_5min', 0)*100, '.1f')}%, "
              f"void PnL ${_fmt(vs.get('void_pnl_5min_mean', 0), '+.4f')}")

    return city_series, city_stats, results_df


def main():
    print("=" * 60)
    print("H4: INFORMATION-VOID MARKET MAKING FOR KXHIGH")
    print("=" * 60)
    print(f"\nCities: {', '.join(GATE_CITIES)}")
    print(f"Data: merged 1-min KXHIGH")
    print(f"Min spread: ${MIN_SPREAD_FOR_INSIDE:.2f}")
    print(f"\nVoid definitions:")
    print(f"  OVERNIGHT: 06Z-12Z UTC")
    print(f"  GFS_VOID: between GFS availability windows")
    print(f"  ECMWF_VOID: between ECMWF availability windows")
    print(f"  COMBINED: overnight OR GFS void")

    all_city_stats = {}
    all_results_list = []

    for city in GATE_CITIES:
        result = analyze_city(city, lookahead=5)
        if result is None:
            continue
        if len(result) == 2:
            all_city_stats[city] = result[1]
        else:
            city_name, stats, results_df = result
            all_city_stats[city_name] = stats
            results_df["city"] = city_name
            all_results_list.append(results_df)

    # === POOLED ANALYSIS ===
    if not all_results_list:
        print("\nNo results from any city. Aborting.")
        return

    pooled = pd.concat(all_results_list, ignore_index=True)
    filled = pooled[pooled["filled"] == True]

    print("\n" + "=" * 60)
    print("POOLED ANALYSIS (ALL CITIES)")
    print("=" * 60)
    print(f"\nTotal maker attempts: {len(pooled):,}")
    print(f"Total fills: {len(filled):,} ({len(filled)/len(pooled)*100:.1f}%)")

    void_defs = ["void_overnight", "void_gfs", "void_ecmwf", "void_combined"]

    print(f"\n{'='*60}")
    print("VOID vs NON-VOID COMPARISON (POOLED)")
    print(f"{'='*60}")

    pooled_results = {}
    for void_col in void_defs:
        pooled_results[void_col] = compute_void_nonvoid_stats(pooled, void_col)
        vs = pooled_results[void_col]
        print(f"\n--- {void_col} ---")
        print(f"  Void: {vs['n_void_attempts']:,} attempts, {vs['n_void_fills']:,} fills "
              f"({vs['void_fill_rate']*100:.1f}%)")
        print(f"  Non-void: {vs['n_nonvoid_attempts']:,} attempts, {vs['n_nonvoid_fills']:,} fills "
              f"({vs['nonvoid_fill_rate']*100:.1f}%)")
        if vs.get("fill_rate_perm_p") is not None:
            print(f"  Fill rate diff: {vs['fill_rate_diff']*100:+.2f}pp "
                  f"(p={vs['fill_rate_perm_p']:.4f})")
        print(f"  Void adverse: {vs.get('void_pct_adverse_5min', 0)*100:.1f}%")
        print(f"  Non-void adverse: {vs.get('nonvoid_pct_adverse_5min', 0)*100:.1f}%")
        if vs.get("adv_perm_p") is not None:
            print(f"  Adverse diff: {vs.get('adv_diff', 0)*100:+.2f}pp "
                  f"(p={vs['adv_perm_p']:.4f})")
        print(f"  Void PnL: ${vs.get('void_pnl_5min_mean', 0):+.4f}/trade "
              f"(p={vs.get('void_pnl_perm_p', 'N/A')})")
        print(f"  Void PnL positive: {vs.get('void_pnl_5min_pos_pct', 0)*100:.1f}%")
        print(f"  Non-void PnL: ${vs.get('nonvoid_pnl_5min_mean', 0):+.4f}/trade")

    # === PER-CITY ANALYSIS ===
    print(f"\n{'='*60}")
    print("PER-CITY VOID EFFECT (COMBINED VOID)")
    print(f"{'='*60}")

    city_void_results = []
    for city_name, stats in all_city_stats.items():
        if isinstance(stats, dict) and "void_combined" in stats:
            vs = stats["void_combined"]
            city_void_results.append({
                "city": city_name,
                "void_fill_rate": vs.get("void_fill_rate", 0),
                "nonvoid_fill_rate": vs.get("nonvoid_fill_rate", 0),
                "fill_rate_diff": vs.get("fill_rate_diff", 0),
                "fill_rate_perm_p": vs.get("fill_rate_perm_p", 1.0),
                "void_adv_pct": vs.get("void_pct_adverse_5min", 0),
                "nonvoid_adv_pct": vs.get("nonvoid_pct_adverse_5min", 0),
                "void_pnl": vs.get("void_pnl_5min_mean", 0),
                "void_pnl_perm_p": vs.get("void_pnl_perm_p", 1.0),
                "n_void_fills": vs.get("n_void_fills", 0),
                "n_nonvoid_fills": vs.get("n_nonvoid_fills", 0),
            })

    city_df = pd.DataFrame(city_void_results)

    # Check which cities have positive void effect
    # Criterion: higher fill rate OR lower adverse OR positive PnL in void
    cities_with_fill_improvement = sum(
        1 for _, r in city_df.iterrows()
        if r["fill_rate_diff"] > 0.01 and r["fill_rate_perm_p"] < 0.10
    )
    cities_with_adv_improvement = sum(
        1 for _, r in city_df.iterrows()
        if r["void_adv_pct"] < r["nonvoid_adv_pct"] - 0.01 and r["n_void_fills"] >= 30
    )
    cities_with_pnl_positive = sum(
        1 for _, r in city_df.iterrows()
        if r["void_pnl"] > 0 and r["void_pnl_perm_p"] < 0.10 and r["n_void_fills"] >= 10
    )

    print(f"\nCities with fill rate improvement (void > non-void +1pp, p<0.10): "
          f"{cities_with_fill_improvement}/{len(city_df)}")
    print(f"Cities with adverse reduction (void < non-void -1pp, n>=30): "
          f"{cities_with_adv_improvement}/{len(city_df)}")
    print(f"Cities with positive void PnL (p<0.10, n>=10): "
          f"{cities_with_pnl_positive}/{len(city_df)}")

    print(f"\nPer-city detail (sorted by void fill rate diff):")
    for _, r in city_df.sort_values("fill_rate_diff", ascending=False).iterrows():
        sig = "***" if r["fill_rate_perm_p"] < 0.05 else "**" if r["fill_rate_perm_p"] < 0.10 else ""
        print(f"  {r['city']}: void fill {r['void_fill_rate']*100:.1f}% vs non-void {r['nonvoid_fill_rate']*100:.1f}% "
              f"(diff {r['fill_rate_diff']*100:+.2f}pp{sig}), "
              f"void adv {r['void_adv_pct']*100:.1f}%, "
              f"void PnL ${r['void_pnl']:+.4f} "
              f"(n_void={int(r['n_void_fills'])}, n_non={int(r['n_nonvoid_fills'])})")

    # === FALSIFICATION CRITERIA CHECK ===
    print(f"\n{'='*60}")
    print("FALSIFICATION CRITERIA CHECK")
    print("=" * 60)

    # C1: Void-period fill rate > non-void fill rate (p < 0.05)
    # Check combined void
    vs_comb = pooled_results["void_combined"]
    c1_pass = vs_comb.get("fill_rate_perm_p", 1.0) < 0.05 and vs_comb.get("fill_rate_diff", 0) > 0
    print(f"\n[C1] Void fill rate > non-void fill rate? "
          f"diff={vs_comb.get('fill_rate_diff', 0)*100:+.2f}pp "
          f"p={vs_comb.get('fill_rate_perm_p', 1.0):.4f} "
          f"{'✓ PASS' if c1_pass else '✗ FAIL'}")

    # C2: Void-period adverse < non-void (p < 0.05)
    c2_pass = vs_comb.get("adv_perm_p", 1.0) < 0.05 and vs_comb.get("adv_diff", 0) < 0
    print(f"[C2] Void adverse < non-void adverse? "
          f"diff={vs_comb.get('adv_diff', 0)*100:+.2f}pp "
          f"p={vs_comb.get('adv_perm_p', 1.0):.4f} "
          f"{'✓ PASS' if c2_pass else '✗ FAIL'}")

    # C3: Void-period inside-spread PnL > $0 (p < 0.05)
    c3_pass = vs_comb.get("void_pnl_perm_p", 1.0) < 0.05 and vs_comb.get("void_pnl_mean", 0) > 0
    print(f"[C3] Void PnL > $0? "
          f"${vs_comb.get('void_pnl_mean', 0):+.4f} "
          f"p={vs_comb.get('void_pnl_perm_p', 1.0):.4f} "
          f"{'✓ PASS' if c3_pass else '✗ FAIL'}")

    # C4: At least one void definition produces measurable effect on ≥2 of C1-C3
    effective_defs = 0
    for void_col in void_defs:
        vs = pooled_results[void_col]
        effects = 0
        if vs.get("fill_rate_perm_p", 1.0) < 0.10 and abs(vs.get("fill_rate_diff", 0)) > 0.005:
            effects += 1
        if vs.get("adv_perm_p", 1.0) < 0.10 and vs.get("adv_diff", 0) < -0.005:
            effects += 1
        if vs.get("void_pnl_perm_p", 1.0) < 0.10 and vs.get("void_pnl_mean", 0) > 0:
            effects += 1
        if effects >= 2:
            effective_defs += 1

    c4_pass = effective_defs >= 1
    print(f"[C4] ≥1 void definition with ≥2 effects? "
          f"{effective_defs} definitions effective "
          f"{'✓ PASS' if c4_pass else '✗ FAIL'}")

    # C5: At least 3 cities show void effect
    cities_with_any_effect = 0
    for _, r in city_df.iterrows():
        effects = 0
        if r["fill_rate_diff"] > 0.01 and r["fill_rate_perm_p"] < 0.10:
            effects += 1
        if r["void_adv_pct"] < r["nonvoid_adv_pct"] - 0.01 and r["n_void_fills"] >= 30:
            effects += 1
        if r["void_pnl"] > 0 and r["void_pnl_perm_p"] < 0.10 and r["n_void_fills"] >= 10:
            effects += 1
        if effects >= 1:
            cities_with_any_effect += 1

    c5_pass = cities_with_any_effect >= 3
    print(f"[C5] ≥3 cities with void effect? "
          f"{cities_with_any_effect} cities "
          f"{'✓ PASS' if c5_pass else '✗ FAIL'}")

    passed = sum([c1_pass, c2_pass, c3_pass, c4_pass, c5_pass])
    thresholds = "4/5 for CONFIRMED, 2-3/5 for PARTIAL, 0-1/5 for FALSIFIED"
    result = "✓ HYPOTHESIS CONFIRMED" if passed >= 4 else \
             "~ HYPOTHESIS PARTIALLY CONFIRMED" if passed >= 2 else \
             "✗ HYPOTHESIS FALSIFIED"
    print(f"\nResult: {passed}/5 criteria passed → {result}")
    print(f"Thresholds: {thresholds}")

    # === HOURLY ANALYSIS ===
    print(f"\n{'='*60}")
    print("HOURLY ANALYSIS (ALL CITIES POOLED)")
    print("=" * 60)

    hourly_stats = []
    for hour in range(24):
        h = filled[filled["hour_utc"] == hour]
        h_all = pooled[pooled["hour_utc"] == hour]
        if len(h) >= 10:
            hr = len(h) / len(h_all) * 100 if len(h_all) > 0 else 0
            hourly_stats.append({
                "hour_utc": hour,
                "n_attempts": len(h_all),
                "n_fills": len(h),
                "fill_rate_pct": hr,
                "adv_pct": h["adverse_5min"].mean() * 100,
                "pnl_mean": h["pnl_5min"].mean(),
                "n_pos_pnl": (h["pnl_5min"] > 0).sum(),
                "pct_pos_pnl": (h["pnl_5min"] > 0).mean() * 100,
            })

    hourly_df = pd.DataFrame(hourly_stats)
    print(f"{'Hour':>5} {'Attempts':>9} {'Fills':>7} {'Fill%':>7} {'Adv%':>7} {'PnL':>8} {'%Pos':>6}")
    for _, r in hourly_df.iterrows():
        void_mark = " [VOID]" if is_void_combined(int(r["hour_utc"])) else ""
        print(f"{int(r['hour_utc']):5d} {int(r['n_attempts']):>9,} {int(r['n_fills']):>7,} "
              f"{r['fill_rate_pct']:>6.1f}% {r['adv_pct']:>6.1f}% "
              f"${r['pnl_mean']:>+.4f} {r['pct_pos_pnl']:>5.1f}%{void_mark}")

    # === SAVE OUTPUTS ===
    if all_results_list:
        all_df = pd.concat(all_results_list, ignore_index=True)
        all_df.to_csv(REPORT_DIR / "void_mm_results.csv", index=False)
        print(f"\nFull results saved to {REPORT_DIR / 'void_mm_results.csv'}")

        city_df.to_csv(REPORT_DIR / "per_city_void_mm.csv", index=False)
        print(f"Per-city summary saved to {REPORT_DIR / 'per_city_void_mm.csv'}")

        hourly_df.to_csv(REPORT_DIR / "hourly_void_mm.csv", index=False)
        print(f"Hourly summary saved to {REPORT_DIR / 'hourly_void_mm.csv'}")

    # Save pooled and per-city stats
    save_results = {
        "pooled": {
            void_col: pooled_results[void_col]
            for void_col in void_defs
        },
        "falsification": {
            "c1_pass": c1_pass, "c2_pass": c2_pass, "c3_pass": c3_pass,
            "c4_pass": c4_pass, "c5_pass": c5_pass,
            "passed": passed, "result": result,
        },
    }
    with open(REPORT_DIR / "void_mm_stats.json", "w") as f:
        json.dump(save_results, f, cls=NpEncoder, indent=2)
    print(f"Stats saved to {REPORT_DIR / 'void_mm_stats.json'}")

    print("\nDone.")


if __name__ == "__main__":
    main()
