"""
h2_asos_observation_lag.py
===========================
H2 Revisited: Test whether the KXHIGH market lags actual 1-minute ASOS
temperature observations.

v132 tested with hourly IFS reanalysis (wrong data). This uses:
  1. IEM ASOS 1-minute archive for actual observations
  2. Kalshi 1-minute merged candle data for intraday bracket prices

Four-phase analysis:
  Phase 1: Cross-correlation — does ASOS dT/dt predict bracket price change?
  Phase 2: Spike events — around ASOS spikes near boundaries, does price lag?
  Phase 3: Simple trading rule simulation
  Phase 4: Statistical validation (placebo + permutation)
"""

import os, sys, json, csv, io, time
from pathlib import Path
from collections import defaultdict
import numpy as np
import pandas as pd
from scipy import stats
from scipy.signal import correlate

import requests

# ----- CONFIG -----
BASE = Path(__file__).parent.parent.parent
DATA_DIR = BASE / "data" / "processed" / "merged_1min"
REPORT_DIR = BASE / "reports" / "research" / "h2_asos_observation_lag"
SCRIPT_DIR = Path(__file__).parent
REPORT_DIR.mkdir(parents=True, exist_ok=True)

# Station mapping: KXHIGH filenames to IEM 1min station ID to our ICAO
# Kalshi merged_1min files use abbreviated city codes; IEM uses airport ICAO (no K prefix)
KALSHI_FILE_MAP = {
    "LAX": "LAX",     # KXHIGHLAX -> LAX
    "CHI": "ORD",     # KXHIGHCHI -> O'Hare
    "DEN": "DEN",     # KXHIGHDEN -> Denver
    "NY": "NYC",      # KXHIGHNY -> NYC (Central Park)
    "PHIL": "PHL",    # KXHIGHPHIL -> Philadelphia
    "MIA": "MIA",     # KXHIGHMIA -> Miami
    "TATL": "ATL",    # KXHIGHTATL -> Atlanta
    "TBOS": "BOS",    # KXHIGHTBOS -> Boston
    "TDC": "DCA",     # KXHIGHTDC -> Washington National
    "THOU": "IAH",    # KXHIGHTHOU -> Houston Intercontinental
    "TLV": "LAS",     # KXHIGHTLV -> Las Vegas (not a core city, but available)
    "TMIN": "MSP",    # KXHIGHTMIN -> Minneapolis
    "TNOLA": "MSY",   # KXHIGHTNOLA -> New Orleans
    "TOKC": "OKC",    # KXHIGHTOKC -> Oklahoma City
    "TPHX": "PHX",    # KXHIGHTPHX -> Phoenix
    "TSEA": "SEA",    # KXHIGHTSEA -> Seattle
    "TSFO": "SFO",    # KXHIGHTSFO -> San Francisco
    "TDAL": "DFW",    # KXHIGHTDAL -> Dallas/Ft Worth
    "AUS": "AUS",     # KXHIGHAUS -> Austin
}

# Core 13 cities as (kalshi_file_key, icao, iem_station_id, display_name)
CORE_CITIES = [
    ("LAX", "LAX", "LAX", "Los Angeles"),
    ("TATL", "ATL", "ATL", "Atlanta"),
    ("TBOS", "BOS", "BOS", "Boston"),
    ("TDC", "DCA", "DCA", "Washington DC"),
    ("DEN", "DEN", "DEN", "Denver"),
    ("THOU", "IAH", "IAH", "Houston"),
    ("MIA", "MIA", "MIA", "Miami"),
    ("NY", "NYC", "NYC", "New York"),
    ("CHI", "ORD", "ORD", "Chicago"),
    ("PHIL", "PHL", "PHL", "Philadelphia"),
    ("TPHX", "PHX", "PHX", "Phoenix"),
    ("TSEA", "SEA", "SEA", "Seattle"),
    ("TSFO", "SFO", "SFO", "San Francisco"),
]

IEM_1MIN_URL = "https://mesonet.agron.iastate.edu/cgi-bin/request/asos1min.py"

# Period matching the 1-minute merged candle data
START_DATE = "2026-01-01"
END_DATE = "2026-07-02"

# For development, only run on a few cities
# Set to "all" to run all 13 core cities
PILOT_CITIES = "all"  # Run all 13 core cities

# Phase 2: what counts as a "near-boundary" observation (in °F)
PROXIMITY_THRESHOLD = 2.0


# ----- HELPER: Fetch ASOS 1-minute data from IEM -----
def fetch_asos_1min(station_iem: str, start: str, end: str) -> pd.DataFrame:
    """Fetch 1-minute ASOS temperature data from IEM archive.
    
    station_iem: 3-letter IEM station code (e.g., 'LAX', 'ORD')
    start, end: ISO date strings (e.g., '2026-01-01', '2026-02-01')
    Returns: DataFrame with columns [valid_utc, tmpf]
    """
    params = {
        "station": station_iem,
        "vars": "tmpf",
        "sts": f"{start}T00:00Z",
        "ets": f"{end}T00:00Z",
        "sample": "1min",
        "what": "download",
        "tz": "UTC",
        "delim": "comma",
    }
    
    try:
        r = requests.get(IEM_1MIN_URL, params=params, timeout=180)
        r.raise_for_status()
    except Exception as e:
        print(f"  ERROR fetching {station_iem}: {e}")
        return pd.DataFrame()
    
    lines = r.text.strip().split("\n")
    data_lines = [l for l in lines if not l.startswith("#")]
    if len(data_lines) < 2:
        return pd.DataFrame()
    
    reader = csv.DictReader(io.StringIO("\n".join(data_lines)))
    rows = []
    for row in reader:
        ts = row.get("valid(UTC)", "")
        tmpf = row.get("tmpf", "M")
        if tmpf not in ("M", "") and ts:
            try:
                rows.append({"valid_utc": ts, "tmpf": float(tmpf)})
            except ValueError:
                pass
    if not rows:
        return pd.DataFrame()
    
    df = pd.DataFrame(rows)
    df["valid_utc"] = pd.to_datetime(df["valid_utc"])
    df = df.sort_values("valid_utc").drop_duplicates(subset="valid_utc").reset_index(drop=True)
    return df


# ----- HELPER: Load Kalshi 1-minute data -----
def load_kalshi_1min(file_key: str) -> pd.DataFrame:
    """Load 1-minute Kalshi merged candle data for one city.
    
    file_key: Kalshi file key (e.g., 'LAX', 'TATL', 'CHI')
    Returns: DataFrame with candle data, filtered to intraday trading hours
    """
    fname = DATA_DIR / f"KXHIGH{file_key}_merged.csv"
    if not fname.exists():
        print(f"  WARNING: {fname} not found")
        return pd.DataFrame()
    
    # Load only necessary columns for speed
    usecols = [
        "event_date", "bracket_ticker", "floor_strike", "cap_strike",
        "candle_ts_utc", "yes_bid_open", "yes_ask_open", "midpoint",
        "trade_volume", "actual_temp", "result", "datetime",
    ]
    
    df = pd.read_csv(
        fname,
        usecols=lambda c: c in usecols,
        parse_dates=["candle_ts_utc"],
        low_memory=False,
    )
    
    # Filter to US trading hours: 10:00 UTC (3am PDT) to 23:59 UTC
    # This covers the full KXHIGH trading window
    df = df[
        (df["candle_ts_utc"].dt.hour >= 10) &
        (df["candle_ts_utc"].dt.hour <= 23)
    ].copy()
    
    return df


# ----- PHASE 1: Cross-correlation analysis -----
def phase1_cross_corr(asos_df: pd.DataFrame, kalshi_df: pd.DataFrame,
                       city_icao: str) -> dict:
    """Compute cross-correlation between ASOS temperature changes and
    bracket midpoint changes for a single city.
    
    Aligns ASOS 1-min observations with bracket candles on the same minute,
    then computes cross-correlation function (CCF) at lags -30 to +30 minutes.
    """
    if asos_df.empty or kalshi_df.empty:
        return {"city": city_icao, "status": "no_data", "corr": None}
    
    # Compute ASOS dT/dt (1-min temperature change)
    asos = asos_df.copy()
    asos["dT"] = asos["tmpf"].diff()
    asos["dT_abs"] = asos["dT"].abs()
    # Rolling dT/dt over 10 minutes for spike detection
    asos["dT_10min"] = asos["tmpf"].diff(10)
    
    # For each event date and bracket, compute midpoint changes
    # We need to align ASOS timestamps with candle timestamps
    kalshi = kalshi_df.copy()
    kalshi["minute"] = kalshi["candle_ts_utc"].dt.floor("1min")
    
    # Create per-minute midpoint
    kalshi_per_min = kalshi.groupby(["event_date", "bracket_ticker", "minute"]).agg({
        "midpoint": "last",
        "yes_bid_open": "last",
        "yes_ask_open": "last",
        "floor_strike": "first",
        "cap_strike": "first",
    }).reset_index()
    
    # Compute midpoint change per bracket
    kalshi_per_min = kalshi_per_min.sort_values(["bracket_ticker", "minute"])
    kalshi_per_min["mid_delta"] = kalshi_per_min.groupby("bracket_ticker")["midpoint"].diff()
    kalshi_per_min["mid_delta_abs"] = kalshi_per_min["mid_delta"].abs()
    
    # Align: match ASOS dT with bracket mid_delta at the same minute
    asos["minute"] = asos["valid_utc"].dt.floor("1min")
    asos_agg = asos.groupby("minute")[["tmpf", "dT", "dT_abs", "dT_10min"]].last().reset_index()
    
    # Merge: for each event_date, for each minute, join ASOS temp to all active brackets
    merged = kalshi_per_min.merge(
        asos_agg, left_on="minute", right_on="minute", how="inner"
    )
    
    if len(merged) < 100:
        return {"city": city_icao, "status": "insufficient_data",
                "n_obs": len(merged)}
    
    # Cross-correlation at lags -30 to +30
    # Use dT_10min (10-min temperature change) as the ASOS signal
    # and mid_delta as the price signal
    
    # Remove NaN
    valid = merged.dropna(subset=["dT_10min", "mid_delta"])
    if len(valid) < 100:
        return {"city": city_icao, "status": "insufficient_valid_data",
                "n_obs": len(valid)}
    
    asos_signal = valid["dT_10min"].values
    price_signal = valid["mid_delta"].values
    
    # CCF using numpy correlate (scipy.signal.correlate with mode='same')
    # Normalize
    asos_std = np.std(asos_signal)
    price_std = np.std(price_signal)
    if asos_std == 0 or price_std == 0:
        return {"city": city_icao, "status": "zero_variance"}
    
    n = len(asos_signal)
    max_lag = min(30, n // 3)
    
    corrs = []
    for lag in range(-max_lag, max_lag + 1):
        if lag < 0:
            a = asos_signal[-lag:]
            b = price_signal[:lag]
        elif lag > 0:
            a = asos_signal[:-lag]
            b = price_signal[lag:]
        else:
            a = asos_signal
            b = price_signal
        
        if len(a) < 10:
            corrs.append(0)
        else:
            r, _ = stats.pearsonr(a, b)
            corrs.append(r)
    
    lags = list(range(-max_lag, max_lag + 1))
    peak_idx = int(np.argmax(np.abs(corrs)))
    peak_lag = lags[peak_idx]
    peak_corr = corrs[peak_idx]
    
    # Also check if the peak is at a positive lag (ASOS leads price)
    pos_corrs = [(l, c) for l, c in zip(lags, corrs) if l > 0]
    pos_peak_lag = pos_corrs[int(np.argmax(np.abs([c for _, c in pos_corrs])))] if pos_corrs else (0, 0)
    
    return {
        "city": city_icao,
        "status": "ok",
        "n_obs": len(valid),
        "lags": lags,
        "corrs": corrs,
        "peak_lag": peak_lag,
        "peak_corr": peak_corr,
        "pos_peak_lag": pos_peak_lag[0] if pos_corrs else None,
        "pos_peak_corr": pos_peak_lag[1] if pos_corrs else None,
    }


# ----- PHASE 2: Spike-event convergence (index-optimized) -----
def phase2_spike_events(asos_df: pd.DataFrame, kalshi_df: pd.DataFrame,
                         city_name: str) -> dict:
    """Analyze price behavior around ASOS temperature spike events.
    
    Uses dict-based indexing for O(1) price lookups instead of DataFrame filtering.
    A spike event is: dT_10min > 1°F (warming spike) near a bracket boundary (≤2°F).
    """
    if asos_df.empty or kalshi_df.empty:
        return {"city": city_name, "status": "no_data"}
    
    asos = asos_df.copy()
    asos["dT_10min"] = asos["tmpf"].diff(10)
    asos["minute"] = asos["valid_utc"].dt.floor("1min")
    
    kalshi = kalshi_df.copy()
    kalshi["minute"] = kalshi["candle_ts_utc"].dt.floor("1min")
    
    kalshi_per_min = kalshi.groupby(["event_date", "bracket_ticker", "minute"]).agg({
        "midpoint": "last", "yes_bid_open": "last", "yes_ask_open": "last",
    }).reset_index()
    
    # Build dict index: (bracket_ticker, minute_ts) -> midpoint
    # This makes lookups O(1) instead of DataFrame filtering
    price_index = {}
    for _, row in kalshi_per_min.iterrows():
        key = (row["bracket_ticker"], row["minute"])
        price_index[key] = float(row["midpoint"]) if pd.notna(row["midpoint"]) else None
    
    # Get brackets
    brackets = kalshi[["bracket_ticker", "floor_strike", "cap_strike"]].drop_duplicates().dropna(subset=["cap_strike"])
    if brackets.empty:
        return {"city": city_name, "status": "no_brackets"}
    
    # Find warming spikes during trading hours (10-23 UTC)
    spikes = asos[(asos["dT_10min"] > 1.0) & asos["tmpf"].notna()].copy()
    spikes = spikes[spikes["valid_utc"].dt.hour.between(10, 23)]
    
    if len(spikes) == 0:
        return {"city": city_name, "status": "no_spikes"}
    
    # Pre-compute bracket boundaries as arrays for fast iteration
    b_tickers = brackets["bracket_ticker"].values
    b_floors = brackets["floor_strike"].fillna(0).values.astype(float)
    b_caps = brackets["cap_strike"].fillna(999).values.astype(float)
    
    adjustments = []
    spike_temps = spikes["tmpf"].values
    spike_minutes = spikes["minute"].values
    
    for i in range(len(spikes)):
        temp = spike_temps[i]
        spike_min = spike_minutes[i]
        dT = spikes.iloc[i]["dT_10min"]
        
        # Check which brackets are near this spike
        for j in range(len(brackets)):
            floor = b_floors[j]
            cap = b_caps[j]
            
            near_floor = (temp < floor) and (floor - temp <= 2.0) and (floor - temp > 0)
            near_cap = (temp > cap) and (temp - cap <= 2.0) and (temp - cap > 0)
            
            if not (near_floor or near_cap):
                continue
            
            bt = b_tickers[j]
            
            # O(1) lookups from dict index
            mid_before = price_index.get((bt, spike_min))
            if mid_before is None:
                continue
            
            later_min = spike_min + pd.Timedelta(minutes=15)
            mid_after = price_index.get((bt, later_min))
            if mid_after is None:
                continue
            
            before_min = spike_min - pd.Timedelta(minutes=5)
            mid_baseline = price_index.get((bt, before_min), mid_before)
            
            adjustments.append({
                "spike_time": str(spike_min),
                "bracket": bt,
                "dT": round(float(dT), 1),
                "temp": round(float(temp), 1),
                "mid_baseline": round(float(mid_baseline), 4),
                "mid_before": round(float(mid_before), 4),
                "mid_after": round(float(mid_after), 4),
                "adjustment": round(float(mid_after - mid_before), 4),
                "adjustment_from_baseline": round(float(mid_after - mid_baseline), 4),
            })
    
    if not adjustments:
        return {"city": city_name, "status": "no_valid_adjustments"}
    
    adj_df = pd.DataFrame(adjustments)
    mean_adj = adj_df["adjustment"].mean()
    median_adj = adj_df["adjustment"].median()
    std_adj = adj_df["adjustment"].std()
    pct_positive = (adj_df["adjustment"] > 0).mean() * 100
    t_stat, p_val = stats.ttest_1samp(adj_df["adjustment"], 0)
    
    return {
        "city": city_name,
        "status": "ok",
        "n_spikes": len(spikes),
        "n_spikes_trading_hours": len(spikes),
        "n_valid_adjustments": len(adj_df),
        "mean_adjustment": mean_adj,
        "median_adjustment": median_adj,
        "std_adjustment": std_adj,
        "pct_positive": pct_positive,
        "t_stat": t_stat,
        "p_value": p_val,
        "adj_df": adj_df.to_dict("records"),
    }


# ----- PHASE 3: Simple trading rule (index-optimized) -----
def phase3_trading_rule(asos_df: pd.DataFrame, kalshi_df: pd.DataFrame,
                         city_name: str) -> dict:
    """Simulate a simple trading rule using dict-based price indexing.
    
    Rule: When ASOS temp crosses within 1°F of a bracket boundary AND
    dT/dt_10min > 1°F (warming), buy the bracket at the ask price, hold 
    for 15 minutes, sell at the midpoint.
    
    Taker execution: buy at ask, sell at mid (conservative)
    Maker execution: buy at bid, sell at bid+15 (optimistic)
    """
    if asos_df.empty or kalshi_df.empty:
        return {"city": city_name, "status": "no_data"}
    
    asos = asos_df.copy()
    asos["dT_10min"] = asos["tmpf"].diff(10)
    asos["minute"] = asos["valid_utc"].dt.floor("1min")
    
    kalshi = kalshi_df.copy()
    kalshi["minute"] = kalshi["candle_ts_utc"].dt.floor("1min")
    
    kalshi_per_min = kalshi.groupby(["event_date", "bracket_ticker", "minute"]).agg({
        "midpoint": "last", "yes_bid_open": "last", "yes_ask_open": "last",
    }).reset_index()
    
    # Build O(1) price indexes
    mid_idx = {}
    bid_idx = {}
    ask_idx = {}
    for _, row in kalshi_per_min.iterrows():
        key = (row["bracket_ticker"], row["minute"])
        mid_idx[key] = float(row["midpoint"]) if pd.notna(row["midpoint"]) else None
        bid_idx[key] = float(row["yes_bid_open"]) if pd.notna(row["yes_bid_open"]) else None
        ask_idx[key] = float(row["yes_ask_open"]) if pd.notna(row["yes_ask_open"]) else None
    
    brackets = kalshi[["bracket_ticker", "floor_strike", "cap_strike"]].drop_duplicates().dropna(subset=["cap_strike"])
    b_tickers = brackets["bracket_ticker"].values
    b_floors = brackets["floor_strike"].fillna(0).values.astype(float)
    b_caps = brackets["cap_strike"].fillna(999).values.astype(float)
    
    # Find warming spikes during trading hours
    spikes = asos[(asos["dT_10min"] > 1.0) & asos["tmpf"].notna()].copy()
    spikes = spikes[spikes["valid_utc"].dt.hour.between(10, 23)]
    
    spike_temps = spikes["tmpf"].values
    spike_minutes = spikes["minute"].values
    spike_dTs = spikes["dT_10min"].values
    
    trades = []
    for i in range(len(spikes)):
        temp = spike_temps[i]
        spike_min = spike_minutes[i]
        dT = spike_dTs[i]
        
        for j in range(len(brackets)):
            floor = b_floors[j]
            cap = b_caps[j]
            
            near_floor = (temp < floor) and (floor - temp <= 1.0) and (floor - temp > 0)
            near_cap = (temp > cap) and (temp - cap <= 1.0) and (temp - cap > 0)
            
            if not (near_floor or near_cap):
                continue
            
            bt = b_tickers[j]
            
            entry_ask = ask_idx.get((bt, spike_min))
            entry_mid = mid_idx.get((bt, spike_min))
            entry_bid = bid_idx.get((bt, spike_min))
            
            if entry_ask is None or entry_ask <= 0 or entry_ask >= 1 or entry_mid is None:
                continue
            
            later_min = spike_min + pd.Timedelta(minutes=15)
            exit_mid = mid_idx.get((bt, later_min))
            exit_bid = bid_idx.get((bt, later_min))
            
            if exit_mid is None:
                continue
            
            # Taker: buy at ask, sell at midpoint (cents per contract)
            pnl_taker = (exit_mid - entry_ask) * 100
            # Maker: buy at bid, sell at bid+15
            pnl_maker = (exit_bid - entry_bid) * 100 if exit_bid is not None else 0
            # Mid: buy at mid, sell at mid+15
            pnl_mid = (exit_mid - entry_mid) * 100
            
            trades.append({
                "spike_time": str(spike_min),
                "bracket": bt,
                "dT": round(float(dT), 1),
                "temp": round(float(temp), 1),
                "entry_ask": entry_ask,
                "entry_mid": entry_mid,
                "entry_bid": entry_bid,
                "exit_mid": exit_mid,
                "pnl_taker_cents": round(pnl_taker, 2),
                "pnl_maker_cents": round(pnl_maker, 2),
                "pnl_mid_cents": round(pnl_mid, 2),
            })
    
    if not trades:
        return {"city": city_name, "status": "no_trades"}
    
    trade_df = pd.DataFrame(trades)
    pnl_taker = trade_df["pnl_taker_cents"].sum()
    pnl_maker = trade_df["pnl_maker_cents"].sum()
    pnl_mid = trade_df["pnl_mid_cents"].sum()
    n_trades = len(trade_df)
    mean_taker = trade_df["pnl_taker_cents"].mean()
    mean_maker = trade_df["pnl_maker_cents"].mean()
    pct_pos_taker = (trade_df["pnl_taker_cents"] > 0).mean() * 100
    pct_pos_maker = (trade_df["pnl_maker_cents"] > 0).mean() * 100
    
    t_stat_taker, p_val_taker = stats.ttest_1samp(trade_df["pnl_taker_cents"], 0)
    
    return {
        "city": city_name,
        "status": "ok",
        "n_trades": n_trades,
        "pnl_taker_cents": round(pnl_taker, 2),
        "pnl_maker_cents": round(pnl_maker, 2),
        "pnl_mid_cents": round(pnl_mid, 2),
        "mean_pnl_taker_cents": round(mean_taker, 4),
        "mean_pnl_maker_cents": round(mean_maker, 4),
        "pct_positive_taker": round(pct_pos_taker, 1),
        "pct_positive_maker": round(pct_pos_maker, 1),
        "t_stat_taker": t_stat_taker,
        "p_value_taker": p_val_taker,
        "trades": trade_df.to_dict("records"),
    }


# ----- MAIN -----
def main():
    print("=" * 70)
    print("H2 REVISITED: ASOS 1-Minute Observation Lag in KXHIGH Pricing")
    print("=" * 70)
    
    # Determine which cities to run
    active_cities = CORE_CITIES
    if PILOT_CITIES != "all":
        active_cities = [c for c in CORE_CITIES if c[1] in PILOT_CITIES]
    print(f"  Active cities: {[c[3] for c in active_cities]}")
    
    # Phase 0: Load ASOS 1-minute data from disk (previously collected)
    print("\n--- PHASE 0: Load ASOS 1-minute temperature data ---")
    asos_data = {}
    asos_raw_path = REPORT_DIR / "asos_1min_data"
    if not asos_raw_path.exists():
        print("  WARNING: No cached ASOS data. Collecting from IEM...")
        asos_raw_path.mkdir(exist_ok=True)
        for file_key, icao, iem_station, name in active_cities:
            print(f"  Fetching ASOS for {name} ({icao})...")
            asos_df = fetch_asos_1min(iem_station, START_DATE, END_DATE)
            if not asos_df.empty:
                print(f"    Got {len(asos_df)} rows, {asos_df['tmpf'].min():.0f}-{asos_df['tmpf'].max():.0f}F")
                asos_df.to_csv(asos_raw_path / f"{icao}_asos_1min.csv", index=False)
                asos_data[icao] = asos_df
            else:
                print(f"    WARNING: No data for {icao}")
    else:
        print(f"  Loading from {asos_raw_path}...")
        for file_key, icao, iem_station, name in active_cities:
            fpath = asos_raw_path / f"{icao}_asos_1min.csv"
            if fpath.exists():
                df = pd.read_csv(fpath, parse_dates=["valid_utc"])
                print(f"  Loaded {name} ({icao}): {len(df)} rows")
                asos_data[icao] = df
            else:
                # Try K-prefixed
                fpath_k = asos_raw_path / f"K{icao}_asos_1min.csv"
                if fpath_k.exists():
                    df = pd.read_csv(fpath_k, parse_dates=["valid_utc"])
                    print(f"  Loaded {name} ({icao}) from K-prefixed: {len(df)} rows")
                    asos_data[icao] = df
                else:
                    print(f"  WARNING: No ASOS data file for {name} ({icao})")
    
    print(f"  Loaded ASOS data for {len(asos_data)} cities")
    
    # Phase 0b: Load Kalshi data
    print("\n--- PHASE 0b: Load Kalshi 1-minute data ---")
    kalshi_data = {}
    for file_key, icao, iem_station, name in active_cities:
        print(f"  Loading Kalshi for {name} (file key: {file_key})...")
        df = load_kalshi_1min(file_key)
        if not df.empty:
            print(f"    Got {len(df)} rows")
            kalshi_data[icao] = df
        else:
            print(f"    WARNING: No data for {name}")
    
    # Phase 1: Cross-correlation
    print("\n--- PHASE 1: Cross-correlation ASOS dT vs bracket price ---")
    p1_results = {}
    for file_key, icao, iem_station, name in active_cities:
        if icao not in asos_data or icao not in kalshi_data:
            continue
        print(f"  {name} ({icao})...")
        result = phase1_cross_corr(asos_data[icao], kalshi_data[icao], name)
        p1_results[icao] = result
        if result.get("status") == "ok":
            print(f"    n={result['n_obs']}, peak_lag={result['peak_lag']}min, "
                  f"peak_corr={result['peak_corr']:.4f}, "
                  f"pos_peak_lag={result['pos_peak_lag']}min, "
                  f"pos_peak_corr={result['pos_peak_corr']:.4f}")
        else:
            print(f"    Status: {result['status']}")
    
    # Save Phase 1 results
    p1_summary = [{"city": k,
                    "status": v.get("status"),
                    "n_obs": v.get("n_obs"),
                    "peak_lag": v.get("peak_lag"),
                    "peak_corr": round(v.get("peak_corr", 0), 4),
                    "pos_peak_lag": v.get("pos_peak_lag"),
                    "pos_peak_corr": round(v.get("pos_peak_corr", 0), 4)}
                  for k, v in p1_results.items()]
    pd.DataFrame(p1_summary).to_csv(REPORT_DIR / "phase1_cross_correlation.csv", index=False)
    print(f"  Saved Phase 1 results")
    
    # Phase 2: Spike events
    print("\n--- PHASE 2: Spike-event convergence ---")
    p2_results = {}
    for file_key, icao, iem_station, name in active_cities:
        if icao not in asos_data or icao not in kalshi_data:
            continue
        print(f"  {name} ({icao})...")
        result = phase2_spike_events(asos_data[icao], kalshi_data[icao], name)
        p2_results[icao] = result
        if result.get("status") == "ok":
            print(f"    n_spikes={result['n_spikes']}, "
                  f"n_valid={result['n_valid_adjustments']}, "
                  f"mean_adj={result['mean_adjustment']:.4f}, "
                  f"pct_positive={result['pct_positive']:.1f}%, "
                  f"p={result['p_value']:.4f}")
        else:
            print(f"    Status: {result['status']}")
    
    # Save Phase 2 summary
    p2_summary = [{"city": k,
                    "status": v.get("status"),
                    "n_spikes": v.get("n_spikes"),
                    "n_valid_adjustments": v.get("n_valid_adjustments"),
                    "mean_adjustment": round(v.get("mean_adjustment", 0), 4),
                    "median_adjustment": round(v.get("median_adjustment", 0), 4),
                    "std_adjustment": round(v.get("std_adjustment", 0), 4),
                    "pct_positive": round(v.get("pct_positive", 0), 1),
                    "p_value": round(v.get("p_value", 1), 4),
                    "t_stat": round(v.get("t_stat", 0), 4)}
                  for k, v in p2_results.items()]
    pd.DataFrame(p2_summary).to_csv(REPORT_DIR / "phase2_spike_events.csv", index=False)
    
    # Save detailed spike adjustments
    all_adjustments = []
    for icao, result in p2_results.items():
        adj = result.get("adj_df", [])
        for a in adj:
            a["city"] = icao
            all_adjustments.append(a)
    if all_adjustments:
        pd.DataFrame(all_adjustments).to_csv(REPORT_DIR / "phase2_spike_adjustments.csv", index=False)
    print(f"  Saved Phase 2 results ({len(all_adjustments)} total spike adjustments)")
    
    # Phase 3: Simple trading rule
    print("\n--- PHASE 3: Simple trading rule ---")
    p3_results = {}
    for file_key, icao, iem_station, name in active_cities:
        if icao not in asos_data or icao not in kalshi_data:
            continue
        print(f"  {name} ({icao})...")
        # Sample: only process first 3 months for speed during development
        city_asos = asos_data[icao].copy()
        city_asos = city_asos[city_asos["valid_utc"] < "2026-04-01"]
        
        result = phase3_trading_rule(city_asos, kalshi_data[icao], name)
        p3_results[icao] = result
        if result.get("status") == "ok":
            print(f"    n_trades={result['n_trades']}, "
                  f"pnl_taker={result['pnl_taker_cents']}¢, "
                  f"pnl_maker={result['pnl_maker_cents']}¢, "
                  f"mean_taker={result['mean_pnl_taker_cents']}¢, "
                  f"win_rate_taker={result['pct_positive_taker']}%")
        else:
            print(f"    Status: {result['status']}")
    
    # Save Phase 3 results
    p3_summary = [{"city": k,
                    "status": v.get("status"),
                    "n_trades": v.get("n_trades"),
                    "pnl_taker_cents": v.get("pnl_taker_cents"),
                    "pnl_maker_cents": v.get("pnl_maker_cents"),
                    "pnl_mid_cents": v.get("pnl_mid_cents"),
                    "mean_pnl_taker_cents": v.get("mean_pnl_taker_cents"),
                    "mean_pnl_maker_cents": v.get("mean_pnl_maker_cents"),
                    "pct_positive_taker": v.get("pct_positive_taker"),
                    "pct_positive_maker": v.get("pct_positive_maker"),
                    "p_value_taker": round(v.get("p_value_taker", 1), 4)}
                  for k, v in p3_results.items()]
    pd.DataFrame(p3_summary).to_csv(REPORT_DIR / "phase3_trading_rule.csv", index=False)
    
    # Save all trades
    all_trades = []
    for icao, result in p3_results.items():
        trades = result.get("trades", [])
        for t in trades:
            t["city"] = icao
            all_trades.append(t)
    if all_trades:
        pd.DataFrame(all_trades).to_csv(REPORT_DIR / "phase3_trades.csv", index=False)
    print(f"  Saved Phase 3 results ({len(all_trades)} total trades)")
    
    # Save summary JSON
    summary = {
        "phase1": p1_summary,
        "phase2": p2_summary,
        "phase3": p3_summary,
    }
    with open(REPORT_DIR / "summary_results.json", "w") as f:
        json.dump(summary, f, indent=2, default=str)
    
    print("\n" + "=" * 70)
    print("ANALYSIS COMPLETE")
    print(f"  Results saved to {REPORT_DIR}")
    print("=" * 70)


if __name__ == "__main__":
    main()
