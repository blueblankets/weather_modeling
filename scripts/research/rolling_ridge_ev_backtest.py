"""
rolling_ridge_ev_backtest.py
=============================
Full EV pipeline backtest comparing 120-day rolling 5-model Ridge against
static 4-model + 0.4 HRRR blend, using real bracket prices with maker execution.

Hypothesis: Rolling Ridge materially improves PnL vs static baseline.

Outputs:
  - reports/research/rolling_ridge_ev_backtest/backtest_results.csv
  - reports/research/rolling_ridge_ev_backtest/rolling_pnl_by_city.csv
  - reports/research/rolling_ridge_ev_backtest/static_pnl_by_city.csv
  - reports/research/rolling_ridge_ev_backtest/comparison_report.md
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

warnings.filterwarnings("ignore")
np.random.seed(42)

ROOT = Path(__file__).resolve().parent.parent.parent
ECMWF_DIR = ROOT / "data" / "external" / "ecmwf_archive"
ACIS_DIR = ROOT / "data" / "external"
HRRR_RAW = ROOT / "reports" / "research" / "hrrr_ensemble_integration" / "hrrr_data_raw.csv"
MARKET_DATA = ROOT / "data" / "processed" / "kalshi_allcities_t24h_2026_with_ground_truth.csv"
SIGMA_PATH = ROOT / "strategies" / "weather_modeling" / "section_c_sigma_estimates.json"
STATIC_COEF_PATH = ROOT / "strategies" / "weather_modeling" / "ridge_coefficients_4model.json"
GATE_RESULTS = ROOT / "strategies" / "weather_modeling" / "section_c_gate_results.csv"
OUT_DIR = ROOT / "reports" / "research" / "rolling_ridge_ev_backtest"
OUT_DIR.mkdir(parents=True, exist_ok=True)

# 13 KXHIGH cities
ALL_CITIES = sorted([
    "KLAX", "KBOS", "KDCA", "KATL", "KSFO", "KNYC", "KPHL",
    "KHOU", "KPHX", "KMIA", "KDEN", "KSEA", "KORD",
])

# Rolling window
ROLLING_WINDOW = 120

# EV pipeline parameters (matching section_c_ev_pipeline.py)
SPREAD_THRESHOLD = 0.05
KALSHI_FEE_RATE = 0.005
SAFETY_MARGIN = 0.10
MIN_EV_TO_TRADE = 0.08
KELLY_FRACTION = 0.25

# Station name mapping for market data
MARKET_CITY_TO_STATION = {
    "Los Angeles": "KLAX", "Miami": "KMIA", "Atlanta": "KATL",
    "Boston": "KBOS", "Washington DC": "KDCA", "New York City": "KNYC",
    "Phoenix": "KPHX", "San Francisco": "KSFO", "Philadelphia": "KPHL",
    "Houston": "KHOU", "Denver": "KDEN", "Seattle": "KSEA",
    "Chicago": "KORD",  # Market uses KMDW station data; ECMWF archive uses KORD
}

# =========================================================================
# Data Loading
# =========================================================================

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
    """Load monthly sigma estimates."""
    with open(SIGMA_PATH) as f:
        return json.load(f)


def load_static_coefs():
    """Load static 4-model Ridge coefficients."""
    with open(STATIC_COEF_PATH) as f:
        return json.load(f)


def load_gate_results():
    """Load gate-passing results."""
    gates = {}
    if GATE_RESULTS.exists():
        df = pd.read_csv(GATE_RESULTS)
        for _, r in df.iterrows():
            gates[r["station"]] = {
                "gate_pass": str(r.get("gate_pass", "FALSE")).strip().upper() == "TRUE",
                "advantage": float(r.get("ensemble_advantage_vs_market", 0) or 0),
            }
    return gates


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

    # Feature columns (5 models)
    feat_cols = ["temp_gfs_seamless_f", "temp_icon_global_f",
                 "temp_gem_global_f", "ecmwf_f", "hrrr_f"]
    merged = merged.dropna(subset=feat_cols + ["actual_temp_f"])
    merged["date_ord"] = merged["date"].map(lambda d: d.toordinal())
    print(f"  Feature dataset: {len(merged)} rows, "
          f"{merged['station'].nunique()} cities")
    print(f"  Date range: {merged['date'].min().date()} to {merged['date'].max().date()}")
    return merged, feat_cols


# =========================================================================
# Static Baseline Prediction
# =========================================================================

def predict_static(temps_f_dict, station, static_coefs):
    """Static 4-model Ridge + 0.4 HRRR blend."""
    coef = static_coefs.get(station)
    if coef is None:
        return None
    gfs = temps_f_dict.get("gfs")
    icon = temps_f_dict.get("icon")
    gem = temps_f_dict.get("gem")
    ecmwf = temps_f_dict.get("ecmwf")
    hrrr = temps_f_dict.get("hrrr")
    if any(v is None for v in [gfs, icon, gem, ecmwf]):
        return None
    ridge_pred = (gfs * coef["gfs"] + icon * coef["icon"]
                  + gem * coef["gem"] + ecmwf * coef["ecmwf"]
                  + coef["intercept"])
    if hrrr is not None and np.isfinite(hrrr):
        return (1 - 0.4) * ridge_pred + 0.4 * hrrr
    return ridge_pred


# =========================================================================
# Rolling Ridge Prediction
# =========================================================================

def predict_rolling(feature_ds, station, target_date, window_days, feat_cols):
    """Train Ridge on window before target_date, predict for target_date.

    Args:
        feature_ds: DataFrame with all cities' features + actuals
        station: Station code
        target_date: datetime for prediction
        window_days: training window size
        feat_cols: feature column names

    Returns:
        predicted temperature in F, or None
    """
    city_ds = feature_ds[feature_ds["station"] == station].sort_values("date")
    window_start = target_date - timedelta(days=window_days)
    train_set = city_ds[(city_ds["date"] >= window_start) & (city_ds["date"] < target_date)]

    if len(train_set) < 20:
        # Fallback: use static blend
        return None

    X_train = train_set[feat_cols].values
    y_train = train_set["actual_temp_f"].values

    # Simple scaling
    X_mean = X_train.mean(axis=0)
    X_std = X_train.std(axis=0)
    X_std[X_std == 0] = 1
    X_train_s = (X_train - X_mean) / X_std

    # CV alpha selection on training set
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

    # Get test features for target date
    test_row = city_ds[city_ds["date"] == target_date]
    if len(test_row) == 0:
        return None
    test_row = test_row.iloc[0]
    X_test = test_row[feat_cols].values.reshape(1, -1)
    X_test_s = (X_test - X_mean) / X_std
    return float(ridge.predict(X_test_s)[0])


# =========================================================================
# EV Pipeline Core (shared between static and rolling)
# =========================================================================

def get_sigma_for_month(station, month, sigma_estimates):
    """Get sigma estimate for a city and month with fallback."""
    est = sigma_estimates.get(station)
    if not est:
        return None
    monthly = est.get("monthly_sigma", {})
    if monthly and str(month) in monthly:
        return monthly[str(month)]["sigma_f"]
    return est.get("sigma_all_f")


def compute_bracket_ev(market_row, ridge_pred_f, sigma, gates):
    """Compute EV for a single bracket row.

    Returns dict with EV metrics, or None if bracket should be skipped.
    """
    stype = market_row.get("strike_type", "")
    if str(stype).strip() != "between":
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

    # P(hit) = CDF over bracket [floor, cap]
    p_hit = sp_stats.norm.cdf(cap, ridge_pred_f, sigma) - sp_stats.norm.cdf(floor, ridge_pred_f, sigma)

    # EV
    ev_raw = p_hit * 1.0 - midpoint
    fee_cost = midpoint * KALSHI_FEE_RATE
    net_ev = ev_raw - fee_cost
    tradable = abs(net_ev) > MIN_EV_TO_TRADE

    # Maker fill simulation
    # For EV > 0 (buying YES): pay midpoint (conservative maker)
    # For EV < 0 (buying NO): receive 1 - midpoint
    if tradable and p_hit > 0.001 and p_hit < 0.999:
        if net_ev > 0:
            # Buying YES at midpoint
            maker_pnl = 1.0 - midpoint if market_row.get("actual_temp", 0) >= floor and market_row.get("actual_temp", 0) <= cap else -midpoint
            kelly = net_ev / midpoint if midpoint > 0 else 0
            kelly_size = min(KELLY_FRACTION * kelly, 1.0) if kelly > 0 else 0
        else:
            # Buying NO (selling YES) at midpoint
            inv_mid = 1.0 - midpoint
            won = not (market_row.get("actual_temp", 0) >= floor and market_row.get("actual_temp", 0) <= cap)
            maker_pnl = inv_mid if won else -(1.0 - inv_mid)
            if inv_mid > 0.01:
                kelly = abs(net_ev) / inv_mid
                kelly_size = min(KELLY_FRACTION * kelly, 1.0) if kelly > 0 else 0
            else:
                kelly_size = 0
    else:
        maker_pnl = 0.0
        kelly_size = 0

    return {
        "city": market_row.get("station", ""),
        "event_date": market_row.get("event_date", ""),
        "event_ticker": market_row.get("event_ticker", ""),
        "bracket_ticker": market_row.get("bracket_ticker", ""),
        "floor": floor,
        "cap": cap,
        "ridge_pred_f": round(ridge_pred_f, 2),
        "sigma_f": round(sigma, 3),
        "yes_bid": yes_bid,
        "yes_ask": yes_ask,
        "midpoint": round(midpoint, 4),
        "spread": round(spread, 4),
        "p_hit": round(p_hit, 4),
        "ev_raw": round(ev_raw, 4),
        "net_ev": round(net_ev, 4),
        "tradable": tradable,
        "kelly_fraction": round(kelly_size, 3),
        "maker_pnl": round(maker_pnl, 6),
        "actual_temp": market_row.get("actual_temp", None),
        "won": int(maker_pnl > 0) if tradable else None,
    }


# =========================================================================
# Backtest — Run EV Pipeline with Given Prediction Function
# =========================================================================

def run_ev_backtest(predict_fn, label, market_data, sigma_estimates,
                    gates, feature_ds=None):
    """Run the full EV pipeline backtest using a prediction function.

    Args:
        predict_fn: callable(station, event_date, temps_f_dict) -> temp in F
        label: string label for logging
        market_data: DataFrame of market data
        sigma_estimates: dict from section_c_sigma_estimates.json
        gates: dict from gate results
        feature_ds: optional DataFrame for rolling prediction (passed as arg)

    Returns:
        list of bracket EV result dicts
    """
    print(f"\n{'=' * 72}")
    print(f"  EV BACKTEST: {label}")
    print(f"  {datetime.now().strftime('%Y-%m-%d %H:%M UTC')}")
    print(f"{'=' * 72}")

    gates_info = {}
    if gates:
        passed = sum(1 for g in gates.values() if g["gate_pass"])
        print(f"  Gate filter: ON ({passed}/{len(gates)} passed)")

    # Load ECMWF data for model temps
    ecmwf = load_ecmwf_all()
    hrrr = load_hrrr()

    # Add station column to market data from city name
    mkt = market_data.copy()
    mkt["station"] = mkt["city"].map(MARKET_CITY_TO_STATION)
    mkt = mkt.dropna(subset=["station"])
    mkt["event_date"] = mkt["event_date"].astype(str)
    mkt_dates = sorted(mkt["event_date"].unique())
    print(f"  Market data: {len(mkt)} rows, {len(mkt_dates)} unique dates")

    results = []
    total_events = 0
    total_brackets = 0
    total_tradable = 0

    for station in sorted(ALL_CITIES):
        # Gate check
        if gates:
            gi = gates.get(station)
            if gi is not None and not gi["gate_pass"]:
                print(f"  {station}: SKIPPED (gate-fail)")
                continue

        station_mkt = mkt[mkt["station"] == station].sort_values("event_date")
        if len(station_mkt) == 0:
            print(f"  {station}: NO MARKET DATA")
            continue

        city_events = station_mkt["event_date"].nunique()
        print(f"\n  {station}: {city_events} events, {len(station_mkt)} brackets")
        total_events += city_events

        for event_date, event_group in station_mkt.groupby("event_date"):
            edt = pd.to_datetime(event_date)

            # Get model temps for this date
            ecmwf_row = ecmwf[(ecmwf["station"] == station) & (ecmwf["date"] == edt)]
            if len(ecmwf_row) == 0:
                continue
            row = ecmwf_row.iloc[0]

            # Get HRRR for this date
            hrrr_row = hrrr[(hrrr["station"] == station) & (hrrr["date"] == edt)]
            hrrr_val = hrrr_row["hrrr_f"].values[0] if len(hrrr_row) > 0 else None

            temps_f = {
                "gfs": row["temp_gfs_seamless_f"],
                "icon": row["temp_icon_global_f"],
                "gem": row["temp_gem_global_f"],
                "ecmwf": row["ecmwf_f"] if pd.notna(row["ecmwf_f"]) else None,
                "hrrr": hrrr_val if (hrrr_val is not None and np.isfinite(hrrr_val)) else None,
            }

            # Get prediction
            if label == "ROLLING_RIDGE" and feature_ds is not None:
                ridge_temp = predict_rolling(feature_ds, station, edt,
                                              ROLLING_WINDOW,
                                              ["temp_gfs_seamless_f",
                                               "temp_icon_global_f",
                                               "temp_gem_global_f",
                                               "ecmwf_f", "hrrr_f"])
                if ridge_temp is None:
                    # Fallback to static
                    ridge_temp = predict_static(temps_f, station, load_static_coefs())
            else:
                ridge_temp = predict_fn(station, event_date, temps_f)

            if ridge_temp is None:
                continue

            # Get sigma
            month = edt.month
            sigma = get_sigma_for_month(station, month, sigma_estimates)
            if sigma is None:
                continue

            # Compute EV for each bracket
            for _, bracket_row in event_group.iterrows():
                result = compute_bracket_ev(bracket_row, ridge_temp, sigma, gates)
                if result is None:
                    continue
                total_brackets += 1
                if result["tradable"]:
                    total_tradable += 1
                results.append(result)

    print(f"\n{'─' * 72}")
    print(f"  Total events: {total_events}")
    print(f"  Total brackets evaluated: {total_brackets}")
    print(f"  Tradable: {total_tradable}")
    print(f"{'─' * 72}")

    return results


# =========================================================================
# Static Prediction Function
# =========================================================================

def static_predict_fn(station, event_date, temps_f):
    """Static baseline prediction function."""
    static_coefs = load_static_coefs()
    return predict_static(temps_f, station, static_coefs)


# =========================================================================
# Analysis
# =========================================================================

def analyze_results(results, label):
    """Compute aggregate PnL and metrics from EV results."""
    if not results:
        print(f"\n  {label}: NO RESULTS")
        return pd.DataFrame(), {}

    df = pd.DataFrame(results)
    tradable = df[df["tradable"]].copy()

    if len(tradable) == 0:
        print(f"\n  {label}: NO TRADABLE EVENTS")
        return df, {}

    # Maker PnL
    total_maker_pnl = tradable["maker_pnl"].sum()
    total_maker_trades = len(tradable)
    avg_maker_pnl = total_maker_pnl / total_maker_trades if total_maker_trades > 0 else 0
    win_rate = (tradable["maker_pnl"] > 0).mean() if len(tradable) > 0 else 0

    # Per-city
    city_pnl = tradable.groupby("city").agg(
        trades=("maker_pnl", "count"),
        total_pnl=("maker_pnl", "sum"),
        avg_pnl=("maker_pnl", "mean"),
        win_rate=("maker_pnl", lambda x: (x > 0).mean()),
    ).sort_values("total_pnl", ascending=False)

    # Permutation test (shuffle PnL sign)
    n_perm = 1000
    actual_sum = total_maker_pnl
    perm_sums = []
    pnls = tradable["maker_pnl"].values
    for _ in range(n_perm):
        np.random.shuffle(pnls)
        perm_sums.append(pnls.sum())
    perm_sums = np.array(perm_sums)
    p_value = (np.abs(perm_sums) >= np.abs(actual_sum)).mean()

    print(f"\n{'=' * 72}")
    print(f"  RESULTS: {label}")
    print(f"{'=' * 72}")
    print(f"  Total maker PnL: ${total_maker_pnl:+.2f}")
    print(f"  Total trades: {total_maker_trades}")
    print(f"  Avg PnL/trade: ${avg_maker_pnl:+.4f}")
    print(f"  Win rate: {win_rate:.1%}")
    print(f"  Permutation p-value: {p_value:.4f}")
    print(f"{'─' * 72}")
    print(f"\n  Per-city PnL:")
    for city, row in city_pnl.iterrows():
        print(f"    {city}: {int(row['trades']):4d} trades, "
              f"${row['total_pnl']:+7.2f} total, "
              f"${row['avg_pnl']:+7.4f}/trade, "
              f"{row['win_rate']:.1%} WR")

    summary = {
        "label": label,
        "total_maker_pnl": total_maker_pnl,
        "total_trades": total_maker_trades,
        "avg_pnl_per_trade": avg_maker_pnl,
        "win_rate": win_rate,
        "n_cities_profitable": int((city_pnl["total_pnl"] > 0).sum()),
        "n_cities": len(city_pnl),
        "permutation_p_value": p_value,
    }

    return df, summary


def run_permutation_test(rolling_results, static_results, n_perm=1000):
    """Run paired permutation test: rolling PnL vs static PnL."""
    if not rolling_results or not static_results:
        return None

    roll_df = pd.DataFrame(rolling_results)
    stat_df = pd.DataFrame(static_results)

    roll_trad = roll_df[roll_df["tradable"]].copy()
    stat_trad = stat_df[stat_df["tradable"]].copy()

    roll_pnl = roll_trad["maker_pnl"].sum()
    stat_pnl = stat_trad["maker_pnl"].sum()
    observed_diff = roll_pnl - stat_pnl

    # Pool all tradable PnLs and shuffle labels
    # Align by matching events present in both
    roll_events = set(roll_trad["event_ticker"].unique())
    stat_events = set(stat_trad["event_ticker"].unique())
    common_events = roll_events & stat_events

    if len(common_events) < 10:
        print(f"  Only {len(common_events)} events in common — "
              f"permutation test may be unreliable")

    # Per-event PnL comparison
    roll_by_event = roll_trad.groupby("event_ticker")["maker_pnl"].sum()
    stat_by_event = stat_trad.groupby("event_ticker")["maker_pnl"].sum()

    common = sorted(common_events)
    diff_vals = np.array([roll_by_event.get(e, 0) - stat_by_event.get(e, 0) for e in common])

    # Shuffle: randomly swap within each event
    perm_diffs = []
    for _ in range(n_perm):
        perm = diff_vals * (np.random.choice([-1, 1], size=len(diff_vals)))
        perm_diffs.append(perm.sum())
    perm_diffs = np.array(perm_diffs)
    p_value = (np.abs(perm_diffs) >= np.abs(observed_diff)).mean()

    return {
        "rolling_pnl": roll_pnl,
        "static_pnl": stat_pnl,
        "diff_pnl": observed_diff,
        "p_value": p_value,
        "n_common_events": len(common),
        "mean_event_diff": diff_vals.mean(),
    }


# =========================================================================
# Output
# =========================================================================

def save_results(rolling_df, static_df, rolling_summary, static_summary, perm_result):
    """Save all results to CSV and produce comparison report."""
    timestamp = datetime.now().strftime("%Y%m%d_%H%M")

    if rolling_df is not None and len(rolling_df) > 0:
        rolling_df.to_csv(OUT_DIR / f"rolling_ridge_ev_{timestamp}.csv", index=False)
        print(f"\n  Saved: rolling_ridge_ev_{timestamp}.csv")
        # Latest symlink
        rolling_df.to_csv(OUT_DIR / "rolling_ridge_ev_latest.csv", index=False)
        print(f"  Updated: rolling_ridge_ev_latest.csv")

    if static_df is not None and len(static_df) > 0:
        static_df.to_csv(OUT_DIR / f"static_ev_{timestamp}.csv", index=False)
        print(f"  Saved: static_ev_{timestamp}.csv")
        static_df.to_csv(OUT_DIR / "static_ev_latest.csv", index=False)
        print(f"  Updated: static_ev_latest.csv")

    # Write comparison report
    report_path = OUT_DIR / "comparison_report.md"
    with open(report_path, "w") as f:
        f.write(f"# Comparison Report: Rolling Ridge vs Static EV Pipeline\n\n")
        f.write(f"**Date**: {datetime.now().strftime('%Y-%m-%d %H:%M UTC')}\n\n")
        f.write(f"## Summary\n\n")
        f.write(f"| Metric | Static | Rolling Ridge (120d) | Delta |\n")
        f.write(f"|--------|--------|---------------------|-------|\n")

        s = static_summary or {}
        r = rolling_summary or {}
        f.write(f"| Total Maker PnL | ${s.get('total_maker_pnl', 0):+.2f} | ${r.get('total_maker_pnl', 0):+.2f} | ${r.get('total_maker_pnl', 0) - s.get('total_maker_pnl', 0):+.2f} |\n")
        f.write(f"| Total Trades | {s.get('total_trades', 0)} | {r.get('total_trades', 0)} | {r.get('total_trades', 0) - s.get('total_trades', 0):+d} |\n")
        f.write(f"| Avg PnL/Trade | ${s.get('avg_pnl_per_trade', 0):+.4f} | ${r.get('avg_pnl_per_trade', 0):+.4f} | ${r.get('avg_pnl_per_trade', 0) - s.get('avg_pnl_per_trade', 0):+.4f} |\n")
        f.write(f"| Win Rate | {s.get('win_rate', 0):.1%} | {r.get('win_rate', 0):.1%} | {r.get('win_rate', 0) - s.get('win_rate', 0):+.1%} |\n")
        f.write(f"| Cities Profitable | {s.get('n_cities_profitable', 0)}/{s.get('n_cities', 0)} | {r.get('n_cities_profitable', 0)}/{r.get('n_cities', 0)} |\n")
        f.write(f"| Permutation p-value | {s.get('permutation_p_value', 1):.4f} | {r.get('permutation_p_value', 1):.4f} | |\n")

        if perm_result:
            f.write(f"\n## Paired Event Comparison\n\n")
            f.write(f"| Metric | Value |\n")
            f.write(f"|--------|-------|\n")
            f.write(f"| Rolling PnL | ${perm_result['rolling_pnl']:+.2f} |\n")
            f.write(f"| Static PnL | ${perm_result['static_pnl']:+.2f} |\n")
            f.write(f"| Difference | ${perm_result['diff_pnl']:+.2f} |\n")
            f.write(f"| Paired Permutation p-value | {perm_result['p_value']:.4f} |\n")
            f.write(f"| Common events | {perm_result['n_common_events']} |\n")
            f.write(f"| Mean event diff | ${perm_result['mean_event_diff']:+.4f} |\n")

        # Per-city comparison
        if rolling_df is not None and static_df is not None:
            f.write(f"\n## Per-City Comparison\n\n")
            f.write(f"| City | Static Trades | Static PnL | Rolling Trades | Rolling PnL | Delta PnL |\n")
            f.write(f"|------|-------------|-----------|---------------|------------|--------|\n")
            roll_trad = rolling_df[rolling_df["tradable"]]
            stat_trad = static_df[static_df["tradable"]]
            for city in sorted(ALL_CITIES):
                r_city = roll_trad[roll_trad["city"] == city]
                s_city = stat_trad[stat_trad["city"] == city]
                r_trades = len(r_city)
                s_trades = len(s_city)
                r_pnl = r_city["maker_pnl"].sum() if r_trades > 0 else 0
                s_pnl = s_city["maker_pnl"].sum() if s_trades > 0 else 0
                delta = r_pnl - s_pnl
                marker = " ✓" if r_pnl > s_pnl else " ✗"
                f.write(f"| {city} | {s_trades} | ${s_pnl:+7.2f} | {r_trades} | ${r_pnl:+7.2f} | ${delta:+7.2f}{marker} |\n")

            # Summary row
            f.write(f"| **ALL** | {len(stat_trad)} | ${stat_trad['maker_pnl'].sum():+.2f} | {len(roll_trad)} | ${roll_trad['maker_pnl'].sum():+.2f} | ${roll_trad['maker_pnl'].sum() - stat_trad['maker_pnl'].sum():+.2f} |\n")

        f.write(f"\n## Falsification Check\n\n")
        if rolling_summary:
            r_pnl = rolling_summary.get("total_maker_pnl", 0)
            s_pnl = static_summary.get("total_maker_pnl", 0)
            diff = r_pnl - s_pnl
            f.write(f"| Criterion | Result | Outcome |\n")
            f.write(f"|-----------|--------|--------|\n")
            f.write(f"| **F1**: Rolling PnL improvement > $50 | Δ = ${diff:+.2f} | {'PASS' if diff > 50 else 'FAIL'} |\n")
            f.write(f"| **F2**: Rolling wins in ≥ 7/13 cities | {rolling_summary.get('n_cities_profitable', 0)}/{rolling_summary.get('n_cities', 0)} | |\n")

    print(f"\n  Report saved: {report_path}")


# =========================================================================
# Main
# =========================================================================

def main():
    print("=" * 72)
    print("  ROLLING RIDGE EV PIPELINE BACKTEST")
    print("  Comparison: 120-day Rolling 5-Model Ridge vs Static 4-Model + HRRR Blend")
    print("=" * 72)

    # Load data
    print("\n[1/5] Loading data...")
    market = pd.read_csv(MARKET_DATA)
    sigma_estimates = load_sigma_estimates()
    gates = load_gate_results()
    feature_ds, feat_cols = build_feature_ds()

    # Run static baseline EV backtest
    print("\n[2/5] Running static baseline EV backtest...")
    static_results = run_ev_backtest(
        static_predict_fn, "STATIC", market, sigma_estimates, gates)
    static_df, static_summary = analyze_results(static_results, "STATIC")

    # Run rolling Ridge EV backtest
    print("\n[3/5] Running rolling Ridge EV backtest...")
    def rolling_predict_wrapper(station, event_date, temps_f):
        """Wrapper that calls predict_rolling. Ignores temps_f (uses feature_ds)."""
        edt = pd.to_datetime(event_date)
        return predict_rolling(feature_ds, station, edt, ROLLING_WINDOW, feat_cols)

    rolling_results = run_ev_backtest(
        rolling_predict_wrapper, "ROLLING_RIDGE", market, sigma_estimates, gates,
        feature_ds=feature_ds)
    rolling_df, rolling_summary = analyze_results(rolling_results, "ROLLING_RIDGE")

    # Paired permutation test
    print("\n[4/5] Running paired permutation test...")
    perm_result = run_permutation_test(rolling_results, static_results)

    # Save and report
    print("\n[5/5] Saving results...")
    save_results(rolling_df, static_df, rolling_summary, static_summary, perm_result)

    # Summary verdict
    print("\n" + "=" * 72)
    print("  VERDICT")
    print("=" * 72)
    if rolling_summary and static_summary:
        r_pnl = rolling_summary["total_maker_pnl"]
        s_pnl = static_summary["total_maker_pnl"]
        diff = r_pnl - s_pnl
        print(f"  Static maker PnL:    ${s_pnl:>+8.2f}")
        print(f"  Rolling Ridge PnL:   ${r_pnl:>+8.2f}")
        print(f"  Delta:               ${diff:>+8.2f}")
        pct = (diff / abs(s_pnl) * 100) if s_pnl != 0 else 0
        print(f"  Relative change:     {pct:+.1f}%")

        if diff > 50:
            print(f"\n  ✓ HYPOTHESIS CONFIRMED: Rolling Ridge improves EV pipeline")
            print(f"    Improvement (${diff:+.2f}) exceeds $50 threshold")
        elif diff > 0:
            print(f"\n  △ HYPOTHESIS PARTIALLY CONFIRMED: Rolling Ridge improves")
            print(f"    but improvement (${diff:+.2f}) below $50 threshold")
        else:
            print(f"\n  ✗ HYPOTHESIS REJECTED: Rolling Ridge does NOT improve EV pipeline")

        if perm_result:
            print(f"\n  Paired permutation p-value: {perm_result['p_value']:.4f}")

    print(f"\n  All outputs: {OUT_DIR}")
    return rolling_results, static_results


if __name__ == "__main__":
    main()
