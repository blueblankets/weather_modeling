"""
section_c_ev_pipeline.py
========================
Section C EV Pipeline — expected value computation for bracket trading.

What this does:
  1. Reads estimated sigma per city-season from historical ensemble errors
  2. For each upcoming KXHIGH event (or from historical data):
     a. Computes Ridge ensemble predicted temperature (from 4-model forecast)
     b. Models N(ridge_pred_f, sigma) as the true temperature distribution
     c. For each bracket, P(hit) = CDF over the bracket [floor, cap]
     d. EV = P(hit) × $1.00 - current YES midpoint price
  3. Flags opportunities where |EV| > (spread + fees + safety margin)
  4. Sizes by Kelly fraction

Output:
  - Reports: strategies/weather_modeling/ev_pipeline/
  - Per-city CSV of current EV opportunities
  - Console summary of actionable trades

Usage:
  .venv/Scripts/python.exe scripts/research/section_c_ev_pipeline.py [--mode live|historical]
  .venv/Scripts/python.exe scripts/research/section_c_ev_pipeline.py --mode historical --date-start 2026-06-01

"""
import sys
import json
import math
import re
from pathlib import Path
from datetime import datetime, timezone, date, timedelta

import numpy as np
import pandas as pd
from scipy import stats

try:
    import requests
except ImportError:
    requests = None
    print("WARNING: requests not installed. Live mode disabled.", file=sys.stderr)


ROOT = Path(__file__).resolve().parent.parent.parent

# ---------------------------------------------------------------------------
# Configuration
# ---------------------------------------------------------------------------

# Gate-passing cities (Section C) — 16 active cities
# Priority 1: Southern heat cities (PHX, SATX, DAL, AUS)
# Priority 2: LV, DEN, PHIL, CHI
# Priority 3: SEA, SFO
CITIES = {
    "KLAX": ("KXHIGHLAX", 33.94, -118.41),
    "KMIA": ("KXHIGHMIA", 25.79, -80.29),
    "KATL": ("KXHIGHTATL", 33.64, -84.43),
    "KBOS": ("KXHIGHTBOS", 42.36, -71.01),
    "KDCA": ("KXHIGHTDC", 38.85, -77.04),
    "KNYC": ("KXHIGHNY", 40.71, -74.01),
    # Priority 1 — southern heat
    "KPHX": ("KXHIGHTPHX", 33.45, -112.07),
    "KSAT": ("KXHIGHTSATX", 29.42, -98.49),
    "KDAL": ("KXHIGHTDAL", 32.78, -96.80),
    "KAUS": ("KXHIGHAUS", 30.30, -97.70),
    # Priority 2
    "KLV":  ("KXHIGHTLV", 36.17, -115.14),
    "KDEN": ("KXHIGHDEN", 39.74, -104.99),
    "KPHL": ("KXHIGHPHIL", 39.95, -75.17),
    "KCHI": ("KXHIGHCHI", 41.88, -87.63),
    # Priority 3
    "KSEA": ("KXHIGHTSEA", 47.61, -122.33),
    "KSFO": ("KXHIGHTSFO", 37.77, -122.42),
}

# Sigma estimates (from section_c_sigma_estimates.json)
SIGMA_PATH = ROOT / "strategies" / "weather_modeling" / "section_c_sigma_estimates.json"

# Ridge coefficients (4-model: GFS/ICON/GEM/ECMWF) — fallback for non-gate cities
RIDGE_COEF_PATH = ROOT / "strategies" / "weather_modeling" / "ridge_coefficients_4model.json"

# SAFE feature Ridge coefficients (per-city optimal: SAFE, SAFE+ECMWF, or RAW_4MODEL)
# Used for the 7 gate-passing cities. Loaded alongside the 4-model coefficients.
SAFE_RIDGE_PATH = ROOT / "strategies" / "weather_modeling" / "ridge_coefficients_safe.json"

# Market data for historical mode
MARKET_DATA_PATH = ROOT / "data" / "processed" / "kalshi_allcities_t24h_2026_with_ground_truth.csv"

# ECMWF archive for historical ensemble predictions
ECMWF_DIR = ROOT / "data" / "external" / "ecmwf_archive"

# ACIS ground truth for historical verification
ACIS_DIR = ROOT / "data" / "external"

# Gate results (from section_c_gate_results.csv)
GATE_RESULTS_PATH = ROOT / "strategies" / "weather_modeling" / "section_c_gate_results.csv"

# Output
OUTPUT_DIR = ROOT / "strategies" / "weather_modeling" / "ev_pipeline"
OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

# EV parameters
SPREAD_THRESHOLD = 0.05       # 5 cent minimum spread (bid-ask)
KALSHI_FEE_RATE = 0.005       # 0.5% per contract (taker fee)
SAFETY_MARGIN = 0.10          # 10% safety margin on EV
MIN_EV_TO_TRADE = 0.08        # |EV| must exceed this (net of fees + margin)
KELLY_FRACTION = 0.25         # Fraction of Kelly (conservative: 25%)

# Gate filter: if True, skip cities where ensemble_advantage_vs_market is
# not convincingly positive (i.e. the ensemble predictor does not beat the
# market's pricing). Prevents trading brackets where the market knows more
# than our model.
USE_GATE_FILTER = True

# Open-Meteo Ridge coefficients for KSFO, KPHX, KSEA (SAFE+ECMWF+OM)
OPENMETEO_RIDGE_PATH = ROOT / "strategies" / "weather_modeling" / "ridge_coefficients_openmeteo.json"

# Open-Meteo forecast API (hourly data — needed for OM feature computation)
OPENMETEO_FORECAST_URL = "https://api.open-meteo.com/v1/forecast"

# Hourly variables needed for OM daily features
OM_HOURLY_VARS = [
    "temperature_2m",
    "relative_humidity_2m",
    "dewpoint_2m",
    "precipitation",
    "windspeed_10m",
    "winddirection_10m",
    "cloud_cover",
    "pressure_msl",
    "shortwave_radiation",
]


def load_gate_results():
    """Load gate-passing results from section_c_gate_results.csv.

    Returns dict: {station: {"gate_pass": bool, "ensemble_advantage": float}}
    or empty dict if file missing.
    """
    if not GATE_RESULTS_PATH.exists():
        print(f"WARNING: {GATE_RESULTS_PATH} not found. Gate filter disabled.",
              file=sys.stderr)
        return {}
    df = pd.read_csv(GATE_RESULTS_PATH)
    gates = {}
    for _, row in df.iterrows():
        station = row.get("station", "")
        if not station:
            continue
        gates[station] = {
            "gate_pass": str(row.get("gate_pass", "FALSE")).strip().upper() == "TRUE",
            "ensemble_advantage": float(row.get("ensemble_advantage_vs_market", 0) or 0),
        }
    return gates


def load_sigma_estimates():
    """Load per-city sigma estimates."""
    if not SIGMA_PATH.exists():
        print(f"ERROR: {SIGMA_PATH} not found. Run sigma estimation first.")
        return {}
    with open(SIGMA_PATH) as f:
        return json.load(f)


def load_ridge_coefficients():
    """Load per-city ridge coefficients."""
    if not RIDGE_COEF_PATH.exists():
        print(f"ERROR: {RIDGE_COEF_PATH} not found.")
        return {}
    with open(RIDGE_COEF_PATH) as f:
        return json.load(f)


def predict_ridge_f(temps_f_dict, station, ridge_coefs):
    '''Compute Ridge ensemble prediction from model temps in Fahrenheit.'''
    coef = ridge_coefs.get(station)
    if not coef:
        return None
    vals = [temps_f_dict.get(m) for m in ['gfs', 'icon', 'gem', 'ecmwf']]
    if any(v is None for v in vals):
        return None
    pred = (vals[0] * coef['gfs']
            + vals[1] * coef['icon']
            + vals[2] * coef['gem']
            + vals[3] * coef['ecmwf']
            + coef.get('intercept', 0))
    return pred


# ---------------------------------------------------------------------------
# SAFE feature Ridge -- per-city optimal models for gate-passing cities
# ---------------------------------------------------------------------------

def load_safe_coefficients():
    '''Load per-city SAFE feature Ridge coefficients.'''
    if not SAFE_RIDGE_PATH.exists():
        print(f'WARNING: {SAFE_RIDGE_PATH} not found. Falling back to 4-model Ridge.',
              file=sys.stderr)
        return {}
    with open(SAFE_RIDGE_PATH) as f:
        return json.load(f)


def load_openmeteo_coefficients():
    '''Load Open-Meteo enhanced Ridge coefficients for KSFO, KPHX, KSEA.'''
    if not OPENMETEO_RIDGE_PATH.exists():
        print(f'WARNING: {OPENMETEO_RIDGE_PATH} not found.',
              file=sys.stderr)
        return {}
    with open(OPENMETEO_RIDGE_PATH) as f:
        return json.load(f)


# ---------------------------------------------------------------------------
# Open-Meteo hourly forecast — needed for OM feature computation
# ---------------------------------------------------------------------------

def fetch_openmeteo_hourly_forecast(lat, lon, forecast_days=3):
    """Fetch hourly forecast data from Open-Meteo for OM feature computation.

    Returns dict:
      {date_str: {variable_name: [hourly_values]}}
    where date_str is 'YYYY-MM-DD' and hourly_values is a list of 24 values.
    """
    if requests is None:
        return {}

    params = {
        "latitude": lat,
        "longitude": lon,
        "hourly": ",".join(OM_HOURLY_VARS),
        "forecast_days": forecast_days,
        "timezone": "America/Los_Angeles",
        "temperature_unit": "fahrenheit",
        "windspeed_unit": "mph",
    }

    for attempt in range(3):
        try:
            r = requests.get(OPENMETEO_FORECAST_URL, params=params, timeout=30)
            if r.status_code == 200:
                break
            print(f"    OM forecast HTTP {r.status_code}, retrying...", file=sys.stderr)
        except Exception as e:
            print(f"    OM forecast error: {e}, retrying...", file=sys.stderr)
    else:
        return {}

    data = r.json()
    hourly = data.get("hourly", {})
    if not hourly:
        return {}

    # Group by date
    times = hourly.get("time", [])
    result = {}
    for i, t in enumerate(times):
        d = t[:10]  # YYYY-MM-DD
        if d not in result:
            result[d] = {var: [] for var in OM_HOURLY_VARS}
        for var in OM_HOURLY_VARS:
            vals = hourly.get(var, [])
            v = vals[i] if i < len(vals) and vals[i] is not None else None
            result[d][var].append(v)

    return result


def compute_openmeteo_daily_features(hourly_by_date, station):
    """Aggregate hourly OM forecast data into daily feature dict.

    Args:
        hourly_by_date: dict from fetch_openmeteo_hourly_forecast(),
                       {date_str: {var: [24 hourly values]}}
        station: ICAO code (KSFO, KPHX, or KSEA) — controls city-specific features

    Returns:
        dict {date_str: {feature_name: value}} matching the feature schema
        used by ridge_coefficients_openmeteo.json.
    """
    features_by_date = {}

    for d, g in sorted(hourly_by_date.items()):
        # Basic hourly lists
        valid_temp = [x for x in g.get("temperature_2m", []) if x is not None]
        valid_rh = [x for x in g.get("relative_humidity_2m", []) if x is not None]
        valid_ws = [x for x in g.get("windspeed_10m", []) if x is not None]
        valid_wd = [x for x in g.get("winddirection_10m", []) if x is not None]
        valid_cc = [x for x in g.get("cloud_cover", []) if x is not None]

        if not valid_temp:
            continue

        temp_min = min(valid_temp)
        temp_max = max(valid_temp)
        temp_mean = np.mean(valid_temp)
        temp_range = temp_max - temp_min

        # Time partitions (local time — America/Los_Angeles)
        morning_hours = list(range(6, 13))    # 6AM-12PM
        afternoon_hours = list(range(12, 19))  # 12PM-6PM
        night_hours = list(range(0, 6)) + list(range(19, 24))

        def hv(hrs, var):
            vals = [g[var][h] for h in hrs if h < len(g[var]) and g[var][h] is not None]
            return np.mean(vals) if vals else None

        morning_temp = hv(morning_hours, "temperature_2m")
        afternoon_temp = hv(afternoon_hours, "temperature_2m")
        morning_rh = hv(morning_hours, "relative_humidity_2m")
        afternoon_rh = hv(afternoon_hours, "relative_humidity_2m")
        morning_wind = hv(morning_hours, "windspeed_10m")
        afternoon_wind = hv(afternoon_hours, "windspeed_10m")
        morning_cloud = hv(morning_hours, "cloud_cover")
        afternoon_cloud = hv(afternoon_hours, "cloud_cover")
        night_cloud = hv(night_hours, "cloud_cover")

        wind_mean = np.mean(valid_ws) if valid_ws else None
        wind_max = max(valid_ws) if valid_ws else None

        if valid_wd:
            rad = np.radians(valid_wd)
            u = np.mean(np.sin(rad))
            v = np.mean(np.cos(rad))
            wind_dir = np.degrees(np.arctan2(u, v)) % 360
        else:
            wind_dir = None

        cloud_mean = np.mean(valid_cc) if valid_cc else None
        rh_mean = np.mean(valid_rh) if valid_rh else None
        rh_range = (max(valid_rh) - min(valid_rh)) if valid_rh and len(valid_rh) > 1 else None

        # Marine suppression = temp_mean - morning_temp
        marine_suppression = (temp_mean - morning_temp) if morning_temp is not None else None
        cloud_humidity = (
            (morning_cloud if morning_cloud else 0) * (morning_rh if morning_rh else 0) / 100.0
        ) if morning_cloud is not None and morning_rh is not None else None

        valid_p = [x for x in g.get("pressure_msl", []) if x is not None]
        pressure_mean = np.mean(valid_p) if valid_p else None

        # Shortwave radiation
        valid_sr = [x for x in g.get("shortwave_radiation", []) if x is not None and x > 0]
        radiation_sum = sum(valid_sr) if valid_sr else None

        f = {
            "om_diurnal_range": temp_range,
            "om_morning_temp": morning_temp,
            "om_afternoon_temp": afternoon_temp,
            "om_rh_mean": rh_mean,
            "om_rh_range": rh_range,
            "om_morning_rh": morning_rh,
            "om_afternoon_rh": afternoon_rh,
            "om_wind_mean": wind_mean,
            "om_wind_max": wind_max,
            "om_wind_dir": wind_dir,
            "om_morning_wind": morning_wind,
            "om_afternoon_wind": afternoon_wind,
            "om_cloud_mean": cloud_mean,
            "om_morning_cloud": morning_cloud,
            "om_afternoon_cloud": afternoon_cloud,
            "om_night_cloud": night_cloud,
            "om_marine_suppression": marine_suppression,
            "om_cloud_humidity": cloud_humidity,
            "om_pressure": pressure_mean,
        }

        # City-specific features (same logic as train_openmeteo_ridge_coefficients.py)
        if station in ("KSFO", "KSEA"):
            if wind_dir is not None and wind_mean is not None:
                f["om_onshore_wind"] = float(200 <= wind_dir <= 330) * wind_mean
            else:
                f["om_onshore_wind"] = 0.0
            marine = (
                (1.0 if morning_cloud is not None and morning_cloud > 60 else 0.0)
                + (1.0 if morning_rh is not None and morning_rh > 80 else 0.0)
                + (1.0 if wind_dir is not None and 200 <= wind_dir <= 330 else 0.0)
            )
            f["om_marine_composite"] = marine
            f["om_temp_winddir"] = (temp_mean * (wind_dir or 0)) / 100.0

        if station == "KPHX":
            f["om_desert_dryness"] = (100 - (rh_mean or 100)) * ((wind_mean or 0) / 10.0)
            afternoon = afternoon_temp if afternoon_temp is not None else 70
            afternoon_rh_val = afternoon_rh if afternoon_rh is not None else 50
            f["om_dewpoint_depression"] = afternoon - (afternoon - (100.0 - afternoon_rh_val) / 5.0)
            f["om_heat_accumulation"] = (temp_mean or 70) - (night_cloud or 50) / 10.0

        # Nonlinear expansions (squared terms)
        _sq_map = {
            "om_rh_mean": "rh_mean",
            "om_wind_mean": "wind_speed_mean_mph",
            "om_cloud_mean": "cloud_mean_pct",
            "om_diurnal_range": "temp_diurnal_range",
        }
        for feat_key, _ in _sq_map.items():
            val = f.get(feat_key)
            f[f"{feat_key}_sq"] = (val ** 2) if val is not None else None

        features_by_date[d] = f

    return features_by_date


def compute_safe_features(temps_f_dict, date_obj):
    '''Compute SAFE features from 4-model forecast temps and date.

    Args:
        temps_f_dict: dict with keys 'gfs', 'icon', 'gem', (optionally 'ecmwf')
        date_obj: datetime.date or datetime.datetime for calendar features

    Returns:
        dict of {feature_name: value} for all SAFE features.
        Missing ECMWF is returned as None (caller handles).
    '''
    gfs = temps_f_dict.get('gfs')
    icon = temps_f_dict.get('icon')
    gem = temps_f_dict.get('gem')
    ecmwf = temps_f_dict.get('ecmwf')

    features = {}

    # Raw model temps
    features['temp_gfs_seamless_f'] = gfs
    features['temp_icon_global_f'] = icon
    features['temp_gem_global_f'] = gem

    # Model disagreement (using available models)
    model_vals = [v for v in [gfs, icon, gem] if v is not None]
    if len(model_vals) >= 2:
        features['model_spread'] = max(model_vals) - min(model_vals)
        features['model_range'] = features['model_spread']
        features['model_std'] = float(np.std(model_vals, ddof=0))
    else:
        features['model_spread'] = 0.0
        features['model_range'] = 0.0
        features['model_std'] = 0.0

    # Model diffs
    features['gfs_icon_diff'] = (gfs - icon) if (gfs is not None and icon is not None) else 0.0
    features['gfs_gem_diff'] = (gfs - gem) if (gfs is not None and gem is not None) else 0.0
    features['icon_gem_diff'] = (icon - gem) if (icon is not None and gem is not None) else 0.0

    # Calendar
    if date_obj is not None:
        try:
            features['month'] = date_obj.month
            features['day_of_year'] = date_obj.timetuple().tm_yday
        except AttributeError:
            features['month'] = 7
            features['day_of_year'] = 187
    else:
        features['month'] = 7
        features['day_of_year'] = 187

    # ECMWF (if available)
    if ecmwf is not None:
        features['temp_ecmwf_f'] = ecmwf

    return features


def predict_safe_f(temps_f_dict, date_obj, station, safe_coefs, fallback_ridge=None):
    '''Compute SAFE Ridge prediction for a gate-passing city.

    Uses the per-city optimal feature set (SAFE, SAFE+ECMWF, or RAW_4MODEL).
    Falls back to predict_ridge_f for RAW_4MODEL cities or if SAFE coefs missing.

    Args:
        temps_f_dict: dict with keys 'gfs', 'icon', 'gem', 'ecmwf' (temps in F)
        date_obj: datetime.date or datetime.datetime
        station: ICAO station code
        safe_coefs: dict loaded from ridge_coefficients_safe.json
        fallback_ridge: optional dict from ridge_coefficients_4model.json (fallback)

    Returns:
        float: predicted temperature in Fahrenheit, or None.
    '''
    coef_entry = safe_coefs.get(station)
    if not coef_entry:
        # Fallback to old 4-model Ridge
        if fallback_ridge:
            return predict_ridge_f(temps_f_dict, station, fallback_ridge)
        return None

    feature_set = coef_entry.get('feature_set', 'RAW_4MODEL')

    # RAW_4MODEL: coefficients are in order [gfs, icon, gem, ecmwf]
    if feature_set == 'RAW_4MODEL':
        coefs = coef_entry.get('coefs', [])
        intercept = coef_entry.get('intercept', 0)
        vals = [temps_f_dict.get(m) for m in ['gfs', 'icon', 'gem', 'ecmwf']]
        if any(v is None for v in vals) or len(coefs) < 4:
            return None
        pred = (vals[0] * coefs[0] + vals[1] * coefs[1]
                + vals[2] * coefs[2] + vals[3] * coefs[3]
                + intercept)
        return pred

    # SAFE or SAFE+ECMWF: compute features and apply linear model
    features = compute_safe_features(temps_f_dict, date_obj)

    feat_names = coef_entry.get('features', [])
    coefs = coef_entry.get('coefs', [])
    intercept = coef_entry.get('intercept', 0)

    if len(feat_names) != len(coefs):
        return None

    # Build value vector from computed features
    values = []
    for fn in feat_names:
        v = features.get(fn)
        if v is None:
            return None
        values.append(v)

    pred = sum(v * c for v, c in zip(values, coefs)) + intercept
    return pred


def predict_openmeteo_f(temps_f_dict, date_obj, station, openmeteo_coefs,
                         om_daily_features):
    '''Compute prediction for KSFO/KPHX/KSEA using SAFE + ECMWF + OM features.

    The OM coefficient entries in ridge_coefficients_openmeteo.json include
    both SAFE features (12) and OM features (~26) in `features`. This function:
      1. Computes SAFE features from model temps + date
      2. Merges OM daily features from hourly forecast
      3. Applies scaled Ridge coefficients (same method as during training)

    Returns predicted temperature in Fahrenheit, or None.
    '''
    coef_entry = openmeteo_coefs.get(station)
    if not coef_entry:
        return None

    # Compute SAFE features
    safe_feats = compute_safe_features(temps_f_dict, date_obj)

    # Get OM daily features for this date
    date_str = date_obj.isoformat() if hasattr(date_obj, 'isoformat') else str(date_obj)
    om_feats = om_daily_features.get(date_str, {})

    if not om_feats:
        # Can't predict without OM data for these cities
        return None

    # Build complete feature vector matching the coefficient's feature list
    feat_names = coef_entry.get('features', [])
    coefs_scaled = coef_entry.get('coefs_scaled', [])
    intercept_scaled = coef_entry.get('intercept_scaled', 0)
    scaler_mean = coef_entry.get('scaler_mean', [])
    scaler_std = coef_entry.get('scaler_std', [])

    if len(feat_names) != len(coefs_scaled):
        return None

    # Build raw (unscaled) feature vector
    values = []
    for fn in feat_names:
        # First try the OM features dict
        v = om_feats.get(fn)
        if v is not None:
            values.append(v)
            continue
        # Then try SAFE features dict
        v = safe_feats.get(fn)
        if v is not None:
            values.append(v)
            continue
        # Fallback — feature not found
        return None

    # Scale features
    values_sc = [
        (v - m) / s if s > 0 else 0.0
        for v, m, s in zip(values, scaler_mean, scaler_std)
    ]

    # Predict using scaled coefficients
    pred = sum(v * c for v, c in zip(values_sc, coefs_scaled)) + intercept_scaled
    return pred


def get_sigma_for_month(station, month, sigma_estimates):
    """Get sigma estimate for a city and month, with fallback."""
    est = sigma_estimates.get(station)
    if not est:
        return None

    # Try monthly sigma first
    monthly = est.get("monthly_sigma", {})
    if monthly and str(month) in monthly:
        return monthly[str(month)]["sigma_f"]

    # Fallback to overall sigma
    return est.get("sigma_all_f")


# ---------------------------------------------------------------------------
# Mode 1: Live — fetch from Open-Meteo + Kalshi API
# ---------------------------------------------------------------------------

def fetch_live_forecast(station, lat, lon, forecast_days=3):
    """Fetch 4-model forecast from Open-Meteo API.
    Returns dict of {date_str: {model_name: temp_f}}
    """
    if requests is None:
        return {}

    url = "https://api.open-meteo.com/v1/forecast"
    params = {
        "latitude": lat,
        "longitude": lon,
        "daily": "temperature_2m_max",
        "forecast_days": forecast_days,
        "models": "gfs_seamless,icon_global,gem_global,ecmwf_ifs025",
        "timezone": "UTC",
        "temperature_unit": "fahrenheit",
    }

    for attempt in range(3):
        try:
            r = requests.get(url, params=params, timeout=15)
            if r.status_code == 200:
                data = r.json()
                if "daily" not in data:
                    return {}
                times = data["daily"].get("time", [])
                model_suffixes = {
                    "gfs": "gfs_seamless",
                    "icon": "icon_global",
                    "gem": "gem_global",
                    "ecmwf": "ecmwf_ifs025",
                }
                result = {}
                for i, dt_str in enumerate(times):
                    models = {}
                    for name, suffix in model_suffixes.items():
                        col = f"temperature_2m_max_{suffix}"
                        temps = data["daily"].get(col, [None] * len(times))
                        if i < len(temps) and temps[i] is not None:
                            models[name] = temps[i]
                    if models:
                        result[dt_str] = models
                return result
            print(f"  API returned {r.status_code}, retrying...")
        except Exception as e:
            print(f"  API error: {e}, retrying...")
    return {}


def fetch_live_markets(event_ticker):
    """Fetch bracket markets for a live event."""
    if requests is None:
        return []
    url = "https://api.elections.kalshi.com/trade-api/v2/markets"
    params = {"event_ticker": event_ticker, "limit": 100}
    try:
        r = requests.get(url, params=params, timeout=15)
        if r.status_code == 200:
            return r.json().get("markets", [])
    except Exception:
        pass
    return []


def fetch_live_events(series_ticker):
    """Fetch open events for a series."""
    if requests is None:
        return []
    url = "https://api.elections.kalshi.com/trade-api/v2/events"
    all_events = []
    cursor = None
    for _ in range(5):
        params = {"series_ticker": series_ticker, "limit": 100}
        if cursor:
            params["cursor"] = cursor
        try:
            r = requests.get(url, params=params, timeout=15)
            if r.status_code == 200:
                data = r.json()
                events = data.get("events", [])
                all_events.extend(events)
                cursor = data.get("cursor")
                if not cursor:
                    break
        except Exception:
            break
    return all_events


def parse_event_date(event_ticker):
    """Parse date from ticker like 'KXHIGHLAX-26JUL06' -> 2026-07-06."""
    m = re.search(r'(\d{2})([A-Z]{3})(\d{2})$', event_ticker)
    if not m:
        return None
    year = 2000 + int(m.group(1))
    month_str = m.group(2)
    day = int(m.group(3))
    months = {"JAN": 1, "FEB": 2, "MAR": 3, "APR": 4, "MAY": 5, "JUN": 6,
              "JUL": 7, "AUG": 8, "SEP": 9, "OCT": 10, "NOV": 11, "DEC": 12}
    month = months.get(month_str.upper())
    if month is None:
        return None
    return date(year, month, day)


def run_live_scan():
    """Live mode: fetch current forecasts and Kalshi events, compute EV."""
    sigma_estimates = load_sigma_estimates()
    ridge_coefs = load_ridge_coefficients()
    safe_coefs = load_safe_coefficients()
    openmeteo_coefs = load_openmeteo_coefficients()

    if not sigma_estimates:
        print("ERROR: Missing sigma estimates.")
        return []

    if not ridge_coefs:
        print("ERROR: Missing ridge coefficients (4-model fallback).")
        return []

    # If we have SAFE coefficients, prefer them for gate-passing cities
    use_safe = bool(safe_coefs)
    if use_safe:
        print(f"  SAFE feature coefficients loaded: {list(safe_coefs.keys())}")

    # Open-Meteo enhanced coefficients for KSFO, KPHX, KSEA
    use_openmeteo = bool(openmeteo_coefs)
    om_cities = {"KSFO", "KPHX", "KSEA"} if use_openmeteo else set()
    if use_openmeteo:
        print(f"  Open-Meteo coefficients loaded: {list(openmeteo_coefs.keys())}")

    # Load gate filter
    gates = load_gate_results() if USE_GATE_FILTER else {}

    print("=" * 72)
    print("  SECTION C EV PIPELINE — LIVE SCAN")
    print(f"  {datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M UTC')}")
    print("=" * 72)

    if USE_GATE_FILTER and gates:
        gate_passed = sum(1 for g in gates.values() if g["gate_pass"])
        gate_failed = sum(1 for g in gates.values() if not g["gate_pass"])
        print(f"  Gate filter: ON ({gate_passed} passed, {gate_failed} blocked)")
    elif USE_GATE_FILTER and not gates:
        print("  Gate filter: requested but no gate data loaded — all cities included")
    else:
        print("  Gate filter: OFF")

    all_ev = []

    for station, (series, lat, lon) in sorted(CITIES.items()):
        # Gate check: skip if ensemble doesn't beat the market
        if USE_GATE_FILTER and gates:
            gate_info = gates.get(station)
            if gate_info is not None and not gate_info["gate_pass"]:
                print(f"\n{'─' * 72}")
                print(f"  {station} ({series})")
                print(f"{'─' * 72}")
                print(f"  SKIPPED: gate-fail (ensemble_advantage={gate_info['ensemble_advantage']:+.3f}F vs market)")
                continue
        print(f"\n{'─' * 72}")
        print(f"  {station} ({series})")
        print(f"{'─' * 72}")

        # Step 1: Fetch forecast
        print("  [1/3] Fetching 4-model forecast...")
        forecast = fetch_live_forecast(station, lat, lon, forecast_days=3)
        if not forecast:
            print("  ERROR: No forecast data")
            continue

        dates_str = ", ".join(f"{d}: {len(forecast[d])} models" for d in sorted(forecast))
        print(f"  Forecast dates: {dates_str}")

        # For OM cities (KSFO, KPHX, KSEA), also fetch hourly forecast for feature computation
        om_daily = None
        if station in om_cities:
            print("  Fetching Open-Meteo hourly forecast for OM features...")
            om_hourly = fetch_openmeteo_hourly_forecast(lat, lon, forecast_days=3)
            if om_hourly:
                om_daily = compute_openmeteo_daily_features(om_hourly, station)
                print(f"    OM daily features computed for {len(om_daily)} dates")
            else:
                print("    WARNING: No OM hourly forecast — will fall back to SAFE prediction")

        # Step 2: Fetch events
        print("  [2/3] Fetching Kalshi events...")
        events = fetch_live_events(series)
        if not events:
            print("  ERROR: No events")
            continue

        # Match forecast dates to events
        matched = []
        for ev in events:
            ticker = ev.get("event_ticker", "")
            ev_date = parse_event_date(ticker)
            if ev_date is None:
                continue
            date_str = ev_date.isoformat()
            if date_str in forecast:
                matched.append((ev, ev_date))

        print(f"  Events in forecast range: {len(matched)}")

        # Step 3: Compute EV per bracket
        print("  [3/3] Computing expected value...")
        for ev, ev_date in sorted(matched, key=lambda x: x[1]):
            ticker = ev.get("event_ticker", "")
            date_str = ev_date.isoformat()
            month = ev_date.month

            # Get ensemble prediction — use OM model for KSFO/KPHX/KSEA, then SAFE for others
            model_temps = forecast[date_str]
            if station in om_cities and om_daily is not None:
                ridge_temp = predict_openmeteo_f(model_temps, ev_date, station,
                                                  openmeteo_coefs, om_daily)
                if ridge_temp is None and use_safe and station in safe_coefs:
                    # Fallback to SAFE model if OM fails
                    ridge_temp = predict_safe_f(model_temps, ev_date, station,
                                                safe_coefs, fallback_ridge=ridge_coefs)
            elif use_safe and station in safe_coefs:
                ridge_temp = predict_safe_f(model_temps, ev_date, station,
                                            safe_coefs, fallback_ridge=ridge_coefs)
            else:
                ridge_temp = predict_ridge_f(model_temps, station, ridge_coefs)
            if ridge_temp is None:
                continue

            # Get sigma for this city-month
            sigma = get_sigma_for_month(station, month, sigma_estimates)
            if sigma is None:
                continue

            # Fetch brackets
            markets = fetch_live_markets(ticker)
            if not markets:
                continue

            # Analyze brackets
            brackets_ev = []
            for m in markets:
                stype = m.get("strike_type", "")
                if stype != "between":
                    continue
                floor = m.get("floor_strike")
                cap = m.get("cap_strike")
                if floor is None or cap is None:
                    continue

                yes_bid = float(m.get("yes_bid_dollars", "0") or "0")
                yes_ask = float(m.get("yes_ask_dollars", "0") or "0")
                if yes_bid <= 0 or yes_ask <= 0:
                    continue

                midpoint = (yes_bid + yes_ask) / 2
                spread = yes_ask - yes_bid

                # P(hit) = CDF over bracket [floor, cap]
                # Ridge predicts the high temp. N(ridge_temp, sigma)
                p_hit = stats.norm.cdf(cap, ridge_temp, sigma) - stats.norm.cdf(floor, ridge_temp, sigma)

                # EV = P(hit) × $1.00 - current YES price
                ev_raw = p_hit * 1.0 - midpoint
                ev_pct = ev_raw * 100  # cents

                # Net EV after fees
                fee_cost = midpoint * KALSHI_FEE_RATE
                net_ev = ev_raw - fee_cost
                net_ev_pct = net_ev * 100

                # Trade threshold check
                cost_to_trade = spread + KALSHI_FEE_RATE + SAFETY_MARGIN
                tradable = abs(net_ev) > MIN_EV_TO_TRADE

                # Kelly sizing
                if tradable and p_hit > 0.001 and p_hit < 0.999:
                    if net_ev > 0:
                        # Buying YES: edge = net_ev, odds = (1-p_hit)/p_hit
                        edge = net_ev
                        # Kelly = edge / (variance_of_outcome)
                        # For binary: f* = p - q/b where b = (1-mid)/mid for selling side
                        # Simpler: Kelly fraction = EV / max_possible_loss
                        # Max loss = midpoint (what you pay)
                        kelly = net_ev / midpoint if midpoint > 0 else 0
                        kelly_size = min(KELLY_FRACTION * kelly, 1.0) if kelly > 0 else 0
                    else:
                        # Buying NO: edge = |net_ev|
                        edge = abs(net_ev)
                        # Kelly for short: f* = q - p/b where b = (mid)/(1-mid)
                        inv_mid = 1.0 - midpoint
                        if inv_mid > 0.01:
                            kelly = edge / inv_mid
                            kelly_size = min(KELLY_FRACTION * kelly, 1.0) if kelly > 0 else 0
                        else:
                            kelly_size = 0
                else:
                    kelly_size = 0

                bracket_ev = {
                    "city": station,
                    "event_date": date_str,
                    "event_ticker": ticker,
                    "bracket_ticker": m.get("ticker", ""),
                    "floor": floor,
                    "cap": cap,
                    "ridge_pred_f": round(ridge_temp, 2),
                    "sigma_f": round(sigma, 3),
                    "yes_bid": yes_bid,
                    "yes_ask": yes_ask,
                    "midpoint": round(midpoint, 4),
                    "spread": round(spread, 4),
                    "p_hit": round(p_hit, 4),
                    "ev_raw": round(ev_raw, 4),
                    "ev_cents": round(ev_pct, 2),
                    "fee_cost": round(fee_cost, 4),
                    "net_ev": round(net_ev, 4),
                    "net_ev_cents": round(net_ev_pct, 2),
                    "tradable": tradable,
                    "kelly_fraction": round(kelly_size, 3),
                }
                brackets_ev.append(bracket_ev)

            if brackets_ev:
                all_ev.extend(brackets_ev)

    return all_ev


# ---------------------------------------------------------------------------
# Mode 2: Historical — using saved market data + ECMWF archive
# ---------------------------------------------------------------------------

def run_historical_scan(start_date=None, end_date=None):
    """Historical mode: compute EV for historical dates from saved data."""
    sigma_estimates = load_sigma_estimates()
    ridge_coefs = load_ridge_coefficients()
    safe_coefs = load_safe_coefficients()

    if not sigma_estimates:
        print("ERROR: Missing sigma estimates.")
        return []

    if not ridge_coefs:
        print("ERROR: Missing ridge coefficients (4-model fallback).")
        return []

    # If we have SAFE coefficients, prefer them for gate-passing cities
    use_safe = bool(safe_coefs)
    if use_safe:
        print(f"  SAFE feature coefficients loaded: {list(safe_coefs.keys())}")

    # Load gate filter
    gates = load_gate_results() if USE_GATE_FILTER else {}

    print("=" * 72)
    print("  SECTION C EV PIPELINE — HISTORICAL BACKTEST")
    print(f"  {datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M UTC')}")
    print("=" * 72)

    if USE_GATE_FILTER and gates:
        gate_passed = sum(1 for g in gates.values() if g["gate_pass"])
        gate_failed = sum(1 for g in gates.values() if not g["gate_pass"])
        print(f"  Gate filter: ON ({gate_passed} passed, {gate_failed} blocked)")
    elif USE_GATE_FILTER and not gates:
        print("  Gate filter: requested but no gate data loaded — all cities included")
    else:
        print("  Gate filter: OFF")

    # Load market data
    print("\nLoading market data...")
    market = pd.read_csv(MARKET_DATA_PATH)
    market["event_date"] = market["event_date"].astype(str)
    
    # City name mapping
    city_name_map = {"Los Angeles": "KLAX", "Miami": "KMIA", "Atlanta": "KATL", "Boston": "KBOS",
                         "Washington DC": "KDCA", "New York": "KNYC"}
    market["station"] = market["city"].map(city_name_map)
    market = market.dropna(subset=["station"])

    if start_date:
        market = market[market["event_date"] >= start_date]
    if end_date:
        market = market[market["event_date"] <= end_date]

    print(f"  Market rows: {len(market)}")
    print(f"  Date range: {market['event_date'].min()} to {market['event_date'].max()}")

    # Per-city ECMWF data
    print("\nLoading ECMWF ensemble predictions...")
    ecmwf_dfs = {}
    for station in CITIES:
        path = ECMWF_DIR / f"{station}_ecmwf.csv"
        if not path.exists():
            print(f"  WARNING: {path} not found for {station}")
            continue
        df = pd.read_csv(path)
        df["date"] = df["date"].astype(str)
        # Convert to F
        for col in ["temp_gfs_seamless", "temp_icon_global", "temp_gem_global"]:
            if col in df.columns:
                df[f"{col}_f"] = df[col] * 9/5 + 32
        # Combined ECMWF
        df["temp_ecmwf_ifs025_f"] = df["temp_ecmwf_ifs025"] * 9/5 + 32
        df["temp_ecmwf_ifs04_f"] = df["temp_ecmwf_ifs04"] * 9/5 + 32
        df["temp_ecmwf_f"] = df["temp_ecmwf_ifs025_f"].fillna(df["temp_ecmwf_ifs04_f"])
        ecmwf_dfs[station] = df
        print(f"  {station}: {len(df)} dates ({df['date'].min()} to {df['date'].max()})")

    if not ecmwf_dfs:
        print("ERROR: No ECMWF data loaded.")
        return []

    # Compute EV per (event, bracket)
    print("\nComputing EV per bracket...")
    all_ev = []
    total_brackets = 0
    total_tradable = 0

    for station in sorted(CITIES):
        # Gate check: skip if ensemble doesn't beat the market
        if USE_GATE_FILTER and gates:
            gate_info = gates.get(station)
            if gate_info is not None and not gate_info["gate_pass"]:
                print(f"\n  {station}: SKIPPED — gate-fail (ensemble_advantage={gate_info['ensemble_advantage']:+.3f}F vs market)")
                continue

        station_market = market[market["station"] == station]
        ecmwf = ecmwf_dfs.get(station)
        if ecmwf is None:
            continue

        print(f"\n  {station}: {station_market['event_date'].nunique()} unique event dates")

        station_ev = []
        for event_date, event_group in station_market.groupby("event_date"):
            # Get ECMWF data for this date
            ecmwf_row = ecmwf[ecmwf["date"] == event_date]
            if len(ecmwf_row) == 0:
                continue

            row = ecmwf_row.iloc[0]
            temps_f = {
                "gfs": row["temp_gfs_seamless_f"],
                "icon": row["temp_icon_global_f"],
                "gem": row["temp_gem_global_f"],
                "ecmwf": row["temp_ecmwf_f"] if pd.notna(row["temp_ecmwf_f"]) else None,
            }

            ridge_temp = predict_ridge_f(temps_f, station, ridge_coefs)
            if use_safe and station in safe_coefs:
                # Also try SAFE model (which uses the date for calendar features)
                ev_date = pd.to_datetime(event_date).date()
                safe_temp = predict_safe_f(temps_f, ev_date, station, safe_coefs, fallback_ridge=ridge_coefs)
                if safe_temp is not None:
                    ridge_temp = safe_temp
            if ridge_temp is None:
                continue

            # Get month for sigma
            dt = pd.to_datetime(event_date)
            month = dt.month
            sigma = get_sigma_for_month(station, month, sigma_estimates)
            if sigma is None:
                continue

            # Process each bracket
            for _, bracket_row in event_group.iterrows():
                stype = bracket_row["strike_type"]
                if stype != "between":
                    continue
                floor = bracket_row["floor_strike"]
                cap = bracket_row["cap_strike"]
                if pd.isna(floor) or pd.isna(cap):
                    continue

                yes_bid = bracket_row.get("t24h_yes_bid", 0)
                yes_ask = bracket_row.get("t24h_yes_ask", 0)
                if pd.isna(yes_bid) or pd.isna(yes_ask) or yes_bid <= 0 or yes_ask <= 0:
                    continue

                midpoint = (yes_bid + yes_ask) / 2
                spread = yes_ask - yes_bid
                bracket_ticker = bracket_row["bracket_ticker"]

                # P(hit) = CDF over bracket
                p_hit = stats.norm.cdf(cap, ridge_temp, sigma) - stats.norm.cdf(floor, ridge_temp, sigma)

                # EV
                ev_raw = p_hit * 1.0 - midpoint
                fee_cost = midpoint * KALSHI_FEE_RATE
                net_ev = ev_raw - fee_cost
                tradable = abs(net_ev) > MIN_EV_TO_TRADE

                total_brackets += 1
                if tradable:
                    total_tradable += 1

                # Kelly
                if tradable and p_hit > 0.001 and p_hit < 0.999:
                    if net_ev > 0:
                        kelly = net_ev / midpoint if midpoint > 0 else 0
                        kelly_size = min(KELLY_FRACTION * kelly, 1.0) if kelly > 0 else 0
                    else:
                        inv_mid = 1.0 - midpoint
                        if inv_mid > 0.01:
                            kelly = abs(net_ev) / inv_mid
                            kelly_size = min(KELLY_FRACTION * kelly, 1.0) if kelly > 0 else 0
                        else:
                            kelly_size = 0
                else:
                    kelly_size = 0

                bracket_ev = {
                    "city": station,
                    "event_date": event_date,
                    "event_ticker": bracket_row.get("event_ticker", ""),
                    "bracket_ticker": bracket_ticker,
                    "floor": floor,
                    "cap": cap,
                    "ridge_pred_f": round(ridge_temp, 2),
                    "sigma_f": round(sigma, 3),
                    "yes_bid": yes_bid,
                    "yes_ask": yes_ask,
                    "midpoint": round(midpoint, 4),
                    "spread": round(spread, 4),
                    "p_hit": round(p_hit, 4),
                    "ev_raw": round(ev_raw, 4),
                    "ev_cents": round(ev_raw * 100, 2),
                    "fee_cost": round(fee_cost, 4),
                    "net_ev": round(net_ev, 4),
                    "net_ev_cents": round(net_ev * 100, 2),
                    "tradable": tradable,
                    "kelly_fraction": round(kelly_size, 3),
                }
                station_ev.append(bracket_ev)

        all_ev.extend(station_ev)
        print(f"    Processed {len(station_ev)} brackets, "
              f"{sum(1 for e in station_ev if e['tradable'])} tradable")

    print(f"\n{'=' * 72}")
    print(f"  Total brackets: {total_brackets}")
    pct = total_tradable / total_brackets * 100 if total_brackets > 0 else 0
    print(f"  Tradable: {total_tradable} ({pct:.1f}%)")
    print(f"{'=' * 72}")

    return all_ev


# ---------------------------------------------------------------------------
# Output
# ---------------------------------------------------------------------------

def format_ev_table(ev_results, top_n=30):
    """Print a formatted table of EV opportunities."""
    if not ev_results:
        print("No EV results to display.")
        return

    df = pd.DataFrame(ev_results)

    # Sort by |net_ev| descending
    df["abs_net_ev"] = df["net_ev"].abs()
    df = df.sort_values("abs_net_ev", ascending=False)

    # Tradable first
    df_tradable = df[df["tradable"]]
    df_notradable = df[~df["tradable"]]

    if len(df_tradable) > 0:
        print(f"\n{'=' * 72}")
        print(f"  TRADABLE OPPORTUNITIES ({len(df_tradable)} total)")
        print(f"{'=' * 72}")
        print(f"  {'City':6s} {'Date':12s} {'Bracket':22s} {'Pred(F)':8s} {'σ(F)':6s} "
              f"{'P(hit)':8s} {'Bid':6s} {'Ask':6s} {'EV¢':6s} {'Kelly':6s}")
        print(f"  {'-' * 72}")
        for _, r in df_tradable.head(top_n).iterrows():
            br = f"{int(r['floor'])}-{int(r['cap'])}F"
            print(f"  {r['city']:6s} {r['event_date']:12s} {br:22s} "
                  f"{r['ridge_pred_f']:>6.1f}F {r['sigma_f']:>5.1f}F "
                  f"{r['p_hit']:>7.1%} {r['yes_bid']:>5.2f} {r['yes_ask']:>5.2f} "
                  f"{r['net_ev_cents']:>+6.2f} {r['kelly_fraction']:>5.1%}")

    # Summary stats
    if len(df_tradable) > 0:
        print(f"\n{'─' * 72}")
        print(f"  Tradable summary by city:")
        for city in sorted(CITIES):
            city_ev = df_tradable[df_tradable["city"] == city]
            if len(city_ev) > 0:
                mean_ev = city_ev["net_ev_cents"].mean()
                max_ev = city_ev["net_ev_cents"].max()
                min_ev = city_ev["net_ev_cents"].min()
                print(f"    {city}: {len(city_ev)} opportunities, "
                      f"avg EV={mean_ev:+.2f}¢, "
                      f"max={max_ev:+.2f}¢, min={min_ev:+.2f}¢")

    if len(df_notradable) > 0:
        print(f"\n  Sub-threshold brackets: {len(df_notradable)} "
              f"(top |EV| = {df_notradable.iloc[0]['net_ev_cents']:+.2f}¢)")

    return df


def save_results(ev_results, mode):
    """Save EV results to CSV and JSON."""
    if not ev_results:
        return

    df = pd.DataFrame(ev_results)
    timestamp = datetime.now().strftime("%Y%m%d_%H%M")

    csv_path = OUTPUT_DIR / f"ev_pipeline_{mode}_{timestamp}.csv"
    df.to_csv(csv_path, index=False)
    print(f"\n  Saved CSV: {csv_path}")

    json_path = OUTPUT_DIR / f"ev_pipeline_{mode}_{timestamp}.json"
    df.to_json(json_path, orient="records", indent=2)
    print(f"  Saved JSON: {json_path}")

    # Also save latest (overwrite) for easy reference
    latest_csv = OUTPUT_DIR / f"ev_pipeline_{mode}_latest.csv"
    df.to_csv(latest_csv, index=False)
    print(f"  Updated: {latest_csv}")

    return csv_path


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

def main():
    import argparse
    parser = argparse.ArgumentParser(description="Section C EV Pipeline")
    parser.add_argument("--mode", choices=["live", "historical"], default="historical",
                        help="Mode: live (API) or historical (from saved data)")
    parser.add_argument("--date-start", type=str, default=None,
                        help="Start date for historical mode (YYYY-MM-DD)")
    parser.add_argument("--date-end", type=str, default=None,
                        help="End date for historical mode (YYYY-MM-DD)")
    parser.add_argument("--top-n", type=int, default=30,
                        help="Number of top opportunities to display (default: 30)")
    args = parser.parse_args()

    if args.mode == "live":
        ev_results = run_live_scan()
    else:
        ev_results = run_historical_scan(
            start_date=args.date_start,
            end_date=args.date_end,
        )

    if ev_results:
        format_ev_table(ev_results, top_n=args.top_n)
        save_results(ev_results, args.mode)
        print(f"\n  Total EV records: {len(ev_results)}")
    else:
        print("\nNo EV results generated. Check data availability.")

    return ev_results


if __name__ == "__main__":
    main()
