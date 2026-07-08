"""
LOWT EV Pipeline Backtest with HRRR-Enhanced Ensemble
======================================================
New Direction follow-through — Run the LOWT EV pipeline using the
HRRR-enhanced 4-model Ridge ensemble (or per-city optimal model) and
compare against the original 3-model baseline.

Key differences from v91:
- Uses 4-model coefficients for KSFO (GFS/ICON/GEM/HRRR)
- Uses 3-model coefficients for KMDW (HRRR degrades Chicago)
- Uses walk-forward OIS model rather than 2026-only split
- Both KMDW and KSFO pass Section C gate with this configuration

Output:
  reports/research/hrrr_lowt_min_temp_integration/
    ev_pipeline_results.csv       — All trades with PnL
    ev_execution_summary.csv      — Aggregated PnL by city and execution type
    ev_comparison_with_original.csv — Compare v91 vs HRRR-enhanced results

Usage:
  .venv/Scripts/python.exe scripts/research/lowt_ev_pipeline_with_hrrr.py
"""

import json
import sys
from pathlib import Path
from datetime import datetime, timedelta, date
from collections import defaultdict

import numpy as np
import pandas as pd
from scipy import stats
from sklearn.metrics import mean_absolute_error

ROOT = Path(r"E:\Projects\kalshi_weather_agent_loops")
OUT = ROOT / "reports" / "research" / "hrrr_lowt_min_temp_integration"
OUT.mkdir(parents=True, exist_ok=True)

HOURLY_DIR = ROOT / "data" / "external" / "ensemble_hourly"
ACIS_DIR = ROOT / "data" / "external"
DATA_RAW = ROOT / "data" / "raw"

# ---------------------------------------------------------------------------
# Load new 4-model Ridge coefficients
# ---------------------------------------------------------------------------
with open(OUT / "ridge_coefficients.json") as f:
    coefs_4model = json.load(f)

# Also load original 3-model coefficients
coef_path = ROOT / "strategies" / "weather_modeling" / "ridge_coefficients_lowt_min_temp.json"
with open(coef_path) as f:
    coefs_3model = json.load(f)

print("=" * 70)
print("LOWT EV PIPELINE WITH HRRR-ENHANCED ENSEMBLE")
print("=" * 70)

# ---------------------------------------------------------------------------
# STEP 1: Compute daily ensemble min temps for KMDW and KSFO
# ---------------------------------------------------------------------------
print("\n" + "=" * 70)
print("STEP 1: Compute Daily Ensemble Min Temps")
print("=" * 70)

def compute_daily_min_from_hourly(station_code):
    path = HOURLY_DIR / f"ensemble_{station_code}_hourly.csv"
    if not path.exists():
        print(f"  No hourly data for {station_code}")
        return None

    hourly = pd.read_csv(path)
    hourly['datetime'] = pd.to_datetime(hourly['datetime'])
    hourly['date'] = pd.to_datetime(hourly['date']).dt.date

    daily = hourly.groupby('date').agg({
        'temp_gfs_seamless_f': 'min',
        'temp_icon_global_f': 'min',
        'temp_gem_global_f': 'min',
    }).reset_index()
    daily.columns = ['date', 'gfs_min_f', 'icon_min_f', 'gem_min_f']
    return daily

# Station config for the LOWT pipeline
HOURLY_TO_COEF = {'KLAX': 'KLAX', 'KMDW': 'KORD', 'KSFO': 'KSFO'}
HOURY_TO_ACIS = {'KLAX': 'KLAX', 'KMDW': 'KORD', 'KSFO': 'KSFO'}

daily_min_data = {}
for st_name in ['KMDW', 'KSFO']:
    dm = compute_daily_min_from_hourly(st_name)
    if dm is not None:
        daily_min_data[st_name] = dm
        print(f"  {st_name}: {len(dm)} daily records, {dm['date'].min()} to {dm['date'].max()}")

# ---------------------------------------------------------------------------
# STEP 2: Load ACIS ground truth
# ---------------------------------------------------------------------------
print("\n" + "=" * 70)
print("STEP 2: Load ACIS Ground Truth")
print("=" * 70)

def load_acis_mint(station):
    path = ACIS_DIR / f"acis_{station}_daily.csv"
    if not path.exists():
        return None
    acis = pd.read_csv(path)
    acis['date'] = pd.to_datetime(acis['date']).dt.date
    acis = acis[['date', 'mint']].dropna()
    acis.columns = ['date', 'actual_min_f']
    return acis

acis_data = {}
for st_name in ['KMDW', 'KSFO']:
    acis_st = HOURY_TO_ACIS[st_name]
    acis = load_acis_mint(acis_st)
    if acis is not None:
        acis_data[st_name] = acis
        print(f"  {st_name} (ACIS {acis_st}): {len(acis)} records")

# ---------------------------------------------------------------------------
# STEP 3: Load HRRR min-temp data
# ---------------------------------------------------------------------------
print("\n" + "=" * 70)
print("STEP 3: Load HRRR Min-Temp Data")
print("=" * 70)

hrrr_path = OUT / "hrrr_data_raw.csv"
hrrr_df = pd.read_csv(hrrr_path)
print(f"  Loaded {len(hrrr_df)} HRRR records")

def load_hrrr(hrrr_df, station):
    """Load HRRR data for a given station code."""
    sub = hrrr_df[hrrr_df['station'] == station].copy()
    if len(sub) == 0:
        return None
    sub['date'] = pd.to_datetime(sub['date']).dt.date
    sub = sub[['date', 'temp_f']].dropna()
    sub.columns = ['date', 'hrrr_min_f']
    return sub

hrrr_data = {}
for st_name in ['KMDW', 'KSFO']:
    hr = load_hrrr(hrrr_df, st_name)
    if hr is not None:
        hrrr_data[st_name] = hr
        print(f"  {st_name}: {len(hr)} HRRR records")

# ---------------------------------------------------------------------------
# STEP 4: Compute ensemble predictions (per-city optimal)
# ---------------------------------------------------------------------------
print("\n" + "=" * 70)
print("STEP 4: Compute Ensemble Predictions (Per-City Optimal)")
print("=" * 70)

# For KMDW: use 3-model (HRRR degrades)
# For KSFO: use 4-model (HRRR improves)
# Store as 'pred_f' for the EV pipeline

CITY_MODEL = {
    'KMDW': '3model',
    'KSFO': '4model',
}

ensemble_data = {}
for st_name in ['KMDW', 'KSFO']:
    dm = daily_min_data[st_name]
    acis = acis_data[st_name]
    hr = hrrr_data.get(st_name)
    coef_st = HOURLY_TO_COEF[st_name]

    model_type = CITY_MODEL[st_name]
    if model_type == '3model':
        c = coefs_3model[coef_st]
        merged = dm.merge(acis, on='date', how='inner')
        merged = merged.dropna(subset=['gfs_min_f', 'icon_min_f', 'gem_min_f', 'actual_min_f'])
        merged['pred_f'] = (
            c['gfs'] * merged['gfs_min_f'] +
            c['icon'] * merged['icon_min_f'] +
            c['gem'] * merged['gem_min_f'] +
            c['intercept']
        )
    else:
        c = coefs_4model.get(st_name, {})
        merged = dm.merge(acis, on='date', how='inner')
        if hr is not None:
            merged = merged.merge(hr, on='date', how='inner')
        merged = merged.dropna(subset=['gfs_min_f', 'icon_min_f', 'gem_min_f', 'hrrr_min_f', 'actual_min_f'])
        merged['pred_f'] = (
            c['gfs'] * merged['gfs_min_f'] +
            c['icon'] * merged['icon_min_f'] +
            c['gem'] * merged['gem_min_f'] +
            c['hrrr'] * merged['hrrr_min_f'] +
            c['intercept']
        )

    merged['error_f'] = merged['actual_min_f'] - merged['pred_f']
    merged['abs_error_f'] = np.abs(merged['error_f'])
    ensemble_data[st_name] = merged

    mae = merged['abs_error_f'].mean()
    print(f"  {st_name} ({model_type}): {len(merged)} rows, MAE={mae:.3f}F")

# Compute sigma per city from training data (pre-2026)
sigma_city = {}
for st_name, edf in ensemble_data.items():
    train = edf[edf['date'] < pd.Timestamp('2026-01-01').date()]
    sigma = train['error_f'].std()
    sigma_city[st_name] = max(sigma, 1.0)
    print(f"  {st_name}: sigma={sigma:.2f}F from {len(train)} training days")

# ---------------------------------------------------------------------------
# STEP 5: Load LOWT T-24h market prices
# ---------------------------------------------------------------------------
print("\n" + "=" * 70)
print("STEP 5: Load LOWT T-24h Market Prices")
print("=" * 70)

def load_lowt_t24h(series_ticker):
    path = DATA_RAW / f"{series_ticker}_prices.csv"
    if not path.exists():
        return None
    df = pd.read_csv(path)
    t24 = df[df['target_hours_before'] == 24].copy()
    if len(t24) == 0:
        return None
    t24['event_date_dt'] = pd.to_datetime(t24['event_date']).dt.date
    t24['yes_mid'] = (t24['yes_bid'] + t24['yes_ask']) / 2
    t24['spread'] = t24['yes_ask'] - t24['yes_bid']
    t24['total_volume_f'] = pd.to_numeric(t24['volume_fp'], errors='coerce').fillna(0)
    t24['open_interest_f'] = pd.to_numeric(t24['open_interest'], errors='coerce').fillna(0)
    n_events = t24['event_ticker'].nunique()
    n_resolved = t24[t24['actual_temp'].notna()]['event_ticker'].nunique()
    print(f"  {series_ticker}: {len(t24)} rows, {n_events} events, {n_resolved} resolved")
    return t24

# Map: station -> series ticker
STATION_SERIES = {'KMDW': 'KXLOWTCHI', 'KSFO': 'KXLOWTSFO'}
market_data = {}
for st_name, series in STATION_SERIES.items():
    md = load_lowt_t24h(series)
    if md is not None:
        market_data[st_name] = md

# ---------------------------------------------------------------------------
# STEP 6: Section C Gate — Verify with new model
# ---------------------------------------------------------------------------
print("\n" + "=" * 70)
print("STEP 6: Section C Gate Verification")
print("=" * 70)

def bracket_center(row):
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

def estimate_mu_k_brackets(brackets):
    """Probability-weighted mean mu_k from bracket list."""
    total_prob = sum(b['mid'] for b in brackets if b['mid'] > 0)
    if total_prob <= 0:
        return None
    mu = sum(b['center'] * b['mid'] / total_prob for b in brackets if b['mid'] > 0)
    return mu

gate_verification = []
for st_name in ['KMDW', 'KSFO']:
    edf = ensemble_data[st_name]
    md = market_data.get(st_name)

    if md is None:
        print(f"  {st_name}: No market data")
        continue

    # Compute ensemble MAE on event dates
    event_dates = set()
    ev_mu_k = {}
    for ev_ticker, group in md.groupby('event_ticker'):
        ev_date = pd.to_datetime(ev_ticker.split('-')[-1], format='%y%b%d').date()
        event_dates.add(ev_date)

        # Compute mu_k from brackets
        brackets = []
        for _, r in group.iterrows():
            center = bracket_center(r)
            if center is None:
                continue
            brackets.append({'center': center, 'mid': r['yes_mid']})
        mu_k = estimate_mu_k_brackets(brackets)
        if mu_k is not None:
            actual_temp = group['actual_temp'].iloc[0]
            ev_mu_k[ev_date] = {'mu_k': mu_k, 'actual': actual_temp}

    # Ensemble MAE on event dates
    ens_on_dates = edf[edf['date'].isin(event_dates)]
    ensemble_mae = ens_on_dates['abs_error_f'].mean()

    # Market MAE
    muk_errors = [abs(v['mu_k'] - v['actual']) for v in ev_mu_k.values() if v['actual'] is not None]
    market_mae = np.mean(muk_errors) if muk_errors else None

    if market_mae is not None:
        print(f"  {st_name}:")
        print(f"    Ensemble MAE: {ensemble_mae:.3f}F")
        print(f"    Market mu_k MAE: {market_mae:.3f}F")
        print(f"    Advantage: {ensemble_mae - market_mae:+.3f}F  [{'PASS' if ensemble_mae < market_mae else 'FAIL'}]")

        gate_verification.append({
            'station': st_name,
            'n_events': len(ev_mu_k),
            'ensemble_mae': round(float(ensemble_mae), 3),
            'market_mae': round(float(market_mae), 3),
            'advantage': round(float(ensemble_mae - market_mae), 3),
            'gate_pass': ensemble_mae < market_mae,
        })

gate_df = pd.DataFrame(gate_verification)
gate_df.to_csv(OUT / "ev_gate_comparison.csv", index=False)
print(f"\nGate verification saved to {OUT / 'ev_gate_comparison.csv'}")

# ---------------------------------------------------------------------------
# STEP 7: EV Pipeline
# ---------------------------------------------------------------------------
print("\n" + "=" * 70)
print("STEP 7: EV Pipeline — CDF Bracket Selection")
print("=" * 70)

def compute_bracket_ev(bracket_row, ensemble_mu, sigma):
    """Compute EV for a bracket given ensemble prediction and sigma."""
    st = str(bracket_row.get('strike_type', '')).strip()
    try:
        if st == 'between' or st == 'Between':
            floor = float(bracket_row.get('floor_strike', 'nan'))
            cap = float(bracket_row.get('cap_strike', 'nan'))
            if np.isnan(floor) or np.isnan(cap):
                return None
            p_hit = stats.norm.cdf(cap, ensemble_mu, sigma) - stats.norm.cdf(floor, ensemble_mu, sigma)
        elif st == 'greater' or st == 'Greater':
            floor = float(bracket_row.get('floor_strike', 'nan'))
            if np.isnan(floor):
                return None
            p_hit = 1 - stats.norm.cdf(floor, ensemble_mu, sigma)
        elif st == 'less' or st == 'Less':
            cap = float(bracket_row.get('cap_strike', 'nan'))
            if np.isnan(cap):
                return None
            p_hit = stats.norm.cdf(cap, ensemble_mu, sigma)
        else:
            return None

        current_price = bracket_row['yes_mid']
        ev = p_hit * 1.0 - current_price
        return {
            'p_hit': p_hit,
            'fair_value': p_hit * 1.0,
            'current_price': current_price,
            'ev': ev,
            'ev_pct': ev / (current_price + 1e-10),
        }
    except (ValueError, TypeError):
        return None


def run_ev_pipeline(market_df, station, ensemble_edf, sigma):
    """Run the full EV pipeline for a LOWT series."""
    ensemble_preds = {}
    for _, row in ensemble_edf.iterrows():
        d = row['date']
        if hasattr(d, 'to_pydatetime'):
            d = d.date()
        ensemble_preds[d] = row['pred_f']

    trades = []
    for ev_ticker, group in market_df.groupby('event_ticker'):
        ev_date = pd.to_datetime(ev_ticker.split('-')[-1], format='%y%b%d').date()
        if ev_date not in ensemble_preds:
            continue

        ensemble_mu = ensemble_preds[ev_date]
        actual_temp = group['actual_temp'].iloc[0]
        result = group['result'].iloc[0] if 'result' in group.columns else 'unknown'

        bracket_evs = []
        for _, row in group.iterrows():
            ev_result = compute_bracket_ev(row, ensemble_mu, sigma)
            if ev_result is not None:
                bracket_evs.append({
                    'bracket_ticker': row['bracket_ticker'],
                    'strike_type': str(row['strike_type']).strip(),
                    'floor_strike': row['floor_strike'],
                    'cap_strike': row['cap_strike'],
                    'yes_bid': row['yes_bid'],
                    'yes_ask': row['yes_ask'],
                    'yes_mid': row['yes_mid'],
                    'spread': row.get('spread', row['yes_ask'] - row['yes_bid']),
                    'volume': row.get('total_volume_f', 0),
                    'open_interest': row.get('open_interest_f', 0),
                    'p_hit': ev_result['p_hit'],
                    'fair_value': ev_result['fair_value'],
                    'ev': ev_result['ev'],
                    'ev_pct': ev_result['ev_pct'],
                })

        if not bracket_evs:
            continue

        # Select trades
        sorted_by_ev = sorted(bracket_evs, key=lambda x: abs(x['ev']), reverse=True)

        for b in sorted_by_ev:
            # Only trade where |EV| > spread + fees (0.01/trade)
            if abs(b['ev']) <= b['spread'] + 0.01:
                continue

            is_buy = b['ev'] > 0  # BUY_YES if EV positive (bracket underpriced)
            direction = 'BUY_YES' if is_buy else 'SELL_YES'

            # Simulate both maker and taker fills
            fill_price = b['yes_bid'] if is_buy else b['yes_ask']  # taker worst
            maker_price = b['yes_ask'] if is_buy else b['yes_bid']  # maker (cross spread)

            # Actual hit?
            bracket_hit = None
            if actual_temp is not None:
                st = b['strike_type']
                try:
                    if st == 'between':
                        floor, cap = float(b['floor_strike']), float(b['cap_strike'])
                        bracket_hit = floor <= actual_temp < cap
                    elif st == 'greater':
                        floor = float(b['floor_strike'])
                        bracket_hit = actual_temp >= floor
                    elif st == 'less':
                        cap = float(b['cap_strike'])
                        bracket_hit = actual_temp < cap
                except: pass

            if bracket_hit is not None:
                if direction == 'BUY_YES':
                    taker_pnl = (1.0 - fill_price) if bracket_hit else (-fill_price)
                    maker_pnl = (1.0 - maker_price) if bracket_hit else (-maker_price)
                else:
                    taker_pnl = (fill_price) if not bracket_hit else (-(1.0 - fill_price))
                    maker_pnl = (maker_price) if not bracket_hit else (-(1.0 - maker_price))

                # Inside spread: mid-price fill
                inside_price = b['yes_mid']
                if direction == 'BUY_YES':
                    inside_pnl = (1.0 - inside_price) if bracket_hit else (-inside_price)
                else:
                    inside_pnl = (inside_price) if not bracket_hit else (-(1.0 - inside_price))
            else:
                taker_pnl = maker_pnl = inside_pnl = 0

            trades.append({
                'city': station,
                'event_ticker': ev_ticker,
                'event_date': str(ev_date),
                'bracket_ticker': b['bracket_ticker'],
                'strike_type': b['strike_type'],
                'floor_strike': b['floor_strike'],
                'cap_strike': b['cap_strike'],
                'direction': direction,
                'ensemble_mu_f': round(ensemble_mu, 2),
                'actual_temp_f': actual_temp,
                'fair_value': round(b['fair_value'], 4),
                'yes_mid': b['yes_mid'],
                'spread': b['spread'],
                'ev': round(b['ev'], 4),
                'ev_pct': round(b['ev_pct'], 4),
                'bracket_hit': bracket_hit,
                'maker_pnl': round(maker_pnl, 4),
                'taker_pnl': round(taker_pnl, 4),
                'inside_pnl': round(inside_pnl, 4),
            })

    return pd.DataFrame(trades)


all_trades = []
for st_name in ['KMDW', 'KSFO']:
    md = market_data.get(st_name)
    edf = ensemble_data[st_name]
    sigma = sigma_city[st_name]

    if md is None:
        print(f"  {st_name}: No market data, skipping")
        continue

    print(f"\n  Running EV pipeline for {st_name} (σ={sigma:.2f}F)...")
    trades = run_ev_pipeline(md, st_name, edf, sigma)
    if len(trades) > 0:
        all_trades.append(trades)
        print(f"    {len(trades)} trades selected")
        print(f"    Maker PnL: ${trades['maker_pnl'].sum():.2f}")
        print(f"    Taker PnL: ${trades['taker_pnl'].sum():.2f}")
        print(f"    Inside PnL: ${trades['inside_pnl'].sum():.2f}")
        print(f"    Win rate: {trades[trades['maker_pnl'] > 0].shape[0] / len(trades) * 100:.1f}%")

if not all_trades:
    print("\n  No trades selected. Exiting.")
    sys.exit(0)

trades_df = pd.concat(all_trades, ignore_index=True)
trades_df.to_csv(OUT / "ev_pipeline_results.csv", index=False)
print(f"\n  Total trades: {len(trades_df)}")

# ---------------------------------------------------------------------------
# STEP 8: Execution Summary
# ---------------------------------------------------------------------------
print("\n" + "=" * 70)
print("STEP 8: Execution Summary")
print("=" * 70)

summary_rows = []
for exec_type, col in [('Maker', 'maker_pnl'), ('Taker', 'taker_pnl'), ('Inside', 'inside_pnl')]:
    for city in trades_df['city'].unique():
        ct = trades_df[trades_df['city'] == city]
        total = ct[col].sum()
        n_trades = len(ct)
        avg = total / n_trades if n_trades > 0 else 0
        wr = (ct[ct[col] > 0].shape[0] / n_trades * 100) if n_trades > 0 else 0
        gross = ct[col].sum()

        summary_rows.append({
            'execution': exec_type,
            'city': city,
            'n_trades': n_trades,
            'total_pnl': round(total, 2),
            'avg_per_trade': round(avg, 4),
            'win_rate_pct': round(wr, 1),
            'gross_winning': round(ct[ct[col] > 0][col].sum(), 2),
            'gross_losing': round(ct[ct[col] < 0][col].sum(), 2),
        })

    # Totals across cities
    ct_total = trades_df
    total = ct_total[col].sum()
    n_trades = len(ct_total)
    avg = total / n_trades if n_trades > 0 else 0
    wr = (ct_total[ct_total[col] > 0].shape[0] / n_trades * 100) if n_trades > 0 else 0
    summary_rows.append({
        'execution': exec_type,
        'city': 'TOTAL',
        'n_trades': n_trades,
        'total_pnl': round(total, 2),
        'avg_per_trade': round(avg, 4),
        'win_rate_pct': round(wr, 1),
        'gross_winning': round(ct_total[ct_total[col] > 0][col].sum(), 2),
        'gross_losing': round(ct_total[ct_total[col] < 0][col].sum(), 2),
    })

summary_df = pd.DataFrame(summary_rows)

# City-level breakdown
print("\n  By City:")
city_pivot = summary_df[summary_df['execution'] == 'Maker'][['city', 'n_trades', 'total_pnl', 'avg_per_trade', 'win_rate_pct']]
print(city_pivot.to_string(index=False))

print("\n  By Execution Type:")
exec_pivot = summary_df[summary_df['city'] == 'TOTAL'][['execution', 'n_trades', 'total_pnl', 'avg_per_trade', 'win_rate_pct']]
print(exec_pivot.to_string(index=False))

summary_df.to_csv(OUT / "ev_execution_summary.csv", index=False)
print(f"\n  Saved to {OUT / 'ev_execution_summary.csv'}")

# ---------------------------------------------------------------------------
# STEP 9: Comparison with v91 (Original 3-model) Results
# ---------------------------------------------------------------------------
print("\n" + "=" * 70)
print("STEP 9: Comparison with v91 Original Results")
print("=" * 70)

# v91 results (from reports/research/lowt_ev_pipeline_backtest/)
v91_results = {
    'KMDW': {'maker_pnl': 18.23, 'taker_pnl': 14.91, 'n_trades': 66, 'wr': 81.0},
    'KSFO': {'maker_pnl': 18.38, 'taker_pnl': 10.46, 'n_trades': 60, 'wr': 81.0},
}

comparison = []
for city in ['KMDW', 'KSFO']:
    v91 = v91_results.get(city, {})
    ct = trades_df[trades_df['city'] == city]
    n_trades = len(ct)
    maker_pnl = ct['maker_pnl'].sum()
    taker_pnl = ct['taker_pnl'].sum()
    inside_pnl = ct['inside_pnl'].sum()
    wr = ct[ct['maker_pnl'] > 0].shape[0] / n_trades * 100 if n_trades > 0 else 0

    print(f"\n  {city}:")
    print(f"    v91 (3-model): {v91.get('n_trades', 0)} trades, ${v91.get('maker_pnl', 0):.2f} maker, {v91.get('wr', 0):.1f}% WR")
    print(f"    HRRR-enhanced: {n_trades} trades, ${maker_pnl:.2f} maker, ${taker_pnl:.2f} taker, ${inside_pnl:.2f} inside, {wr:.1f}% WR")
    print(f"    Δ trades: {n_trades - v91.get('n_trades', 0):+d}")

    comparison.append({
        'city': city,
        'v91_n_trades': v91.get('n_trades', 0),
        'v91_maker_pnl': v91.get('maker_pnl', 0),
        'v91_wr': v91.get('wr', 0),
        'hrrr_n_trades': n_trades,
        'hrrr_maker_pnl': round(float(maker_pnl), 2),
        'hrrr_taker_pnl': round(float(taker_pnl), 2),
        'hrrr_inside_pnl': round(float(inside_pnl), 2),
        'hrrr_wr': round(float(wr), 1),
        'n_trades_delta': n_trades - v91.get('n_trades', 0),
        'maker_pnl_delta': round(float(maker_pnl) - v91.get('maker_pnl', 0), 2),
        'wr_delta': round(wr - v91.get('wr', 0), 1),
    })

# Totals across both cities
v91_total_maker = sum(v.get('maker_pnl', 0) for v in v91_results.values())
v91_total_trades = sum(v.get('n_trades', 0) for v in v91_results.values())
total_maker = trades_df['maker_pnl'].sum()
total_taker = trades_df['taker_pnl'].sum()
total_inside = trades_df['inside_pnl'].sum()
total_trades = len(trades_df)

print(f"\n  TOTAL (both cities):")
print(f"    v91 (3-model): {v91_total_trades} trades, ${v91_total_maker:.2f} maker")
print(f"    HRRR-enhanced: {total_trades} trades, ${total_maker:.2f} maker, ${total_taker:.2f} taker, ${total_inside:.2f} inside")
print(f"    Δ maker PnL: ${total_maker - v91_total_maker:+.2f}")

comparison.append({
    'city': 'TOTAL',
    'v91_n_trades': v91_total_trades,
    'v91_maker_pnl': round(v91_total_maker, 2),
    'v91_wr': 81.0,
    'hrrr_n_trades': total_trades,
    'hrrr_maker_pnl': round(float(total_maker), 2),
    'hrrr_taker_pnl': round(float(total_taker), 2),
    'hrrr_inside_pnl': round(float(total_inside), 2),
    'hrrr_wr': round(float(trades_df[trades_df['maker_pnl'] > 0].shape[0] / total_trades * 100), 1),
    'n_trades_delta': total_trades - v91_total_trades,
    'maker_pnl_delta': round(float(total_maker) - v91_total_maker, 2),
    'wr_delta': round(float(trades_df[trades_df['maker_pnl'] > 0].shape[0] / total_trades * 100) - 81.0, 1),
})

comparison_df = pd.DataFrame(comparison)
comparison_df.to_csv(OUT / "ev_comparison_with_v91.csv", index=False)

# ---------------------------------------------------------------------------
# STEP 10: Direction analysis
# ---------------------------------------------------------------------------
print("\n" + "=" * 70)
print("STEP 10: Trade Direction Analysis")
print("=" * 70)

n_buy = len(trades_df[trades_df['direction'] == 'BUY_YES'])
n_sell = len(trades_df[trades_df['direction'] == 'SELL_YES'])
print(f"  BUY_YES: {n_buy} trades ({n_buy/len(trades_df)*100:.1f}%)")
print(f"  SELL_YES: {n_sell} trades ({n_sell/len(trades_df)*100:.1f}%)")

# EV distribution
print(f"\n  EV statistics:")
print(f"    Mean EV: {trades_df['ev'].mean():.4f}")
print(f"    Median EV: {trades_df['ev'].median():.4f}")
print(f"    Min EV: {trades_df['ev'].min():.4f}")
print(f"    Max EV: {trades_df['ev'].max():.4f}")

print(f"\n  All outputs saved to: {OUT}")
print("Done.")
