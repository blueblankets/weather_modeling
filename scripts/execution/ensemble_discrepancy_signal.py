"""
ensemble_discrepancy_signal.py
================================
Live ensemble discrepancy signal for the paper trading scanner.

Fetches multi-model weather forecasts from Open-Meteo API for each city,
computes the 4-model ridge ensemble prediction, estimates the market's
implied temperature (mu_k) from live bracket prices, and generates a
trading signal when the ensemble substantially disagrees with the market.

Signal logic:
  - If ensemble_pred > mu_k by > 1.5F (market too cold): buy warm-side tails
  - If mu_k > ensemble_pred by > 1.5F (market too warm): sell warm-side tails
  - Only triggers for significant cities (where ensemble has best accuracy)

Usage:
  from scripts.execution.ensemble_discrepancy_signal import compute_ensemble_signal
"""

import sys, json, time, math
from pathlib import Path
from datetime import datetime, timezone

try:
    import requests
except ImportError:
    requests = None

ROOT = Path(__file__).resolve().parent.parent.parent

# Station -> lat/lon for Open-Meteo
STATION_COORDS = {
    'KLAX': (33.94, -118.41),
    'KNYC': (40.78, -73.97),
    'KORD': (41.98, -87.90),
    'KMIA': (25.79, -80.29),
    'KDEN': (39.86, -104.67),
    'KPHL': (39.87, -75.24),
    'KHOU': (29.99, -95.34),
    'KATL': (33.64, -84.43),
    'KSEA': (47.45, -122.31),
    'KPHX': (33.43, -112.02),
    'KBOS': (42.36, -71.01),
    'KDCA': (38.85, -77.04),
    'KSFO': (37.62, -122.38),
}

# Map series_ticker -> nws_station
SERIES_TO_STATION = {
    # High-temp series (KXHIGH*)
    'KXHIGHTPHX': 'KPHX',
    'KXHIGHLAX': 'KLAX',
    'KXHIGHTHOU': 'KHOU',
    'KXHIGHMIA': 'KMIA',
    'KXHIGHTMIN': None,    # no Open-Meteo data
    'KXHIGHTLV': None,     # no Open-Meteo data
    # Low-temp series (KXLOWT*)
    'KXLOWTLAX': 'KLAX',
    'KXLOWTCHI': 'KORD',
    'KXLOWTSFO': 'KSFO',
}
# All three LOWT cities have Open-Meteo data and ridge coefficients.

# Load ridge coefficients
RIDGE_COEF_PATH = ROOT / "strategies" / "weather_modeling" / "ridge_coefficients_4model.json"
_ridge_coefs = None


def load_ridge_coefficients():
    global _ridge_coefs
    if _ridge_coefs is not None:
        return _ridge_coefs
    if not RIDGE_COEF_PATH.exists():
        print(f"WARNING: Ridge coefficients not found at {RIDGE_COEF_PATH}")
        _ridge_coefs = {}
        return _ridge_coefs
    with open(RIDGE_COEF_PATH) as f:
        _ridge_coefs = json.load(f)
    return _ridge_coefs


def fetch_forecast_models(station):
    """Fetch GFS, ICON, GEM, ECMWF IFS025 from Open-Meteo API.
    
    Returns dict of {model_name: temp_f} or None on failure.
    Uses the archived daily max for today+1 (the forecast horizon).
    """
    coords = STATION_COORDS.get(station)
    if coords is None:
        return None
    
    lat, lon = coords
    
    # Get today's date and tomorrow for the forecast horizon
    # KXHIGH events close at 12:00 UTC = daily high for that day
    # The relevant forecast is the daily max forecast for closing day
    # Open-Meteo archive API has historical forecasts; for live we use standard API
    url = "https://api.open-meteo.com/v1/forecast"
    params = {
        'latitude': lat,
        'longitude': lon,
        'daily': 'temperature_2m_max',
        'models': 'gfs_seamless,icon_global,gem_global,ecmwf_ifs025',
        'timezone': 'GMT',
        'forecast_days': 3,  # today + 2 days
        'forecast_hours': None,
    }
    
    try:
        r = requests.get(url, params=params, timeout=15)
        if r.status_code != 200:
            return None
        data = r.json()
        if 'daily' not in data:
            return None
        
        times = data['daily'].get('time', [])
        if len(times) < 2:
            return None
        
        # Today's forecast (index 0) - this is the today-soon-to-close event
        # Index 1 is tomorrow's
        idx = 0  # today's max
        
        # Extract temps in C and convert to F
        models_c = {
            'gfs': data['daily'].get('temperature_2m_max_gfs_seamless', [None]*len(times)),
            'icon': data['daily'].get('temperature_2m_max_icon_global', [None]*len(times)),
            'gem': data['daily'].get('temperature_2m_max_gem_global', [None]*len(times)),
            'ecmwf': data['daily'].get('temperature_2m_max_ecmwf_ifs025', [None]*len(times)),
        }
        
        result = {}
        for name, temps in models_c.items():
            if idx < len(temps) and temps[idx] is not None:
                result[name] = temps[idx] * 9/5 + 32  # C -> F
        
        return result
    except Exception as e:
        print(f"    [ENSEMBLE] API error for {station}: {e}")
        return None


def compute_ridge4_pred(model_temps, station):
    """Apply per-city ridge coefficients to model temperatures.
    
    model_temps: dict of {model_name: temp_f}
    Returns: (ridge_pred_f, n_models_used) or (None, 0)
    """
    coefs = load_ridge_coefficients()
    if station not in coefs:
        return None, 0
    
    coef = coefs[station]
    
    # Build feature vector: [gfs, icon, gem, ecmwf]
    required = ['gfs', 'icon', 'gem', 'ecmwf']
    values = []
    for m in required:
        v = model_temps.get(m)
        if v is None:
            return None, 0  # need all 4 for live ridge
        values.append(v)
    
    pred = (values[0] * coef['gfs']
            + values[1] * coef['icon']
            + values[2] * coef['gem']
            + values[3] * coef['ecmwf']
            + coef['intercept'])
    
    return pred, 4


def estimate_mu_k_from_brackets(ranked_brackets):
    """Estimate market-implied temperature (mu_k) from ranked bracket prices.
    
    Uses the same logic as paper_tail_seller.py's estimate_mu_k_from_brackets.
    R1 (highest midpoint bracket) defines the most likely temperature.
    
    Ticker format:
      - Greater: KXHIGHLAX-26JAN01-T68  → mu_k ≈ 68.5
      - Between: KXHIGHLAX-26JAN01-B67.5 → mu_k ≈ 67.5
    
    Args:
        ranked_brackets: list of bracket dicts sorted by midpoint descending
    
    Returns: mu_k (float) or None if can't determine
    """
    if not ranked_brackets:
        return None
    
    r1 = ranked_brackets[0]
    ticker = r1.get('ticker', '')
    if not ticker:
        return None
    
    try:
        suffix = ticker.rsplit('-', 1)[-1]
        
        if suffix.startswith('B'):
            # Between bracket: center at the B value
            val = float(suffix[1:])
            return val
        
        elif suffix.startswith('T'):
            # Greater bracket: center just above the threshold
            val = float(suffix[1:])
            return val + 0.5
        
        return None
    except (ValueError, IndexError):
        return None


def compute_ensemble_signal(series_ticker, ranked_brackets):
    """Main entry point: compute ensemble discrepancy signal for an event.
    
    Args:
        series_ticker: e.g. 'KXHIGHTPHX'
        ranked_brackets: list of bracket dicts from rank_brackets()
    
    Returns:
        list of signal dicts (same format as evaluate_signals output),
        or empty list if no signal.
    """
    station = SERIES_TO_STATION.get(series_ticker)
    if station is None:
        return []  # no model data for this city
    
    # Fetch live model forecasts
    model_temps = fetch_forecast_models(station)
    if model_temps is None:
        return []
    
    # Compute ridge4 prediction
    ridge_pred, n_models = compute_ridge4_pred(model_temps, station)
    if ridge_pred is None:
        return []
    
    # Estimate mu_k from bracket prices
    mu_k = estimate_mu_k_from_brackets(ranked_brackets)
    if mu_k is None:
        return []
    
    # Compute discrepancy
    disc = ridge_pred - mu_k  # positive = ensemble says warmer than market
    
    # Thresholds from research: 
    # When disc < -1.5F (market too warm), market error averages -1.57F
    # When disc > 1.5F (market too cold), market error averages +1.04F
    # Best signal on warm-side overpricing: disc < -1.5F → sell warm tails
    
    signals = []
    now = datetime.now(timezone.utc)
    
    # Check for stale bid on R1 (is market's center stale?)
    r1 = ranked_brackets[0] if ranked_brackets else {}
    r1_vol = r1.get('volume', 0)
    r1_vol_24h = r1.get('volume_24h', 0)
    
    if disc < -1.5:
        # Market too warm → sell warm-side (greater) tails
        for b in ranked_brackets:
            rank = b['rank']
            # Only trigger on R3+ brackets (tail)
            if rank < 3:
                continue
            bid = b.get('yes_bid', 0)
            if bid is None or bid <= 0:
                continue
            
            # The "greater" brackets (warm side) are those above R1
            higher_ranks = [x for x in ranked_brackets if x['rank'] < rank]
            r1_strike_type = r1.get('strike_type', '')
            
            # We want to sell warm-side brackets (greater-than brackets at high ranks)
            # Check ticker for 'T' (greater) vs 'B' (between) vs 'L' (less)
            signals.append({
                'signal_name': 'ENSEMBLE_DISCREPANCY',
                'series_ticker': series_ticker,
                'event_ticker': '',  # filled by caller
                'bracket_ticker': b['ticker'],
                'rank': rank,
                'bid_price': bid,
                'ask_price': b.get('yes_ask', 0),
                'volume': b.get('volume', 0),
                'vol_24h': b.get('volume_24h', 0),
                'city': '',  # filled by caller
                'reason': (f"Ensemble disc={disc:.1f}F (mkt too warm). "
                          f"Ridge4={ridge_pred:.1f}F mkt={mu_k:.1f}F. "
                          f"Sell R{rank} warm-side tail."),
                'stale_bid': False,
                'timestamp_utc': now.isoformat(),
                'ensemble_disc': round(disc, 2),
                'ridge_pred': round(ridge_pred, 2),
                'mu_k': round(mu_k, 2),
                'n_models': n_models,
            })
    
    elif disc > 1.5:
        # Market too cold → buy warm-side (greater) tails
        for b in ranked_brackets:
            rank = b['rank']
            if rank < 3:
                continue
            bid = b.get('yes_bid', 0)
            if bid is None or bid <= 0:
                continue
            
            signals.append({
                'signal_name': 'ENSEMBLE_DISCREPANCY',
                'series_ticker': series_ticker,
                'event_ticker': '',
                'bracket_ticker': b['ticker'],
                'rank': rank,
                'bid_price': bid,
                'ask_price': b.get('yes_ask', 0),
                'volume': b.get('volume', 0),
                'vol_24h': b.get('volume_24h', 0),
                'city': '',
                'reason': (f"Ensemble disc={disc:.1f}F (mkt too cold). "
                          f"Ridge4={ridge_pred:.1f}F mkt={mu_k:.1f}F. "
                          f"Buy R{rank} warm-side tail."),
                'stale_bid': False,
                'timestamp_utc': now.isoformat(),
                'ensemble_disc': round(disc, 2),
                'ridge_pred': round(ridge_pred, 2),
                'mu_k': round(mu_k, 2),
                'n_models': n_models,
            })
    
    return signals


def verify_ensemble_signal(series_ticker='KXHIGHTPHX', nws_station='KPHX'):
    """One-shot test: fetch ensemble and model forecast, print results."""
    print(f"\n{'='*60}")
    print(f"ENSEMBLE DISCREPANCY SIGNAL TEST: {series_ticker} ({nws_station})")
    print(f"{'='*60}")
    
    # Fetch forecast
    model_temps = fetch_forecast_models(nws_station)
    if model_temps:
        print(f"Model temps (F):")
        for name, temp in model_temps.items():
            print(f"  {name}: {temp:.1f}F")
        
        pred, n = compute_ridge4_pred(model_temps, nws_station)
        if pred:
            print(f"Ridge4 prediction: {pred:.1f}F ({n} models)")
        else:
            print(f"Ridge4 prediction: FAILED (no coefficients for {nws_station})")
    else:
        print(f"Failed to fetch forecast for {nws_station}")


if __name__ == "__main__":
    # Quick test
    for series, station in SERIES_TO_STATION.items():
        if station:
            verify_ensemble_signal(series, station)
