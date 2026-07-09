"""
ecdf_cdf_ev_comparison.py
==========================
Compare Empirical CDF vs Gaussian CDF for EV pipeline bracket selection.

Hypothesis: ECDF-based P(hit) changes bracket EV ranking for >=5% of events
and produces higher PnL than Gaussian-based selection.

Outputs:
  - reports/research/ecdf_cdf_ev_comparison/ecdf_vs_gaussian_results.csv
  - reports/research/ecdf_cdf_ev_comparison/normality_test_results.csv
  - reports/research/ecdf_cdf_ev_comparison/ranking_changes.csv
  - reports/research/ecdf_cdf_ev_comparison/ecdf_comparison_results.json
  - reports/research/ecdf_cdf_ev_comparison/analysis_report.md
"""

import json
import sys
import math
import warnings
from pathlib import Path
from datetime import datetime, timedelta

import numpy as np
import pandas as pd
from sklearn.linear_model import Ridge
from sklearn.preprocessing import StandardScaler
from scipy import stats as sp_stats
from scipy.stats import normaltest, shapiro

warnings.filterwarnings("ignore")
np.random.seed(42)

ROOT = Path(__file__).resolve().parent.parent.parent
ECMWF_DIR = ROOT / "data" / "external" / "ecmwf_archive"
ACIS_DIR = ROOT / "data" / "external"
HRRR_RAW = ROOT / "reports" / "research" / "hrrr_ensemble_integration" / "hrrr_data_raw.csv"
MARKET_DATA = ROOT / "data" / "processed" / "kalshi_allcities_t24h_2026_with_ground_truth.csv"
SIGMA_PATH = ROOT / "strategies" / "weather_modeling" / "section_c_sigma_estimates.json"
OUT_DIR = ROOT / "reports" / "research" / "ecdf_cdf_ev_comparison"
OUT_DIR.mkdir(parents=True, exist_ok=True)

# 13 KXHIGH cities
ALL_CITIES = sorted([
    "KLAX", "KBOS", "KDCA", "KATL", "KSFO", "KNYC", "KPHL",
    "KHOU", "KPHX", "KMIA", "KDEN", "KSEA", "KORD",
])

ROLLING_WINDOW = 120

# EV pipeline parameters
MIN_EV_TO_TRADE = 0.08
KELLY_FRACTION = 0.25
KALSHI_FEE_RATE = 0.005

MARKET_CITY_TO_STATION = {
    "Los Angeles": "KLAX", "Miami": "KMIA", "Atlanta": "KATL",
    "Boston": "KBOS", "Washington DC": "KDCA", "New York City": "KNYC",
    "Phoenix": "KPHX", "San Francisco": "KSFO", "Philadelphia": "KPHL",
    "Houston": "KHOU", "Denver": "KDEN", "Seattle": "KSEA",
    "Chicago": "KORD",
}

# =====================================================================
# Data Loading
# =====================================================================

def load_ecmwf_all():
    """Load ECMWF archive for all cities, return DataFrame with model temps in F."""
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
    """Load ACIS actual temps."""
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
    """Load HRRR daily max temperature data."""
    hrrr = pd.read_csv(HRRR_RAW)
    hrrr["date"] = pd.to_datetime(hrrr["date"])
    hrrr.rename(columns={"temp_f": "hrrr_f"}, inplace=True)
    return hrrr


def load_sigma_estimates():
    with open(SIGMA_PATH) as f:
        return json.load(f)


def build_feature_ds():
    """Build merged feature dataset (ECMWF + HRRR + ACIS)."""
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
    print(f"  Feature dataset: {len(merged)} rows, "
          f"{merged['station'].nunique()} cities")
    print(f"  Date range: {merged['date'].min().date()} to {merged['date'].max().date()}")
    return merged, feat_cols


# =====================================================================
# Rolling Ridge Predictions
# =====================================================================

def predict_rolling(feature_ds, station, target_date, window_days, feat_cols):
    """Train Ridge on window before target_date, predict for target_date."""
    city_ds = feature_ds[feature_ds["station"] == station].sort_values("date")
    window_start = target_date - timedelta(days=window_days)
    train_set = city_ds[(city_ds["date"] >= window_start) & (city_ds["date"] < target_date)]

    if len(train_set) < 20:
        return None

    X_train = train_set[feat_cols].values
    y_train = train_set["actual_temp_f"].values

    X_mean = X_train.mean(axis=0)
    X_std = X_train.std(axis=0)
    X_std[X_std == 0] = 1
    X_train_s = (X_train - X_mean) / X_std

    best_alpha = 1.0
    best_score = -np.inf
    for alpha_candidate in [0.1, 0.5, 1.0, 5.0, 10.0, 50.0, 100.0]:
        ridge = Ridge(alpha=alpha_candidate)
        split = int(len(X_train_s) * 0.8)
        ridge.fit(X_train_s[:split], y_train[:split])
        score = ridge.score(X_train_s[split:], y_train[split:])
        if score > best_score:
            best_score = score
            best_alpha = alpha_candidate

    ridge = Ridge(alpha=best_alpha)
    ridge.fit(X_train_s, y_train)

    test_row = city_ds[city_ds["date"] == target_date]
    if len(test_row) == 0:
        return None
    test_row = test_row.iloc[0]
    X_test = test_row[feat_cols].values.reshape(1, -1)
    X_test_s = (X_test - X_mean) / X_std
    return float(ridge.predict(X_test_s)[0])


def compute_all_predictions(feature_ds, feat_cols):
    """Compute 120d rolling Ridge predictions for all cities and dates."""
    print("Computing rolling Ridge predictions for all cities...")
    results = []
    for station in sorted(feature_ds["station"].unique()):
        city_ds = feature_ds[feature_ds["station"] == station].sort_values("date")
        dates = city_ds["date"].unique()
        # Start after first ROLLING_WINDOW days
        min_date = dates[0] + timedelta(days=ROLLING_WINDOW)
        valid_dates = [d for d in dates if d >= min_date]
        print(f"  {station}: {len(valid_dates)} prediction dates")

        for target_date in valid_dates:
            pred = predict_rolling(feature_ds, station, target_date,
                                   ROLLING_WINDOW, feat_cols)
            if pred is not None:
                actual_row = city_ds[city_ds["date"] == target_date].iloc[0]
                results.append({
                    "station": station,
                    "date": target_date,
                    "pred_f": pred,
                    "actual_f": actual_row["actual_temp_f"],
                })

    result_df = pd.DataFrame(results)
    result_df["residual_f"] = result_df["pred_f"] - result_df["actual_f"]
    result_df["abs_residual_f"] = result_df["residual_f"].abs()
    return result_df


# =====================================================================
# Normality Tests
# =====================================================================

def test_residual_normality(pred_df):
    """Test residual normality per city using D'Agostino-Pearson and Shapiro-Wilk."""
    print("\nTesting residual normality per city...")
    results = []
    for station in sorted(pred_df["station"].unique()):
        residuals = pred_df[pred_df["station"] == station]["residual_f"].dropna().values
        n = len(residuals)
        if n < 8:
            continue

        # D'Agostino-Pearson
        dp_stat, dp_p = normaltest(residuals)

        # Shapiro-Wilk (limited to 5000 samples)
        if n <= 5000:
            sw_stat, sw_p = shapiro(residuals)
        else:
            sw_stat, sw_p = shapiro(np.random.choice(residuals, 5000, replace=False))

        # Skew and kurtosis
        skew = sp_stats.skew(residuals)
        kurt = sp_stats.kurtosis(residuals, fisher=True)  # excess kurtosis

        results.append({
            "station": station,
            "n": n,
            "mean_residual": float(np.mean(residuals)),
            "std_residual": float(np.std(residuals)),
            "skew": float(skew),
            "excess_kurtosis": float(kurt),
            "dp_stat": float(dp_stat),
            "dp_p": float(dp_p),
            "sw_stat": float(sw_stat),
            "sw_p": float(sw_p),
            "dpass_normal_dp": dp_p > 0.05,
            "pass_normal_sw": sw_p > 0.05,
        })
    return pd.DataFrame(results)


# =====================================================================
# ECDF Construction
# =====================================================================

def build_ecdf_dict(pred_df):
    """Build empirical CDF per city per pred_bin from residuals."""
    print("\nBuilding ECDF lookup tables...")
    ecdf_dict = {}

    for station in sorted(pred_df["station"].unique()):
        city_df = pred_df[pred_df["station"] == station].copy()
        # Bin by predicted temp in 5F increments
        city_df["pred_bin"] = city_df["pred_f"].apply(
            lambda x: f"{int(np.floor(x/5)*5)}-{int(np.floor(x/5)*5+5)}"
        )
        ecdf_dict[station] = {}
        for bin_label, bin_df in city_df.groupby("pred_bin"):
            residuals = bin_df["residual_f"].values
            n = len(residuals)
            if n < 10:
                continue  # too few samples for reliable ECDF
            # Build ECDF from sorted residuals
            sorted_res = np.sort(residuals)
            ecdf_dict[station][bin_label] = {
                "values": sorted_res.tolist(),
                "n": n,
                "mean": float(np.mean(residuals)),
                "std": float(np.std(residuals)),
            }
    return ecdf_dict


def ecdf_prob(ecdf_data, lower, upper, pred_f):
    """
    Compute P(lower ≤ actual ≤ upper) using ECDF.
    ECDF is from residuals = pred - actual.
    So for a requested temp window [lower, upper]:
      P(hit) = P(pred - lower >= residual >= pred - upper)
             = ECDF(pred - lower) - ECDF(pred - upper)
    """
    values = np.array(ecdf_data["values"])
    n = ecdf_data["n"]

    # Residual = pred - actual, so actual = pred - residual
    # P(lower ≤ actual ≤ upper) = P(lower ≤ pred - residual ≤ upper)
    #                           = P(pred - upper ≤ residual ≤ pred - lower)
    res_upper = pred_f - lower
    res_lower = pred_f - upper

    # Count residuals in [res_lower, res_upper]
    count = np.sum((values >= res_lower) & (values <= res_upper))
    return count / n


# =====================================================================
# EV Pipeline
# =====================================================================

def get_sigma_for_month(station, month, sigma_estimates):
    est = sigma_estimates.get(station)
    if not est:
        return None
    monthly = est.get("monthly_sigma", {})
    if monthly and str(month) in monthly:
        return monthly[str(month)]["sigma_f"]
    return est.get("sigma_all_f")


def compute_bracket_p_hit_gaussian(market_row, ridge_pred_f, sigma):
    """Compute P(hit) using Gaussian CDF."""
    stype = market_row.get("strike_type", "")
    s = str(stype).strip()
    if s == "between":
        floor = market_row.get("floor_strike")
        cap = market_row.get("cap_strike")
        if pd.isna(floor) or pd.isna(cap):
            return None
        return float(sp_stats.norm.cdf(cap, ridge_pred_f, sigma) -
                     sp_stats.norm.cdf(floor, ridge_pred_f, sigma))
    return None


def compute_bracket_p_hit_ecdf(market_row, ridge_pred_f, ecdf_data, station, temp_bin):
    """Compute P(hit) using ECDF."""
    stype = market_row.get("strike_type", "")
    s = str(stype).strip()
    if s == "between":
        floor = market_row.get("floor_strike")
        cap = market_row.get("cap_strike")
        if pd.isna(floor) or pd.isna(cap):
            return None

        # Get ECDF for this station and temp bin
        bin_label = f"{temp_bin}-{temp_bin+5}"
        city_ecdf = ecdf_data.get(station, {})
        bin_ecdf = city_ecdf.get(bin_label)

        if bin_ecdf is None:
            # Fallback to nearest bin
            fallback_bins = sorted(city_ecdf.keys(), key=lambda x: abs(int(x.split("-")[0]) - temp_bin))
            for fb in fallback_bins:
                bin_ecdf = city_ecdf.get(fb)
                if bin_ecdf is not None:
                    break

        if bin_ecdf is None:
            return compute_bracket_p_hit_gaussian(market_row, ridge_pred_f, 
                                                   get_sigma_for_fallback(station))

        return ecdf_prob(bin_ecdf, floor, cap, ridge_pred_f)
    return None


def get_sigma_for_fallback(station):
    """Return a default sigma for fallback cases."""
    sigma_estimates = load_sigma_estimates()
    est = sigma_estimates.get(station)
    if est:
        return est.get("sigma_all_f", 2.0)
    return 2.0


def run_ev_comparison(pred_df, market_df, sigma_estimates, ecdf_dict):
    """Run EV pipeline with both Gaussian and ECDF CDF, compare bracket selection."""
    print("\nRunning EV pipeline comparison...")

    # Merge predictions with market data
    pred_df["date"] = pd.to_datetime(pred_df["date"])
    market_df["event_date"] = pd.to_datetime(market_df["event_date"])

    # Map market city names to station codes
    market_df["station"] = market_df["city"].map(MARKET_CITY_TO_STATION)

    # Rename columns for consistent access
    market_df["midpoint"] = market_df["t24h_midpoint"]
    market_df["actual_temp"] = market_df["actual_temp"]

    merged = market_df.merge(
        pred_df[["station", "date", "pred_f", "actual_f", "residual_f"]],
        left_on=["station", "event_date"],
        right_on=["station", "date"], how="inner",
    )
    print(f"  Merged rows: {len(merged)}")

    # Use the prediction-side actual as ground truth
    merged["actual_for_pnl"] = merged["actual_f"]

    results = []
    ranking_changes = []

    for (station, date), group in merged.groupby(["station", "date"]):
        group = group.sort_values("midpoint")
        if len(group) == 0:
            continue

        row = group.iloc[0]
        ridge_pred = row.get("pred_f")
        if pd.isna(ridge_pred):
            continue

        month = pd.to_datetime(date).month
        sigma = get_sigma_for_month(station, month, sigma_estimates)
        if sigma is None or sigma <= 0:
            sigma = 2.0

        gaussian_brackets = []
        ecdf_brackets = []

        temp_bin = int(np.floor(ridge_pred / 5) * 5)

        for _, bracket in group.iterrows():
            # Gaussian
            p_gauss = compute_bracket_p_hit_gaussian(bracket, ridge_pred, sigma)
            if p_gauss is None or p_gauss <= 0.001 or p_gauss >= 0.999:
                continue

            ev_gauss = p_gauss - bracket["midpoint"]
            net_ev_gauss = ev_gauss - bracket["midpoint"] * KALSHI_FEE_RATE

            gaussian_brackets.append({
                "floor": bracket["floor_strike"],
                "cap": bracket["cap_strike"],
                "midpoint": bracket["midpoint"],
                "p_hit": p_gauss,
                "ev": net_ev_gauss,
            })

            # ECDF
            p_ecdf = compute_bracket_p_hit_ecdf(bracket, ridge_pred, ecdf_dict,
                                                  station, temp_bin)
            if p_ecdf is None or p_ecdf <= 0.001 or p_ecdf >= 0.999:
                continue

            ev_ecdf = p_ecdf - bracket["midpoint"]
            net_ev_ecdf = ev_ecdf - bracket["midpoint"] * KALSHI_FEE_RATE

            ecdf_brackets.append({
                "floor": bracket["floor_strike"],
                "cap": bracket["cap_strike"],
                "midpoint": bracket["midpoint"],
                "p_hit": p_ecdf,
                "ev": net_ev_ecdf,
            })

        if not gaussian_brackets or not ecdf_brackets:
            continue

        best_gauss = max(gaussian_brackets, key=lambda x: x["ev"])
        best_ecdf = max(ecdf_brackets, key=lambda x: x["ev"])

        # Identify brackets by (floor, cap)
        gauss_key = (best_gauss["floor"], best_gauss["cap"])
        ecdf_key = (best_ecdf["floor"], best_ecdf["cap"])
        same_bracket = gauss_key == ecdf_key
        both_tradeable = (abs(best_gauss["ev"]) > MIN_EV_TO_TRADE and
                          abs(best_ecdf["ev"]) > MIN_EV_TO_TRADE)

        actual_temp = row.get("actual_for_pnl")

        def bracket_hit(b, actual):
            if actual is None or pd.isna(actual):
                return None
            floor = b["floor"]
            cap = b["cap"]
            if pd.notna(floor) and pd.notna(cap):
                return 1.0 if floor <= actual <= cap else 0.0
            return None

        gauss_hit = bracket_hit(best_gauss, actual_temp)
        ecdf_hit = bracket_hit(best_ecdf, actual_temp)

        # Maker PnL: buy YES at midpoint (EV>0) or buy NO (EV<0)
        def compute_maker_pnl(b, hit):
            if hit is None:
                return None
            if b["ev"] > 0:
                # Buying YES at midpoint
                return hit - b["midpoint"]
            else:
                # Buying NO at midpoint (selling YES)
                return b["midpoint"] - hit

        gauss_pnl = compute_maker_pnl(best_gauss, gauss_hit)
        ecdf_pnl = compute_maker_pnl(best_ecdf, ecdf_hit)

        results.append({
            "station": station,
            "date": str(date)[:10],
            "ridge_pred_f": ridge_pred,
            "actual_temp_f": actual_temp if not pd.isna(actual_temp) else None,
            "gauss_floor": best_gauss["floor"],
            "gauss_cap": best_gauss["cap"],
            "gauss_p_hit": best_gauss["p_hit"],
            "gauss_ev": best_gauss["ev"],
            "gauss_hit": gauss_hit,
            "gauss_pnl": gauss_pnl,
            "ecdf_floor": best_ecdf["floor"],
            "ecdf_cap": best_ecdf["cap"],
            "ecdf_p_hit": best_ecdf["p_hit"],
            "ecdf_ev": best_ecdf["ev"],
            "ecdf_hit": ecdf_hit,
            "ecdf_pnl": ecdf_pnl,
            "same_bracket": same_bracket,
            "both_tradeable": both_tradeable,
        })

        if not same_bracket:
            ranking_changes.append({
                "station": station,
                "date": str(date)[:10],
                "gauss_bracket": f"{best_gauss['floor']}-{best_gauss['cap']}",
                "ecdf_bracket": f"{best_ecdf['floor']}-{best_ecdf['cap']}",
                "gauss_ev": best_gauss["ev"],
                "ecdf_ev": best_ecdf["ev"],
                "gauss_pnl": gauss_pnl,
                "ecdf_pnl": ecdf_pnl,
            })

    result_df = pd.DataFrame(results)
    change_df = pd.DataFrame(ranking_changes)

    print(f"  Total events compared: {len(result_df)}")
    print(f"  Events with different bracket selection: {len(change_df)}")

    return result_df, change_df


def compute_metrics(result_df, change_df):
    """Compute comparative metrics."""
    total = len(result_df)
    diff_bracket = len(change_df)

    # Filter to tradeable events (where at least one method says |EV| > threshold)
    tradeable = result_df[
        (result_df["gauss_ev"].abs() > MIN_EV_TO_TRADE) |
        (result_df["ecdf_ev"].abs() > MIN_EV_TO_TRADE)
    ]
    n_tradeable = len(tradeable)

    # Bracket selection change rate among tradeable events
    tradeable_diff = change_df[
        (change_df["gauss_ev"].abs() > MIN_EV_TO_TRADE) |
        (change_df["ecdf_ev"].abs() > MIN_EV_TO_TRADE)
    ]
    change_rate = len(tradeable_diff) / max(n_tradeable, 1) * 100

    # PnL comparison (only where both methods have valid PnL)
    valid_pnl = result_df.dropna(subset=["gauss_pnl", "ecdf_pnl"])
    gauss_total_pnl = valid_pnl["gauss_pnl"].sum()
    ecdf_total_pnl = valid_pnl["ecdf_pnl"].sum()
    pnl_diff = ecdf_total_pnl - gauss_total_pnl

    # Per-city PnL
    city_pnl = valid_pnl.groupby("station").agg(
        gauss_pnl=("gauss_pnl", "sum"),
        ecdf_pnl=("ecdf_pnl", "sum"),
        n=("gauss_pnl", "count"),
        n_diff=("same_bracket", lambda x: (~x).sum()),
    ).reset_index()
    city_pnl["pnl_diff"] = city_pnl["ecdf_pnl"] - city_pnl["gauss_pnl"]

    return {
        "total_events": total,
        "n_tradeable": n_tradeable,
        "diff_bracket_total": len(change_df),
        "diff_bracket_tradeable": len(tradeable_diff),
        "change_rate_tradeable_pct": round(change_rate, 2),
        "gauss_total_pnl": round(gauss_total_pnl, 2),
        "ecdf_total_pnl": round(ecdf_total_pnl, 2),
        "pnl_diff": round(pnl_diff, 2),
        "pnl_diff_pct": round(pnl_diff / max(abs(gauss_total_pnl), 0.01) * 100, 2),
    }


# =====================================================================
# Main
# =====================================================================

def main():
    print("=" * 60)
    print("ECDF vs Gaussian CDF EV Pipeline Comparison")
    print("=" * 60)
    print(f"Date: {datetime.now().strftime('%Y-%m-%d %H:%M')}")

    # 1. Load data
    print("\n--- Step 1: Load Data ---")
    feature_ds, feat_cols = build_feature_ds()

    # 2. Compute rolling Ridge predictions
    print("\n--- Step 2: Rolling Ridge Predictions ---")
    pred_df = compute_all_predictions(feature_ds, feat_cols)
    print(f"  Total predictions: {len(pred_df)}")

    # 3. Test residual normality
    print("\n--- Step 3: Normality Tests ---")
    norm_df = test_residual_normality(pred_df)
    print(norm_df[["station", "n", "skew", "excess_kurtosis", "dp_p", "sw_p"]].to_string(index=False))
    n_non_normal = sum(norm_df["dpass_normal_dp"] == False)
    print(f"  Non-normal cities (D'Agostino-Pearson p<0.05): {n_non_normal}/{len(norm_df)}")

    # 4. Build ECDF dictionaries
    print("\n--- Step 4: Build ECDF Lookup ---")
    ecdf_dict = build_ecdf_dict(pred_df)
    total_bins = sum(len(v) for v in ecdf_dict.values())
    print(f"  Total city-bin ECDFs built: {total_bins}")

    # 5. Load market data and run comparison
    print("\n--- Step 5: EV Pipeline Comparison ---")
    market_df = pd.read_csv(MARKET_DATA)
    sigma_estimates = load_sigma_estimates()

    result_df, change_df = run_ev_comparison(pred_df, market_df, sigma_estimates, ecdf_dict)

    # 6. Compute metrics
    print("\n--- Step 6: Metrics ---")
    metrics = compute_metrics(result_df, change_df)
    for k, v in metrics.items():
        print(f"  {k}: {v}")

    # 7. Save outputs
    print("\n--- Step 7: Save Outputs ---")
    norm_path = OUT_DIR / "normality_test_results.csv"
    norm_df.to_csv(norm_path, index=False)
    print(f"  Saved: {norm_path}")

    result_path = OUT_DIR / "ecdf_vs_gaussian_results.csv"
    result_df.to_csv(result_path, index=False)
    print(f"  Saved: {result_path}")

    change_path = OUT_DIR / "ranking_changes.csv"
    if len(change_df) > 0:
        change_df.to_csv(change_path, index=False)
        print(f"  Saved: {change_path}")

    # Per-city PnL
    valid_pnl = result_df.dropna(subset=["gauss_pnl", "ecdf_pnl"])
    city_pnl = valid_pnl.groupby("station").agg(
        gauss_pnl=("gauss_pnl", "sum"),
        ecdf_pnl=("ecdf_pnl", "sum"),
        n=("gauss_pnl", "count"),
        n_diff=("same_bracket", lambda x: (~x).sum()),
    ).reset_index()
    city_pnl["pnl_diff"] = city_pnl["ecdf_pnl"] - city_pnl["gauss_pnl"]
    city_pnl["diff_pct"] = (city_pnl["pnl_diff"] / city_pnl["gauss_pnl"].abs().replace(0, 0.01) * 100).round(1)
    city_pnl_path = OUT_DIR / "per_city_comparison.csv"
    city_pnl.to_csv(city_pnl_path, index=False)
    print(f"  Saved: {city_pnl_path}")

    # JSON summary
    summary = {
        "hypothesis": "ECDF-based CDF bracket selection produces different and better PnL than Gaussian CDF",
        "mode": "New Direction",
        "date": datetime.now().strftime("%Y-%m-%d %H:%M"),
        "rolling_window_days": ROLLING_WINDOW,
        "metrics": metrics,
        "non_normal_cities": n_non_normal,
        "total_cities_normality_tested": len(norm_df),
        "total_ecdf_bins": total_bins,
    }
    summary_path = OUT_DIR / "comparison_summary.json"
    with open(summary_path, "w") as f:
        json.dump(summary, f, indent=2, default=str)
    print(f"  Saved: {summary_path}")

    print("\nDone.")
    return result_df, change_df, norm_df, metrics


if __name__ == "__main__":
    result_df, change_df, norm_df, metrics = main()
