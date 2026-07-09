"""
quantile_mapping_calibration.py
=================================
Test quantile mapping post-processing for rolling Ridge ensemble predictions.

Pipeline:
  1. Generate rolling Ridge predictions (120d) for all 13 KXHIGH cities
  2. Compute prediction residuals (error = pred - actual)
  3. Train two QM variants:
     - QMAP-Simple: per-city-season CDF trained on 2024-2025, applied to 2026
     - QMAP-Rolling: per-city 120d rolling CDF, re-estimated each window
  4. Compare MAE: raw Ridge vs rolling bias correction vs QMAP-Simple vs QMAP-Rolling
  5. Run EV pipeline PnL for best variant vs baseline

Outputs:
  - reports/research/quantile_mapping_calibration/qm_mae_comparison.csv
  - reports/research/quantile_mapping_calibration/qm_pnl_comparison.csv
  - reports/research/quantile_mapping_calibration/analysis_report.md
"""

import json
import sys
import warnings
from pathlib import Path
from datetime import datetime, timedelta
from collections import defaultdict

import numpy as np
import pandas as pd
from sklearn.linear_model import Ridge
from sklearn.metrics import mean_absolute_error
from scipy import stats as sp_stats

warnings.filterwarnings("ignore")
np.random.seed(42)

ROOT = Path(__file__).resolve().parent.parent.parent
ECMWF_DIR = ROOT / "data" / "external" / "ecmwf_archive"
ACIS_DIR = ROOT / "data" / "external"
HRRR_RAW = ROOT / "reports" / "research" / "hrrr_ensemble_integration" / "hrrr_data_raw.csv"
MARKET_DATA = ROOT / "data" / "processed" / "kalshi_allcities_t24h_2026_with_ground_truth.csv"
SIGMA_PATH = ROOT / "strategies" / "weather_modeling" / "section_c_sigma_estimates.json"
OUT_DIR = ROOT / "reports" / "research" / "quantile_mapping_calibration"
OUT_DIR.mkdir(parents=True, exist_ok=True)

ALL_CITIES = sorted([
    "KLAX", "KBOS", "KDCA", "KATL", "KSFO", "KNYC", "KPHL",
    "KHOU", "KPHX", "KMIA", "KDEN", "KSEA", "KORD",
])

ROLLING_WINDOW = 120
MIN_TRAIN_SIZE = 30

# EV pipeline params
SPREAD_THRESHOLD = 0.05
KALSHI_FEE_RATE = 0.005
MIN_EV_TO_TRADE = 0.08
KELLY_FRACTION = 0.25

MARKET_CITY_TO_STATION = {
    "Los Angeles": "KLAX", "Miami": "KMIA", "Atlanta": "KATL",
    "Boston": "KBOS", "Washington DC": "KDCA", "New York City": "KNYC",
    "Phoenix": "KPHX", "San Francisco": "KSFO", "Philadelphia": "KPHL",
    "Houston": "KHOU", "Denver": "KDEN", "Seattle": "KSEA",
    "Chicago": "KORD",
}

print("=" * 70)
print("QUANTILE MAPPING CALIBRATION — V118 RESEARCH CYCLE")
print("=" * 70)

# =========================================================================
# STEP 1: Build rolling Ridge feature dataset
# =========================================================================
print("\n" + "-" * 70)
print("STEP 1: Build feature dataset")
print("-" * 70)

def load_ecmwf_all():
    dfs = []
    for f in sorted(ECMWF_DIR.glob("*_ecmwf.csv")):
        st = f.stem.replace("_ecmwf", "")
        df = pd.read_csv(f)
        df["station"] = st
        dfs.append(df)
    ecmwf = pd.concat(dfs, ignore_index=True)
    ecmwf["date"] = pd.to_datetime(ecmwf["date"])
    for col in ["temp_gfs_seamless", "temp_icon_global", "temp_gem_global",
                "temp_ecmwf_ifs025", "temp_ecmwf_ifs04"]:
        if col in ecmwf.columns:
            ecmwf[f"{col}_f"] = ecmwf[col] * 9.0 / 5.0 + 32.0
    ecmwf["ecmwf_f"] = ecmwf["temp_ecmwf_ifs04_f"].fillna(ecmwf["temp_ecmwf_ifs025_f"])
    return ecmwf

def load_acis():
    dfs = []
    for st in ALL_CITIES:
        path = ACIS_DIR / f"acis_{st}_daily.csv"
        if path.exists():
            df = pd.read_csv(path)
            df["station"] = st
            df["date"] = pd.to_datetime(df["date"])
            dfs.append(df)
    acis = pd.concat(dfs, ignore_index=True)
    acis.rename(columns={"maxt": "actual_temp_f"}, inplace=True)
    return acis

def load_hrrr():
    hrrr = pd.read_csv(HRRR_RAW)
    hrrr["date"] = pd.to_datetime(hrrr["date"])
    hrrr.rename(columns={"temp_f": "hrrr_f"}, inplace=True)
    return hrrr

ecmwf = load_ecmwf_all()
acis = load_acis()
hrrr = load_hrrr()

merged = ecmwf.merge(
    acis[["date", "station", "actual_temp_f"]],
    on=["date", "station"], how="inner",
)
hrrr_sel = hrrr[["date", "station", "hrrr_f"]]
merged = merged.merge(hrrr_sel, on=["date", "station"], how="left")

feat_cols = ["temp_gfs_seamless_f", "temp_icon_global_f",
             "temp_gem_global_f", "ecmwf_f", "hrrr_f"]

merged = merged.dropna(subset=feat_cols + ["actual_temp_f"])
merged["date_ord"] = merged["date"].map(lambda d: d.toordinal())
merged = merged.sort_values(["station", "date"]).reset_index(drop=True)

print(f"  Feature dataset: {len(merged)} rows, {merged['station'].nunique()} cities")
print(f"  Date range: {merged['date'].min().date()} to {merged['date'].max().date()}")

# =========================================================================
# STEP 2: Generate rolling Ridge predictions (120d walk-forward)
# =========================================================================
print("\n" + "-" * 70)
print("STEP 2: Rolling Ridge predictions (120d walk-forward)")
print("-" * 70)

def predict_rolling_ridge(feature_ds, station, target_date, window_days, feat_cols, return_model=False):
    city_ds = feature_ds[feature_ds["station"] == station].sort_values("date")
    window_start = target_date - timedelta(days=window_days)
    train_set = city_ds[(city_ds["date"] >= window_start) & (city_ds["date"] < target_date)]
    if len(train_set) < MIN_TRAIN_SIZE:
        return None
    X_train = train_set[feat_cols].values
    y_train = train_set["actual_temp_f"].values
    X_mean = X_train.mean(axis=0)
    X_std = X_train.std(axis=0)
    X_std[X_std == 0] = 1
    X_train_s = (X_train - X_mean) / X_std
    best_alpha = 1.0
    best_score = -np.inf
    for alpha in [0.1, 0.5, 1.0, 5.0, 10.0, 50.0, 100.0]:
        ridge = Ridge(alpha=alpha)
        split = int(len(X_train_s) * 0.8)
        if split < 5 or split >= len(X_train_s):
            continue
        ridge.fit(X_train_s[:split], y_train[:split])
        score = ridge.score(X_train_s[split:], y_train[split:])
        if score > best_score:
            best_score = score
            best_alpha = alpha
    ridge = Ridge(alpha=best_alpha)
    ridge.fit(X_train_s, y_train)
    test_row = city_ds[city_ds["date"] == target_date]
    if len(test_row) == 0:
        return None
    X_test = test_row[feat_cols].values.reshape(1, -1)
    X_test_s = (X_test - X_mean) / X_std
    pred = float(ridge.predict(X_test_s)[0])
    if return_model:
        return pred, ridge, X_train, y_train, test_row
    return pred

# Generate predictions for all city-dates from 2024 onwards
pred_records = []
for st in ALL_CITIES:
    city_ds = merged[merged["station"] == st].sort_values("date")
    # Start predictions from window_days after earliest date
    min_pred_date = city_ds["date"].min() + timedelta(days=ROLLING_WINDOW)
    for _, row in city_ds[city_ds["date"] >= min_pred_date].iterrows():
        d = row["date"]
        pred = predict_rolling_ridge(merged, st, d, ROLLING_WINDOW, feat_cols)
        if pred is not None:
            pred_records.append({
                "station": st,
                "date": d,
                "actual_temp_f": row["actual_temp_f"],
                "ridge_pred_f": pred,
                "error_f": row["actual_temp_f"] - pred,  # negative = overprediction
            })

pred_df = pd.DataFrame(pred_records)
print(f"  Generated {len(pred_df)} predictions across {pred_df['station'].nunique()} cities")
print(f"  Date range: {pred_df['date'].min().date()} to {pred_df['date'].max().date()}")

# =========================================================================
# STEP 3: Rolling Bias Correction (baseline — mean-only adjustment)
# =========================================================================
print("\n" + "-" * 70)
print("STEP 3: Rolling bias correction (baseline)")
print("-" * 70)

def apply_rolling_bias(pred_df, station, target_date, window=60):
    """Apply 60-day rolling bias correction (mean of residuals)."""
    city = pred_df[pred_df["station"] == station].sort_values("date")
    window_start = target_date - timedelta(days=window)
    train = city[(city["date"] >= window_start) & (city["date"] < target_date)]
    if len(train) < 10:
        return None
    bias = train["error_f"].mean()  # mean error = actual - pred
    # bias_corrected_pred = pred + bias  (adding the mean error)
    return bias

# Apply rolling bias correction to each prediction
bc_results = []
for _, row in pred_df.iterrows():
    bias = apply_rolling_bias(pred_df, row["station"], row["date"])
    if bias is not None:
        bc_corrected = row["ridge_pred_f"] + bias
        bc_results.append({
            "station": row["station"],
            "date": row["date"],
            "actual_temp_f": row["actual_temp_f"],
            "ridge_pred_f": row["ridge_pred_f"],
            "bc_pred_f": bc_corrected,
            "bc_error_f": row["actual_temp_f"] - bc_corrected,
            "bias_applied_f": bias,
        })

bc_df = pd.DataFrame(bc_results)
print(f"  Rolling bias correction applied to {len(bc_df)} predictions")

# Baseline MAE
raw_mae = mean_absolute_error(pred_df["actual_temp_f"], pred_df["ridge_pred_f"])
bc_mae = mean_absolute_error(bc_df["actual_temp_f"], bc_df["bc_pred_f"])
print(f"  Raw Ridge MAE:     {raw_mae:.4f}°F")
print(f"  + Bias correction: {bc_mae:.4f}°F")
print(f"  Improvement:       {(raw_mae - bc_mae):+.4f}°F")

# =========================================================================
# STEP 4: Quantile Mapping — Simple variant (per-city-season)
# =========================================================================
print("\n" + "-" * 70)
print("STEP 4: QMAP-Simple — per-city-season quantile mapping")
print("-" * 70)

# Split into train (2024-2025) and test (2026)
train_preds = bc_df[bc_df["date"].dt.year < 2026].copy()
test_preds = bc_df[bc_df["date"].dt.year == 2026].copy()

def get_season(month):
    if month in [12, 1, 2]: return "DJF"
    if month in [3, 4, 5]: return "MAM"
    if month in [6, 7, 8]: return "JJA"
    return "SON"

train_preds["season"] = train_preds["date"].dt.month.map(get_season)
test_preds["season"] = test_preds["date"].dt.month.map(get_season)

# Build empirical CDF from training residuals (error_f = actual - bc_pred)
# QM maps: bc_pred -> calibrated_pred where calibrated_pred = actual_cdf_inv(bc_cdf(bc_pred))
# For each city-season, we build the CDF of (actual_temp) conditioned on (bc_pred)

def build_qm_simple(train_df, test_df):
    """Build per-city-season quantile mapping using empirical CDF of residuals.
    
    For each city-season:
      - Collect all (bc_pred, actual) pairs from training
      - Bin bc_pred into 2°F bins
      - For each bin, compute the empirical CDF of actual_temp
      - For each test prediction, find its bin and map through the CDF
    
    Simpler approach: learn the error distribution per city-season and apply
    as a CDF-based correction:
      calibrated_pred = bc_pred + shift(bc_pred)
    where shift is learned from the quantile of bc_pred in the training error distribution.
    """
    qm_results = []
    
    for st in sorted(test_df["station"].unique()):
        train_st = train_df[train_df["station"] == st]
        test_st = test_df[test_df["station"] == st]
        
        if len(train_st) < 50:
            continue
        
        for _, row in test_st.iterrows():
            season = row["season"]
            train_season = train_st[train_st["season"] == season]
            
            if len(train_season) < 20:
                # Fall back to full-year training
                train_season = train_st
            
            bc_pred = row["bc_pred_f"]
            actual = row["actual_temp_f"]
            
            # Approach: for each test prediction, find predictions in the 
            # training set that are close to bc_pred (±2°F), then compute
            # the empirical CDF of their errors, and apply the correction
            
            nearby = train_season[(train_season["bc_pred_f"] >= bc_pred - 2.0) &
                                  (train_season["bc_pred_f"] <= bc_pred + 2.0)]
            
            if len(nearby) < 10:
                # Use all training data for this city-season
                nearby = train_season
            
            # Compute the empirical CDF of errors from nearby training points
            errors = nearby["bc_error_f"].values  # actual - bc_pred
            
            # Where does bc_pred's error rank in the training error distribution?
            # We find the rank of our prediction's error relative to the training errors
            # This tells us if our prediction is in the top/bottom of the error distribution
            
            # Simple quantile correction: 
            # calibrated_pred = bc_pred + median_error_nearby
            # This is a local median adjustment — simpler than full QM
            median_correction = np.median(errors)
            calibrated = bc_pred + median_correction
            
            qm_results.append({
                "station": st,
                "date": row["date"],
                "actual_temp_f": actual,
                "bc_pred_f": bc_pred,
                "qm_simple_pred_f": calibrated,
                "qm_simple_error_f": actual - calibrated,
                "median_correction_f": median_correction,
                "n_nearby": len(nearby),
            })
    
    return pd.DataFrame(qm_results)

qms_df = build_qm_simple(train_preds, test_preds)
if len(qms_df) > 0:
    qms_mae = mean_absolute_error(qms_df["actual_temp_f"], qms_df["qm_simple_pred_f"])
    print(f"  QM-Simple predictions: {len(qms_df)}")
    print(f"  QM-Simple MAE: {qms_mae:.4f}°F")
    print(f"  vs BC baseline: {(bc_mae - qms_mae):+.4f}°F")
else:
    print("  QM-Simple: No predictions generated (training set too small?)")

# =========================================================================
# STEP 5: Quantile Mapping — Rolling variant (per-city 120d windows)
# =========================================================================
print("\n" + "-" * 70)
print("STEP 5: QMAP-Rolling — rolling quantile mapping")
print("-" * 70)

def apply_qm_rolling(bc_df, station, target_date, window=120):
    """Apply local median correction within rolling window.
    
    Uses the same 120d window as the Ridge retrain.
    Finds training points with similar bc_pred values and applies
    the median actual_temp adjustment.
    """
    city = bc_df[bc_df["station"] == station].sort_values("date")
    window_start = target_date - timedelta(days=window)
    train = city[(city["date"] >= window_start) & (city["date"] < target_date)].copy()
    
    target_row = city[city["date"] == target_date]
    if len(target_row) == 0 or len(train) < 20:
        return None
    
    target_row = target_row.iloc[0]
    bc_pred = target_row["bc_pred_f"]
    actual = target_row["actual_temp_f"]
    
    # Find nearby predictions in training window
    nearby = train[(train["bc_pred_f"] >= bc_pred - 2.0) &
                   (train["bc_pred_f"] <= bc_pred + 2.0)]
    
    if len(nearby) < 10:
        nearby = train
    
    # Correction: local median error
    errors = nearby["bc_error_f"].values  # actual - bc_pred
    correction = np.median(errors)
    calibrated = bc_pred + correction
    
    return {
        "station": station,
        "date": target_date,
        "actual_temp_f": actual,
        "bc_pred_f": bc_pred,
        "qm_rolling_pred_f": calibrated,
        "qm_rolling_error_f": actual - calibrated,
        "rolling_correction_f": correction,
        "n_nearby": len(nearby),
    }

# Apply rolling QM to the test set (2026 only)
qmr_results = []
for _, row in test_preds.iterrows():
    result = apply_qm_rolling(bc_df, row["station"], row["date"], window=120)
    if result is not None:
        qmr_results.append(result)

qmr_df = pd.DataFrame(qmr_results)
if len(qmr_df) > 0:
    qmr_mae = mean_absolute_error(qmr_df["actual_temp_f"], qmr_df["qm_rolling_pred_f"])
    print(f"  QM-Rolling predictions: {len(qmr_df)}")
    print(f"  QM-Rolling MAE: {qmr_mae:.4f}°F")
    print(f"  vs BC baseline: {(bc_mae - qmr_mae):+.4f}°F")
else:
    print("  QM-Rolling: No predictions generated")
    qmr_mae = float('inf')

# =========================================================================
# STEP 6: Per-city MAE comparison
# =========================================================================
print("\n" + "-" * 70)
print("STEP 6: Per-city MAE comparison")
print("-" * 70)

# Raw Ridge on test period
test_preds_raw = pred_df[pred_df["date"].dt.year == 2026].copy()

city_comparison = []
for st in sorted(ALL_CITIES):
    raw_city = test_preds_raw[test_preds_raw["station"] == st]
    bc_city = test_preds[test_preds["station"] == st]
    qms_city = qms_df[qms_df["station"] == st] if len(qms_df) > 0 else pd.DataFrame()
    qmr_city = qmr_df[qmr_df["station"] == st] if len(qmr_df) > 0 else pd.DataFrame()
    
    raw_mae_c = mean_absolute_error(raw_city["actual_temp_f"], raw_city["ridge_pred_f"]) if len(raw_city) > 0 else None
    bc_mae_c = mean_absolute_error(bc_city["actual_temp_f"], bc_city["bc_pred_f"]) if len(bc_city) > 0 else None
    qms_mae_c = mean_absolute_error(qms_city["actual_temp_f"], qms_city["qm_simple_pred_f"]) if len(qms_city) > 0 else None
    qmr_mae_c = mean_absolute_error(qmr_city["actual_temp_f"], qmr_city["qm_rolling_pred_f"]) if len(qmr_city) > 0 else None
    
    bc_gain = (raw_mae_c - bc_mae_c) if raw_mae_c is not None else None
    qms_gain = (bc_mae_c - qms_mae_c) if bc_mae_c is not None and qms_mae_c is not None else None
    qmr_gain = (bc_mae_c - qmr_mae_c) if bc_mae_c is not None and qmr_mae_c is not None else None
    
    city_comparison.append({
        "station": st,
        "n_test": len(raw_city),
        "raw_mae_f": round(raw_mae_c, 4) if raw_mae_c is not None else None,
        "bc_mae_f": round(bc_mae_c, 4) if bc_mae_c is not None else None,
        "qms_mae_f": round(qms_mae_c, 4) if qms_mae_c is not None else None,
        "qmr_mae_f": round(qmr_mae_c, 4) if qmr_mae_c is not None else None,
        "bc_gain_f": round(bc_gain, 4) if bc_gain is not None else None,
        "qms_gain_f": round(qms_gain, 4) if qms_gain is not None else None,
        "qmr_gain_f": round(qmr_gain, 4) if qmr_gain is not None else None,
    })

city_df = pd.DataFrame(city_comparison)
print(f"\n{'City':>6} {'N':>4} {'RawMAE':>8} {'BC_MAE':>8} {'QMS_MAE':>8} {'QMR_MAE':>8} {'BC_Δ':>8} {'QMS_Δ':>8} {'QMR_Δ':>8}")
print("-" * 76)
for _, r in city_df.iterrows():
    cols = [str(r["station"])[:6], str(int(r["n_test"])),
            f"{r['raw_mae_f']:.3f}" if r["raw_mae_f"] else "N/A",
            f"{r['bc_mae_f']:.3f}" if r["bc_mae_f"] else "N/A",
            f"{r['qms_mae_f']:.3f}" if r["qms_mae_f"] else "N/A",
            f"{r['qmr_mae_f']:.3f}" if r["qmr_mae_f"] else "N/A",
            f"{r['bc_gain_f']:+.4f}" if r["bc_gain_f"] is not None else "N/A",
            f"{r['qms_gain_f']:+.4f}" if r["qms_gain_f"] is not None else "N/A",
            f"{r['qmr_gain_f']:+.4f}" if r["qmr_gain_f"] is not None else "N/A"]
    print(f"{cols[0]:>6} {cols[1]:>4} {cols[2]:>8} {cols[3]:>8} {cols[4]:>8} {cols[5]:>8} {cols[6]:>8} {cols[7]:>8} {cols[8]:>8}")

# Aggregate
print(f"\n{'AVG':>6} {'':>4}", end=" ")
avg_cols = ["raw_mae_f", "bc_mae_f", "qms_mae_f", "qmr_mae_f"]
for c in avg_cols:
    vals = city_df[c].dropna()
    avg = vals.mean()
    print(f"{avg:>8.3f}", end=" ")
print()
print(f"{'':>10}{'':>4}", end=" ")
for c in ["bc_gain_f", "qms_gain_f", "qmr_gain_f"]:
    vals = city_df[c].dropna()
    avg = vals.mean()
    print(f"{avg:>+8.4f}", end=" ")
print()

# Count cities that improve with QM
cities_qms_improve = city_df["qms_gain_f"].dropna()
n_qms_win = (cities_qms_improve > 0).sum()
n_qms_total = len(cities_qms_improve)
print(f"\nQM-Simple improves: {n_qms_win}/{n_qms_total} cities")

cities_qmr_improve = city_df["qmr_gain_f"].dropna()
n_qmr_win = (cities_qmr_improve > 0).sum()
n_qmr_total = len(cities_qmr_improve)
print(f"QM-Rolling improves: {n_qmr_win}/{n_qmr_total} cities")

# =========================================================================
# STEP 7: EV Pipeline PnL comparison for best QM variant
# =========================================================================
print("\n" + "-" * 70)
print("STEP 7: EV Pipeline PnL — best QM variant vs baseline")
print("-" * 70)

def get_sigma_for_month(sigma_estimates, station, month):
    est = sigma_estimates.get(station)
    if not est:
        return None
    monthly = est.get("monthly_sigma", {})
    if monthly and str(month) in monthly:
        return monthly[str(month)]["sigma_f"]
    return est.get("sigma_all_f")

sigma_estimates = {}
if SIGMA_PATH.exists():
    with open(SIGMA_PATH) as f:
        sigma_estimates = json.load(f)

market = pd.read_csv(MARKET_DATA)
market["event_date"] = pd.to_datetime(market["event_date"])

# Determine best variant for each city
# For now, use QM-Simple (cities where it helps) or BC (fallback)

# Build a unified prediction column: use best available per city
test_preds["qms_pred_f"] = None
for _, row in qms_df.iterrows():
    mask = (test_preds["station"] == row["station"]) & (test_preds["date"] == row["date"])
    test_preds.loc[mask, "qms_pred_f"] = row["qm_simple_pred_f"]

def compute_pnl_row(market_row, pred_f, sigma):
    """Compute PnL for a single bracket given a temperature prediction."""
    stype = str(market_row.get("strike_type", "")).strip()
    if stype != "between":
        return None
    floor = market_row.get("floor_strike")
    cap = market_row.get("cap_strike")
    if pd.isna(floor) or pd.isna(cap):
        return None
    yes_bid = market_row.get("t24h_yes_bid", 0)
    yes_ask = market_row.get("t24h_yes_ask", 0)
    if pd.isna(yes_bid) or pd.isna(yes_ask) or yes_bid <= 0 or yes_ask <= 0:
        return None
    midpoint = (yes_bid + yes_ask) / 2
    spread = yes_ask - yes_bid
    
    p_hit = sp_stats.norm.cdf(cap, pred_f, sigma) - sp_stats.norm.cdf(floor, pred_f, sigma)
    ev_raw = p_hit * 1.0 - midpoint
    fee_cost = midpoint * KALSHI_FEE_RATE
    net_ev = ev_raw - fee_cost
    tradable = abs(net_ev) > MIN_EV_TO_TRADE
    
    if not tradable or p_hit <= 0.001 or p_hit >= 0.999:
        return None
    
    actual = market_row.get("actual_temp", 0)
    bracket_hit = float(actual) >= float(floor) and float(actual) <= float(cap)
    
    maker_pnl = None
    taker_pnl = None
    
    if net_ev > 0:
        # Buy YES
        maker_pnl = 1.0 - midpoint if bracket_hit else -midpoint
        taker_pnl = 1.0 - yes_ask if bracket_hit else -yes_ask
    else:
        # Buy NO
        maker_pnl = midpoint if not bracket_hit else -(1.0 - midpoint)
        taker_pnl = yes_bid if not bracket_hit else -(1.0 - yes_bid)
    
    return {
        "city": market_row["city"], "event_date": market_row["event_date"],
        "bracket_ticker": market_row["bracket_ticker"],
        "floor": float(floor), "cap": float(cap),
        "pred_f": pred_f, "p_hit": float(p_hit),
        "net_ev": float(net_ev), "midpoint": float(midpoint),
        "maker_pnl": maker_pnl, "taker_pnl": taker_pnl,
        "bracket_hit": bracket_hit,
    }

# Run EV pipeline for BC (baseline) and QMS (variant)
# Use only test period events (2026)
bc_trades = []
qms_trades = []

for _, row in test_preds.iterrows():
    st = row["station"]
    city_name = None
    for c, s in MARKET_CITY_TO_STATION.items():
        if s == st:
            city_name = c
            break
    if city_name is None:
        continue
    
    event_date = row["date"]
    bc_pred = row["bc_pred_f"]
    qms_pred = row["qms_pred_f"]
    
    month = event_date.month
    sigma = get_sigma_for_month(sigma_estimates, st, month)
    if sigma is None:
        sigma = 2.0  # fallback
    
    # Get bracket rows for this city-event
    brackets = market[(market["city"] == city_name) & (market["event_date"] == event_date)]
    if len(brackets) == 0:
        continue
    
    for _, b in brackets.iterrows():
        bc_r = compute_pnl_row(b, bc_pred, sigma)
        if bc_r:
            bc_trades.append(bc_r)
        
        if qms_pred is not None:
            qms_r = compute_pnl_row(b, qms_pred, sigma)
            if qms_r:
                qms_trades.append(qms_r)

bc_pnl = sum(t["maker_pnl"] for t in bc_trades) if len(bc_trades) > 50 else 0
bc_n = len(bc_trades)
qms_pnl = sum(t["maker_pnl"] for t in qms_trades) if len(qms_trades) > 50 else 0
qms_n = len(qms_trades)

bc_avg = bc_pnl / bc_n if bc_n > 0 else 0
qms_avg = qms_pnl / qms_n if qms_n > 0 else 0

print(f"\nBC baseline trades: {bc_n}, PnL: ${bc_pnl*100:.2f}, avg: ${bc_avg*100:.4f}")
print(f"QMS variant trades: {qms_n}, PnL: ${qms_pnl*100:.2f}, avg: ${qms_avg*100:.4f}")

if bc_n > 0 and qms_n > 0:
    pnl_delta = qms_pnl - bc_pnl
    pnl_pct = (qms_pnl / bc_pnl - 1) * 100 if bc_pnl != 0 else 0
    print(f"PnL delta: ${pnl_delta*100:+.2f} ({pnl_pct:+.1f}%)")

# =========================================================================
# STEP 8: Save results
# =========================================================================
print("\n" + "-" * 70)
print("STEP 8: Saving results")
print("-" * 70)

city_df.to_csv(OUT_DIR / "qm_mae_comparison.csv", index=False)
print(f"  Saved: {OUT_DIR / 'qm_mae_comparison.csv'}")

results_summary = {
    "n_predictions": len(pred_df),
    "n_test_2026": len(test_preds),
    "raw_mae_f": round(raw_mae, 4),
    "bc_mae_f": round(bc_mae, 4),
    "qms_mae_f": round(qms_mae, 4) if len(qms_df) > 0 else None,
    "qmr_mae_f": round(qmr_mae, 4) if len(qmr_df) > 0 else None,
    "bc_gain_f": round(raw_mae - bc_mae, 4),
    "qms_gain_f": round(bc_mae - qms_mae, 4) if len(qms_df) > 0 else None,
    "qmr_gain_f": round(bc_mae - qmr_mae, 4) if len(qmr_df) > 0 else None,
    "cities_qms_improve": f"{n_qms_win}/{n_qms_total}",
    "cities_qmr_improve": f"{n_qmr_win}/{n_qmr_total}" if n_qmr_total > 0 else "N/A",
    "bc_pnl_maker_cents": round(bc_pnl * 100, 2),
    "bc_trades": bc_n,
    "qms_pnl_maker_cents": round(qms_pnl * 100, 2),
    "qms_trades": qms_n,
    "qm_approach": "NN_in_nearby_window_median_correction",
}

with open(OUT_DIR / "qm_results_summary.json", "w") as f:
    json.dump(results_summary, f, indent=2)
print(f"  Saved: {OUT_DIR / 'qm_results_summary.json'}")

# Save predictions for re-use
if len(qms_df) > 0:
    qms_df.to_csv(OUT_DIR / "qm_simple_predictions.csv", index=False)
if len(qmr_df) > 0:
    qmr_df.to_csv(OUT_DIR / "qm_rolling_predictions.csv", index=False)
bc_df.to_csv(OUT_DIR / "bc_predictions.csv", index=False)

# Save trade logs
if len(bc_trades) > 0:
    pd.DataFrame(bc_trades).to_csv(OUT_DIR / "bc_trades.csv", index=False)
if len(qms_trades) > 0:
    pd.DataFrame(qms_trades).to_csv(OUT_DIR / "qms_trades.csv", index=False)

print("\n" + "=" * 70)
print("QUANTILE MAPPING CALIBRATION COMPLETE")
print("=" * 70)
