"""
ev_pipeline_historical_backtest.py
=====================================
Full historical backtest of the Section C EV pipeline.

For each of the 10 gate-passing cities, for every available event in the
historical market data (Jan-Jun 2026):
  1. Load the Ridge ensemble prediction from ECMWF archive model temps
  2. Compute P(hit) for each bracket using N(mu, sigma) CDF
  3. Compute EV = P(hit) * $1.00 - current YES midpoint
  4. Simulate trades where |EV| exceeds spread + fees + safety margin
  5. Track PnL by city, execution type, month, bracket category

Execution models:
  - TAKER: buy at ask / hit bid. Fee = 0.55 cents/contract.
  - MAKER_MID: fill at midpoint. Rebate = 0.25 cents/contract.
  - MAKER_INSIDE: fill at midpoint +/- 1/3 spread. Rebate = 0.25 cents/contract.
  - HOLD: hold to settlement, record actual payout.

Usage:
  .venv/Scripts/python.exe scripts/research/ev_pipeline_historical_backtest.py

Output:
  - reports/research/ev_pipeline_backtest/backtest_results.csv
  - reports/research/ev_pipeline_backtest/backtest_summary.csv
  - reports/research/ev_pipeline_backtest/per_city_results.csv
  - reports/research/ev_pipeline_backtest/analysis_report.md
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
RIDGE_4MODEL = ROOT / "strategies" / "weather_modeling" / "ridge_coefficients_4model.json"
RIDGE_SAFE = ROOT / "strategies" / "weather_modeling" / "ridge_coefficients_safe.json"
OUTPUT_DIR = ROOT / "reports" / "research" / "ev_pipeline_backtest"
OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

# -------------------------------------------------------------------
# Parameters
# -------------------------------------------------------------------
SPREAD_THRESHOLD = 0.02       # Minimum spread to consider maker entry (2 cents)
MIN_NET_EV = 0.01             # Minimum net EV after fees to trade (1 cent)
KALSHI_TAKER_FEE = 0.0055     # $0.0055 per contract
KALSHI_MAKER_REBATE = 0.0025  # $0.0025 rebate per contract

# Gate-passing cities from section_c_gate_results.csv (all 10)
GATE_PASSING_CITIES = {
    "KLAX": {"features": "RAW_4MODEL", "advantage": 0.541},
    "KMIA": {"features": "SAFE+ECMWF", "advantage": 0.188},
    "KATL": {"features": "SAFE+ECMWF", "advantage": 0.367},
    "KBOS": {"features": "SAFE+ECMWF", "advantage": 0.111},
    "KHOU": {"features": "SAFE+ECMWF", "advantage": 0.029},
    "KNYC": {"features": "SAFE", "advantage": 0.130},
    "KDCA": {"features": "SAFE", "advantage": 0.075},
    "KSFO": {"features": "SAFE+ECMWF+OM", "advantage": 0.044},
    "KPHX": {"features": "SAFE+ECMWF+OM", "advantage": 0.144},
    "KSEA": {"features": "OM_only", "advantage": 0.201},
}


def load_ridge_coefficients():
    """Load 4-model Ridge coefficients (fallback for non-SAFE cities)."""
    with open(RIDGE_4MODEL) as f:
        return json.load(f)


def load_safe_coefficients():
    """Load SAFE feature Ridge coefficients."""
    if not RIDGE_SAFE.exists():
        return {}
    with open(RIDGE_SAFE) as f:
        return json.load(f)


def load_openmeteo_models():
    """Load Open-Meteo multi-model data for all cities."""
    data = {}
    for fname in os.listdir(OPENMETEO_DIR):
        if not fname.startswith("openmeteo_") or not fname.endswith("_models.csv"):
            continue
        st = fname.replace("openmeteo_", "").replace("_models.csv", "")
        df = pd.read_csv(OPENMETEO_DIR / fname)
        df["date"] = pd.to_datetime(df["date"])
        # Convert temps from C to F
        for col in ["temp_gfs_seamless", "temp_icon_global", "temp_gem_global"]:
            if col in df.columns:
                df[f"{col}_f"] = df[col] * 9 / 5 + 32
        if "temp_ecmwf_ifs04" in df.columns:
            df["temp_ecmwf_f"] = df["temp_ecmwf_ifs04"] * 9 / 5 + 32
        data[st] = df
    return data


def load_ecmwf_archive():
    """Load ECMWF archive (backfilled model data with all 4 models)."""
    data = {}
    for fname in os.listdir(ECMWF_DIR):
        if not fname.endswith("_ecmwf.csv"):
            continue
        st = fname.replace("_ecmwf.csv", "")
        df = pd.read_csv(ECMWF_DIR / fname)
        df["date"] = pd.to_datetime(df["date"])
        # Convert all model temps from C to F
        for col in ["temp_gfs_seamless", "temp_icon_global", "temp_gem_global", "temp_ecmwf_ifs04", "temp_ecmwf_ifs025"]:
            if col in df.columns:
                df[f"{col}_f"] = df[col] * 9 / 5 + 32
        data[st] = df
    return data


def load_ensemble_predictions(ridge_coefs, safe_coefs, ecmwf_data, om_data, city, dates):
    """
    Load ensemble predictions for a city on specific dates.
    Uses ECMWF archive data (backfilled, complete) as primary source,
    falls back to Open-Meteo multi-model data.
    
    Returns dict: {date_str: ridge_pred_f}
    """
    predictions = {}
    city_key = None
    
    # Find model data key — try station_to_model mapping
    station_to_model_local = {
        "KLAX": "KLAX", "KMIA": "KMIA", "KATL": "KATL", "KBOS": "KBOS",
        "KHOU": "KHOU", "KNYC": "KNYC", "KDCA": "KDCA",
        "KSFO": "KSFO", "KPHX": "KPHX", "KSEA": "KSEA",
    }
    model_city = station_to_model_local.get(city, city)
    
    # Try ECMWF archive first
    ecmwf = ecmwf_data.get(model_city)
    if ecmwf is not None:
        mask = ecmwf["date"].isin(dates)
        subset = ecmwf[mask]
        for _, row in subset.iterrows():
            d = row["date"].strftime("%Y-%m-%d")
            if d in predictions:
                continue
            
            # Safely get temps — use pd.notna because NaN is truthy with 'or'
            def safe_get(series, col, use_fallback=None):
                v = series.get(col)
                if v is not None and not (isinstance(v, (float, np.floating)) and math.isnan(v)):
                    return float(v)
                if use_fallback is not None:
                    fv = series.get(use_fallback)
                    if fv is not None and not (isinstance(fv, (float, np.floating)) and math.isnan(fv)):
                        return float(fv)
                return None
            
            temps = {
                "gfs": safe_get(row, "temp_gfs_seamless_f"),
                "icon": safe_get(row, "temp_icon_global_f"),
                "gem": safe_get(row, "temp_gem_global_f"),
                "ecmwf": safe_get(row, "temp_ecmwf_ifs04_f", "temp_ecmwf_ifs025_f"),
            }
            
            pred = _ridge_predict(temps, city, ridge_coefs, safe_coefs)
            if pred is not None:
                predictions[d] = pred
    
    # Fall back to Open-Meteo data for any missing dates
    om = om_data.get(city)
    if om is not None:
        missing_dates = [d for d in dates if d.strftime("%Y-%m-%d") if d.strftime("%Y-%m-%d") not in predictions]
        if missing_dates:
            def safe_get_om(series, col):
                v = series.get(col)
                if v is not None and not (isinstance(v, (float, np.floating)) and math.isnan(v)):
                    return float(v)
                return None
            
            mask = om["date"].isin(missing_dates)
            subset = om[mask]
            for _, row in subset.iterrows():
                d = row["date"].strftime("%Y-%m-%d")
                if d in predictions:
                    continue
                temps = {
                    "gfs": safe_get_om(row, "temp_gfs_seamless_f"),
                    "icon": safe_get_om(row, "temp_icon_global_f"),
                    "gem": safe_get_om(row, "temp_gem_global_f"),
                    "ecmwf": safe_get_om(row, "temp_ecmwf_f"),
                }
                pred = _ridge_predict(temps, city, ridge_coefs, safe_coefs)
                if pred is not None:
                    predictions[d] = pred
    
    return predictions


def _ridge_predict(temps_f, city, ridge_coefs, safe_coefs):
    """Compute Ridge ensemble prediction from model temps.
    
    Uses the 4-model Ridge coefficients (simple: gfs*coef_gfs + icon*coef_icon
    + gem*coef_gem + ecmwf*coef_ecmwf + intercept).
    
    The SAFE coefficients are more complex (11+ features including model spread,
    rolling bias, seasonal terms) and require feature engineering — we use the
    simpler 4-model Ridge for this backtest since it's the common denominator
    across all 10 gate-passing cities and was already validated as the optimal
    simple ensemble.
    """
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


def get_sigma(sigma_data, city, month):
    """Get sigma for a city, optionally by month."""
    city_sigma = sigma_data.get(city)
    if city_sigma is None:
        return 2.0  # Default fallback
    monthly = city_sigma.get("monthly_sigma", {})
    month_str = str(month)
    if month_str in monthly:
        return monthly[month_str]["sigma_f"]
    return city_sigma.get("sigma_all_f", 2.0)


def compute_p_hit(mu, sigma, floor, cap):
    """
    P(actual temp in [floor, cap]) ~ N(mu, sigma).
    For bracket types:
      - between: CDF(cap) - CDF(floor)
      - greater: 1 - CDF(floor)
      - less: CDF(cap)
    """
    if sigma <= 0:
        return 0.5
    if floor is not None and cap is not None:
        # between bracket
        return stats.norm.cdf(cap, mu, sigma) - stats.norm.cdf(floor, mu, sigma)
    elif floor is not None:
        # greater (T) bracket: temp > floor
        return 1.0 - stats.norm.cdf(floor, mu, sigma)
    elif cap is not None:
        # less (T) bracket: temp < cap
        return stats.norm.cdf(cap, mu, sigma)
    return 0.5


def simulate_trade(p_hit, midpoint, bid, ask, strike_type, floor, cap):
    """
    Simulate a single bracket trade across 4 execution models.
    
    Returns dict with PnL for each execution type.
    """
    # Determine position direction
    # If P(hit) > midpoint, we're buying YES (favoring the bracket hitting)
    # If P(hit) < midpoint, we're selling YES (favoring the bracket not hitting)
    is_buy = p_hit > midpoint
    expected_payout = p_hit  # Expected value of 1 YES contract
    
    # TAKER: buy at ask, sell at bid
    if is_buy:
        taker_entry = ask + KALSHI_TAKER_FEE
        taker_exit = bid - KALSHI_TAKER_FEE  # exiting by selling
    else:
        taker_entry = bid - KALSHI_TAKER_FEE  # selling short
        taker_exit = ask + KALSHI_TAKER_FEE   # covering
    
    # Maker at midpoint: fill at midpoint, earn rebate
    maker_entry = midpoint - KALSHI_MAKER_REBATE if is_buy else midpoint + KALSHI_MAKER_REBATE
    
    # MAKER_INSIDE: fill at midpoint +- 1/3 spread
    spread = ask - bid
    inside_offset = spread / 3.0
    if is_buy:
        inside_entry = midpoint - inside_offset - KALSHI_MAKER_REBATE
    else:
        inside_entry = midpoint + inside_offset + KALSHI_MAKER_REBATE
    
    # Net EV: expected payout - entry cost
    taker_net_ev = expected_payout - taker_entry
    maker_net_ev = expected_payout - maker_entry
    inside_net_ev = expected_payout - inside_entry
    
    return {
        "is_buy": is_buy,
        "p_hit": p_hit,
        "expected_payout": expected_payout,
        "taker_entry": taker_entry,
        "maker_entry": maker_entry,
        "inside_entry": inside_entry,
        "taker_net_ev": taker_net_ev,
        "maker_net_ev": maker_net_ev,
        "inside_net_ev": inside_net_ev,
        "spread": spread,
    }


def compute_settlement_pnl(result, is_buy, entry_price):
    """
    Compute actual PnL given settlement.
    If result='yes' and we bought: payout = $1.00 - entry = profit
    If result='yes' and we sold: payout = entry - $1.00 = loss
    """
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
    print("EV PIPELINE HISTORICAL BACKTEST")
    print("=" * 60)
    print()
    
    # Load data
    print("Loading market data...")
    market = pd.read_csv(MARKET_DATA)
    market["event_date"] = pd.to_datetime(market["event_date"])
    market["candle_ts_utc"] = pd.to_datetime(market["candle_ts_utc"])
    print(f"  Total rows: {len(market)}")
    
    print("Loading model data...")
    ridge_coefs = load_ridge_coefficients()
    safe_coefs = load_safe_coefficients()
    ecmwf_data = load_ecmwf_archive()
    om_data = load_openmeteo_models()
    
    with open(SIGMA_PATH) as f:
        sigma_data = json.load(f)
    
    # Filter to gate-passing cities
    print("Filtering to gate-passing cities...")
    gate_cities = set(GATE_PASSING_CITIES.keys())
    market = market[market["nws_station"].isin(gate_cities)].copy()
    print(f"  Gate-passing city rows: {len(market)}")
    
    # Filter 2026 only
    market = market[market["event_date"] >= "2026-01-01"].copy()
    print(f"  2026 rows: {len(market)}")
    
    # Filter to valid bracket types (between, greater, less)
    valid_types = ["between", "greater", "less"]
    market = market[market["strike_type"].isin(valid_types)].copy()
    print(f"  Valid bracket rows: {len(market)}")
    
    # Remove rows with missing prices
    market = market.dropna(subset=["t24h_yes_bid", "t24h_yes_ask"])
    print(f"  With valid prices: {len(market)}")
    
    # Group by city and date
    city_dates = market.groupby(["nws_station", "event_date"])
    print(f"  Unique city-dates: {len(city_dates)}")
    print()
    
    # Map station codes in market data to our model data codes
    station_to_model = {
        "KLAX": "KLAX", "KMIA": "KMIA", "KATL": "KATL", "KBOS": "KBOS",
        "KHOU": "KHOU", "KNYC": "KNYC", "KDCA": "KDCA",
        "KSFO": "KSFO", "KPHX": "KPHX", "KSEA": "KSEA",
    }
    
    # Batch predictions by city
    print("Pre-computing ensemble predictions...")
    all_predictions = {}
    for city in gate_cities:
        city_dates_list = sorted(market[market["nws_station"] == city]["event_date"].unique())
        print(f"  {city}: {len(city_dates_list)} dates")
        print(f"    Sample dates: {[d.strftime('%Y-%m-%d') for d in city_dates_list[:3]]}")
        
        # Debug: check ECMWF data for this city
        model_city = station_to_model.get(city, city)
        ecmwf_for_city = ecmwf_data.get(model_city)
        if ecmwf_for_city is not None:
            overlap = sum(ecmwf_for_city["date"].isin(city_dates_list))
            print(f"    ECMWF overlap: {overlap}/{len(city_dates_list)}")
        
        preds = load_ensemble_predictions(
            ridge_coefs, safe_coefs, ecmwf_data, om_data,
            city, city_dates_list
        )
        all_predictions[city] = preds
        found = sum(1 for d in city_dates_list if d.strftime("%Y-%m-%d") in preds)
        print(f"    Predictions available: {found}/{len(city_dates_list)}")
    print()
    
    # Run backtest
    print("Running backtest...")
    trades = []
    stats = defaultdict(lambda: {
        "n_taker": 0, "n_maker": 0, "n_inside": 0,
        "pnl_taker": 0.0, "pnl_maker": 0.0, "pnl_inside": 0.0,
        "n_wins": 0, "n_losses": 0,
        "total_ev_adv": 0.0, "total_midpoint": 0.0,
    })
    
    for (city, event_date), group in city_dates:
        date_str = event_date.strftime("%Y-%m-%d")
        month = event_date.month
        
        model_city = station_to_model.get(city, city)
        pred = all_predictions.get(model_city, {}).get(date_str)
        if pred is None:
            continue
        
        sigma = get_sigma(sigma_data, model_city, month)
        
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
            
            # Skip if prices are invalid
            if bid <= 0 or ask >= 1 or bid >= ask:
                continue
            
            # Compute P(hit)
            p_hit = compute_p_hit(pred, sigma, floor, cap)
            
            if p_hit <= 0 or p_hit >= 1:
                continue
            
            # Simulate trade
            trade = simulate_trade(p_hit, midpoint, bid, ask, strike_type, floor, cap)
            
            # Compute settlement PnL
            settle_taker = compute_settlement_pnl(
                result, trade["is_buy"], trade["taker_entry"]
            )
            settle_maker = compute_settlement_pnl(
                result, trade["is_buy"], trade["maker_entry"]
            )
            settle_inside = compute_settlement_pnl(
                result, trade["is_buy"], trade["inside_entry"]
            )
            
            # Also compute hold EV (just expected value, not paid)
            hold_pnl = 1.0 - trade["maker_entry"] if result == "yes" else -trade["maker_entry"]
            
            # Only count as tradeable if net EV positive for at least one execution model
            min_tradeable = max(
                trade["taker_net_ev"],
                trade["maker_net_ev"],
                trade["inside_net_ev"],
            )
            
            trade_record = {
                "city": city,
                "event_date": date_str,
                "strike_type": strike_type,
                "floor": floor,
                "cap": cap,
                "bid": bid,
                "ask": ask,
                "midpoint": midpoint,
                "spread": trade["spread"],
                "ridge_pred_f": round(pred, 2),
                "sigma_f": round(sigma, 3),
                "p_hit": round(p_hit, 4),
                "expected_payout": round(trade["expected_payout"], 4),
                "is_buy": trade["is_buy"],
                "ev_raw": round(p_hit - midpoint, 4),
                "taker_net_ev": round(trade["taker_net_ev"], 4),
                "maker_net_ev": round(trade["maker_net_ev"], 4),
                "inside_net_ev": round(trade["inside_net_ev"], 4),
                "actual_temp": actual_temp,
                "result": result,
                "settle_taker": round(settle_taker, 4),
                "settle_maker": round(settle_maker, 4),
                "settle_inside": round(settle_inside, 4),
                "bracket_ticker": row["bracket_ticker"],
            }
            trades.append(trade_record)
            
            city_key = city
            stats[city_key]["total_midpoint"] += midpoint
            
            if trade["taker_net_ev"] > 0:
                stats[city_key]["n_taker"] += 1
                stats[city_key]["pnl_taker"] += settle_taker
            if trade["maker_net_ev"] > 0:
                stats[city_key]["n_maker"] += 1
                stats[city_key]["pnl_maker"] += settle_maker
            if trade["inside_net_ev"] > 0:
                stats[city_key]["n_inside"] += 1
                stats[city_key]["pnl_inside"] += settle_inside
    
    trades_df = pd.DataFrame(trades)
    print(f"  Total trade records: {len(trades_df)}")
    
    # Save full results
    trades_df.to_csv(OUTPUT_DIR / "backtest_results.csv", index=False)
    print(f"  Saved: {OUTPUT_DIR / 'backtest_results.csv'}")
    
    # Compute summaries
    print()
    print("=" * 60)
    print("SUMMARY")
    print("=" * 60)
    
    # Per-city summary
    rows = []
    for city in sorted(gate_cities):
        s = stats[city]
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
        
        rows.append({
            "city": city,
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
        })
    
    summary_df = pd.DataFrame(rows)
    summary_df.to_csv(OUTPUT_DIR / "per_city_results.csv", index=False)
    print(f"  Saved: {OUTPUT_DIR / 'per_city_results.csv'}")
    print()
    
    # City summary table
    print(f"{'City':<8} {'Taker':<8} {'Maker':<8} {'Inside':<8} "
          f"{'PnL_Tk':<10} {'PnL_Mk':<10} {'PnL_In':<10} {'WR%':<6} {'AvgEV_Mk':<10}")
    print("-" * 80)
    
    total_taker = 0
    total_maker = 0
    total_inside = 0
    total_n_taker = 0
    total_n_maker = 0
    total_n_inside = 0
    
    for _, r in summary_df.iterrows():
        print(f"{r['city']:<8} {r['n_taker']:<8} {r['n_maker']:<8} {r['n_inside']:<8} "
              f"${r['pnl_taker']:<8.2f} ${r['pnl_maker']:<8.2f} ${r['pnl_inside']:<8.2f} "
              f"{r['win_rate']:<5.1f}% ${r['avg_ev_maker']:<8.4f}")
        total_taker += r["pnl_taker"]
        total_maker += r["pnl_maker"]
        total_inside += r["pnl_inside"]
        total_n_taker += r["n_taker"]
        total_n_maker += r["n_maker"]
        total_n_inside += r["n_inside"]
    
    print("-" * 80)
    print(f"{'TOTAL':<8} {total_n_taker:<8} {total_n_maker:<8} {total_n_inside:<8} "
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
        "n_cities_positive_maker": len(summary_df[summary_df["pnl_maker"] > 0]),
        "total_records_analyzed": len(trades_df),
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
