"""
HRRR-Enhanced Non-Core EV Pipeline — Standalone Test

Tests whether adding HRRR to the non-core ensemble (GFS+ICON) improves
the unified EV pipeline's non-core PnL for the 7 non-core KXHIGH cities.

Strategy:
- 5 cities that improved with HRRR: use 3-model rolling Ridge (GFS+ICON+HRRR)
- 2 cities that degraded: keep 2-model (GFS+ICON) as before
- Compare PnL against the original 2-model baseline

Usage:
  .venv/Scripts/python.exe scripts/research/hrrr_noncore_ev_test.py

Output:
  reports/research/hrrr_noncore_integration/
    ev_pnl_comparison.csv    — PnL comparison
    trades_hrrr.csv          — HRRR-enhanced trades
    trades_baseline.csv      — Baseline (2-model) trades
"""

import json
import sys
import warnings
from pathlib import Path

import numpy as np
import pandas as pd
import scipy.stats as sp_stats

warnings.filterwarnings("ignore")

ROOT = Path(__file__).resolve().parent.parent.parent
OUTPUT_DIR = ROOT / "reports" / "research" / "hrrr_noncore_integration"
OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

ENSEMBLE_DIR = ROOT / "data" / "external" / "ensemble_hourly"
ACIS_DIR = ROOT / "data" / "external"
MARKET_DATA = ROOT / "data" / "processed" / "kalshi_allcities_t24h_2026_with_ground_truth.csv"
SIGMA_PATH = ROOT / "strategies" / "weather_modeling" / "section_c_sigma_estimates.json"
HRRR_NONCORE = OUTPUT_DIR / "hrrr_data_raw.csv"

NON_CORE_CITIES = ["KAUS", "KDFW", "KLAS", "KMSP", "KMSY", "KOKC", "KSAT"]
NON_CORE_MAP = {"Austin": "KAUS", "Dallas": "KDFW", "Las Vegas": "KLAS",
                "Minneapolis": "KMSP", "New Orleans": "KMSY",
                "Oklahoma City": "KOKC", "San Antonio": "KSAT"}
NON_CORE_ICAO_TO_NAME = {v: k for k, v in NON_CORE_MAP.items()}

# Cities where HRRR improved MAE — use 3-model
HRRR_IMPROVED = {"KAUS": True, "KLAS": True, "KMSP": True, "KOKC": True, "KSAT": True}
# Cities where HRRR degraded — keep 2-model
HRRR_DEGRADED = {"KDFW": True, "KMSY": True}

MARKET_CITY_TO_ICAO = {
    "Austin": "KAUS", "Dallas": "KDFW", "Las Vegas": "KLAS",
    "Minneapolis": "KMSP", "New Orleans": "KMSY",
    "Oklahoma City": "KOKC", "San Antonio": "KSAT",
}

STATION_TO_MODEL = {"KMDW": "KORD"}
NON_CORE_ICAO_TO_NAME = {v: k for k, v in MARKET_CITY_TO_ICAO.items()}

MAKER_REBATE = 0.0025
TAKER_FEE = 0.0055
TRADE_THRESHOLD = 0.02  # Minimum |EV| to trade


# =============================================================================
# Data Loading
# =============================================================================

def load_hrrr_noncore():
    """Load collected HRRR data for non-core cities."""
    if not HRRR_NONCORE.exists():
        print(f"  WARNING: {HRRR_NONCORE} not found")
        return pd.DataFrame()
    hrrr = pd.read_csv(HRRR_NONCORE)
    hrrr["date"] = hrrr["date"].astype(str)
    print(f"  Non-core HRRR: {len(hrrr)} rows, {hrrr['station'].nunique()} cities")
    return hrrr


def load_hourly_ensemble():
    """Load hourly ensemble data for non-core cities."""
    hourly = {}
    for icao in NON_CORE_CITIES:
        path = ENSEMBLE_DIR / f"ensemble_{icao}_hourly.csv"
        if not path.exists():
            print(f"  WARNING: {path} not found")
            continue
        df = pd.read_csv(path)
        df["date"] = pd.to_datetime(df["date"])
        df = df.sort_values(["date", "hour"])
        hourly[icao] = df
    print(f"  Hourly ensemble: {len(hourly)} cities")
    return hourly


def compute_noncore_daily_features(hourly_data, hrrr_data):
    """Compute daily max from GFS+ICON and merge HRRR + ACIS."""
    daily = {}
    for icao, df_h in hourly_data.items():
        d = df_h.groupby("date").agg(
            gfs_daily_max=("temp_gfs_seamless_f", "max"),
            icon_daily_max=("temp_icon_global_f", "max"),
        ).reset_index()
        d["station"] = icao
        d["date"] = d["date"].astype(str)

        # Merge HRRR
        city_hrrr = hrrr_data[hrrr_data["station"] == icao][["date", "temp_f"]].copy()
        city_hrrr.columns = ["date", "hrrr_daily_max"]
        d = d.merge(city_hrrr, on="date", how="left")

        # Load ACIS ground truth
        acis_path = ACIS_DIR / f"acis_{icao}_daily.csv"
        if acis_path.exists():
            acis = pd.read_csv(acis_path)
            acis["date"] = acis["date"].astype(str)
            acis = acis[["date", "maxt"]].rename(columns={"maxt": "actual_f"})
            d = d.merge(acis, on="date", how="left")
        else:
            print(f"  WARNING: ACIS not found for {icao}")

        daily[icao] = d
    return daily


def load_market_data():
    """Load T-24h market data."""
    df = pd.read_csv(MARKET_DATA)
    df["event_date"] = pd.to_datetime(df["event_date"])
    df = df[df["event_date"] >= "2026-01-01"].copy()
    df = df[df["strike_type"].isin(["between", "greater", "less"])].copy()
    df = df.dropna(subset=["t24h_yes_bid", "t24h_yes_ask"])

    df["icao"] = df["city"].map(MARKET_CITY_TO_ICAO)
    df = df.dropna(subset=["icao"])

    print(f"  Market data: {len(df)} rows, {df['icao'].nunique()} cities")
    return df


def load_sigma():
    """Load existing monthly sigma estimates."""
    if not SIGMA_PATH.exists():
        return {}
    with open(SIGMA_PATH) as f:
        return json.load(f)


def get_sigma(sigma_data, city, month, default=2.0):
    """Get sigma for a city and month."""
    city_key = city
    city_sigma = sigma_data.get(city_key)
    if city_sigma is None:
        return default
    monthly = city_sigma.get("monthly_sigma", {})
    month_str = str(month)
    if month_str in monthly:
        return monthly[month_str]["sigma_f"]
    return city_sigma.get("sigma_all_f", default)


# =============================================================================
# Rolling Ridge — Baseline (2-model) and HRRR-enhanced (3-model)
# =============================================================================

def rolling_ridge_baseline(daily_data, cities, window=120):
    """Rolling Ridge using GFS+ICON only (baseline)."""
    from sklearn.linear_model import Ridge

    model_features = ["gfs_daily_max", "icon_daily_max"]
    results = []

    for icao in cities:
        df = daily_data.get(icao)
        if df is None:
            continue
        df = df.sort_values("date").reset_index(drop=True)

        feat_avail = df[model_features].notna().all(axis=1)
        target_avail = df["actual_f"].notna()
        valid = feat_avail & target_avail

        if valid.sum() < window + 10:
            continue

        city_valid = df[valid].copy()
        X = city_valid[model_features].values
        y = city_valid["actual_f"].values
        n = len(city_valid)

        ridge = Ridge(alpha=1.0)
        for i in range(window, n):
            X_train = X[i-window:i]
            y_train = y[i-window:i]
            ridge.fit(X_train, y_train)
            pred = float(ridge.predict(X[i:i+1])[0])
            results.append({
                "station": icao,
                "date": str(city_valid.iloc[i]["date"]),
                "pred_f": pred,
                "actual_f": y[i],
                "residual_f": pred - y[i],
            })

    return pd.DataFrame(results) if results else pd.DataFrame()


def rolling_ridge_hrrr(daily_data, cities, window=120):
    """Rolling Ridge using GFS+ICON+HRRR (HRRR-enhanced)."""
    from sklearn.linear_model import Ridge

    model_features = ["gfs_daily_max", "icon_daily_max", "hrrr_daily_max"]
    results = []

    for icao in cities:
        if icao in HRRR_DEGRADED:
            continue  # These cities use baseline (2-model)
        df = daily_data.get(icao)
        if df is None:
            continue
        df = df.sort_values("date").reset_index(drop=True)

        feat_avail = df[model_features].notna().all(axis=1)
        target_avail = df["actual_f"].notna()
        valid = feat_avail & target_avail

        if valid.sum() < window + 10:
            continue

        city_valid = df[valid].copy()
        X = city_valid[model_features].values
        y = city_valid["actual_f"].values
        n = len(city_valid)

        ridge = Ridge(alpha=1.0)
        for i in range(window, n):
            X_train = X[i-window:i]
            y_train = y[i-window:i]
            ridge.fit(X_train, y_train)
            pred = float(ridge.predict(X[i:i+1])[0])
            results.append({
                "station": icao,
                "date": str(city_valid.iloc[i]["date"]),
                "pred_f": pred,
                "actual_f": y[i],
                "residual_f": pred - y[i],
            })

    return pd.DataFrame(results) if results else pd.DataFrame()


# =============================================================================
# EV Pipeline
# =============================================================================

def get_bracket_center(row):
    """Get the representative temperature for a bracket."""
    st = str(row.get("strike_type", "")).strip()
    if st == "between":
        return (row["floor_strike"] + row["cap_strike"]) / 2.0
    elif st == "greater":
        return row["floor_strike"] + 5.0
    elif st == "less":
        return row["cap_strike"] - 5.0
    return np.nan


def gaussian_prob(mu, sigma, floor, cap):
    """P(actual temp in [floor, cap]) ~ N(mu, sigma)."""
    if sigma <= 0:
        return 0.5
    if floor is not None and cap is not None:
        return (sp_stats.norm.cdf(cap, mu, sigma) -
                sp_stats.norm.cdf(floor, mu, sigma))
    elif floor is not None:
        return 1.0 - sp_stats.norm.cdf(floor, mu, sigma)
    elif cap is not None:
        return sp_stats.norm.cdf(cap, mu, sigma)
    return 0.5


def estimate_mu_k(event_brackets):
    """Estimate market-implied temperature using probability-weighted mean."""
    brackets = event_brackets.copy()
    brackets["bracket_temp"] = brackets.apply(get_bracket_center, axis=1)
    brackets["prob"] = (brackets["t24h_yes_bid"] + brackets["t24h_yes_ask"]) / 2.0
    total_prob = brackets["prob"].sum()
    if total_prob > 0 and len(brackets) >= 3:
        return (brackets["bracket_temp"] * brackets["prob"]).sum() / total_prob
    return np.nan


def run_ev_pipeline(ridge_preds, market_df, sigma_data):
    """Run the EV pipeline for non-core cities."""
    trades = []

    for icao in NON_CORE_CITIES:
        city_name = NON_CORE_ICAO_TO_NAME.get(icao, icao)
        city_preds = ridge_preds[ridge_preds["station"] == icao].copy()
        if city_preds.empty:
            continue

        city_preds["date"] = city_preds["date"].astype(str)
        city_market = market_df[market_df["icao"] == icao].copy()
        city_market["edate"] = city_market["event_date"].dt.strftime("%Y-%m-%d")

        for edate in city_preds["date"].unique():
            pred_row = city_preds[city_preds["date"] == edate]
            if pred_row.empty:
                continue
            pred_f = pred_row["pred_f"].iloc[0]
            residual = pred_row["residual_f"].iloc[0]

            # Get market brackets for this event
            event_b = city_market[city_market["edate"] == edate].copy()
            if len(event_b) < 3:
                continue

            # Get sigma
            ev_date = pd.to_datetime(edate)
            month = ev_date.month
            sigma = get_sigma(sigma_data, icao, month)

            # Compute market mu_k
            mu_k = estimate_mu_k(event_b)
            if np.isnan(mu_k):
                continue

            # Compute EV for each bracket
            best_trade = None

            for _, br in event_b.iterrows():
                st = str(br.get("strike_type", "")).strip()
                floor = br.get("floor_strike")
                cap = br.get("cap_strike")

                if pd.isna(floor) and st == "between":
                    continue
                if pd.isna(cap) and st == "less":
                    cap = cap  # cap may be NaN for 'greater' types
                if pd.isna(floor) and st == "greater":
                    floor = floor  # may be NaN for 'less' types

                if st == "between" and (pd.isna(floor) or pd.isna(cap)):
                    continue

                floor_val = None if pd.isna(floor) else float(floor)
                cap_val = None if pd.isna(cap) else float(cap)

                p_hit = gaussian_prob(pred_f, sigma, floor_val, cap_val)
                if p_hit is None:
                    continue

                mid = (br["t24h_yes_bid"] + br["t24h_yes_ask"]) / 2.0
                ev = p_hit - mid  # Positive EV = buy YES; negative EV = sell YES

                if abs(ev) < TRADE_THRESHOLD:
                    continue

                # Maker execution
                if ev > 0:
                    entry = br["t24h_yes_bid"] + 0.01  # inside spread
                    maker_pnl = p_hit * (1.0 - entry + MAKER_REBATE) + \
                                (1 - p_hit) * (-entry + MAKER_REBATE)
                    side = "BUY_YES"
                else:
                    entry = br["t24h_yes_ask"] - 0.01  # inside spread
                    # Sell YES = buy NO: collect premium
                    maker_pnl = (1 - p_hit) * (entry + MAKER_REBATE) + \
                                p_hit * (entry - 1.0 + MAKER_REBATE)
                    side = "SELL_YES"

                trade = {
                    "station": icao,
                    "city": city_name,
                    "date": edate,
                    "bracket_ticker": br.get("bracket_ticker", ""),
                    "strike_type": st,
                    "side": side,
                    "pred_f": round(pred_f, 2),
                    "actual_f": pred_row["actual_f"].iloc(0) if hasattr(pred_row["actual_f"], 'iloc') else pred_row["actual_f"].values[0],
                    "mu_k": round(mu_k, 2),
                    "mid": round(mid, 4),
                    "entry": round(entry, 4),
                    "p_hit": round(p_hit, 4),
                    "ev": round(ev, 4),
                    "sigma": round(sigma, 2),
                    "maker_pnl": round(maker_pnl, 4),
                }

                if best_trade is None or abs(trade["ev"]) > abs(best_trade["ev"]):
                    best_trade = trade

            if best_trade is not None:
                trades.append(best_trade)

    return pd.DataFrame(trades)


def main():
    print("=" * 60)
    print("HRRR-Enhanced Non-Core EV Pipeline — Standalone Test")
    print("=" * 60)

    print("\n[1/4] Loading data...")
    hrrr_data = load_hrrr_noncore()
    hourly = load_hourly_ensemble()
    market_df = load_market_data()
    sigma_data = load_sigma()

    print("\n[2/4] Computing daily features and rolling Ridge...")
    daily_data = compute_noncore_daily_features(hourly, hrrr_data)

    # Baseline: 2-model rolling Ridge
    print("\n  Baseline (2-model GFS+ICON)...")
    baseline_preds = rolling_ridge_baseline(daily_data, NON_CORE_CITIES)
    print(f"  Baseline predictions: {len(baseline_preds)}")

    # HRRR-enhanced: 3-model for improved cities, 2-model for degraded
    print("\n  HRRR-enhanced (3-model for improved cities)...")
    # For HRRR-degraded cities, use baseline
    hrrr_preds_list = []

    # 3-model for improved cities
    hrrr_ridge = rolling_ridge_hrrr(daily_data, NON_CORE_CITIES)
    hrrr_preds_list.append(hrrr_ridge)

    # 2-model for degraded cities (re-run baseline for just those)
    from sklearn.linear_model import Ridge
    degraded_cities = list(HRRR_DEGRADED.keys())
    if degraded_cities:
        deg_ridge = rolling_ridge_baseline(daily_data, degraded_cities)
        hrrr_preds_list.append(deg_ridge)

    hrrr_preds = pd.concat(hrrr_preds_list, ignore_index=True) if hrrr_preds_list else pd.DataFrame()
    print(f"  HRRR-enhanced predictions: {len(hrrr_preds)}")

    if hrrr_preds.empty or baseline_preds.empty:
        print("ERROR: No predictions generated")
        return

    print("\n[3/4] Running EV pipeline...")

    # Count per-city predictions
    print("\n  Per-city prediction counts:")
    for icao in NON_CORE_CITIES:
        baseline_n = len(baseline_preds[baseline_preds["station"] == icao])
        hrrr_n = len(hrrr_preds[hrrr_preds["station"] == icao])
        mode = "3-model" if icao in HRRR_IMPROVED else "2-model"
        print(f"    {icao}: baseline={baseline_n}, HRRR={hrrr_n} ({mode})")

    # Run EV pipeline for both
    baseline_trades = run_ev_pipeline(baseline_preds, market_df, sigma_data)
    hrrr_trades = run_ev_pipeline(hrrr_preds, market_df, sigma_data)

    print(f"\n  Baseline trades: {len(baseline_trades)}")
    print(f"  HRRR-enhanced trades: {len(hrrr_trades)}")

    if len(baseline_trades) == 0 and len(hrrr_trades) == 0:
        print("ERROR: No trades generated")
        return

    # Save trades
    if len(baseline_trades) > 0:
        baseline_trades.to_csv(OUTPUT_DIR / "ev_trades_baseline.csv", index=False)
    if len(hrrr_trades) > 0:
        hrrr_trades.to_csv(OUTPUT_DIR / "ev_trades_hrrr.csv", index=False)

    print("\n[4/4] Results comparison...")

    # Aggregate by city
    print(f"\n{'City':<8} {'Baseline':>12} {'HRRR':>12} {'Delta':>12} {'Mode':<10}")
    print("-" * 56)

    total_baseline = 0.0
    total_hrrr = 0.0

    for icao in NON_CORE_CITIES:
        b_trades = baseline_trades[baseline_trades["station"] == icao] if len(baseline_trades) > 0 else pd.DataFrame()
        h_trades = hrrr_trades[hrrr_trades["station"] == icao] if len(hrrr_trades) > 0 else pd.DataFrame()

        b_pnl = b_trades["maker_pnl"].sum() if len(b_trades) > 0 else 0.0
        h_pnl = h_trades["maker_pnl"].sum() if len(h_trades) > 0 else 0.0
        delta = h_pnl - b_pnl
        mode = "3-model" if icao in HRRR_IMPROVED else "2-model"

        b_n = len(b_trades)
        h_n = len(h_trades)
        b_wr = (b_trades["maker_pnl"] > 0).mean() * 100 if b_n > 0 else 0
        h_wr = (h_trades["maker_pnl"] > 0).mean() * 100 if h_n > 0 else 0

        imp = "✓" if delta > 0 else "✗"
        print(f"  {icao:<6} ${b_pnl:<+8.2f} ${h_pnl:<+8.2f} ${delta:<+8.2f} {mode:<10} {imp}")
        print(f"          trades={b_n}, WR={b_wr:.0f}%      trades={h_n}, WR={h_wr:.0f}%")

        total_baseline += b_pnl
        total_hrrr += h_pnl

    print("-" * 56)
    total_delta = total_hrrr - total_baseline
    imp_mark = "✓" if total_delta > 0 else "✗"
    print(f"  TOTAL    ${total_baseline:<+8.2f} ${total_hrrr:<+8.2f} ${total_delta:<+8.2f}          {imp_mark}")

    # Compute win rate metrics
    if len(baseline_trades) > 0:
        b_wr = (baseline_trades["maker_pnl"] > 0).mean() * 100
        print(f"\n  Baseline overall: ${total_baseline:.2f}, {len(baseline_trades)} trades, WR={b_wr:.1f}%")
        print(f"  Side distribution: {baseline_trades['side'].value_counts().to_dict()}")
    if len(hrrr_trades) > 0:
        h_wr = (hrrr_trades["maker_pnl"] > 0).mean() * 100
        print(f"  HRRR overall:     ${total_hrrr:.2f}, {len(hrrr_trades)} trades, WR={h_wr:.1f}%")
        print(f"  Side distribution: {hrrr_trades['side'].value_counts().to_dict()}")

    return {
        "baseline_pnl": total_baseline,
        "hrrr_pnl": total_hrrr,
        "delta": total_hrrr - total_baseline,
        "baseline_trades": len(baseline_trades),
        "hrrr_trades": len(hrrr_trades),
    }


if __name__ == "__main__":
    result = main()
    if result:
        print(f"\n{'='*60}")
        print(f"FINAL RESULT: ${result['baseline_pnl']:.2f} → ${result['hrrr_pnl']:.2f} (Δ: ${result['delta']:+.2f})")
        print(f"Trades: {result['baseline_trades']} → {result['hrrr_trades']}")
        print(f"{'='*60}")
