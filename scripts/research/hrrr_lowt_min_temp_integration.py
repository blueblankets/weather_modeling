"""
HRRR Integration for MIN Temperature (LOWT)
=============================================
New Direction — Test whether adding HRRR (3km CONUS) daily min temperature
forecasts to the LOWT 3-model ensemble (GFS/ICON/GEM) closes the Section C
gate for KXLOWT markets.

Data source: Open-Meteo Historical Forecast API
  (https://historical-forecast-api.open-meteo.com/v1/forecast)
  Models: ncep_hrrr_conus
  Variable: daily temperature_2m_min

Output:
  reports/research/hrrr_lowt_min_temp_integration/
    hrrr_data_raw.csv              — Raw HRRR daily min temps per city/date
    daily_min_data.csv             — Merged daily min: GFS/ICON/GEM/HRRR vs ACIS
    ensemble_results.csv           — Per-city MAE comparison (3-model vs +HRRR vs GFS+HRRR)
    gate_comparison.csv            — Section C gate check per city
    ridge_coefficients.json        — 4-model Ridge coefficients (GFS/ICON/GEM/HRRR)
    analysis_report.md             — Full report

Usage:
  .venv/Scripts/python.exe scripts/research/hrrr_lowt_min_temp_integration.py
"""

import sys
import csv
import json
import time
import os
from pathlib import Path
from datetime import datetime, timedelta, date
from collections import defaultdict

import requests
import numpy as np
import pandas as pd
from sklearn.linear_model import RidgeCV
from sklearn.metrics import mean_absolute_error

# ---------------------------------------------------------------------------
# Paths
# ---------------------------------------------------------------------------
ROOT = Path(r"E:\Projects\kalshi_weather_agent_loops")
OUTPUT_DIR = ROOT / "reports" / "research" / "hrrr_lowt_min_temp_integration"
OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

HOURLY_DIR = ROOT / "data" / "external" / "ensemble_hourly"
ACIS_DIR = ROOT / "data" / "external"
DATA_RAW = ROOT / "data" / "raw"
HISTORICAL_FORECAST_URL = "https://historical-forecast-api.open-meteo.com/v1/forecast"

# ---------------------------------------------------------------------------
# City configuration
# ---------------------------------------------------------------------------
CITIES = [
    ("KLAX", 33.94, -118.41, "KLAX", "KLAX", "KXLOWTLAX"),
    ("KMDW", 41.79, -87.75, "KMDW", "KORD", "KXLOWTCHI"),
    ("KSFO", 37.62, -122.38, "KSFO", "KSFO", "KXLOWTSFO"),
]

# ---------------------------------------------------------------------------
# Step 1: Fetch HRRR daily min temps
# ---------------------------------------------------------------------------
def fetch_hrrr_daily_min(station_code, lat, lon, start_date, end_date):
    """Fetch HRRR daily min temperature from Historical Forecast API."""
    params = {
        "latitude": lat,
        "longitude": lon,
        "start_date": start_date,
        "end_date": end_date,
        "daily": "temperature_2m_min",
        "models": "ncep_hrrr_conus",
        "temperature_unit": "fahrenheit",
        "timezone": "America/New_York",
    }

    for attempt in range(3):
        try:
            r = requests.get(HISTORICAL_FORECAST_URL, params=params, timeout=120)
            if r.status_code == 200:
                break
            print(f"  {station_code}: HTTP {r.status_code} — retry {attempt+1}/3", file=sys.stderr)
            time.sleep(2 ** attempt)
        except Exception as e:
            print(f"  {station_code}: {e} — retry {attempt+1}/3", file=sys.stderr)
            time.sleep(2 ** attempt)
    else:
        print(f"  {station_code}: FAILED after 3 attempts", file=sys.stderr)
        return {}

    data = r.json()
    daily = data.get("daily", {})
    if not daily:
        print(f"  {station_code}: No daily data in response", file=sys.stderr)
        return {}

    dates = daily.get("time", [])
    temps = daily.get("temperature_2m_min", [])

    result = {}
    for d, t in zip(dates, temps):
        if t is not None:
            result[d] = t
    print(f"  {station_code}: fetched {len(result)} daily min temp records")
    return result


# ---------------------------------------------------------------------------
# Step 2: Compute daily min from hourly ensemble data
# ---------------------------------------------------------------------------
def compute_daily_min_from_hourly(station_code):
    """Load hourly ensemble CSV and compute per-model daily minimum."""
    path = HOURLY_DIR / f"ensemble_{station_code}_hourly.csv"
    if not path.exists():
        print(f"  No hourly data for {station_code} at {path}")
        return None, None, None

    data = []
    with open(path) as f:
        reader = csv.DictReader(f)
        for row in reader:
            data.append(row)

    print(f"  {station_code}: {len(data)} hourly records loaded")

    daily_gfs = defaultdict(list)
    daily_icon = defaultdict(list)
    daily_gem = defaultdict(list)

    for row in data:
        d = row.get("date", "")
        try:
            g = float(row["temp_gfs_seamless_f"]) if row.get("temp_gfs_seamless_f") else np.nan
            i = float(row["temp_icon_global_f"]) if row.get("temp_icon_global_f") else np.nan
            ge = float(row["temp_gem_global_f"]) if row.get("temp_gem_global_f") else np.nan
        except (ValueError, KeyError):
            continue
        if not np.isnan(g): daily_gfs[d].append(g)
        if not np.isnan(i): daily_icon[d].append(i)
        if not np.isnan(ge): daily_gem[d].append(ge)

    dates = sorted(set(list(daily_gfs.keys()) + list(daily_icon.keys()) + list(daily_gem.keys())))
    gfs_mins = {d: float(np.min(v)) for d, v in daily_gfs.items() if v}
    icon_mins = {d: float(np.min(v)) for d, v in daily_icon.items() if v}
    gem_mins = {d: float(np.min(v)) for d, v in daily_gem.items() if v}

    print(f"  {station_code}: daily mins — GFS: {len(gfs_mins)} ICON: {len(icon_mins)} GEM: {len(gem_mins)}")
    return gfs_mins, icon_mins, gem_mins


# ---------------------------------------------------------------------------
# Step 3: Load ACIS ground truth
# ---------------------------------------------------------------------------
def load_acis_mint(acis_station):
    """Load ACIS daily data and return {date_str: mint_f}."""
    path = ACIS_DIR / f"acis_{acis_station}_daily.csv"
    if not path.exists():
        print(f"  No ACIS data for {acis_station} at {path}")
        return {}
    result = {}
    with open(path) as f:
        reader = csv.DictReader(f)
        for row in reader:
            try:
                result[row["date"]] = float(row["mint"])
            except (ValueError, KeyError):
                pass
    return result


# ---------------------------------------------------------------------------
# Step 4: Bracket center calculation (from lowt_ev_pipeline_backtest.py)
# ---------------------------------------------------------------------------
def bracket_center(row):
    """Get the center temperature of a LOWT bracket."""
    st = str(row.get('strike_type', '')).strip().lower()
    try:
        if st == 'between' or st == 'b':
            floor = float(row.get('floor_strike', 'nan'))
            cap = float(row.get('cap_strike', 'nan'))
            if not np.isnan(floor) and not np.isnan(cap):
                return (floor + cap) / 2
        elif st == 'less' or st == 'l':
            cap = float(row.get('cap_strike', 'nan'))
            if not np.isnan(cap):
                return cap - 0.5
        elif st == 'greater' or st == 'g':
            floor = float(row.get('floor_strike', 'nan'))
            if not np.isnan(floor):
                return floor
    except (ValueError, TypeError):
        pass
    return None


# ---------------------------------------------------------------------------
# Step 5: Load LOWT T-24h market prices and compute mu_k
# ---------------------------------------------------------------------------
def load_lowt_t24h(series_ticker):
    """Load LOWT CSV and filter to T-24h snapshots."""
    path = DATA_RAW / f"{series_ticker}_prices.csv"
    if not path.exists():
        print(f"  No raw data for {series_ticker}, trying processed...")
        path = ROOT / "data" / "processed" / f"{series_ticker}_normalized.csv"
        if not path.exists():
            print(f"  No data for {series_ticker} at all")
            return None

    df = pd.read_csv(path)

    # Filter to T-24h
    if 'target_hours_before' in df.columns:
        t24 = df[df['target_hours_before'] == 24].copy()
    else:
        # Normalized CSV is already T-24h
        t24 = df.copy()

    if len(t24) == 0:
        print(f"  {series_ticker}: No T-24h data found")
        return None

    t24['event_date_dt'] = pd.to_datetime(t24['event_date']).dt.date
    t24['yes_mid'] = (t24['yes_bid'] + t24['yes_ask']) / 2

    n_events = t24['event_ticker'].nunique()
    n_resolved = t24[t24['actual_temp'].notna()]['event_ticker'].nunique() if 'actual_temp' in t24.columns else 0
    print(f"  {series_ticker}: {len(t24)} rows, {n_events} events, {n_resolved} resolved")

    # Compute mu_k per event date
    event_mu_k = {}
    for event_date, group in t24.groupby('event_date_dt'):
        brackets = []
        for _, r in group.iterrows():
            center = bracket_center(r)
            if center is None:
                continue
            mid = r['yes_mid']
            if mid <= 0:
                continue
            brackets.append({'center': center, 'midpoint': mid})

        if len(brackets) < 3:
            continue

        # Probability-weighted mean
        total_prob = sum(b['midpoint'] for b in brackets)
        if total_prob <= 0:
            continue
        mu_k = sum(b['center'] * b['midpoint'] / total_prob for b in brackets)
        event_mu_k[event_date] = mu_k

    print(f"  {series_ticker}: {len(event_mu_k)} events with valid mu_k")
    return event_mu_k


# ---------------------------------------------------------------------------
# Step 6: Train and evaluate Ridge ensembles
# ---------------------------------------------------------------------------
def train_and_evaluate_ridge(dates_data, city_name):
    """Train Ridge ensembles and evaluate on walk-forward OOS."""
    complete = [d for d in dates_data if None not in d[1:]]
    if len(complete) < 60:
        print(f"  {city_name}: only {len(complete)} complete records, skipping")
        return None

    complete.sort(key=lambda x: x[0])
    split_idx = int(len(complete) * 2 / 3)
    train = complete[:split_idx]
    test = complete[split_idx:]

    print(f"  {city_name}: {len(train)} train, {len(test)} test samples")

    def build_xy(data, feat_indices):
        X, y = [], []
        for d in data:
            X.append([d[i] for i in feat_indices])
            y.append(d[-1])
        return np.array(X), np.array(y)

    # Feature indices: date=0, gfs=1, icon=2, gem=3, hrrr=4, actual=5
    X3, y = build_xy(train, [1, 2, 3])
    Xt3, yt = build_xy(test, [1, 2, 3])

    m3 = RidgeCV(alphas=np.logspace(-3, 3, 13), cv=5).fit(X3, y)
    p3 = m3.predict(Xt3)
    mae3 = mean_absolute_error(yt, p3)

    X4, _ = build_xy(train, [1, 2, 3, 4])
    Xt4, _ = build_xy(test, [1, 2, 3, 4])
    m4 = RidgeCV(alphas=np.logspace(-3, 3, 13), cv=5).fit(X4, y)
    p4 = m4.predict(Xt4)
    mae4 = mean_absolute_error(yt, p4)

    Xgh, _ = build_xy(train, [1, 4])
    Xtgh, _ = build_xy(test, [1, 4])
    mgh = RidgeCV(alphas=np.logspace(-3, 3, 13), cv=5).fit(Xgh, y)
    pgh = mgh.predict(Xtgh)
    maegh = mean_absolute_error(yt, pgh)

    results = {
        "city": city_name,
        "n_train": len(train),
        "n_test": len(test),
        "mae_3model": round(mae3, 4),
        "mae_4model": round(mae4, 4),
        "mae_gfs_hrrr": round(maegh, 4),
        "improvement_3to4": round(mae3 - mae4, 4),
        "improvement_pct": round((mae3 - mae4) / mae3 * 100, 2) if mae3 > 0 else 0,
        "coefs_3model": {
            "gfs": round(m3.coef_[0], 4), "icon": round(m3.coef_[1], 4),
            "gem": round(m3.coef_[2], 4), "intercept": round(m3.intercept_, 4),
        },
        "coefs_4model": {
            "gfs": round(m4.coef_[0], 4), "icon": round(m4.coef_[1], 4),
            "gem": round(m4.coef_[2], 4), "hrrr": round(m4.coef_[3], 4),
            "intercept": round(m4.intercept_, 4),
        },
        "predictions": {
            "dates": [d[0] for d in test],
            "actual": [round(d[-1], 2) for d in test],
            "pred_3model": [round(p, 2) for p in p3],
            "pred_4model": [round(p, 2) for p in p4],
        },
    }
    return results


# =========================================================================
# MAIN
# =========================================================================
print("=" * 70)
print("HRRR MIN TEMPERATURE INTEGRATION FOR LOWT MARKETS")
print("=" * 70)

# ---- Step 1: Fetch HRRR daily min temps ----
print("\n" + "=" * 70)
print("STEP 1: Fetch HRRR Daily Min Temps")
print("=" * 70)

hrrr_all = {}
for short_name, lat, lon, hourly_st, acis_st, series in CITIES:
    print(f"\n  Fetching HRRR min temp for {short_name}...")
    hrrr_all[short_name] = fetch_hrrr_daily_min(short_name, lat, lon, "2024-01-01", "2026-06-30")

# Save raw HRRR data
with open(OUTPUT_DIR / "hrrr_data_raw.csv", "w", newline="") as f:
    w = csv.writer(f)
    w.writerow(["station", "date", "temp_f"])
    for short_name in sorted(hrrr_all.keys()):
        for d in sorted(hrrr_all[short_name].keys()):
            w.writerow([short_name, d, round(hrrr_all[short_name][d], 1)])
total_hrrr = sum(len(v) for v in hrrr_all.values())
print(f"\n  Saved {total_hrrr} HRRR min-temp records")

# ---- Step 2-3: Daily ensemble min + ACIS ----
print("\n" + "=" * 70)
print("STEPS 2-3: Compute Daily Ensemble Min + ACIS")
print("=" * 70)

daily_data = {}
for short_name, lat, lon, hourly_st, acis_st, series in CITIES:
    print(f"\n  Processing {short_name}...")
    gfs_mins, icon_mins, gem_mins = compute_daily_min_from_hourly(hourly_st)
    acis = load_acis_mint(acis_st)
    hrrr = hrrr_all.get(short_name, {})

    all_dates = sorted(set(
        list(gfs_mins.keys() if gfs_mins else []) +
        list(icon_mins.keys() if icon_mins else []) +
        list(gem_mins.keys() if gem_mins else []) +
        list(hrrr.keys()) + list(acis.keys())
    ))
    merged = []
    for d in all_dates:
        g = gfs_mins.get(d) if gfs_mins else None
        i = icon_mins.get(d) if icon_mins else None
        ge = gem_mins.get(d) if gem_mins else None
        h = hrrr.get(d)
        a = acis.get(d)
        merged.append((d, g, i, ge, h, a))
    daily_data[short_name] = merged
    print(f"  {short_name}: {len(merged)} merged date records")

# Save merged data
with open(OUTPUT_DIR / "daily_min_data.csv", "w", newline="") as f:
    w = csv.writer(f)
    w.writerow(["station", "date", "gfs_min_f", "icon_min_f", "gem_min_f", "hrrr_min_f", "actual_min_f"])
    for short_name in sorted(daily_data.keys()):
        for d, g, i, ge, h, a in daily_data[short_name]:
            w.writerow([short_name, d,
                        round(g, 2) if g is not None else "",
                        round(i, 2) if i is not None else "",
                        round(ge, 2) if ge is not None else "",
                        round(h, 2) if h is not None else "",
                        round(a, 2) if a is not None else ""])

# ---- Step 4: Train Ridge ensembles ----
print("\n" + "=" * 70)
print("STEP 4: Train Ridge Ensembles")
print("=" * 70)

all_results = {}
for short_name, lat, lon, hourly_st, acis_st, series in CITIES:
    print(f"\n  Training Ridge for {short_name}...")
    r = train_and_evaluate_ridge(daily_data[short_name], short_name)
    if r:
        all_results[short_name] = r
        c = r["coefs_4model"]
        print(f"    3-model MAE: {r['mae_3model']:.4f}°F")
        print(f"    4-model MAE: {r['mae_4model']:.4f}°F  (Δ{r['improvement_3to4']:+.4f})")
        print(f"    GFS+HRRR MAE: {r['mae_gfs_hrrr']:.4f}°F")
        print(f"    Coefs: GFS={c['gfs']:.3f} ICON={c['icon']:.3f} GEM={c['gem']:.3f} HRRR={c['hrrr']:.3f} intercept={c['intercept']:.2f}")

# ---- Step 5: Section C Gate Evaluation ----
print("\n" + "=" * 70)
print("STEP 5: Section C Gate Evaluation")
print("=" * 70)

# Load LOWT market prices
print("\n  Loading LOWT T-24h market prices...")
market_mu_k = {}
for short_name, lat, lon, hourly_st, acis_st, series in CITIES:
    mu_k = load_lowt_t24h(series)
    if mu_k:
        market_mu_k[short_name] = mu_k
        print(f"  {short_name}: {len(mu_k)} events with mu_k")

# For each city, evaluate gate on test period dates
gate_results = []
for short_name in sorted(all_results.keys()):
    r = all_results[short_name]
    if "predictions" not in r:
        continue

    test_dates = r["predictions"]["dates"]
    mu_k = market_mu_k.get(short_name, {})

    # Get actual + ensemble predictions by date
    actual_map = dict(zip(r["predictions"]["dates"], r["predictions"]["actual"]))
    pred3_map = dict(zip(r["predictions"]["dates"], r["predictions"]["pred_3model"]))
    pred4_map = dict(zip(r["predictions"]["dates"], r["predictions"]["pred_4model"]))

    # Find common dates between predictions (test period) and market mu_k
    # mu_k keys are date objects; test_dates are date strings
    common = []
    for td in test_dates:
        td_date = datetime.strptime(td, "%Y-%m-%d").date()
        if td_date in mu_k and mu_k[td_date] is not None and actual_map.get(td) is not None:
            common.append(td)

    if len(common) < 10:
        print(f"\n  {short_name}: only {len(common)} common dates with valid mu_k — insufficient for gate")
        gate_results.append({
            "city": short_name,
            "n_market_dates": len(common),
            "mae_3model": r["mae_3model"], "mae_4model": r["mae_4model"],
            "market_mae_muk": None, "delta_3model": None, "delta_4model": None,
            "gate_3model": "INSUFFICIENT", "gate_4model": "INSUFFICIENT",
            "improvement_3to4": r["improvement_3to4"],
            "improvement_pct": r["improvement_pct"],
        })
        continue

    # Compute MAEs on common dates
    actuals = [actual_map[d] for d in common]
    p3 = [pred3_map[d] for d in common]
    p4 = [pred4_map[d] for d in common]
    muk = [float(mu_k[datetime.strptime(d, "%Y-%m-%d").date()]) for d in common]

    # Filter out any remaining NaN
    valid = [(a, p3v, p4v, mv) for a, p3v, p4v, mv in zip(actuals, p3, p4, muk)
             if not (np.isnan(a) or np.isnan(p3v) or np.isnan(p4v) or np.isnan(mv))]
    if len(valid) < 10:
        print(f"\n  {short_name}: {len(valid)} valid (non-NaN) dates — insufficient")
        gate_results.append({
            "city": short_name, "n_market_dates": len(valid),
            "mae_3model": r["mae_3model"], "mae_4model": r["mae_4model"],
            "market_mae_muk": None,
            "delta_3model": None, "delta_4model": None,
            "gate_3model": "INSUFFICIENT", "gate_4model": "INSUFFICIENT",
            "improvement_3to4": r["improvement_3to4"],
            "improvement_pct": r["improvement_pct"],
        })
        continue

    actuals, p3, p4, muk = zip(*valid)
    mae3 = mean_absolute_error(actuals, p3)
    mae4 = mean_absolute_error(actuals, p4)
    maem = mean_absolute_error(actuals, muk)

    delta3 = mae3 - maem
    delta4 = mae4 - maem
    gate3 = "PASS" if mae3 < maem else "FAIL"
    gate4 = "PASS" if mae4 < maem else "FAIL"

    gate_results.append({
        "city": short_name,
        "n_market_dates": len(common),
        "mae_3model": round(mae3, 3),
        "mae_4model": round(mae4, 3),
        "market_mae_muk": round(maem, 3),
        "delta_3model": round(delta3, 3),
        "delta_4model": round(delta4, 3),
        "gate_3model": gate3,
        "gate_4model": gate4,
        "improvement_3to4": round(mae3 - mae4, 3),
        "improvement_pct": round((mae3 - mae4) / mae3 * 100, 2) if mae3 > 0 else 0,
    })

    print(f"\n  {short_name} — Section C Gate Results ({len(common)} test dates):")
    print(f"    3-model ensemble MAE: {mae3:.3f}°F")
    print(f"    4-model (+HRRR) MAE:  {mae4:.3f}°F")
    print(f"    Market mu_k MAE:      {maem:.3f}°F")
    print(f"    3-model vs market:    {delta3:+.3f}°F  [{gate3}]")
    print(f"    4-model vs market:    {delta4:+.3f}°F  [{gate4}]")

# Save gate results
with open(OUTPUT_DIR / "gate_comparison.csv", "w", newline="") as f:
    w = csv.writer(f)
    w.writerow(["city", "n_market_dates", "mae_3model", "mae_4model", "market_mae_muk",
                 "delta_3model", "delta_4model", "gate_3model", "gate_4model",
                 "improvement_3to4", "improvement_pct"])
    for gr in gate_results:
        w.writerow([gr["city"], gr["n_market_dates"],
                    gr.get("mae_3model", ""), gr.get("mae_4model", ""),
                    gr.get("market_mae_muk", ""), gr.get("delta_3model", ""),
                    gr.get("delta_4model", ""), gr["gate_3model"], gr["gate_4model"],
                    gr.get("improvement_3to4", ""), gr.get("improvement_pct", "")])

# ---- Save ensemble results ----
with open(OUTPUT_DIR / "ensemble_results.csv", "w", newline="") as f:
    w = csv.writer(f)
    w.writerow(["city", "n_train", "n_test", "mae_3model", "mae_4model", "mae_gfs_hrrr",
                 "improvement_3to4", "improvement_pct", "alpha_3model", "alpha_4model"])
    for short_name in sorted(all_results.keys()):
        r = all_results[short_name]
        w.writerow([short_name, r["n_train"], r["n_test"],
                    r["mae_3model"], r["mae_4model"], r["mae_gfs_hrrr"],
                    r["improvement_3to4"], r["improvement_pct"],
                    r.get("alpha_3model", ""), r.get("alpha_4model", "")])

# ---- Save Ridge coefficients ----
coefs_4model = {}
for short_name in sorted(all_results.keys()):
    coefs_4model[short_name] = all_results[short_name]["coefs_4model"]
with open(OUTPUT_DIR / "ridge_coefficients.json", "w") as f:
    json.dump(coefs_4model, f, indent=2)

# ---- Summary ----
print("\n" + "=" * 70)
print("SUMMARY")
print("=" * 70)

print("\n  Ensemble MAE Results (walk-forward OOS):")
print(f"  {'City':<10} {'3-Model':>10} {'4-Model':>10} {'GFS+HRRR':>10} {'Δ(3→4)':>10} {'Δ%':>10}")
print(f"  {'-'*10:<10} {'-'*10:>10} {'-'*10:>10} {'-'*10:>10} {'-'*10:>10} {'-'*10:>10}")
for short_name in sorted(all_results.keys()):
    r = all_results[short_name]
    print(f"  {short_name:<10} {r['mae_3model']:>10.4f} {r['mae_4model']:>10.4f} {r['mae_gfs_hrrr']:>10.4f} {r['improvement_3to4']:>+10.4f} {r['improvement_pct']:>+9.2f}%")

print("\n  Section C Gate Results:")
hdr = f"  {'City':<10} {'N':>5} {'3-Model':>9} {'4-Model':>9} {'Market':>9} {'3-Gate':>8} {'4-Gate':>8} {'Δ3vMkt':>9} {'Δ4vMkt':>9}"
print(hdr)
print(f"  {'-'*10:<10} {'-'*5:>5} {'-'*9:>9} {'-'*9:>9} {'-'*9:>9} {'-'*8:>8} {'-'*8:>8} {'-'*9:>9} {'-'*9:>9}")
for gr in gate_results:
    m3 = f"{gr['mae_3model']:.3f}" if gr.get('mae_3model') else "N/A"
    m4 = f"{gr['mae_4model']:.3f}" if gr.get('mae_4model') else "N/A"
    mk = f"{gr['market_mae_muk']:.3f}" if gr.get('market_mae_muk') else "N/A"
    d3 = f"{gr['delta_3model']:+.3f}" if gr.get('delta_3model') is not None else "N/A"
    d4 = f"{gr['delta_4model']:+.3f}" if gr.get('delta_4model') is not None else "N/A"
    print(f"  {gr['city']:<10} {gr['n_market_dates']:>5} {m3:>9} {m4:>9} {mk:>9} {gr['gate_3model']:>8} {gr['gate_4model']:>8} {d3:>9} {d4:>9}")

print(f"\n  Ridge Coefficients (4-model):")
print(f"  {'City':<10} {'GFS':>8} {'ICON':>8} {'GEM':>8} {'HRRR':>8} {'Intercept':>10}")
print(f"  {'-'*10:<10} {'-'*8:>8} {'-'*8:>8} {'-'*8:>8} {'-'*8:>8} {'-'*10:>10}")
for short_name in sorted(all_results.keys()):
    c = all_results[short_name]["coefs_4model"]
    print(f"  {short_name:<10} {c['gfs']:>8.3f} {c['icon']:>8.3f} {c['gem']:>8.3f} {c['hrrr']:>8.3f} {c['intercept']:>10.2f}")

print(f"\n  Outputs: {OUTPUT_DIR}")
print("Done.")
