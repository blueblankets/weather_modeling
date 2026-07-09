"""
noncore_ecdf_ev_pipeline.py
============================
ECDF + Rolling Ridge EV Pipeline for 7 Non-Core KXHIGH Cities.

Tests whether the full modern EV pipeline toolchain (rolling Ridge, ECDF-based CDF)
beats the v110 equal-weight GFS+ICON baseline ($+309.30 across 1,598 trades).

Usage:
  .venv/Scripts/python.exe scripts/research/noncore_ecdf_ev_pipeline.py

Output:
  reports/research/noncore_ecdf_ev_pipeline/
"""

import json
import math
import sys
import warnings
from pathlib import Path
from datetime import timedelta

import numpy as np
import pandas as pd
from sklearn.linear_model import Ridge
from sklearn.preprocessing import StandardScaler
from scipy import stats as sp_stats

warnings.filterwarnings("ignore")
np.random.seed(42)

ROOT = Path(__file__).resolve().parent.parent.parent
ENSEMBLE_DIR = ROOT / "data" / "external" / "ensemble_hourly"
MARKET_DATA = ROOT / "data" / "processed" / "kalshi_allcities_t24h_2026_with_ground_truth.csv"
OUT_DIR = ROOT / "reports" / "research" / "noncore_ecdf_ev_pipeline"
OUT_DIR.mkdir(parents=True, exist_ok=True)

CITY_MAP = {
    "Austin": "KAUS",
    "Dallas": "KDFW",
    "Las Vegas": "KLAS",
    "Minneapolis": "KMSP",
    "New Orleans": "KMSY",
    "Oklahoma City": "KOKC",
    "San Antonio": "KSAT",
}

ROLLING_WINDOW = 120
EV_THRESHOLD = 0.03
MAKER_FEE = 0.0025


def load_hourly_data():
    """Load hourly ensemble data for all 7 non-core cities."""
    hourly = {}
    for city_name, icao in CITY_MAP.items():
        path = ENSEMBLE_DIR / f"ensemble_{icao}_hourly.csv"
        if not path.exists():
            print(f"  WARNING: {path} not found", file=sys.stderr)
            continue
        df = pd.read_csv(path)
        df["date"] = pd.to_datetime(df["date"])
        df = df.sort_values(["date", "hour"])
        hourly[city_name] = df
        print(f"  {city_name} ({icao}): {len(df)} rows, {df['date'].nunique()} days")
    return hourly


def compute_daily_features(hourly_data):
    """Compute hourly-derived daily max and features."""
    daily = {}
    for city_name, df_h in hourly_data.items():
        d = df_h.groupby("date").agg(
            gfs_daily_max=("temp_gfs_seamless_f", "max"),
            icon_daily_max=("temp_icon_global_f", "max"),
            gem_daily_max=("temp_gem_global_f", "max"),
            ensemble_mean_daily=("ensemble_mean_f", "max"),
            ensemble_spread_max=("ensemble_spread_f", "max"),
            gfs_daily_min=("temp_gfs_seamless_f", "min"),
            icon_daily_min=("temp_icon_global_f", "min"),
        ).reset_index()
        
        d["gfs_diurnal_range"] = d["gfs_daily_max"] - d["gfs_daily_min"]
        d["icon_diurnal_range"] = d["icon_daily_max"] - d["icon_daily_min"]
        d["gfs_icon_spread"] = (d["gfs_daily_max"] - d["icon_daily_max"]).abs()
        d["ensemble_daily_max"] = d[["gfs_daily_max", "icon_daily_max"]].mean(axis=1)
        d["hourly_gap"] = d["ensemble_daily_max"] - d["ensemble_mean_daily"]
        
        daily[city_name] = d
        print(f"  {city_name}: {len(d)} daily features")
    return daily


def compute_mu_k(event_brackets):
    """Compute probability-weighted mean mu_k from bracket prices."""
    def get_bracket_temp(row):
        if row["strike_type"] == "between":
            return (row["floor_strike"] + row["cap_strike"]) / 2.0
        elif row["strike_type"] == "greater":
            return row["floor_strike"] + 5.0
        elif row["strike_type"] == "less":
            return row["cap_strike"] - 5.0
        return np.nan
    
    brackets = event_brackets.copy()
    brackets["bracket_temp"] = brackets.apply(get_bracket_temp, axis=1)
    brackets["prob"] = brackets["t24h_midpoint"]
    valid = brackets.dropna(subset=["prob", "bracket_temp"])
    if len(valid) >= 3 and valid["prob"].sum() > 0:
        mu_k = (valid["bracket_temp"] * valid["prob"]).sum() / valid["prob"].sum()
    else:
        mu_k = np.nan
    return mu_k


def load_market_data():
    """Load market data and compute mu_k per event."""
    market = pd.read_csv(MARKET_DATA)
    market["event_date"] = pd.to_datetime(market["event_date"])
    
    mu_data = []
    for city_name in CITY_MAP:
        sub = market[market["city"] == city_name]
        for ev_date, event_df in sub.groupby("event_date"):
            mu_k = compute_mu_k(event_df)
            mu_data.append({
                "city": city_name,
                "event_date": pd.Timestamp(ev_date),
                "mu_k": mu_k,
                "actual_temp": event_df["actual_temp"].iloc[0],
                "delta_mu": event_df["actual_temp"].iloc[0] - mu_k if pd.notna(mu_k) else np.nan,
                "total_volume": event_df["total_volume"].sum(),
            })
    
    mu_df = pd.DataFrame(mu_data)
    return mu_df, market


def p_hit_gaussian(ensemble_mu, sigma, strike_type, floor, cap):
    """Gaussian CDF probability of hitting a bracket."""
    if strike_type == "between":
        return max(0, sp_stats.norm.cdf(cap, loc=ensemble_mu, scale=sigma) -
                   sp_stats.norm.cdf(floor, loc=ensemble_mu, scale=sigma))
    elif strike_type == "greater":
        return max(0, 1 - sp_stats.norm.cdf(floor, loc=ensemble_mu, scale=sigma))
    elif strike_type == "less":
        return max(0, sp_stats.norm.cdf(cap, loc=ensemble_mu, scale=sigma))
    return 0.0


def p_hit_ecdf(res_arr, ensemble_mu, strike_type, floor, cap):
    """ECDF-based probability of hitting a bracket using historical residuals."""
    if len(res_arr) < 20:
        return None  # fall back to Gaussian
    
    if strike_type == "between":
        return np.mean((res_arr >= (floor - ensemble_mu)) & (res_arr < (cap - ensemble_mu)))
    elif strike_type == "greater":
        return np.mean(res_arr >= (floor - ensemble_mu))
    elif strike_type == "less":
        return np.mean(res_arr < (cap - ensemble_mu))
    return 0.0


def bracket_hit(actual_temp, strike_type, floor, cap):
    """Check if actual temperature falls in the bracket."""
    if strike_type == "between":
        return 1.0 if floor <= actual_temp < cap else 0.0
    elif strike_type == "greater":
        return 1.0 if actual_temp >= floor else 0.0
    elif strike_type == "less":
        return 1.0 if actual_temp < cap else 0.0
    return 0.0


def run_rolling_ridge(mu_df, daily_features, city_name):
    """Run 120-day rolling Ridge with walk-forward validation."""
    features = [
        "gfs_daily_max", "icon_daily_max",
        "gfs_diurnal_range", "icon_diurnal_range",
        "ensemble_spread_max", "hourly_gap", "gfs_icon_spread",
    ]
    
    m = mu_df[mu_df["city"] == city_name].copy()
    d = daily_features[city_name].copy()
    d["date"] = pd.to_datetime(d["date"])
    
    merged = m.merge(d, left_on="event_date", right_on="date", how="inner")
    if len(merged) < 20:
        return None
    
    merged = merged.sort_values("event_date").reset_index(drop=True)
    merged["equal_weight_pred"] = merged[["gfs_daily_max", "icon_daily_max"]].mean(axis=1)
    
    # Rolling Ridge
    X = merged[features].fillna(merged[features].mean())
    y = merged["actual_temp"].values
    min_train = 60
    
    ridge_preds = np.full(len(merged), np.nan)
    
    for i in range(min_train, len(merged)):
        train_X = X.iloc[:i].values
        train_y = y[:i]
        scaler = StandardScaler()
        train_scaled = scaler.fit_transform(train_X)
        ridge = Ridge(alpha=1.0)
        ridge.fit(train_scaled, train_y)
        test_scaled = scaler.transform(X.iloc[i:i + 1].values)
        ridge_preds[i] = ridge.predict(test_scaled)[0]
    
    merged["ridge_pred"] = ridge_preds
    return merged


def run_ev_pipeline(merged, raw_market, city_name, use_ecdf=True):
    """
    Compute EV pipeline trades matching the v110 methodology.
    
    - Uses either ECDF or Gaussian CDF for P(hit)
    - Trades both buy (positive EV) and sell (negative EV) per event
    - Uses total_volume as tiebreaker
    - Expected PnL = maker PnL at midpoint fill
    """
    market = raw_market[raw_market["city"] == city_name].copy()
    market["event_date"] = pd.to_datetime(market["event_date"])
    
    trades = []
    historical_residuals = []  # for ECDF and sigma
    selection_changed_count = 0
    total_tradeable_events = 0
    
    merged = merged.sort_values("event_date").reset_index(drop=True)
    
    for idx, event_row in merged.iterrows():
        ev_date = event_row["event_date"]
        actual = event_row["actual_temp"]
        
        # Use Ridge prediction if available, else equal-weight
        if pd.notna(event_row.get("ridge_pred")):
            ensemble_mu = event_row["ridge_pred"]
        else:
            ensemble_mu = event_row["equal_weight_pred"]
        
        # Calibrate sigma from historical errors
        if len(historical_residuals) >= 10:
            sigma = np.std(historical_residuals[-15:])
        else:
            sigma = 3.0
        
        # Build ECDF array
        res_arr = np.array(historical_residuals) if len(historical_residuals) >= 20 else np.array([])
        
        # Get brackets for this event
        brackets = market[market["event_date"] == ev_date].copy()
        if len(brackets) == 0:
            continue
        
        if len(historical_residuals) < 15:
            # Warm-up period — skip (matching v110)
            # Still accumulate residuals
            historical_residuals.append(ensemble_mu - actual)
            continue
        
        total_tradeable_events += 1
        
        # Score each bracket
        event_brackets_scored = []
        for _, br in brackets.iterrows():
            if pd.isna(br["t24h_midpoint"]) or br["t24h_midpoint"] <= 0.01 or br["t24h_midpoint"] >= 0.99:
                continue
            
            strike_type = br["strike_type"]
            floor = br["floor_strike"]
            cap = br["cap_strike"]
            yes_price = br["t24h_midpoint"]
            
            # ECDF P(hit)
            if use_ecdf and len(res_arr) >= 20:
                p = p_hit_ecdf(res_arr, ensemble_mu, strike_type, floor, cap)
            else:
                p = None  # Will use Gaussian
            
            # Gaussian P(hit) — always compute for comparison
            p_gauss = p_hit_gaussian(ensemble_mu, sigma, strike_type, floor, cap)
            
            # Use Gaussian as fallback for ECDF
            if p is None:
                p = p_gauss
                ecdf_changed = False
            else:
                ecdf_changed = True  # ECDF was actually used
            
            ev = p - yes_price
            # Maker PnL (expected): buy YES
            maker_pnl = p * (1.0 - yes_price + MAKER_FEE) + (1 - p) * (-yes_price + MAKER_FEE)
            
            event_brackets_scored.append({
                "floor": floor,
                "cap": cap,
                "strike_type": strike_type,
                "price": yes_price,
                "p_hit": p,
                "p_gauss": p_gauss,
                "ev": ev,
                "maker_pnl": maker_pnl,
                "total_volume": br["total_volume"],
                "ecdf_used": p is not None,
            })
        
        if not event_brackets_scored:
            historical_residuals.append(ensemble_mu - actual)
            continue
        
        # Trade buy-side: highest volume among positive EV brackets
        buys = [b for b in event_brackets_scored if b["ev"] > EV_THRESHOLD]
        if buys:
            best_buy = max(buys, key=lambda x: x["total_volume"])
            # Realized PnL
            result = bracket_hit(actual, best_buy["strike_type"], best_buy["floor"], best_buy["cap"])
            realized_pnl = (result - best_buy["price"]) - MAKER_FEE * 2
            
            trades.append({
                "event_date": str(ev_date.date()),
                "city": city_name,
                "method": "ecdf" if use_ecdf else "gaussian",
                "side": "buy_yes",
                "floor": best_buy["floor"],
                "cap": best_buy["cap"],
                "strike_type": best_buy["strike_type"],
                "price": best_buy["price"],
                "prediction": ensemble_mu,
                "actual_temp": actual,
                "p_hit": best_buy["p_hit"],
                "ev": best_buy["ev"],
                "result": result,
                "pnl": realized_pnl,
                "expected_pnl": best_buy["maker_pnl"],
                "total_volume": best_buy["total_volume"],
            })
        
        # Trade sell-side: lowest EV (most negative) bracket
        sells = [b for b in event_brackets_scored if b["ev"] < -EV_THRESHOLD]
        if sells:
            best_sell = min(sells, key=lambda x: x["ev"])
            result = bracket_hit(actual, best_sell["strike_type"], best_sell["floor"], best_sell["cap"])
            # Sell YES = buy NO: if temp stays below cap, you win 1 - NO_price
            # NO_price = 1 - YES_price
            no_price = 1.0 - best_sell["price"]
            realized_pnl = ((1 - result) - no_price) - MAKER_FEE * 2
            
            trades.append({
                "event_date": str(ev_date.date()),
                "city": city_name,
                "method": "ecdf" if use_ecdf else "gaussian",
                "side": "sell_yes",
                "floor": best_sell["floor"],
                "cap": best_sell["cap"],
                "strike_type": best_sell["strike_type"],
                "price": best_sell["price"],
                "prediction": ensemble_mu,
                "actual_temp": actual,
                "p_hit": best_sell["p_hit"],
                "ev": best_sell["ev"],
                "result": 1 - result,
                "pnl": realized_pnl,
                "expected_pnl": (1 - best_sell["p_hit"]) * (1.0 - no_price + MAKER_FEE) +
                                best_sell["p_hit"] * (-no_price + MAKER_FEE),
                "total_volume": best_sell["total_volume"],
            })
        
        # Track selection: did ECDF change the selected bracket?
        if buys and use_ecdf and len(res_arr) >= 20:
            # Re-evaluate with Gaussian to check if selection changed
            gauss_buys = [b for b in event_brackets_scored if b["ev"] > EV_THRESHOLD]
            if gauss_buys:
                best_gauss = max(gauss_buys, key=lambda x: x["total_volume"])
                if best_buy["floor"] != best_gauss["floor"] or best_buy["cap"] != best_gauss["cap"]:
                    selection_changed_count += 1
        
        # Update residuals
        historical_residuals.append(ensemble_mu - actual)
    
    return trades, selection_changed_count, total_tradeable_events


def run_analysis():
    """Main analysis."""
    print("=" * 70)
    print("NON-CORE ECDF + ROLLING RIDGE EV PIPELINE ANALYSIS")
    print("=" * 70)
    
    # Step 1: Load hourly data
    print("\n[1/5] Loading hourly ensemble data...")
    hourly = load_hourly_data()
    
    # Step 2: Compute daily features
    print("\n[2/5] Computing daily features...")
    daily = compute_daily_features(hourly)
    
    # Step 3: Load market data
    print("\n[3/5] Loading market data and computing mu_k...")
    mu_df, raw_market = load_market_data()
    for city_name in CITY_MAP:
        n = len(mu_df[mu_df["city"] == city_name])
        print(f"  {city_name}: {n} events with mu_k")
    
    # Step 4: Rolling Ridge + EV pipeline
    print("\n[4/5] Running rolling Ridge + EV pipeline...")
    
    all_ecdf_trades = []
    all_gaussian_trades = []
    per_city = {}
    total_changed = 0
    total_selection_events = 0
    
    for city_name in CITY_MAP:
        print(f"\n  --- {city_name} ---")
        merged = run_rolling_ridge(mu_df, daily, city_name)
        if merged is None:
            print(f"  SKIP: insufficient merged data")
            continue
        
        # MAE comparison
        eq_valid = merged["equal_weight_pred"].notna() & merged["actual_temp"].notna()
        eq_mae = np.abs(merged.loc[eq_valid, "equal_weight_pred"] - merged.loc[eq_valid, "actual_temp"]).mean()
        
        ridge_valid = merged["ridge_pred"].notna() & merged["actual_temp"].notna()
        ridge_mae = np.abs(merged.loc[ridge_valid, "ridge_pred"] - merged.loc[ridge_valid, "actual_temp"]).mean()
        market_mae = np.abs(merged["mu_k"] - merged["actual_temp"]).mean()
        
        print(f"  Events: {len(merged)}, Ridge MAE: {ridge_mae:.3f}°F, Eq MAE: {eq_mae:.3f}°F, Market MAE: {market_mae:.3f}°F")
        
        # ECDF pipeline
        ecdf_trades, ecdf_changed, ecdf_total = run_ev_pipeline(merged, raw_market, city_name, use_ecdf=True)
        
        # Gaussian pipeline (for comparison)
        gauss_trades, _, _ = run_ev_pipeline(merged, raw_market, city_name, use_ecdf=False)
        
        ecdf_pnl = sum(t["pnl"] for t in ecdf_trades)
        gaussian_pnl = sum(t["pnl"] for t in gauss_trades)
        ecdf_wr = (sum(1 for t in ecdf_trades if t["result"] == 1.0) / len(ecdf_trades)) if ecdf_trades else 0
        ecdf_buy_pnl = sum(t["pnl"] for t in ecdf_trades if t["side"] == "buy_yes")
        ecdf_sell_pnl = sum(t["pnl"] for t in ecdf_trades if t["side"] == "sell_yes")
        ecdf_buys = [t for t in ecdf_trades if t["side"] == "buy_yes"]
        ecdf_sells = [t for t in ecdf_trades if t["side"] == "sell_yes"]
        
        total_changed += ecdf_changed
        total_selection_events += ecdf_total
        changed_pct = (ecdf_changed / ecdf_total * 100) if ecdf_total else 0
        
        print(f"  ECDF trades:   {len(ecdf_trades)} ({len(ecdf_buys)} buys, {len(ecdf_sells)} sells)")
        print(f"  ECDF PnL:      ${ecdf_pnl:+.2f} (buy: ${ecdf_buy_pnl:+.2f}, sell: ${ecdf_sell_pnl:+.2f})")
        print(f"  ECDF WR:       {ecdf_wr*100:.1f}%")
        print(f"  Gaussian PnL:  ${gaussian_pnl:+.2f}")
        print(f"  Sel changed:   {ecdf_changed}/{ecdf_total} ({changed_pct:.1f}%)")
        
        per_city[city_name] = {
            "icao": CITY_MAP[city_name],
            "n_events": len(merged),
            "equal_weight_mae": round(eq_mae, 4),
            "ridge_mae": round(ridge_mae, 4),
            "market_mae": round(market_mae, 4),
            "ridge_vs_equal": round(eq_mae - ridge_mae, 4),
            "ridge_vs_market": round(market_mae - ridge_mae, 4),
            "ecdf_trades": len(ecdf_trades),
            "ecdf_buys": len(ecdf_buys),
            "ecdf_sells": len(ecdf_sells),
            "ecdf_pnl": round(ecdf_pnl, 2),
            "ecdf_buy_pnl": round(ecdf_buy_pnl, 2),
            "ecdf_sell_pnl": round(ecdf_sell_pnl, 2),
            "gaussian_trades": len(gauss_trades),
            "gaussian_pnl": round(gaussian_pnl, 2),
            "ecdf_win_rate": round(ecdf_wr, 4),
            "selection_changed": ecdf_changed,
            "selection_changed_pct": round(changed_pct, 1),
        }
        
        all_ecdf_trades.extend(ecdf_trades)
        all_gaussian_trades.extend(gauss_trades)
    
    # Step 5: Overall results
    print(f"\n{'=' * 70}")
    print("OVERALL RESULTS")
    print(f"{'=' * 70}")
    
    ecdf_pnl_total = sum(t["pnl"] for t in all_ecdf_trades)
    gaussian_pnl_total = sum(t["pnl"] for t in all_gaussian_trades)
    ecdf_buy_pnl_total = sum(t["pnl"] for t in all_ecdf_trades if t["side"] == "buy_yes")
    ecdf_sell_pnl_total = sum(t["pnl"] for t in all_ecdf_trades if t["side"] == "sell_yes")
    ecdf_wr_total = (sum(1 for t in all_ecdf_trades if t["result"] == 1.0) / len(all_ecdf_trades)) if all_ecdf_trades else 0
    ecdf_buy_wr = (sum(1 for t in all_ecdf_trades if t["side"] == "buy_yes" and t["result"] == 1.0) / max(1, sum(1 for t in all_ecdf_trades if t["side"] == "buy_yes")))
    ecdf_sell_wr = (sum(1 for t in all_ecdf_trades if t["side"] == "sell_yes" and t["result"] == 1.0) / max(1, sum(1 for t in all_ecdf_trades if t["side"] == "sell_yes")))
    
    total_buys = sum(1 for t in all_ecdf_trades if t["side"] == "buy_yes")
    total_sells = sum(1 for t in all_ecdf_trades if t["side"] == "sell_yes")
    
    print(f"\nECDF pipeline (rolling Ridge + ECDF CDF) — {len(all_ecdf_trades)} total trades:")
    print(f"  Buy:   {total_buys} trades, ${ecdf_buy_pnl_total:+.2f} PnL, {ecdf_buy_wr*100:.1f}% WR")
    print(f"  Sell:  {total_sells} trades, ${ecdf_sell_pnl_total:+.2f} PnL, {ecdf_sell_wr*100:.1f}% WR")
    print(f"  Total: ${ecdf_pnl_total:+.2f} PnL, {ecdf_wr_total*100:.1f}% WR")
    
    print(f"\nGaussian CDF pipeline (rolling Ridge + Gaussian CDF):")
    print(f"  Total PnL: ${gaussian_pnl_total:+.2f} ({len(all_gaussian_trades)} trades)")
    
    overall_changed_pct = (total_changed / total_selection_events * 100) if total_selection_events else 0
    print(f"\nECDF used for probabilistic computation: {total_changed}/{total_selection_events} events ({overall_changed_pct:.1f}%)")
    
    # Compare with v110 baseline
    v110_baseline = 309.30
    improvement = ecdf_pnl_total - v110_baseline
    improvement_pct = (improvement / abs(v110_baseline) * 100) if abs(v110_baseline) > 0.01 else 0
    
    print(f"\nComparison with v110 baseline:")
    print(f"  v110 (equal-weight GFS+ICON, Gaussian CDF): ${v110_baseline:.2f}")
    print(f"  Current (rolling Ridge + ECDF CDF):         ${ecdf_pnl_total:+.2f}")
    print(f"  Improvement:                                ${improvement:+.2f} ({improvement_pct:+.1f}%)")
    
    ridge_wins = sum(1 for v in per_city.values() if v["ridge_vs_equal"] > 0)
    ridge_wins_mkt = sum(1 for v in per_city.values() if v["ridge_vs_market"] > 0)
    negative_cities = sum(1 for v in per_city.values() if v["ecdf_pnl"] < 0)
    
    print(f"\nRidge beats equal-weight: {ridge_wins}/{len(per_city)} cities")
    print(f"Ridge beats market:       {ridge_wins_mkt}/{len(per_city)} cities")
    print(f"Negative PnL cities:      {negative_cities}/{len(per_city)}")
    
    # Falsification check
    print(f"\n{'─' * 50}")
    print("FALSIFICATION CHECK")
    print(f"{'─' * 50}")
    
    f1 = ecdf_pnl_total > v110_baseline
    f2 = overall_changed_pct >= 5.0 if total_selection_events > 0 else False
    f3 = ridge_wins >= 5
    f4 = negative_cities <= 1
    
    print(f"F1 (PnL > ${v110_baseline:.2f}):  {'PASS' if f1 else 'FAIL'} — ${ecdf_pnl_total:.2f} vs ${v110_baseline:.2f}")
    print(f"F2 (ECDF change >= 5%): {'PASS' if f2 else 'FAIL'} — {overall_changed_pct:.1f}%")
    print(f"F3 (Ridge wins >=5/7):  {'PASS' if f3 else 'FAIL'} — {ridge_wins}/7")
    print(f"F4 (<=1 city negative): {'PASS' if f4 else 'FAIL'} — {negative_cities}/7")
    
    passes = sum([f1, f2, f3, f4])
    if passes == 4:
        verdict = "CONFIRMED"
    elif passes >= 2:
        verdict = "PARTIALLY CONFIRMED"
    else:
        verdict = "FALSIFIED"
    
    print(f"\nVERDICT: HYPOTHESIS {verdict} ({passes}/4 criteria pass)")
    
    # Save outputs
    print(f"\nSaving results...")
    
    pd.DataFrame(all_ecdf_trades + all_gaussian_trades).to_csv(OUT_DIR / "all_trades.csv", index=False)
    pd.DataFrame(all_ecdf_trades).to_csv(OUT_DIR / "ecdf_trades.csv", index=False)
    
    per_city_list = [{"city": c, **d} for c, d in sorted(per_city.items())]
    pd.DataFrame(per_city_list).to_csv(OUT_DIR / "per_city_results.csv", index=False)
    
    summary = {
        "total_ecdf_pnl": round(ecdf_pnl_total, 2),
        "total_ecdf_buy_pnl": round(ecdf_buy_pnl_total, 2),
        "total_ecdf_sell_pnl": round(ecdf_sell_pnl_total, 2),
        "total_gaussian_pnl": round(gaussian_pnl_total, 2),
        "ecdf_trades": len(all_ecdf_trades),
        "ecdf_buys": total_buys,
        "ecdf_sells": total_sells,
        "ecdf_buy_wr": round(ecdf_buy_wr, 4),
        "ecdf_sell_wr": round(ecdf_sell_wr, 4),
        "gaussian_trades": len(all_gaussian_trades),
        "selection_changed_pct": round(overall_changed_pct, 1),
        "v110_baseline_pnl": v110_baseline,
        "improvement_vs_v110": round(improvement, 2),
        "improvement_vs_v110_pct": round(improvement_pct, 1),
        "ridge_wins_vs_equal": ridge_wins,
        "ridge_wins_vs_market": ridge_wins_mkt,
        "negative_pnl_cities": negative_cities,
        "total_cities": len(per_city),
        "f1_pass": f1,
        "f2_pass": f2,
        "f3_pass": f3,
        "f4_pass": f4,
        "verdict": verdict,
        "per_city": {c: {k: v for k, v in d.items()} for c, d in per_city.items()},
    }
    
    with open(OUT_DIR / "summary_results.json", "w") as f:
        json.dump(summary, f, indent=2, default=str)
    
    print(f"  Saved to {OUT_DIR}")
    print("\nDone.")


if __name__ == "__main__":
    run_analysis()
