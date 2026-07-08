"""
ev_pipeline_historical_backtest_hrrr13.py
===========================================
Full historical backtest of the Section C EV pipeline with HRRR-enhanced
ensemble across ALL 13 gate-passing cities.

Extends the original 10-city 4-model backtest (ev_pipeline_historical_backtest.py)
by:
  1. Including 3 new gate-passing cities (KPHL, KORD, KDEN)
  2. Using HRRR-enhanced ensemble predictions (5-model blend)
  3. Comparing against original 4-model baseline

Execution models:
  - TAKER: buy at ask / hit bid. Fee = 0.55 cents/contract.
  - MAKER_MID: fill at midpoint. Rebate = 0.25 cents/contract.
  - MAKER_INSIDE: fill at midpoint +/- 1/3 spread. Rebate = 0.25 cents/contract.

Usage:
  .venv/Scripts/python.exe scripts/research/ev_pipeline_historical_backtest_hrrr13.py

Output:
  - reports/research/ev_pipeline_backtest_hrrr13/backtest_results.csv
  - reports/research/ev_pipeline_backtest_hrrr13/backtest_summary.json
  - reports/research/ev_pipeline_backtest_hrrr13/per_city_results.csv
  - reports/research/ev_pipeline_backtest_hrrr13/comparison_with_original.csv
  - reports/research/ev_pipeline_backtest_hrrr13/analysis_report.md
"""

import os
import sys
import json
import math
from pathlib import Path
from datetime import datetime
from collections import defaultdict

import numpy as np
import pandas as pd
from scipy import stats

ROOT = Path(__file__).resolve().parent.parent.parent

# -------------------------------------------------------------------
# Paths
# -------------------------------------------------------------------
MARKET_DATA = ROOT / "data" / "processed" / "kalshi_allcities_t24h_2026_with_ground_truth.csv"
ECMWF_DIR = ROOT / "data" / "external" / "ecmwf_archive"
OPENMETEO_DIR = ROOT / "data" / "external"
GATE_RESULTS = ROOT / "strategies" / "weather_modeling" / "section_c_gate_results.csv"
SIGMA_PATH = ROOT / "strategies" / "weather_modeling" / "section_c_sigma_estimates.json"
RIDGE_COEFS = ROOT / "strategies" / "weather_modeling" / "ridge_coefficients_4model.json"
HRRR_RAW = ROOT / "reports" / "research" / "hrrr_ensemble_integration" / "hrrr_data_raw.csv"
ORIGINAL_BACKTEST = ROOT / "reports" / "research" / "ev_pipeline_backtest" / "per_city_results.csv"
OUTPUT_DIR = ROOT / "reports" / "research" / "ev_pipeline_backtest_hrrr13"
OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

# -------------------------------------------------------------------
# Parameters
# -------------------------------------------------------------------
SPREAD_THRESHOLD = 0.02       # Minimum spread to consider maker entry (2 cents)
MIN_NET_EV = 0.01             # Minimum net EV after fees to trade (1 cent)
KALSHI_TAKER_FEE = 0.0055     # $0.0055 per contract
KALSHI_MAKER_REBATE = 0.0025  # $0.0025 rebate per contract
HRRR_BLEND_WEIGHT = 0.4       # Weight for HRRR in blended prediction

# All 13 gate-passing cities with 4MODEL+HRRR feature set
# Station mapping: market data uses KMDW for Chicago; ECWMF/HRRR data uses KORD
# The gate results use KORD
GATE_CITIES = {
    "KLAX": {"features": "4MODEL+HRRR", "gate_advantage": 0.701},
    "KMIA": {"features": "4MODEL+HRRR", "gate_advantage": 0.352},
    "KATL": {"features": "4MODEL+HRRR", "gate_advantage": 0.824},
    "KBOS": {"features": "4MODEL+HRRR", "gate_advantage": 0.698},
    "KHOU": {"features": "4MODEL+HRRR", "gate_advantage": 0.088},
    "KNYC": {"features": "4MODEL+HRRR", "gate_advantage": 0.427},
    "KDCA": {"features": "4MODEL+HRRR", "gate_advantage": 0.521},
    "KSFO": {"features": "4MODEL+HRRR", "gate_advantage": 0.215},
    "KPHX": {"features": "4MODEL+HRRR", "gate_advantage": 0.307},
    "KSEA": {"features": "4MODEL+HRRR", "gate_advantage": 0.457},
    "KPHL": {"features": "4MODEL+HRRR", "gate_advantage": 0.574},
    "KORD": {"features": "4MODEL+HRRR", "gate_advantage": 0.464},
    "KDEN": {"features": "4MODEL+HRRR", "gate_advantage": 0.686},
}

# Market data uses KMDW for Chicago; ECMWF/HRRR use KORD
# Map from market nws_station -> model data key
STATION_TO_MODEL = {
    "KLAX": "KLAX", "KMIA": "KMIA", "KATL": "KATL", "KBOS": "KBOS",
    "KHOU": "KHOU", "KNYC": "KNYC", "KDCA": "KDCA",
    "KSFO": "KSFO", "KPHX": "KPHX", "KSEA": "KSEA",
    "KPHL": "KPHL", "KMDW": "KORD", "KDEN": "KDEN",
}

# Model data cities we actually load (for ECMWF archive and HRRR)
MODEL_CITIES = list(GATE_CITIES.keys())  # includes KORD


def load_ridge_coefficients():
    """Load 4-model Ridge coefficients."""
    with open(RIDGE_COEFS) as f:
        return json.load(f)


def load_ecmwf_archive():
    """Load ECMWF archive backfill data."""
    data = {}
    for model_city in GATE_CITIES:
        # Try both KORD and other naming
        for fname_candidate in [f"{model_city}_ecmwf.csv"]:
            filepath = ECMWF_DIR / fname_candidate
            if filepath.exists():
                break
        else:
            print(f"  WARNING: ECMWF archive not found for {model_city}")
            continue
        df = pd.read_csv(filepath)
        df["date"] = pd.to_datetime(df["date"])
        for col in ["temp_gfs_seamless", "temp_icon_global", "temp_gem_global", "temp_ecmwf_ifs04", "temp_ecmwf_ifs025"]:
            if col in df.columns:
                df[f"{col}_f"] = df[col] * 9 / 5 + 32
        data[model_city] = df
        print(f"  Loaded {model_city}: {len(df)} days")
    return data


def load_hrrr_data():
    """Load HRRR daily max temps from the raw CSV."""
    hrrr = defaultdict(dict)  # station -> {date_str: temp_f}
    if not HRRR_RAW.exists():
        print(f"  WARNING: HRRR data not found at {HRRR_RAW}")
        return hrrr
    df = pd.read_csv(HRRR_RAW)
    for _, row in df.iterrows():
        sc = row["station"]
        hrrr[sc][row["date"]] = float(row["temp_f"])
    print(f"  Loaded HRRR: {sum(len(v) for v in hrrr.values())} datapoints across {len(hrrr)} cities")
    return hrrr


def load_sigma_data():
    """Load per-city sigma estimates."""
    with open(SIGMA_PATH) as f:
        return json.load(f)


def get_sigma(sigma_data, city, month):
    """Get sigma for a city, using fallback logic."""
    city_key = city
    # Map KCHI -> KORD for sigma data
    if city_key == "KORD":
        city_key = "KCHI"
    city_sigma = sigma_data.get(city_key)
    if city_sigma is None:
        return 2.0  # Default fallback
    monthly = city_sigma.get("monthly_sigma", {})
    month_str = str(month)
    if month_str in monthly:
        return monthly[month_str]["sigma_f"]
    return city_sigma.get("sigma_all_f", 2.0)


def ridge_predict(temps_f, city, ridge_coefs):
    """Compute 4-model Ridge ensemble prediction."""
    if any(v is None or (isinstance(v, float) and math.isnan(v)) for v in temps_f.values()):
        return None
    ridge = ridge_coefs.get(city)
    if ridge:
        try:
            pred = (
                ridge.get("gfs", 0.25) * temps_f["gfs"]
                + ridge.get("icon", 0.25) * temps_f["icon"]
                + ridge.get("gem", 0.25) * temps_f["gem"]
                + ridge.get("ecmwf", 0.25) * (temps_f["ecmwf"] or 0)
                + ridge.get("intercept", 0)
            )
            if not math.isnan(pred) and pred > -50 and pred < 150:
                return pred
        except (TypeError, ValueError):
            pass
    return None


def load_ensemble_predictions(ridge_coefs, ecmwf_data, hrrr_data, city, dates):
    """
    Load ensemble predictions using blended 4-model Ridge + HRRR.

    Returns:
        dict: {date_str: {"ridge_pred": float, "hrrr_pred": float, "blended_pred": float}}
    """
    results = {}
    ecmwf = ecmwf_data.get(city)
    if ecmwf is None:
        print(f"  WARNING: No ECMWF data for {city}")
        return results

    hrrr = hrrr_data.get(city, {})

    def safe_get(series, col, fallback=None):
        v = series.get(col)
        if v is not None and not (isinstance(v, (float, np.floating)) and math.isnan(v)):
            return float(v)
        if fallback is not None:
            fv = series.get(fallback)
            if fv is not None and not (isinstance(fv, (float, np.floating)) and math.isnan(fv)):
                return float(fv)
        return None

    mask = ecmwf["date"].isin(dates)
    subset = ecmwf[mask]
    for _, row in subset.iterrows():
        d = row["date"].strftime("%Y-%m-%d")
        if d in results:
            continue
        temps = {
            "gfs": safe_get(row, "temp_gfs_seamless_f"),
            "icon": safe_get(row, "temp_icon_global_f"),
            "gem": safe_get(row, "temp_gem_global_f"),
            "ecmwf": safe_get(row, "temp_ecmwf_ifs04_f", "temp_ecmwf_ifs025_f"),
        }
        ridge_pred = ridge_predict(temps, city, ridge_coefs)
        hrrr_val = hrrr.get(d)
        if ridge_pred is not None:
            # Blended prediction: weight HRRR at HRRR_BLEND_WEIGHT
            if hrrr_val is not None:
                blended = (1 - HRRR_BLEND_WEIGHT) * ridge_pred + HRRR_BLEND_WEIGHT * hrrr_val
            else:
                blended = ridge_pred  # fallback to Ridge if no HRRR
            results[d] = {
                "ridge_pred": ridge_pred,
                "hrrr_pred": hrrr_val,
                "blended_pred": blended,
            }
    return results


def compute_p_hit(mu, sigma, floor, cap):
    """P(actual temp in [floor, cap]) ~ N(mu, sigma)."""
    if sigma <= 0:
        return 0.5
    if floor is not None and cap is not None:
        return stats.norm.cdf(cap, mu, sigma) - stats.norm.cdf(floor, mu, sigma)
    elif floor is not None:
        return 1.0 - stats.norm.cdf(floor, mu, sigma)
    elif cap is not None:
        return stats.norm.cdf(cap, mu, sigma)
    return 0.5


def simulate_trade(p_hit, midpoint, bid, ask):
    """Simulate a single bracket trade across 3 execution models."""
    is_buy = p_hit > midpoint
    expected_payout = p_hit

    if is_buy:
        taker_entry = ask + KALSHI_TAKER_FEE
    else:
        taker_entry = bid - KALSHI_TAKER_FEE

    maker_entry = midpoint - KALSHI_MAKER_REBATE if is_buy else midpoint + KALSHI_MAKER_REBATE
    spread = ask - bid
    inside_offset = spread / 3.0
    if is_buy:
        inside_entry = midpoint - inside_offset - KALSHI_MAKER_REBATE
    else:
        inside_entry = midpoint + inside_offset + KALSHI_MAKER_REBATE

    return {
        "is_buy": is_buy,
        "p_hit": p_hit,
        "taker_entry": taker_entry,
        "maker_entry": maker_entry,
        "inside_entry": inside_entry,
        "taker_net_ev": expected_payout - taker_entry,
        "maker_net_ev": expected_payout - maker_entry,
        "inside_net_ev": expected_payout - inside_entry,
        "spread": spread,
    }


def compute_settlement_pnl(result, is_buy, entry_price):
    """Compute actual PnL given settlement outcome."""
    payout = 1.0 if result == "yes" else 0.0
    if is_buy:
        return payout - entry_price
    else:
        return entry_price - payout


def parse_floor_cap(strike_type, floor_val, cap_val):
    """Parse floor and cap, handling NaN/None."""
    floor = None
    cap = None
    try:
        if strike_type == "between":
            floor = float(floor_val) if pd.notna(floor_val) else None
            cap = float(cap_val) if pd.notna(cap_val) else None
        elif strike_type == "greater":
            floor = float(floor_val) if pd.notna(floor_val) else None
        elif strike_type == "less":
            cap = float(cap_val) if pd.notna(cap_val) else None
    except (ValueError, TypeError):
        pass
    return floor, cap


def run_backtest():
    print("=" * 60)
    print("EV PIPELINE HISTORICAL BACKTEST — 13-CITY HRRR-ENHANCED")
    print("=" * 60)
    print()

    # Load data
    print("Loading market data...")
    market = pd.read_csv(MARKET_DATA)
    market["event_date"] = pd.to_datetime(market["event_date"])
    market["candle_ts_utc"] = pd.to_datetime(market["candle_ts_utc"])
    print(f"  Total rows: {len(market)}")

    print("Loading Ridge coefficients...")
    ridge_coefs = load_ridge_coefficients()
    print(f"  {len(ridge_coefs)} cities with coefficients")

    print("Loading ECMWF archive...")
    ecmwf_data = load_ecmwf_archive()

    print("Loading HRRR data...")
    hrrr_data = load_hrrr_data()

    print("Loading sigma estimates...")
    sigma_data = load_sigma_data()

    # Filter to gate-passing cities
    # Market data nws_station uses KMDW for Chicago; map to model city KORD
    print("Filtering to 13 gate-passing cities...")
    market_stations = set(GATE_CITIES.keys())
    # Add KMDW (Chicago in market data) mapped to KORD model city
    market_stations.add("KMDW")

    market = market[market["nws_station"].isin(market_stations)].copy()
    print(f"  Gate-passing city rows: {len(market)}")

    # Filter 2026 only
    market = market[market["event_date"] >= "2026-01-01"].copy()
    print(f"  2026 rows: {len(market)}")

    # Filter valid bracket types
    valid_types = ["between", "greater", "less"]
    market = market[market["strike_type"].isin(valid_types)].copy()
    print(f"  Valid bracket rows: {len(market)}")

    # Remove rows with missing prices
    market = market.dropna(subset=["t24h_yes_bid", "t24h_yes_ask"])
    print(f"  With valid prices: {len(market)}")

    # Group by station and date (use model city for grouping)
    # Map nws_station -> model_city for KMDW -> KORD
    market["model_city"] = market["nws_station"].map(STATION_TO_MODEL)
    unknown_stations = market[market["model_city"].isna()]["nws_station"].unique()
    if len(unknown_stations) > 0:
        print(f"  WARNING: Unknown stations (dropped): {unknown_stations}")
    market = market.dropna(subset=["model_city"])

    city_dates = market.groupby(["model_city", "event_date"])
    print(f"  Unique model_city-dates: {len(city_dates)}")
    print()

    # Batch predictions by model_city
    print("Pre-computing ensemble predictions...")
    all_predictions = {}
    for city in GATE_CITIES:
        city_dates_list = sorted(
            market[market["model_city"] == city]["event_date"].unique()
        )
        print(f"  {city}: {len(city_dates_list)} dates")
        if len(city_dates_list) == 0:
            print(f"    SKIP — no market data for this city")
            continue
        print(f"    Sample dates: {[d.strftime('%Y-%m-%d') for d in city_dates_list[:3]]}")

        preds = load_ensemble_predictions(
            ridge_coefs, ecmwf_data, hrrr_data, city, city_dates_list
        )
        all_predictions[city] = preds
        found = sum(1 for d in city_dates_list if d.strftime("%Y-%m-%d") in preds)
        print(f"    Predictions available: {found}/{len(city_dates_list)}")
        if found > 0:
            sample_date = list(preds.keys())[0]
            sample = preds[sample_date]
            print(f"    Sample: ridge=({sample['ridge_pred']:.2f}F), "
                  f"hrrr=({sample['hrrr_pred']:.2f}F), "
                  f"blended=({sample['blended_pred']:.2f}F)")
    print()

    # Run backtest
    print("Running backtest...")
    trades = []
    stats_container = defaultdict(lambda: {
        "n_taker": 0, "n_maker": 0, "n_inside": 0,
        "pnl_taker": 0.0, "pnl_maker": 0.0, "pnl_inside": 0.0,
        "n_wins": 0, "n_losses": 0,
        "total_midpoint": 0.0,
    })

    for (city, event_date), group in city_dates:
        date_str = event_date.strftime("%Y-%m-%d")
        month = event_date.month

        preds = all_predictions.get(city, {}).get(date_str)
        if preds is None:
            continue

        pred = preds["blended_pred"]
        ridge_only = preds["ridge_pred"]
        sigma = get_sigma(sigma_data, city, month)

        for _, row in group.iterrows():
            strike_type = row["strike_type"]
            floor, cap = parse_floor_cap(strike_type, row["floor_strike"], row["cap_strike"])

            if floor is None and cap is None:
                continue

            bid = float(row["t24h_yes_bid"])
            ask = float(row["t24h_yes_ask"])
            midpoint = float(row["t24h_midpoint"])
            actual_temp = row["actual_temp"]
            result = row["result"]
            original_city = row["nws_station"]

            if bid <= 0 or ask >= 1 or bid >= ask:
                continue

            # Compute P(hit) with blended prediction
            p_hit = compute_p_hit(pred, sigma, floor, cap)
            if p_hit <= 0 or p_hit >= 1:
                continue

            # Also compute P(hit) with Ridge-only for comparison
            p_hit_ridge = compute_p_hit(ridge_only, sigma, floor, cap)

            trade = simulate_trade(p_hit, midpoint, bid, ask)
            ridge_trade = simulate_trade(p_hit_ridge, midpoint, bid, ask)

            settle_taker = compute_settlement_pnl(result, trade["is_buy"], trade["taker_entry"])
            settle_maker = compute_settlement_pnl(result, trade["is_buy"], trade["maker_entry"])
            settle_inside = compute_settlement_pnl(result, trade["is_buy"], trade["inside_entry"])

            # Ridge-only settlement PnL (using ridge-predicted trade direction)
            ridge_settle_maker = compute_settlement_pnl(
                result, ridge_trade["is_buy"], ridge_trade["maker_entry"]
            )

            trade_record = {
                "city": original_city,
                "model_city": city,
                "event_date": date_str,
                "strike_type": strike_type,
                "floor": floor,
                "cap": cap,
                "bid": bid,
                "ask": ask,
                "midpoint": midpoint,
                "spread": trade["spread"],
                "ridge_pred_f": round(ridge_only, 2),
                "hrrr_pred_f": round(preds["hrrr_pred"], 2) if preds["hrrr_pred"] is not None else None,
                "blended_pred_f": round(pred, 2),
                "sigma_f": round(sigma, 3),
                "p_hit_blended": round(p_hit, 4),
                "p_hit_ridge": round(p_hit_ridge, 4),
                "is_buy": trade["is_buy"],
                "taker_net_ev": round(trade["taker_net_ev"], 4),
                "maker_net_ev": round(trade["maker_net_ev"], 4),
                "inside_net_ev": round(trade["inside_net_ev"], 4),
                "actual_temp": actual_temp,
                "result": result,
                "settle_taker": round(settle_taker, 4),
                "settle_maker": round(settle_maker, 4),
                "settle_inside": round(settle_inside, 4),
                "ridge_only_settle_maker": round(ridge_settle_maker, 4),
                "bracket_ticker": row["bracket_ticker"],
            }
            trades.append(trade_record)

            city_key = original_city
            stats_container[city_key]["total_midpoint"] += midpoint

            if trade["taker_net_ev"] > 0:
                stats_container[city_key]["n_taker"] += 1
                stats_container[city_key]["pnl_taker"] += settle_taker
            if trade["maker_net_ev"] > 0:
                stats_container[city_key]["n_maker"] += 1
                stats_container[city_key]["pnl_maker"] += settle_maker
            if trade["inside_net_ev"] > 0:
                stats_container[city_key]["n_inside"] += 1
                stats_container[city_key]["pnl_inside"] += settle_inside

    trades_df = pd.DataFrame(trades)
    print(f"  Total trade records: {len(trades_df)}")

    # Save full results
    trades_df.to_csv(OUTPUT_DIR / "backtest_results.csv", index=False)
    print(f"  Saved: {OUTPUT_DIR / 'backtest_results.csv'}")

    # Compute summaries
    print()
    print("=" * 60)
    print("SUMMARY — 13-CITY HRRR-ENHANCED EV PIPELINE")
    print("=" * 60)

    # Per-city summary
    rows = []
    # Sort cities by original market station name
    city_order = sorted(stats_container.keys(),
                       key=lambda c: list(GATE_CITIES.keys()).index(c) if c in GATE_CITIES else 99)
    # Handle KMDW ordering
    city_order = sorted(city_order)

    for city in city_order:
        s = stats_container[city]
        if s["n_maker"] == 0 and s["n_taker"] == 0:
            continue
        n_win = 0
        n_loss = 0
        city_trades = trades_df[trades_df["city"] == city]
        for _, tr in city_trades.iterrows():
            settle = tr["settle_maker"]
            if settle > 0:
                n_win += 1
            elif settle < 0:
                n_loss += 1

        # Model city for lookup
        model_c = STATION_TO_MODEL.get(city, city)

        rows.append({
            "city": city,
            "model_city": model_c,
            "n_taker": s["n_taker"],
            "n_maker": s["n_maker"],
            "n_inside": s["n_inside"],
            "pnl_taker": round(s["pnl_taker"], 2),
            "pnl_maker": round(s["pnl_maker"], 2),
            "pnl_inside": round(s["pnl_inside"], 2),
            "avg_ev_maker": round(s["pnl_maker"] / max(s["n_maker"], 1), 4),
            "avg_ev_taker": round(s["pnl_taker"] / max(s["n_taker"], 1), 4),
            "n_win": n_win,
            "n_loss": n_loss,
            "n_total": len(city_trades),
            "win_rate": round(n_win / max(n_win + n_loss, 1) * 100, 1),
            "gate_advantage": GATE_CITIES.get(model_c, {}).get("gate_advantage", "N/A"),
            "features": GATE_CITIES.get(model_c, {}).get("features", "N/A"),
        })

    summary_df = pd.DataFrame(rows)
    summary_df.to_csv(OUTPUT_DIR / "per_city_results.csv", index=False)
    print(f"  Saved: {OUTPUT_DIR / 'per_city_results.csv'}")
    print()

    # City summary table
    header = f"{'City':<8} {'Adv':<8} {'n_Taker':<8} {'n_Maker':<8} {'PnL_Tk':<10} {'PnL_Mk':<10} {'PnL_In':<10} {'WR%':<6} {'AvgEV_Mk':<10}"
    print(header)
    print("-" * 90)

    total_taker = 0
    total_maker = 0
    total_inside = 0
    total_n_taker = 0
    total_n_maker = 0
    total_n_inside = 0

    for _, r in summary_df.iterrows():
        adv = r.get("gate_advantage", "N/A")
        if isinstance(adv, (int, float)):
            adv_str = f"{adv:+.3f}"
        else:
            adv_str = str(adv)
        print(f"{r['city']:<8} {adv_str:<8} {r['n_taker']:<8} {r['n_maker']:<8} "
              f"${r['pnl_taker']:<8.2f} ${r['pnl_maker']:<8.2f} ${r['pnl_inside']:<8.2f} "
              f"{r['win_rate']:<5.1f}% ${r['avg_ev_maker']:<8.4f}")
        total_taker += r["pnl_taker"]
        total_maker += r["pnl_maker"]
        total_inside += r["pnl_inside"]
        total_n_taker += r["n_taker"]
        total_n_maker += r["n_maker"]
        total_n_inside += r["n_inside"]

    print("-" * 90)
    print(f"{'TOTAL':<8} {'':<8} {total_n_taker:<8} {total_n_maker:<8} "
          f"${total_taker:<8.2f} ${total_maker:<8.2f} ${total_inside:<8.2f}")

    overall_wins = len(trades_df[trades_df["settle_maker"] > 0])
    overall_losses = len(trades_df[trades_df["settle_maker"] < 0])
    overall_wr = overall_wins / max(overall_wins + overall_losses, 1) * 100

    print()
    print(f"Overall win rate (maker): {overall_wins}/{overall_wins + overall_losses} = {overall_wr:.1f}%")
    print(f"Total trades (maker positive EV): {total_n_maker}")
    print(f"Total maker PnL: ${total_maker:.2f}")
    print(f"Total taker PnL: ${total_taker:.2f}")
    print(f"Total inside PnL: ${total_inside:.2f}")
    print(f"Number of cities with trades: {len(summary_df)}")
    cities_positive_maker = len(summary_df[summary_df["pnl_maker"] > 0])
    print(f"Cities with positive maker PnL: {cities_positive_maker}/{len(summary_df)}")

    # Analysis by bracket type
    print()
    print("=" * 60)
    print("ANALYSIS BY BRACKET TYPE")
    print("=" * 60)

    for bt in ["between", "greater", "less"]:
        bt_trades = trades_df[trades_df["strike_type"] == bt]
        if len(bt_trades) == 0:
            continue
        bt_maker = bt_trades[bt_trades["maker_net_ev"] > 0]
        bt_wins = len(bt_maker[bt_maker["settle_maker"] > 0])
        bt_losses = len(bt_maker[bt_maker["settle_maker"] < 0])
        bt_pnl = bt_maker["settle_maker"].sum()
        print(f"{bt:<10} n_total={len(bt_trades):<6} n_tradeable={len(bt_maker):<6} "
              f"PnL=${bt_pnl:<8.2f} WR={bt_wins/max(bt_wins+bt_losses,1)*100:.1f}%")

    # Analysis by EV threshold
    print()
    print("=" * 60)
    print("ANALYSIS BY EV THRESHOLD")
    print("=" * 60)

    for threshold in [0.01, 0.02, 0.03, 0.05, 0.08, 0.10]:
        thresh_trades = trades_df[trades_df["maker_net_ev"] >= threshold]
        if len(thresh_trades) < 5:
            continue
        thresh_wins = len(thresh_trades[thresh_trades["settle_maker"] > 0])
        thresh_losses = len(thresh_trades[thresh_trades["settle_maker"] < 0])
        thresh_pnl = thresh_trades["settle_maker"].sum()
        print(f"|EV| >= ${threshold:<.2f}: n={len(thresh_trades):<6} "
              f"PnL=${thresh_pnl:<8.2f} WR={thresh_wins/max(thresh_wins+thresh_losses,1)*100:.1f}% "
              f"avg=${thresh_pnl/max(len(thresh_trades),1):<8.4f}")

    # Analysis by month
    print()
    print("=" * 60)
    print("ANALYSIS BY MONTH")
    print("=" * 60)

    trades_df["month"] = pd.to_datetime(trades_df["event_date"]).dt.month
    for month_num in sorted(trades_df["month"].unique()):
        mt = trades_df[trades_df["month"] == month_num]
        mt_tradeable = mt[mt["maker_net_ev"] > 0]
        if len(mt_tradeable) < 5:
            continue
        mt_pnl = mt_tradeable["settle_maker"].sum()
        mt_wins = len(mt_tradeable[mt_tradeable["settle_maker"] > 0])
        mt_losses = len(mt_tradeable[mt_tradeable["settle_maker"] < 0])
        month_name = datetime(2026, month_num, 1).strftime("%b")
        print(f"{month_name:<6} n={len(mt_tradeable):<6} "
              f"PnL=${mt_pnl:<8.2f} WR={mt_wins/max(mt_wins+mt_losses,1)*100:.1f}% "
              f"avg=${mt_pnl/max(len(mt_tradeable),1):<8.4f}")

    # === Comparison with original 10-city 4-model backtest ===
    print()
    print("=" * 60)
    print("COMPARISON WITH ORIGINAL 10-CITY 4-MODEL BACKTEST")
    print("=" * 60)

    # Load original results if available
    original = None
    if ORIGINAL_BACKTEST.exists():
        original = pd.read_csv(ORIGINAL_BACKTEST)
        print(f"Loaded original results from {ORIGINAL_BACKTEST}")

    # Compare HRRR vs Ridge-only on the same trades
    print()
    print("HRRR-enhanced vs Ridge-only comparison (same trades):")
    print(f"{'Metric':<45} {'HRRR':<15} {'Ridge':<15}")
    print("-" * 75)

    # For maker trades only
    hrrr_trades = trades_df[trades_df["maker_net_ev"] > 0]
    # Ridge-only: use the ridge_settle_maker column for same trades
    ridge_maker_trades = trades_df[trades_df["maker_net_ev"] > 0]  # same rows

    hrrr_total = hrrr_trades["settle_maker"].sum()
    ridge_total = ridge_maker_trades["ridge_only_settle_maker"].sum()

    print(f"{'Maker Total PnL':<45} ${hrrr_total:<12.2f} ${ridge_total:<12.2f}")
    print(f"{'Maker Trades':<45} {len(hrrr_trades):<15} {len(ridge_maker_trades):<15}")

    hrrr_wr = len(hrrr_trades[hrrr_trades["settle_maker"] > 0]) / max(len(hrrr_trades), 1) * 100
    ridge_wr = len(ridge_maker_trades[ridge_maker_trades["ridge_only_settle_maker"] > 0]) / max(len(ridge_maker_trades), 1) * 100
    print(f"{'Maker Win Rate':<45} {hrrr_wr:<15.1f}% {ridge_wr:<15.1f}%")

    # Per-city comparison
    if original is not None:
        print()
        print("Per-city comparison: HRRR 13-city vs Original 10-city (maker)")
        comp_header = f"{'City':<8} {'HRRR_PnL':<12} {'Orig_PnL':<12} {'Delta':<12} {'Features':<18}"
        print(comp_header)
        print("-" * 62)

        orig_map = {}
        for _, r in original.iterrows():
            orig_map[r["city"]] = r["pnl_maker"]

        for _, r in summary_df.iterrows():
            city = r["city"]
            hrrr_pnl = r["pnl_maker"]
            orig_pnl = orig_map.get(city, None)
            if orig_pnl is not None:
                delta = hrrr_pnl - orig_pnl
                print(f"{city:<8} ${hrrr_pnl:<9.2f} ${orig_pnl:<9.2f} ${delta:<+9.2f} "
                      f"{r.get('features', ''):<18}")
            else:
                print(f"{city:<8} ${hrrr_pnl:<9.2} {'NEW':<12} {'':<12} "
                      f"{r.get('features', ''):<18}")

    # Save summary
    overall = {
        "total_taker_pnl": round(total_taker, 2),
        "total_maker_pnl": round(total_maker, 2),
        "total_inside_pnl": round(total_inside, 2),
        "total_taker_trades": total_n_taker,
        "total_maker_trades": total_n_maker,
        "total_inside_trades": total_n_inside,
        "overall_win_rate_pct": round(overall_wr, 1),
        "overall_wins": overall_wins,
        "overall_losses": overall_losses,
        "n_cities_with_trades": len(summary_df),
        "n_cities_positive_maker": cities_positive_maker,
        "total_records_analyzed": len(trades_df),
        "ridge_only_maker_pnl": round(ridge_total, 2),
        "ridge_only_maker_wr": round(ridge_wr, 1),
        "n_new_cities": 3,
        "new_cities_list": ["KPHL", "KORD", "KDEN"],
        "hrrr_blend_weight": HRRR_BLEND_WEIGHT,
        "n_gate_cities": len(GATE_CITIES),
        "original_10city_maker_pnl": 108.85,
        "original_10city_maker_trades": 2057,
        "hrrr_vs_original_delta_pnl": round(total_maker - 108.85, 2),
    }

    with open(OUTPUT_DIR / "backtest_summary.json", "w") as f:
        json.dump(overall, f, indent=2)

    # Save readable summary
    with open(OUTPUT_DIR / "backtest_summary.csv", "w") as f:
        f.write("metric,value\n")
        for k, v in overall.items():
            f.write(f"{k},{v}\n")

    print()
    print(f"Saved summary to: {OUTPUT_DIR / 'backtest_summary.json'}")
    print(f"Saved summary to: {OUTPUT_DIR / 'backtest_summary.csv'}")
    print()
    print("Done.")

    return trades_df, summary_df, overall


if __name__ == "__main__":
    trades_df, summary_df, overall = run_backtest()
