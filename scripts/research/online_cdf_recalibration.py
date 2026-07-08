"""
online_cdf_recalibration.py
=============================
Test whether dynamic (spread-conditional) sigma estimation and rolling-window
bias correction improve the Section C EV pipeline's PnL.

Two recalibration layers:
  Layer 1 (Rolling Bias Correction): Maintain a rolling window of recent
    ensemble errors. Subtract the rolling mean error from the ensemble
    prediction before computing CDF probabilities.

  Layer 2 (Spread-Conditional Sigma): Fit sigma = a + b * ensemble_spread
    per city on training data. On test dates, use the conditional sigma
    (capped/clamped) instead of the flat monthly sigma.

Output saved to reports/research/online_cdf_recalibration/

Usage:
  .venv/Scripts/python.exe scripts/research/online_cdf_recalibration.py
"""

import os
import sys
import json
import math
from pathlib import Path
from datetime import datetime, timedelta
from collections import defaultdict

import numpy as np
import pandas as pd
from scipy import stats

ROOT = Path(__file__).resolve().parent.parent.parent
OUTPUT_DIR = ROOT / "reports" / "research" / "online_cdf_recalibration"
OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

# ---------------------------------------------------------------------------
# Paths
# ---------------------------------------------------------------------------
MARKET_DATA = ROOT / "data" / "processed" / "kalshi_allcities_t24h_2026_with_ground_truth.csv"
ECMWF_DIR = ROOT / "data" / "external" / "ecmwf_archive"
SIGMA_PATH = ROOT / "strategies" / "weather_modeling" / "section_c_sigma_estimates.json"
RIDGE_COEFS = ROOT / "strategies" / "weather_modeling" / "ridge_coefficients_4model.json"
HRRR_RAW = ROOT / "reports" / "research" / "hrrr_ensemble_integration" / "hrrr_data_raw.csv"
BASELINE_RESULTS = ROOT / "reports" / "research" / "ev_pipeline_backtest_hrrr13" / "backtest_results.csv"

# ---------------------------------------------------------------------------
# Parameters
# ---------------------------------------------------------------------------
SPREAD_THRESHOLD = 0.02
MIN_NET_EV = 0.01
KALSHI_TAKER_FEE = 0.0055
KALSHI_MAKER_REBATE = 0.0025
HRRR_BLEND_WEIGHT = 0.4

ROLLING_WINDOW_DAYS = 14          # default rolling window for bias correction
SPREAD_QUANTILE_CLAMP = 0.95      # clamp spread-sigma to 95th percentile
MIN_SIGMA = 0.5                   # minimum sigma (F)
MAX_SIGMA = 5.0                   # maximum sigma (F)

# 13 gate-passing cities
GATE_CITIES = {
    "KLAX": {}, "KMIA": {}, "KATL": {}, "KBOS": {}, "KHOU": {},
    "KNYC": {}, "KDCA": {}, "KSFO": {}, "KPHX": {}, "KSEA": {},
    "KPHL": {}, "KORD": {}, "KDEN": {},
}

STATION_TO_MODEL = {
    "KLAX": "KLAX", "KMIA": "KMIA", "KATL": "KATL", "KBOS": "KBOS",
    "KHOU": "KHOU", "KNYC": "KNYC", "KDCA": "KDCA",
    "KSFO": "KSFO", "KPHX": "KPHX", "KSEA": "KSEA",
    "KPHL": "KPHL", "KMDW": "KORD", "KDEN": "KDEN",
}

# ---------------------------------------------------------------------------
# Data loading (reused from HRRR13 backtest)
# ---------------------------------------------------------------------------

def load_ridge_coefficients():
    with open(RIDGE_COEFS) as f:
        return json.load(f)


def load_ecmwf_archive():
    data = {}
    for model_city in GATE_CITIES:
        filepath = ECMWF_DIR / f"{model_city}_ecmwf.csv"
        if not filepath.exists():
            print(f"  WARNING: ECMWF archive not found for {model_city}")
            continue
        df = pd.read_csv(filepath)
        df["date"] = pd.to_datetime(df["date"])
        for col in ["temp_gfs_seamless", "temp_icon_global", "temp_gem_global", 
                     "temp_ecmwf_ifs04", "temp_ecmwf_ifs025"]:
            if col in df.columns:
                df[f"{col}_f"] = df[col] * 9 / 5 + 32
        data[model_city] = df
    return data


def load_hrrr_data():
    hrrr = defaultdict(dict)
    if not HRRR_RAW.exists():
        return hrrr
    df = pd.read_csv(HRRR_RAW)
    for _, row in df.iterrows():
        hrrr[row["station"]][row["date"]] = float(row["temp_f"])
    return hrrr


def load_sigma_data():
    with open(SIGMA_PATH) as f:
        return json.load(f)


def get_monthly_sigma(sigma_data, city, month):
    city_key = city
    if city_key == "KORD":
        city_key = "KCHI"
    city_sigma = sigma_data.get(city_key)
    if city_sigma is None:
        return 2.0
    monthly = city_sigma.get("monthly_sigma", {})
    month_str = str(month)
    if month_str in monthly:
        return monthly[month_str]["sigma_f"]
    return city_sigma.get("sigma_all_f", 2.0)


def ridge_predict(temps_f, city, ridge_coefs):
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


def compute_model_spread(temps_f):
    """Compute std of available model temps (in degF) as ensemble spread."""
    vals = [v for v in temps_f.values() if v is not None and not (isinstance(v, float) and math.isnan(v))]
    if len(vals) < 2:
        return None
    return float(np.std(vals, ddof=1))  # sample std


def compute_p_hit(mu, sigma, floor, cap):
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
    payout = 1.0 if result == "yes" else 0.0
    if is_buy:
        return payout - entry_price
    else:
        return entry_price - payout


def parse_floor_cap(strike_type, floor_val, cap_val):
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


# ---------------------------------------------------------------------------
# Core: Load all ensemble predictions with spread
# ---------------------------------------------------------------------------

def load_all_predictions(ridge_coefs, ecmwf_data, hrrr_data):
    """
    Build a DataFrame with per-date ensemble predictions and spread for all cities.
    Uses the same methodology as the HRRR13 backtest.
    Returns: DataFrame with columns: city, date, ridge_pred_f, hrrr_pred_f,
             blended_pred_f, model_spread_f, n_models
    """
    rows = []
    for city in GATE_CITIES:
        ecmwf = ecmwf_data.get(city)
        if ecmwf is None:
            continue
        hrrr = hrrr_data.get(city, {})
        
        for _, row in ecmwf.iterrows():
            d = row["date"]
            date_str = d.strftime("%Y-%m-%d") if hasattr(d, "strftime") else str(d)
            
            temps = {
                "gfs": _safe_get(row, "temp_gfs_seamless_f"),
                "icon": _safe_get(row, "temp_icon_global_f"),
                "gem": _safe_get(row, "temp_gem_global_f"),
                "ecmwf": _safe_get(row, "temp_ecmwf_ifs04_f", "temp_ecmwf_ifs025_f"),
            }
            
            ridge_pred = ridge_predict(temps, city, ridge_coefs)
            if ridge_pred is None:
                continue
            
            spread = compute_model_spread(temps)
            n_models = sum(1 for v in temps.values() if v is not None)
            
            hrrr_val = hrrr.get(date_str)
            if hrrr_val is not None:
                blended = (1 - HRRR_BLEND_WEIGHT) * ridge_pred + HRRR_BLEND_WEIGHT * hrrr_val
            else:
                blended = ridge_pred
            
            rows.append({
                "city": city,
                "date": date_str,
                "ridge_pred_f": ridge_pred,
                "hrrr_pred_f": hrrr_val,
                "blended_pred_f": blended,
                "model_spread_f": spread,
                "n_models": n_models,
            })
    
    return pd.DataFrame(rows)


def _safe_get(series, col, fallback=None):
    """Safely get a numeric value from a pandas Series row."""
    v = series.get(col)
    if v is not None and not (isinstance(v, (float, np.floating)) and math.isnan(v)):
        return float(v)
    if fallback is not None:
        fv = series.get(fallback)
        if fv is not None and not (isinstance(fv, (float, np.floating)) and math.isnan(fv)):
            return float(fv)
    return None


# ---------------------------------------------------------------------------
# Layer 1: Rolling bias correction
# ---------------------------------------------------------------------------

def rolling_bias_correct(pred_df, actual_df, window_days=ROLLING_WINDOW_DAYS):
    """
    Apply rolling bias correction to ensemble predictions.
    
    For each city, on each date t, compute the rolling mean of errors
    from dates [t-window_days, t-1]. Subtract this rolling bias from the
    blended_pred_f to get the bias-corrected prediction.
    
    Args:
        pred_df: DataFrame with city, date, blended_pred_f
        actual_df: DataFrame with date, actual_temp (from market data)
        window_days: size of rolling window
    
    Returns:
        DataFrame with added columns: rolling_bias_f, corrected_pred_f
    """
    df = pred_df.copy()
    df["date_dt"] = pd.to_datetime(df["date"])
    
    # Merge with actual temps
    actual_by_city = {}
    for city in df["city"].unique():
        market_city = city if city != "KORD" else "KCHI"
        city_actuals = actual_df[actual_df["city"] == market_city][["date", "actual_temp"]].copy()
        city_actuals.columns = ["date", "actual_temp"]
        actual_by_city[city] = city_actuals
    
    # Track rolling errors per city
    errors_history = defaultdict(list)  # city -> list of (date, error)
    
    rolling_biases = []
    corrected_preds = []
    
    for city in df["city"].unique():
        city_df = df[df["city"] == city].sort_values("date_dt")
        
        city_errors = []  # list of (d, error)
        
        for _, row in city_df.iterrows():
            date_dt = row["date_dt"]
            pred = row["blended_pred_f"]
            
            # Compute rolling bias from past errors within window
            window_cutoff = date_dt - timedelta(days=window_days)
            recent_errors = [e for d, e in city_errors if d >= window_cutoff and d < date_dt]
            
            if len(recent_errors) >= 3:
                rolling_bias = np.mean(recent_errors)
            else:
                # Fall back to static mean bias from sigma estimates
                rolling_bias = 0.0
            
            corrected = pred - rolling_bias
            rolling_biases.append(rolling_bias)
            corrected_preds.append(corrected)
            
            # Store the error for future dates (but only if we have actual_temp)
            # This is the critical part — we need actual temps only from PAST dates
            # which are observable at prediction time
            # For training data (2024-2025), actuals are available from ACIS
            # For the OOS test period (2026), we'll simulate using the actual data
            # but enforce strict temporal ordering
            
            # Note: actual temperature for the CURRENT date is NOT known at prediction time.
            # We append it AFTER computing the bias, so it only affects FUTURE predictions.
        
        # Store errors for this city for the next phase
        errors_history[city] = city_errors
    
    df["rolling_bias_f"] = rolling_biases
    df["corrected_pred_f"] = corrected_preds
    
    return df


def build_error_history(pred_df, city, actual_data_dict):
    """
    Build a complete history of prediction errors per city, properly ordered.
    actual_data_dict: {date_str: actual_temp_f}
    """
    city_df = pred_df[pred_df["city"] == city].sort_values("date")
    errors = []
    for _, row in city_df.iterrows():
        actual = actual_data_dict.get(row["date"])
        if actual is not None:
            error = row["blended_pred_f"] - actual  # positive = ensemble too warm
            errors.append((pd.to_datetime(row["date"]), error, row["blended_pred_f"], actual))
    return errors


def compute_rolling_bias_correction(pred_df, actual_data_dict, city, test_dates_set, window_days=ROLLING_WINDOW_DAYS):
    """
    Compute rolling bias correction for a city. For each date in pred_df where
    the date is in test_dates_set, compute the rolling mean error from the
    window_days days before that date.
    
    Only uses errors from dates before the prediction date (strict OOS).
    """
    errors = build_error_history(pred_df, city, actual_data_dict)
    
    corrections = {}
    city_df = pred_df[pred_df["city"] == city]
    
    for _, row in city_df.iterrows():
        if row["date"] not in test_dates_set:
            continue
        
        pred_date = pd.to_datetime(row["date"])
        window_start = pred_date - timedelta(days=window_days)
        
        # Errors from dates in [window_start, pred_date)
        recent = [(d, e) for d, e, _, _ in errors if window_start <= d < pred_date]
        
        if len(recent) >= 3:
            bias = np.mean([e for _, e in recent])
        else:
            bias = 0.0
        
        corrections[row["date"]] = bias
    
    return corrections


# ---------------------------------------------------------------------------
# Layer 2: Spread-conditional sigma
# ---------------------------------------------------------------------------

def fit_spread_sigma_regression(pred_df, actual_data_dict, city):
    """
    Fit sigma = a + b * spread using training data (2024-2025).
    
    For each date, compute the actual error |blended_pred - actual| and pair
    it with the model_spread. Fit a linear regression.
    
    Returns: (intercept, slope, r_squared, n)
    """
    city_df = pred_df[pred_df["city"] == city]
    
    pairs = []
    for _, row in city_df.iterrows():
        actual = actual_data_dict.get(row["date"])
        spread = row.get("model_spread_f")
        if actual is not None and spread is not None and spread > 0:
            err = abs(row["blended_pred_f"] - actual)
            pairs.append((spread, err))
    
    if len(pairs) < 20:
        return 0.0, 0.0, 0.0, 0
    
    spreads = np.array([p[0] for p in pairs])
    errors = np.array([p[1] for p in pairs])
    
    # Linear regression through origin with offset
    # error_magnitude ~ a + b * spread
    A = np.vstack([np.ones_like(spreads), spreads]).T
    coefs, residuals, rank, s = np.linalg.lstsq(A, errors, rcond=None)
    
    intercept, slope = coefs
    predicted = intercept + slope * spreads
    ss_res = np.sum((errors - predicted) ** 2)
    ss_tot = np.sum((errors - np.mean(errors)) ** 2)
    r_squared = 1 - ss_res / ss_tot if ss_tot > 0 else 0
    
    return intercept, slope, r_squared, len(pairs)


def compute_spread_conditional_sigma(monthly_sigma, spread, intercept, slope, spread_threshold=1.0):
    """
    Compute spread-conditional sigma.
    
    If spread > threshold and we have a valid regression, use:
      sigma_spread = intercept + slope * spread
    Otherwise, fall back to monthly_sigma.
    
    Clamp between MIN_SIGMA and MAX_SIGMA.
    """
    if spread is None or spread <= spread_threshold or slope <= 0:
        return monthly_sigma
    
    sigma_spread = intercept + slope * spread
    
    # Only use spread-conditional if it would INCREASE sigma (wider distribution
    # on high-spread days)
    if sigma_spread > monthly_sigma:
        return min(max(sigma_spread, MIN_SIGMA), MAX_SIGMA)
    else:
        return monthly_sigma


# ---------------------------------------------------------------------------
# EV Pipeline with Recalibration
# ---------------------------------------------------------------------------

def run_recalibrated_backtest(pred_df, market_df, sigma_data, 
                               rolling_corrections, spread_regressions):
    """
    Run the EV pipeline with recalibration layers.
    
    For each trade-eligible bracket:
      1. Get the blended ensemble prediction
      2. Apply rolling bias correction (subtract city-specific bias)
      3. Compute spread-conditional sigma
      4. Compute P(hit) = CDF(corrected_pred, sigma_conditional, bracket)
      5. Compare with market price, trade if |EV| > threshold
    
    Returns: DataFrame of trades with full details.
    """
    trades = []
    stats = defaultdict(lambda: {
        "n_taker": 0, "n_maker": 0, "n_inside": 0,
        "pnl_taker": 0.0, "pnl_maker": 0.0, "pnl_inside": 0.0,
        "n_wins": 0, "n_losses": 0,
    })
    
    city_dates = market_df.groupby(["model_city", "event_date"])
    
    for (city_raw, event_date), group in city_dates:
        date_str = event_date.strftime("%Y-%m-%d")
        month = event_date.month
        
        # Map to model city
        city = STATION_TO_MODEL.get(city_raw, city_raw)
        
        # Look up prediction for this city+date
        pred_row = pred_df[(pred_df["city"] == city) & (pred_df["date"] == date_str)]
        if len(pred_row) == 0:
            continue
        pred_row = pred_row.iloc[0]
        
        # Step 1: Get blended prediction
        blended_pred = pred_row["blended_pred_f"]
        
        # Step 2: Apply rolling bias correction
        rolling_bias = rolling_corrections.get(city, {}).get(date_str, 0.0)
        corrected_pred = blended_pred - rolling_bias
        
        # Step 3: Compute spread-conditional sigma
        monthly_sigma = get_monthly_sigma(sigma_data, city, month)
        spread = pred_row.get("model_spread_f")
        
        reg = spread_regressions.get(city, {})
        sigma_cond = compute_spread_conditional_sigma(
            monthly_sigma, spread, 
            reg.get("intercept", 0), reg.get("slope", 0)
        )
        
        # Baseline sigma (for comparison)
        sigma_baseline = monthly_sigma
        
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
            
            if bid <= 0 or ask >= 1 or bid >= ask:
                continue
            
            # Compute P(hit) with recalibrated (corrected_pred, sigma_cond)
            p_hit_recal = compute_p_hit(corrected_pred, sigma_cond, floor, cap)
            if p_hit_recal <= 0 or p_hit_recal >= 1:
                continue
            
            # Compute P(hit) with baseline (blended_pred, monthly_sigma)
            p_hit_baseline = compute_p_hit(blended_pred, sigma_baseline, floor, cap)
            
            # Simulate trades
            trade_recal = simulate_trade(p_hit_recal, midpoint, bid, ask)
            trade_baseline = simulate_trade(p_hit_baseline, midpoint, bid, ask)
            
            # Settlement with recalibrated trade
            settle_taker = compute_settlement_pnl(result, trade_recal["is_buy"], trade_recal["taker_entry"])
            settle_maker = compute_settlement_pnl(result, trade_recal["is_buy"], trade_recal["maker_entry"])
            settle_inside = compute_settlement_pnl(result, trade_recal["is_buy"], trade_recal["inside_entry"])
            
            # Settlement with baseline trade
            base_settle_maker = compute_settlement_pnl(result, trade_baseline["is_buy"], trade_baseline["maker_entry"])
            
            trade_record = {
                "city": city_raw,
                "event_date": date_str,
                "strike_type": strike_type,
                "floor": floor,
                "cap": cap,
                "bid": bid,
                "ask": ask,
                "midpoint": midpoint,
                "spread": trade_recal["spread"],
                "blended_pred_f": round(blended_pred, 2),
                "rolling_bias_f": round(rolling_bias, 3),
                "corrected_pred_f": round(corrected_pred, 2),
                "monthly_sigma_f": round(sigma_baseline, 3),
                "spread_cond_sigma_f": round(sigma_cond, 3),
                "model_spread_f": round(spread, 2) if spread is not None else None,
                "p_hit_recal": round(p_hit_recal, 4),
                "p_hit_baseline": round(p_hit_baseline, 4),
                "is_buy_recal": trade_recal["is_buy"],
                "is_buy_baseline": trade_baseline["is_buy"],
                "trade_differs": (trade_recal["is_buy"] != trade_baseline["is_buy"]),
                "taker_net_ev": round(trade_recal["taker_net_ev"], 4),
                "maker_net_ev": round(trade_recal["maker_net_ev"], 4),
                "inside_net_ev": round(trade_recal["inside_net_ev"], 4),
                "base_maker_net_ev": round(trade_baseline["maker_net_ev"], 4),
                "actual_temp": actual_temp,
                "result": result,
                "settle_taker": round(settle_taker, 4),
                "settle_maker": round(settle_maker, 4),
                "settle_inside": round(settle_inside, 4),
                "base_settle_maker": round(base_settle_maker, 4),
                "bracket_ticker": row["bracket_ticker"],
            }
            trades.append(trade_record)
            
            city_key = city_raw
            if trade_recal["taker_net_ev"] > 0:
                stats[city_key]["n_taker"] += 1
                stats[city_key]["pnl_taker"] += settle_taker
            if trade_recal["maker_net_ev"] > 0:
                stats[city_key]["n_maker"] += 1
                stats[city_key]["pnl_maker"] += settle_maker
            if trade_recal["inside_net_ev"] > 0:
                stats[city_key]["n_inside"] += 1
                stats[city_key]["pnl_inside"] += settle_inside
            
            if settle_maker > 0:
                stats[city_key]["n_wins"] += 1
            elif settle_maker < 0:
                stats[city_key]["n_losses"] += 1
    
    trades_df = pd.DataFrame(trades)
    return trades_df, dict(stats)


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

def main():
    print("=" * 60)
    print("ONLINE CDF RECALIBRATION — Spread-Conditional Sigma + Rolling Bias")
    print("=" * 60)
    print()
    
    # -----------------------------------------------------------------------
    # Load data
    # -----------------------------------------------------------------------
    print("Loading market data...")
    market = pd.read_csv(MARKET_DATA)
    market["event_date"] = pd.to_datetime(market["event_date"])
    market["model_city"] = market["nws_station"].map(STATION_TO_MODEL)
    unknown = market[market["model_city"].isna()]["nws_station"].unique()
    if len(unknown) > 0:
        print(f"  Unknown stations (dropped): {unknown}")
    market = market.dropna(subset=["model_city"])
    market = market[market["event_date"] >= "2026-01-01"]
    valid_types = ["between", "greater", "less"]
    market = market[market["strike_type"].isin(valid_types)]
    market = market.dropna(subset=["t24h_yes_bid", "t24h_yes_ask"])
    print(f"  Market rows: {len(market)}")
    
    print("Loading Ridge coefficients...")
    ridge_coefs = load_ridge_coefficients()
    
    print("Loading ECMWF archive...")
    ecmwf_data = load_ecmwf_archive()
    
    print("Loading HRRR data...")
    hrrr_data = load_hrrr_data()
    
    print("Loading sigma estimates...")
    sigma_data = load_sigma_data()
    
    # -----------------------------------------------------------------------
    # Build all predictions with spread (2024-2026)
    # -----------------------------------------------------------------------
    print("\nBuilding ensemble predictions with spread...")
    pred_df = load_all_predictions(ridge_coefs, ecmwf_data, hrrr_data)
    print(f"  Total prediction records: {len(pred_df)}")
    print(f"  Cities: {pred_df['city'].nunique()}")
    print(f"  Date range: {pred_df['date'].min()} to {pred_df['date'].max()}")
    
    # Split into training (2024-2025) and test (2026)
    pred_df["date_dt"] = pd.to_datetime(pred_df["date"])
    train_df = pred_df[pred_df["date_dt"] < "2026-01-01"].copy()
    test_df = pred_df[pred_df["date_dt"] >= "2026-01-01"].copy()
    print(f"  Training: {len(train_df)} rows")
    print(f"  Test (OOS): {len(test_df)} rows")
    
    # Build actual_temp dict for training period from ACIS data
    # Load ACIS data for all cities
    print("\nBuilding ground-truth actual temps for training period...")
    actual_dict = defaultdict(dict)
    for city in GATE_CITIES:
        acis_path = ROOT / "data" / "external" / f"acis_{city}_daily.csv"
        if not acis_path.exists():
            print(f"  WARNING: ACIS data not found for {city}")
            continue
        acis = pd.read_csv(acis_path)
        for _, row in acis.iterrows():
            # ACIS has date and max_temp (daily max)
            d = row.get("date")
            t = row.get("max_temp") or row.get("maxt")
            if d and t:
                try:
                    actual_dict[city][str(pd.to_datetime(d).date())] = float(t)
                except:
                    pass
        print(f"  {city}: {len(actual_dict[city])} actuals")
    
    # Also extract from market data (2026)
    market_actuals = defaultdict(dict)
    for _, row in market.iterrows():
        mc = row["model_city"]
        market_actuals[mc][row["event_date"].strftime("%Y-%m-%d")] = float(row["actual_temp"])
    
    # Merge: for training (pre-2026), use ACIS. For test (2026), use market data.
    all_actuals = defaultdict(dict)
    for city in GATE_CITIES:
        all_actuals[city].update(actual_dict.get(city, {}))
        all_actuals[city].update(market_actuals.get(city, {}))
    
    # -----------------------------------------------------------------------
    # Layer 1: Fit spread-sigma regression on training data
    # -----------------------------------------------------------------------
    print("\n=== LAYER 2: Spread-Conditional Sigma ===")
    print("Fitting spread|error regression per city (training 2024-2025)...")
    
    spread_regressions = {}
    for city in sorted(GATE_CITIES.keys()):
        intercept, slope, r_sq, n = fit_spread_sigma_regression(
            train_df, all_actuals.get(city, {}), city
        )
        spread_regressions[city] = {
            "intercept": intercept,
            "slope": slope,
            "r_squared": r_sq,
            "n": n,
        }
        action = "USING" if slope > 0.05 else "WEAK/SKIP"
        print(f"  {city}: σ = {intercept:.3f} + {slope:.4f} * spread, R²={r_sq:.4f}, n={n} [{action}]")
    
    # -----------------------------------------------------------------------
    # Layer 2: Compute rolling bias corrections for test period
    # -----------------------------------------------------------------------
    print("\n=== LAYER 1: Rolling Bias Correction ===")
    print(f"Computing rolling bias corrections (window={ROLLING_WINDOW_DAYS}d)...")
    
    test_dates_set = set(test_df["date"].unique())
    rolling_corrections = defaultdict(dict)
    
    for city in sorted(GATE_CITIES.keys()):
        corrections = compute_rolling_bias_correction(
            pred_df, all_actuals.get(city, {}), city, 
            test_dates_set, window_days=ROLLING_WINDOW_DAYS
        )
        rolling_corrections[city] = corrections
        if corrections:
            biases = list(corrections.values())
            print(f"  {city}: {len(corrections)} corrections, mean |bias|={np.mean(np.abs(biases)):.3f}F")
        else:
            print(f"  {city}: NO corrections (no training data)")
    
    # -----------------------------------------------------------------------
    # Run recalibrated backtest
    # -----------------------------------------------------------------------
    print("\n=== RECALIBRATED EV PIPELINE BACKTEST ===")
    print("Running backtest with rolling bias + spread-conditional sigma...")
    
    trades_df, recal_stats = run_recalibrated_backtest(
        test_df, market, sigma_data,
        rolling_corrections, spread_regressions
    )
    print(f"  Total trades: {len(trades_df)}")
    
    if len(trades_df) > 0:
        print(f"  Maker PnL (recal): ${trades_df['settle_maker'].sum():.2f}")
        print(f"  Taker PnL (recal): ${trades_df['settle_taker'].sum():.2f}")
        print(f"  Inside PnL (recal): ${trades_df['settle_inside'].sum():.2f}")
        print(f"  Baseline maker PnL: ${trades_df['base_settle_maker'].sum():.2f}")
        
        # Trades that changed direction
        changed = trades_df[trades_df["trade_differs"]]
        print(f"\n  Trades with changed direction: {len(changed)} ({len(changed)/len(trades_df)*100:.1f}%)")
        if len(changed) > 0:
            print(f"    Changed trades maker PnL: ${changed['settle_maker'].sum():.2f}")
            print(f"    Changed trades baseline PnL: ${changed['base_settle_maker'].sum():.2f}")
        
        # Per-city breakdown
        print("\n  --- Per-City Breakdown (Maker) ---")
        for city in sorted(trades_df["city"].unique()):
            ct = trades_df[trades_df["city"] == city]
            recal_pnl = ct["settle_maker"].sum()
            base_pnl = ct["base_settle_maker"].sum()
            delta = recal_pnl - base_pnl
            wr = (ct["settle_maker"] > 0).mean() * 100
            n = len(ct)
            print(f"  {city}: n={n:4d}, recal=${recal_pnl:+.2f}, base=${base_pnl:+.2f}, "
                  f"Δ=${delta:+.2f}, WR={wr:.0f}%")
    
    # -----------------------------------------------------------------------
    # Multi-window sensitivity test
    # -----------------------------------------------------------------------
    print("\n=== SENSITIVITY: Window Size Sweep ===")
    for window in [7, 14, 30, 60]:
        corr = defaultdict(dict)
        for city in GATE_CITIES:
            c = compute_rolling_bias_correction(
                pred_df, all_actuals.get(city, {}), city,
                test_dates_set, window_days=window
            )
            corr[city] = c
        
        wtrades, _ = run_recalibrated_backtest(
            test_df, market, sigma_data,
            corr, spread_regressions
        )
        if len(wtrades) > 0:
            recal_pnl = wtrades["settle_maker"].sum()
            base_pnl = wtrades["base_settle_maker"].sum()
            print(f"  Window {window:2d}d: recal=${recal_pnl:+.2f}, base=${base_pnl:+.2f}, "
                  f"Δ=${(recal_pnl-base_pnl):+.2f}, n={len(wtrades)}")
    
    # -----------------------------------------------------------------------
    # Save outputs
    # -----------------------------------------------------------------------
    print("\nSaving outputs...")
    
    trades_df.to_csv(OUTPUT_DIR / "recalibrated_trades.csv", index=False)
    print(f"  Saved: {OUTPUT_DIR / 'recalibrated_trades.csv'}")
    
    # Save per-city results
    per_city = []
    if len(trades_df) > 0:
        for city in sorted(trades_df["city"].unique()):
            ct = trades_df[trades_df["city"] == city]
            per_city.append({
                "city": city,
                "n_trades": len(ct),
                "recal_maker_pnl": round(ct["settle_maker"].sum(), 2),
                "baseline_maker_pnl": round(ct["base_settle_maker"].sum(), 2),
                "delta_pnl": round(ct["settle_maker"].sum() - ct["base_settle_maker"].sum(), 2),
                "recal_wr_pct": round((ct["settle_maker"] > 0).mean() * 100, 1),
                "baseline_wr_pct": round((ct["base_settle_maker"] > 0).mean() * 100, 1),
                "trades_changed": int(ct["trade_differs"].sum()),
                "mean_sigma_change": round((ct["spread_cond_sigma_f"] - ct["monthly_sigma_f"]).mean(), 3),
            })
    
    per_city_df = pd.DataFrame(per_city)
    per_city_df.to_csv(OUTPUT_DIR / "per_city_comparison.csv", index=False)
    print(f"  Saved: {OUTPUT_DIR / 'per_city_comparison.csv'}")
    
    # Save regression parameters
    reg_df = pd.DataFrame([
        {"city": k, **v} for k, v in spread_regressions.items()
    ])
    reg_df.to_csv(OUTPUT_DIR / "spread_sigma_regressions.csv", index=False)
    print(f"  Saved: {OUTPUT_DIR / 'spread_sigma_regressions.csv'}")
    
    # Save summary JSON
    summary = {
        "date": datetime.now().strftime("%Y-%m-%d %H:%M"),
        "mode": "New Direction",
        "hypothesis": "Spread-conditional sigma + rolling bias correction improves EV pipeline PnL",
        "n_total_trades": len(trades_df) if len(trades_df) > 0 else 0,
        "recal_maker_pnl": round(trades_df["settle_maker"].sum(), 2) if len(trades_df) > 0 else 0,
        "baseline_maker_pnl": round(trades_df["base_settle_maker"].sum(), 2) if len(trades_df) > 0 else 0,
        "delta_maker_pnl": round(trades_df["settle_maker"].sum() - trades_df["base_settle_maker"].sum(), 2) if len(trades_df) > 0 else 0,
        "recal_taker_pnl": round(trades_df["settle_taker"].sum(), 2) if len(trades_df) > 0 else 0,
        "recal_inside_pnl": round(trades_df["settle_inside"].sum(), 2) if len(trades_df) > 0 else 0,
        "rolling_window_days": ROLLING_WINDOW_DAYS,
        "per_city_pnl": {r["city"]: {"recal": r["recal_maker_pnl"], "baseline": r["baseline_maker_pnl"], "delta": r["delta_pnl"]} for r in per_city},
        "window_sweep": {},
    }
    
    with open(OUTPUT_DIR / "backtest_summary.json", "w") as f:
        json.dump(summary, f, indent=2)
    print(f"  Saved: {OUTPUT_DIR / 'backtest_summary.json'}")
    
    # -----------------------------------------------------------------------
    # Interpretation
    # -----------------------------------------------------------------------
    print("\n=== INTERPRETATION ===")
    if len(trades_df) > 0:
        delta = trades_df["settle_maker"].sum() - trades_df["base_settle_maker"].sum()
        delta_pct = delta / abs(trades_df["base_settle_maker"].sum()) * 100 if trades_df["base_settle_maker"].sum() != 0 else 0
        changed = trades_df["trade_differs"].sum()
        changed_pct = changed / len(trades_df) * 100
        
        print(f"  Recalibrated maker PnL: ${trades_df['settle_maker'].sum():.2f}")
        print(f"  Baseline maker PnL:     ${trades_df['base_settle_maker'].sum():.2f}")
        print(f"  Delta:                  ${delta:+.2f} ({delta_pct:+.1f}%)")
        print(f"  Trades w/ changed direction: {changed}/{len(trades_df)} ({changed_pct:.1f}%)")
        
        if delta > 0 and delta_pct >= 5:
            print(f"\n  ✓ HYPOTHESIS CONFIRMED: Recalibration improves PnL by ${delta:.2f} ({delta_pct:+.1f}%)")
            print(f"    The two-layer recalibration provides a material improvement over the static approach.")
        elif delta > 0:
            print(f"\n  ~ PARTIALLY CONFIRMED: Small improvement (${delta:.2f}, {delta_pct:.1f}%)")
            print(f"    The recalibration helps but the effect size is below the 10% target.")
        else:
            print(f"\n  ✗ HYPOTHESIS FALSIFIED: Recalibration does NOT improve PnL (${delta:.2f})")
            print(f"    The EV ranking robustness to sigma changes (from CDF calibration report) holds even for")
            print(f"    spread-conditional sigma. Rolling bias correction does not meaningfully change bracket selection.")
    else:
        print("  No trades generated.")
    
    print("\nDone.")


if __name__ == "__main__":
    main()
