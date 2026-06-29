"""
build_master_dataset.py
=======================
Build a master ML dataset from collected Kalshi prices + ACIS weather + Open-Meteo forecasts.

For each series (KXHIGHLAX, KXLOWTLAX, etc.), produces:
  - data/processed/{series}_ml.csv with one row per event date
  - Columns: mu_k, sigma_k, delta_mu, actual_temp, model_spread, etc.
"""
import pandas as pd
import numpy as np
from pathlib import Path
from scipy import stats
import sys

ROOT = Path(__file__).parent.parent
RAW_DIR = ROOT / "data" / "raw"
EXT_DIR = ROOT / "data" / "external"
PROC_DIR = ROOT / "data" / "processed"
PROC_DIR.mkdir(parents=True, exist_ok=True)

SERIES_INFO = {
    "KXHIGHLAX": {"city": "los_angeles", "type": "high", "station": "KLAX"},
    "KXLOWTLAX": {"city": "los_angeles", "type": "low", "station": "KLAX"},
    "KXHIGHNY": {"city": "new_york", "type": "high", "station": "KNYC"},
    "KXLOWTNYC": {"city": "new_york", "type": "low", "station": "KNYC"},
    "KXHIGHCHI": {"city": "chicago", "type": "high", "station": "KORD"},
    "KXLOWTCHI": {"city": "chicago", "type": "low", "station": "KORD"},
    "KXHIGHTSFO": {"city": "san_francisco", "type": "high", "station": "KSFO"},
    "KXLOWTSFO": {"city": "san_francisco", "type": "low", "station": "KSFO"},
    "KXHIGHTPHX": {"city": "phoenix", "type": "high", "station": "KPHX"},
    "KXLOWTPHX": {"city": "phoenix", "type": "low", "station": "KPHX"},
    "KXHIGHTDC": {"city": "washington_dc", "type": "high", "station": "KDCA"},
    "KXLOWTDC": {"city": "washington_dc", "type": "low", "station": "KDCA"},
}


def compute_event_moments(prices):
    """
    Compute market-implied mean (mu_k) and std (sigma_k) from bracket prices.
    
    prices: list of dicts with keys yes_bid, yes_ask, strike_type, 
            floor_strike, cap_strike
    
    Returns (mu_k, sigma_k, prob_sum) or (None, None, None) if invalid.
    """
    brackets = []
    for p in prices:
        bid = float(p.get("yes_bid", 0) or 0)
        ask = float(p.get("yes_ask", 0) or 0)
        if bid <= 0 or ask <= 0:
            continue
        
        mid = (bid + ask) / 2
        stype = p.get("strike_type", "")
        try:
            floor = float(p.get("floor_strike", "")) if p.get("floor_strike", "") else None
            cap = float(p.get("cap_strike", "")) if p.get("cap_strike", "") else None
        except (ValueError, TypeError):
            continue
        
        # Assign midpoint for moment calculation
        if stype == "between" and floor is not None and cap is not None:
            midpoint = (floor + cap) / 2.0
            brackets.append((midpoint, mid))
        elif stype == "less" and cap is not None:
            midpoint = cap - 2.0  # rough: 2F below cap
            brackets.append((midpoint, mid))
        elif stype == "greater" and floor is not None:
            midpoint = floor + 2.0  # rough: 2F above floor
            brackets.append((midpoint, mid))
    
    if len(brackets) < 3:
        return None, None, None
    
    prob_sum = sum(b for _, b in brackets)
    if prob_sum < 0.8 or prob_sum > 1.2:
        return None, None, prob_sum
    
    # Weighted mean
    mu_k = sum(m * p for m, p in brackets) / prob_sum
    
    # Weighted variance
    var_k = sum(p * (m - mu_k) ** 2 for m, p in brackets) / prob_sum
    sigma_k = np.sqrt(var_k)
    
    return mu_k, sigma_k, prob_sum


def process_series(series_ticker, info):
    """Build ML dataset for one series."""
    csv_path = RAW_DIR / f"{series_ticker}_prices.csv"
    if not csv_path.exists():
        print(f"  {series_ticker}: no price data found")
        return None
    
    df = pd.read_csv(csv_path)
    df = df[df["target_hours_before"] == "24"].copy()  # T-24h snapshot only
    df["yes_bid"] = pd.to_numeric(df["yes_bid"], errors="coerce")
    df["yes_ask"] = pd.to_numeric(df["yes_ask"], errors="coerce")
    df["yes_mid"] = pd.to_numeric(df["yes_mid"], errors="coerce")
    
    station = info["station"]
    temp_type = "maxt" if info["type"] == "high" else "mint"
    
    # Load ACIS weather data
    acis_path = EXT_DIR / f"acis_{station}_daily.csv"
    acis = pd.read_csv(acis_path) if acis_path.exists() else None
    
    # Load model spread data
    model_path = EXT_DIR / f"openmeteo_{station}_models.csv"
    models = pd.read_csv(model_path) if model_path.exists() else None
    
    # Group by event
    results = []
    for event_date, group in df.groupby("event_date"):
        actual_temp = None
        try:
            at = group["actual_temp"].dropna().iloc[0]
            actual_temp = float(at)
        except:
            pass
        
        # Compute market moments from T-24h prices
        prices = group.to_dict("records")
        mu_k, sigma_k, prob_sum = compute_event_moments(prices)
        
        if mu_k is None:
            continue
        
        delta_mu = actual_temp - mu_k if actual_temp is not None else None
        
        # ACIS weather features
        precip = None
        if acis is not None:
            row = acis[acis["date"] == event_date]
            if len(row) > 0:
                try:
                    at_acis = float(row[temp_type].iloc[0]) if row[temp_type].iloc[0] != "" else None
                    if actual_temp is None:
                        actual_temp = at_acis
                        delta_mu = actual_temp - mu_k if actual_temp is not None else None
                    precip = float(row["pcpn"].iloc[0]) if row["pcpn"].iloc[0] != "" else 0.0
                except:
                    pass
        
        # Model spread features
        model_spread = None
        model_mean = None
        if models is not None:
            row = models[models["date"] == event_date]
            if len(row) > 0:
                try:
                    model_spread = float(row["model_spread"].iloc[0]) if row["model_spread"].iloc[0] != "" else None
                    model_mean = float(row["model_mean"].iloc[0]) if row["model_mean"].iloc[0] != "" else None
                except:
                    pass
        
        # Count brackets with data
        n_brackets = len(prices)
        
        results.append({
            "event_date": event_date,
            "series_ticker": series_ticker,
            "city": info["city"],
            "type": info["type"],
            "station": station,
            "mu_k": mu_k,
            "sigma_k": sigma_k,
            "prob_sum_raw": prob_sum,
            "n_brackets": n_brackets,
            "actual_temp": actual_temp,
            "delta_mu": delta_mu,
            "precip": precip,
            "model_spread_24h": model_spread,
            "model_mean_24h": model_mean,
        })
    
    if not results:
        return None
    
    result_df = pd.DataFrame(results)
    output_path = PROC_DIR / f"{series_ticker}_ml.csv"
    result_df.to_csv(output_path, index=False)
    
    return result_df


def main():
    print("=" * 60)
    print("BUILD MASTER ML DATASETS")
    print("=" * 60)
    
    all_results = []
    
    for series_ticker, info in SERIES_INFO.items():
        print(f"\n--- {series_ticker} ({info['city']}, {info['type']}) ---")
        df = process_series(series_ticker, info)
        if df is not None:
            print(f"  {len(df)} events, delta_mu mean={df['delta_mu'].mean():+.2f}F")
            all_results.append(df)
        else:
            print(f"  No data")
    
    if all_results:
        combined = pd.concat(all_results, ignore_index=True)
        combined_path = PROC_DIR / "all_cities_ml.csv"
        combined.to_csv(combined_path, index=False)
        print(f"\nCombined: {len(combined)} events across {combined['series_ticker'].nunique()} series")
        print(f"Saved to {combined_path}")
    else:
        print("\nNo data processed")


if __name__ == "__main__":
    main()
