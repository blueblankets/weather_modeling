"""
metar_spike_trading.py
=======================
H2: METAR Observation-Based Spike Trading for KXHIGH Kalshi Markets.

Two phases:
  1) Collect hourly temperature observations from Open-Meteo Historical Weather API
     for all 13 core KXHIGH cities.
  2) Analyze whether hourly observations predict the daily max temperature,
     and test simple spike-trading rules against T-24h market prices.

Usage:
  .venv/Scripts/python.exe scripts/research/metar_spike_trading.py

Output:
  reports/research/intraday_metar_spike_trading/
"""

import json
import math
import sys
import warnings
from pathlib import Path
from datetime import datetime, timedelta, timezone

import numpy as np
import pandas as pd
import requests
from scipy import stats as sp_stats

warnings.filterwarnings("ignore")
np.random.seed(42)

# __file__ is in scripts/research/, so parent.parent = project root
ROOT = Path(__file__).resolve().parent.parent.parent
OUT_DIR = ROOT / "reports" / "research" / "intraday_metar_spike_trading"
OUT_DIR.mkdir(parents=True, exist_ok=True)

MARKET_DATA = ROOT / "data" / "processed" / "kalshi_allcities_t24h_2026_with_ground_truth.csv"

# 13 KXHIGH core cities with lat/lon for airport ASOS stations
CORE_CITIES = [
    ("KLAX", "Los Angeles", 33.9425, -118.4081),
    ("KMIA", "Miami", 25.7932, -80.2906),
    ("KATL", "Atlanta", 33.6407, -84.4277),
    ("KBOS", "Boston", 42.3643, -71.0052),
    ("KHOU", "Houston", 29.9902, -95.3368),
    ("KNYC", "New York City", 40.6895, -74.1745),   # JFK
    ("KORD", "Chicago", 41.9742, -87.9073),
    ("KPHL", "Philadelphia", 39.8719, -75.2411),
    ("KDEN", "Denver", 39.8561, -104.6737),
    ("KSEA", "Seattle", 47.4502, -122.3088),
    ("KSFO", "San Francisco", 37.6213, -122.3790),
    ("KPHX", "Phoenix", 33.4343, -112.0116),
    ("KDCA", "Washington DC", 38.8512, -77.0402),   # Reagan
]

TIMEZONE_OFFSETS = {
    "KLAX": -7, "KMIA": -4, "KATL": -4, "KBOS": -4,
    "KHOU": -5, "KNYC": -4, "KORD": -5, "KPHL": -4,
    "KDEN": -6, "KSEA": -7, "KSFO": -7, "KPHX": -7,
    "KDCA": -4,
}  # UTC offset hours (simplified, no DST adjustment needed since we use UTC times)

# KXHIGH settles at 23:59 UTC. Hourly observation windows in UTC:
# T-8h = 16:00 UTC, T-6h = 18:00 UTC, T-4h = 20:00 UTC, T-2h = 22:00 UTC
OBSERVATION_HOURS_UTC = [16, 18, 20, 22]  # hours before settlement (23:59 UTC)

HISTORICAL_API = "https://archive-api.open-meteo.com/v1/archive"


def fetch_hourly_temps(icao, lat, lon, start_date, end_date):
    """
    Fetch hourly temperature_2m data from Open-Meteo Historical Weather API.
    Uses Best Match model (ECMWF IFS for 2017+, ERA5 for earlier).
    """
    url = HISTORICAL_API
    params = {
        "latitude": lat,
        "longitude": lon,
        "start_date": start_date,
        "end_date": end_date,
        "hourly": "temperature_2m",
        "timezone": "UTC",
    }
    try:
        r = requests.get(url, params=params, timeout=60)
        if r.status_code == 200:
            data = r.json()
        else:
            print(f"  {icao}: HTTP {r.status_code} — {r.text[:200]}")
            return None
    except Exception as e:
        print(f"  {icao}: Error — {e}")
        return None

    hourly = data.get("hourly", {})
    if not hourly or "time" not in hourly:
        print(f"  {icao}: No hourly data in response")
        return None

    times = hourly["time"]
    temps = hourly.get("temperature_2m", [])

    df = pd.DataFrame({
        "datetime_utc": pd.to_datetime(times),
        "temp_c": pd.to_numeric(temps, errors="coerce"),
    })
    df["icao"] = icao
    df["city_name"] = dict((c[0], c[1]) for c in CORE_CITIES).get(icao, icao)
    # Convert to Fahrenheit
    df["temp_f"] = df["temp_c"] * 9.0 / 5.0 + 32.0
    df["date_utc"] = df["datetime_utc"].dt.date.astype(str)
    df["hour_utc"] = df["datetime_utc"].dt.hour

    print(f"  {icao}: {len(df)} hourly rows, "
          f"temp range [{df['temp_f'].min():.1f}°F, {df['temp_f'].max():.1f}°F]")
    return df


def load_market_data():
    """Load T-24h market data with ground truth for all 13 core cities."""
    df = pd.read_csv(MARKET_DATA)
    df["event_date"] = pd.to_datetime(df["event_date"]).dt.date.astype(str)
    print(f"  Market data: {len(df)} rows, "
          f"{df['event_date'].nunique()} days, "
          f"{df['nws_station'].nunique()} stations")
    return df


def collect_all_hourly(start_date="2026-01-01", end_date="2026-06-30"):
    """Fetch hourly temperature data for all 13 core cities."""
    print("=" * 60)
    print("Phase 1: Collecting hourly temperature observations")
    print(f"  Period: {start_date} to {end_date}")
    print("=" * 60)

    all_dfs = []
    for icao, city, lat, lon in CORE_CITIES:
        print(f"\nFetching {city} ({icao})...")
        df = fetch_hourly_temps(icao, lat, lon, start_date, end_date)
        if df is not None and len(df) > 0:
            all_dfs.append(df)

    if not all_dfs:
        print("\nERROR: No hourly data collected!")
        return None

    combined = pd.concat(all_dfs, ignore_index=True)
    print(f"\nTotal: {len(combined)} hourly rows across {combined['icao'].nunique()} cities")
    return combined


def extract_observation_windows(hourly_df):
    """
    For each (city, date), extract observed temperature at specific
    UTC hours (16, 18, 20, 22 UTC = T-8h to T-2h before 23:59 UTC settlement).
    Also compute the daily max temperature from ALL hourly observations for that date.
    """
    records = []

    for (icao, date_utc), group in hourly_df.groupby(["icao", "date_utc"]):
        group = group.sort_values("hour_utc")

        # Daily max from all observations
        daily_max = group["temp_f"].max()

        # Temperature at each observation hour
        for hour in OBSERVATION_HOURS_UTC:
            match = group[group["hour_utc"] == hour]
            if not match.empty:
                obs_temp = match["temp_f"].iloc[0]
            else:
                # Find nearest hour within 1 hour
                nearest = group.iloc[(group["hour_utc"] - hour).abs().argsort()[:1]]
                if abs(nearest["hour_utc"].iloc[0] - hour) <= 1:
                    obs_temp = nearest["temp_f"].iloc[0]
                else:
                    continue

            gap_to_daily_max = daily_max - obs_temp
            fraction_reached = obs_temp / daily_max if daily_max != 0 else np.nan

            records.append({
                "icao": icao,
                "date_utc": date_utc,
                "hour_utc": hour,
                "obs_temp_f": round(obs_temp, 2),
                "daily_max_f": round(daily_max, 2),
                "gap_to_max_f": round(gap_to_daily_max, 2),
                "fraction_reached": round(fraction_reached, 4),
            })

    return pd.DataFrame(records)


def analyze_gap_closure(obs_df):
    """
    F2: Test whether gap_to_max_f decreases monotonically as settlement approaches.
    """
    print("\n" + "=" * 60)
    print("Analysis R1: Gap Closure Over Time")
    print("=" * 60)

    results = []
    for icao, group in obs_df.groupby("icao"):
        city_name = dict((c[0], c[1]) for c in CORE_CITIES).get(icao, icao)
        for hour in OBSERVATION_HOURS_UTC:
            h_group = group[group["hour_utc"] == hour]
            if len(h_group) < 10:
                continue
            mean_gap = h_group["gap_to_max_f"].mean()
            median_gap = h_group["gap_to_max_f"].median()
            mean_frac = h_group["fraction_reached"].mean()
            corr = h_group["gap_to_max_f"].corr(
                h_group["daily_max_f"] - h_group["obs_temp_f"]
            )

            results.append({
                "icao": icao,
                "city": city_name,
                "hour_utc": hour,
                "n_obs": len(h_group),
                "mean_gap_f": round(mean_gap, 3),
                "median_gap_f": round(median_gap, 3),
                "mean_fraction_reached": round(mean_frac * 100, 1),
            })

    r_df = pd.DataFrame(results)
    r_df.to_csv(OUT_DIR / "gap_closure_by_hour.csv", index=False)

    # Summarize
    print(f"\n{'City':<15} {'Hour':>6} {'N':>6} {'Mean Gap(°F)':>14} {'Frac Reached':>14}")
    print("-" * 55)
    for _, row in r_df.iterrows():
        print(f"{row['city']:<15} {row['hour_utc']:>6} {row['n_obs']:>6} "
              f"{row['mean_gap_f']:>10.2f}°F  {row['mean_fraction_reached']:>10.1f}%")

    # Test F2: monotonic gap closure
    print("\n--- F2: Monotonic Gap Closure ---")
    monotonic_count = 0
    total_cities = 0
    for icao, group in r_df[r_df["hour_utc"].isin(OBSERVATION_HOURS_UTC)].groupby("icao"):
        if len(group) >= 4:
            total_cities += 1
            group = group.sort_values("hour_utc")
            gaps = group["mean_gap_f"].values
            is_monotonic = all(gaps[i] >= gaps[i + 1] for i in range(len(gaps) - 1))
            if is_monotonic:
                monotonic_count += 1
                print(f"  {icao}: MONOTONIC — gaps: {[f'{g:.2f}' for g in gaps]}")
            else:
                print(f"  {icao}: NOT monotonic — gaps: {[f'{g:.2f}' for g in gaps]}")

    f2_pass = monotonic_count >= total_cities * 0.7
    print(f"\n  Monotonic: {monotonic_count}/{total_cities} cities "
          f"({'PASS' if f2_pass else 'FAIL'}, need ≥{int(total_cities * 0.7)})")
    return r_df, f2_pass


def analyze_prediction_correlation(obs_df, market_df):
    """
    F1: Test whether observed temp at each hour correlates with eventual daily max.
    Also compare to market's mu_k implied by T-24h prices.
    """
    print("\n" + "=" * 60)
    print("Analysis R2: Observed Temp vs Daily Max Prediction")
    print("=" * 60)

    # Merge obs with market data to get actual_temp (ground truth)
    market_actuals = market_df[["nws_station", "event_date", "actual_temp"]].drop_duplicates()
    market_actuals = market_actuals.rename(
        columns={"nws_station": "icao", "event_date": "date_utc"}
    )
    # event_date is already a date string in the market data

    obs_merged = obs_df.merge(market_actuals, on=["icao", "date_utc"], how="left")
    # Filter to rows where we have ground truth
    obs_merged = obs_merged.dropna(subset=["actual_temp"])

    results = []
    for icao, group in obs_merged.groupby("icao"):
        city_name = dict((c[0], c[1]) for c in CORE_CITIES).get(icao, icao)
        for hour in OBSERVATION_HOURS_UTC:
            h_group = group[group["hour_utc"] == hour]
            if len(h_group) < 10:
                continue

            # Correlation: obs_temp vs actual_temp
            r_obs, p_obs = sp_stats.pearsonr(
                h_group["obs_temp_f"], h_group["actual_temp"]
            )

            # Correlation: obs_temp vs daily_max from hourly data
            r_daily_max, p_daily_max = sp_stats.pearsonr(
                h_group["obs_temp_f"], h_group["daily_max_f"]
            )

            # Also check: gap_to_max_f vs error (gap between actual and daily max)
            h_group["actual_vs_obs_gap"] = h_group["actual_temp"] - h_group["obs_temp_f"]

            results.append({
                "icao": icao,
                "city": city_name,
                "hour_utc": hour,
                "n_obs": len(h_group),
                "r_obs_vs_actual": round(r_obs, 4),
                "p_obs_vs_actual": round(p_obs, 6),
                "r_obs_vs_dailymax": round(r_daily_max, 4),
                "p_obs_vs_dailymax": round(p_daily_max, 6),
                "mean_obs_temp": round(h_group["obs_temp_f"].mean(), 2),
                "mean_actual_temp": round(h_group["actual_temp"].mean(), 2),
                "mean_daily_max": round(h_group["daily_max_f"].mean(), 2),
            })

    r_df = pd.DataFrame(results)
    r_df.to_csv(OUT_DIR / "prediction_correlation.csv", index=False)

    print(f"\n{'City':<15} {'Hour':>6} {'N':>6} {'r(obs,actual)':>15} {'r(obs,dmax)':>15}")
    print("-" * 57)
    for _, row in r_df.iterrows():
        print(f"{row['city']:<15} {row['hour_utc']:>6} {row['n_obs']:>6} "
              f"{row['r_obs_vs_actual']:>10.4f} (p={row['p_obs_vs_actual']:.4f})  "
              f"{row['r_obs_vs_dailymax']:>8.4f}")

    # F1: Mean |r| for obs vs actual across cities at T-4h (20 UTC)
    f1_df = r_df[r_df["hour_utc"] == 20]  # T-4h
    if len(f1_df) > 0:
        mean_r = f1_df["r_obs_vs_actual"].mean()
        print(f"\n--- F1: Mean r(obs, actual) at T-4h = {mean_r:.4f} "
              f"({'PASS' if abs(mean_r) > 0.40 else 'FAIL'}, need |r| > 0.40) ---")

    return r_df


def analyze_spike_probability(obs_df, market_df):
    """
    F3: For brackets where observed temp at T-4h is within 1.5°F of a bracket boundary,
    compare empirical P(bracket hits) vs market-implied probability.
    """
    print("\n" + "=" * 60)
    print("Analysis R3: Spike Probability — Observed Temp Near Bracket Boundary")
    print("=" * 60)

    # Get records at T-4h (20 UTC, 1pm PDT / 4pm EDT)
    obs_t4 = obs_df[obs_df["hour_utc"] == 20].copy()

    # Merge with market data
    market_actuals = market_df[["nws_station", "event_date", "actual_temp", "result",
                                "bracket_ticker", "strike_type", "floor_strike",
                                "cap_strike", "t24h_midpoint", "t24h_yes_bid", "t24h_yes_ask",
                                "total_volume"]].copy()
    market_actuals = market_actuals.rename(
        columns={"nws_station": "icao", "event_date": "date_utc"}
    )

    merged = obs_t4.merge(market_actuals, on=["icao", "date_utc"], how="inner")
    merged = merged.dropna(subset=["actual_temp"])

    if len(merged) == 0:
        print("  No merged data available for spike analysis")
        return None

    # For each bracket, compute distance from observed temp to bracket boundary
    def compute_distance_to_bracket(row):
        """Distance from obs_temp_f to the nearest bracket boundary."""
        obs = row["obs_temp_f"]
        if row["strike_type"] == "greater":
            # greater-type: bracket hits if actual > floor_strike
            return obs - row["floor_strike"]
        elif row["strike_type"] == "less":
            # less-type: bracket hits if actual < cap_strike
            return row["cap_strike"] - obs
        elif row["strike_type"] == "between":
            # between-type: bracket hits if floor < actual < cap
            dist_to_floor = obs - row["floor_strike"]
            dist_to_cap = row["cap_strike"] - obs
            return min(dist_to_floor, dist_to_cap)
        return np.nan

    merged["dist_to_bracket"] = merged.apply(compute_distance_to_bracket, axis=1)
    merged["near_bracket"] = merged["dist_to_bracket"].abs() <= 1.5

    # Analyze: for brackets near observation, what's the hit rate?
    near_brackets = merged[merged["near_bracket"]]
    far_brackets = merged[~merged["near_bracket"]]

    print(f"\n  Total events: {len(merged)}")
    print(f"  Brackets near observed temp (≤1.5°F): {len(near_brackets)}")
    print(f"  Brackets far from observed temp: {len(far_brackets)}")

    if len(near_brackets) > 0:
        near_hit_rate = near_brackets["result"].eq("yes").mean() * 100
        print(f"  Near-bracket hit rate: {near_hit_rate:.1f}%")

        # Compare with market-implied probability
        near_brackets["market_implied_prob"] = near_brackets["t24h_midpoint"]
        mean_market = near_brackets["t24h_midpoint"].mean() * 100
        print(f"  Market-implied prob (T-24h midpoint): {mean_market:.1f}%")

        # City-by-city
        print(f"\n{'City':<15} {'Near Events':>12} {'Hit Rate':>10} {'Market Mid':>12} {'Delta':>8}")
        print("-" * 57)
        city_deltas = []
        for icao, group in near_brackets.groupby("icao"):
            city_name = dict((c[0], c[1]) for c in CORE_CITIES).get(icao, icao)
            n = len(group)
            hit_pct = group["result"].eq("yes").mean() * 100
            mkt_pct = group["t24h_midpoint"].mean() * 100
            delta = hit_pct - mkt_pct
            city_deltas.append(delta)
            print(f"{city_name:<15} {n:>12} {hit_pct:>8.1f}%  {mkt_pct:>8.1f}%  {delta:>+7.1f}pp")

        # F3: At least 3 cities with delta > 5pp
        delta_over_5 = sum(1 for d in city_deltas if d > 5)
        print(f"\n  Cities with delta > 5pp: {delta_over_5}/13 "
              f"({'PASS' if delta_over_5 >= 3 else 'FAIL'}, need ≥3)")

    return merged


def analyze_simple_rule(obs_df, market_df):
    """
    F4: Test a simple trading rule:
    "If observed temp at T-4h is within 1°F of a bracket, buy that bracket.
    If the observation is below the bracket floor (greater-type) or above the cap (less-type),
    it's a buy-YES. If above the floor (less-type), buy-NO."

    Simplified version: For each event, if obs temp is close to a bracket boundary,
    the bracket at that boundary should have positive EV.
    """
    print("\n" + "=" * 60)
    print("Analysis R4: Simple Trading Rule Backtest")
    print("=" * 60)

    # Get T-4h observations
    obs_t4 = obs_df[obs_df["hour_utc"] == 20].copy()

    market_actuals = market_df[["nws_station", "event_date", "actual_temp", "result",
                                "bracket_ticker", "strike_type", "floor_strike",
                                "cap_strike", "t24h_midpoint", "t24h_yes_bid", "t24h_yes_ask",
                                "total_volume"]].copy()
    market_actuals = market_actuals.rename(
        columns={"nws_station": "icao", "event_date": "date_utc"}
    )

    merged = obs_t4.merge(market_actuals, on=["icao", "date_utc"], how="inner")
    merged = merged.dropna(subset=["actual_temp"])

    if len(merged) == 0:
        print("  No data for rule backtest")
        return None

    def compute_distance_to_bracket(row):
        obs = row["obs_temp_f"]
        if row["strike_type"] == "greater":
            return obs - row["floor_strike"]
        elif row["strike_type"] == "less":
            return row["cap_strike"] - obs
        elif row["strike_type"] == "between":
            dist_floor = obs - row["floor_strike"]
            dist_cap = row["cap_strike"] - obs
            return min(dist_floor, dist_cap)
        return np.nan

    merged["dist_to_bracket"] = merged.apply(compute_distance_to_bracket, axis=1)

    # Rule: buy bracket if observed temp within 1.0°F of boundary
    merged["trade_signal"] = merged["dist_to_bracket"].abs() <= 1.0

    rule_trades = merged[merged["trade_signal"]].copy()
    print(f"\n  Total events with trade signal: {len(rule_trades)}")

    if len(rule_trades) == 0:
        print("  No trades triggered. Rule too strict?")
        return None

    # Compute maker PnL: buy at bid, sell at ask when result=yes
    # For simplicity, compute EV at midpoint
    rule_trades["maker_pnl"] = 0.0
    for idx, trade in rule_trades.iterrows():
        hit = trade["result"] == "yes"
        midpoint = trade["t24h_midpoint"]
        bid = trade["t24h_yes_bid"]
        ask = trade["t24h_yes_ask"]

        # Maker: Buy at bid, sell at settlement
        # If we buy YES at bid:
        if hit:
            # Settlement = 1.00
            maker_pnl = 1.00 - bid
        else:
            # Settlement = 0.00
            maker_pnl = 0.00 - bid
        rule_trades.at[idx, "maker_pnl"] = maker_pnl

    total_pnl = rule_trades["maker_pnl"].sum()
    win_rate = (rule_trades["maker_pnl"] > 0).mean() * 100
    n_trades = len(rule_trades)

    print(f"\n  Simple rule (obs within 1°F → buy YES at bid)")
    print(f"  Trades: {n_trades}")
    print(f"  Total maker PnL: ${total_pnl:.2f}")
    print(f"  Win rate: {win_rate:.1f}%")
    print(f"  Avg PnL per trade: ${total_pnl / n_trades:.4f}")

    # Per-city breakdown
    print(f"\n{'City':<15} {'Trades':>8} {'PnL':>10} {'WR':>8} {'Avg PnL':>10}")
    print("-" * 51)
    positive_cities = 0
    for icao, group in rule_trades.groupby("icao"):
        city_name = dict((c[0], c[1]) for c in CORE_CITIES).get(icao, icao)
        pnl = group["maker_pnl"].sum()
        wr = (group["maker_pnl"] > 0).mean() * 100
        avg = group["maker_pnl"].mean()
        n = len(group)
        flag = " ✓" if pnl > 0 else ""
        if pnl > 0:
            positive_cities += 1
        print(f"{city_name:<15} {n:>8} ${pnl:>+7.2f} {wr:>6.1f}% ${avg:>+7.4f}{flag}")

    print(f"\n  Positive cities: {positive_cities}/13")

    # F4: Rule produces positive EV for >60% of events
    positive_events = (rule_trades["maker_pnl"] > 0).sum()
    f4_pass = positive_events / n_trades > 0.60
    print(f"\n  --- F4: Positive EV fraction = {positive_events / n_trades:.1%} "
          f"({'PASS' if f4_pass else 'FAIL'}, need >60%) ---")

    # F5: At least 5/13 cities positive
    f5_pass = positive_cities >= 5
    print(f"  --- F5: {positive_cities}/13 cities positive "
          f"({'PASS' if f5_pass else 'FAIL'}, need ≥5) ---")

    # Save trades
    rule_trades.to_csv(OUT_DIR / "simple_rule_trades.csv", index=False)

    return rule_trades


def main():
    print("=" * 60)
    print("H2: METAR Observation-Based Spike Trading")
    print("Date: 2026-07-11")
    print("=" * 60)

    # Phase 1: Collect hourly data
    print("\n" + "-" * 60)
    print("Phase 1: Data Collection")
    print("-" * 60 + "\n")

    hourly_path = OUT_DIR / "hourly_obs_all_cities.csv"
    if hourly_path.exists():
        print("Loading cached hourly data...")
        hourly_df = pd.read_csv(hourly_path)
        hourly_df["datetime_utc"] = pd.to_datetime(hourly_df["datetime_utc"])
        print(f"  Loaded {len(hourly_df)} rows across {hourly_df['icao'].nunique()} cities")
    else:
        hourly_df = collect_all_hourly()
        if hourly_df is None:
            print("FATAL: Could not collect hourly data. Exiting.")
            return
        hourly_df.to_csv(hourly_path, index=False)
        print(f"\nSaved hourly data to {hourly_path}")

    # Load market data
    print("\nLoading market data...")
    market_df = load_market_data()

    # Phase 2: Extract observation windows
    print("\n" + "-" * 60)
    print("Phase 2: Extract Observation Windows")
    print("-" * 60 + "\n")

    obs_df = extract_observation_windows(hourly_df)
    obs_df.to_csv(OUT_DIR / "observation_windows.csv", index=False)
    print(f"  Extracted {len(obs_df)} (city, date, hour) observations")
    print(f"  Cities: {obs_df['icao'].nunique()}")
    print(f"  Dates: {obs_df['date_utc'].nunique()}")

    # Analysis R1: Gap closure
    gap_df, f2_pass = analyze_gap_closure(obs_df)

    # Analysis R2: Prediction correlation
    corr_df = analyze_prediction_correlation(obs_df, market_df)

    # Analysis R3: Spike probability
    spike_df = analyze_spike_probability(obs_df, market_df)

    # Analysis R4: Simple rule backtest
    rule_df = analyze_simple_rule(obs_df, market_df)

    # F1 check
    print("\n" + "=" * 60)
    print("Falsification Criteria Summary")
    print("=" * 60)

    # F1: |r| > 0.40 for obs vs actual at T-4h
    f1_df = corr_df[corr_df["hour_utc"] == 20] if corr_df is not None else pd.DataFrame()
    if len(f1_df) > 0:
        mean_r = f1_df["r_obs_vs_actual"].mean()
        f1_pass = abs(mean_r) > 0.40
        print(f"F1 (|r|>0.40 at T-4h): mean r={mean_r:.4f} — {'PASS' if f1_pass else 'FAIL'}")

    print(f"F2 (Monotonic gap closure): {'PASS' if f2_pass else 'FAIL'}")

    # F3-F5 are checked inside the respective functions
    # Collect summary flags
    summary = {
        "mode": "New Direction — H2: METAR Spike Trading",
        "hypothesis": "Hourly observations predict daily max with enough precision for bracket-level spike trades",
        "F1_prediction_correlation": "TBD",
        "F2_gap_closure": "PASS" if f2_pass else "FAIL",
        "F3_spike_probability": "TBD",
        "F4_simple_rule_pnl": "TBD",
        "F5_city_generality": "TBD",
    }

    if spike_df is not None:
        near_brackets = spike_df[spike_df["near_bracket"]]
        if len(near_brackets) > 0:
            city_deltas = []
            for icao, group in near_brackets.groupby("icao"):
                hit_pct = group["result"].eq("yes").mean() * 100
                mkt_pct = group["t24h_midpoint"].mean() * 100
                city_deltas.append(hit_pct - mkt_pct)
            delta_over_5 = sum(1 for d in city_deltas if d > 5)
            f3_pass = delta_over_5 >= 3
            summary["F3_spike_probability"] = f"PASS ({delta_over_5}/13 cities)" if f3_pass else f"FAIL ({delta_over_5}/13 cities)"

    if rule_df is not None:
        n = len(rule_df)
        pos_frac = (rule_df["maker_pnl"] > 0).mean()
        f4_pass = pos_frac > 0.60
        summary["F4_simple_rule_pnl"] = f"PASS ({pos_frac:.1%} positive)" if f4_pass else f"FAIL ({pos_frac:.1%} positive)"

        pos_cities = 0
        for icao, group in rule_df.groupby("icao"):
            if group["maker_pnl"].sum() > 0:
                pos_cities += 1
        f5_pass = pos_cities >= 5
        summary["F5_city_generality"] = f"PASS ({pos_cities}/13)" if f5_pass else f"FAIL ({pos_cities}/13)"

    with open(OUT_DIR / "summary_results.json", "w") as f:
        json.dump(summary, f, indent=2)

    print(f"\nSummary: {json.dumps(summary, indent=2)}")
    print(f"\nAll outputs saved to: {OUT_DIR}")


if __name__ == "__main__":
    main()
