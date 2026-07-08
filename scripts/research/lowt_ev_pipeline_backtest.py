"""KXLOWT EV Pipeline Backtest

Test whether the ensemble-based CDF bracket EV strategy works for
KXLOWT (min temperature) markets in Chicago and San Francisco.

This is a NEW DIRECTION — no EV pipeline work has been done on LOWT markets.

Key differences from KXHIGH EV pipeline:
- LOWT uses MIN temperature (not MAX)
- Ensemble: 3-model GFS/ICON/GEM (no HRRR, no ECMWF for min temp)
- LOWT-specific ridge coefficients trained on hourly data → daily min
- Bracket semantics: T prefix = "less than" for LOWT vs "greater than" for KXHIGH
- Only 2 cities with T-24h data: CHI (68 events), SFO (60 events)
"""

import pandas as pd
import numpy as np
import json
import sys
from pathlib import Path
from collections import defaultdict
from scipy import stats

ROOT = Path(r"E:\Projects\kalshi_weather_agent_loops")
OUT = ROOT / "reports" / "research" / "lowt_ev_pipeline_backtest"
OUT.mkdir(parents=True, exist_ok=True)

# ============================================================
# STEP 1: Load LOWT ridge coefficients (min temp)
# ============================================================
print("=" * 60)
print("STEP 1: Load LOWT Ridge Coefficients")
print("=" * 60)

coef_path = ROOT / "strategies" / "weather_modeling" / "ridge_coefficients_lowt_min_temp.json"
if not coef_path.exists():
    print(f"ERROR: LOWT coefficients not found at {coef_path}")
    print("Running lowt_min_temp_ridge.py first would generate them.")
    # Fall back to checking what we have
    print("Loading from lowt_min_temp_ridge_results.csv...")
    results = pd.read_csv(ROOT / "strategies" / "weather_modeling" / "lowt_min_temp_ridge_results.csv")
    print(results)

with open(coef_path) as f:
    lowt_coefs = json.load(f)

print(f"Loaded LOWT coefficients for: {list(lowt_coefs.keys())}")
for st, c in lowt_coefs.items():
    print(f"  {st}: GFS={c['gfs']:.4f} ICON={c['icon']:.4f} GEM={c['gem']:.4f} intercept={c['intercept']:.2f}")

# ============================================================
# STEP 2: Load hourly ensemble data and compute daily min
# ============================================================
print("\n" + "=" * 60)
print("STEP 2: Load Hourly Ensemble → Daily Min")
print("=" * 60)

# Map series ticker -> station for hourly data
SERIES_TO_HOURLY = {
    'KXLOWTLAX': 'KLAX',
    'KXLOWTCHI': 'KMDW',  # Chicago uses KMDW for hourly data
    'KXLOWTSFO': 'KSFO',
}

# For ACIS ground truth, use the station that has data
# LOWT coefficients are stored under 'KORD' (Chicago O'Hare)
# Hourly data is at KMDW (Midway) — same metro min-temp behavior
HOURY_TO_ACIS = {
    'KLAX': 'KLAX',
    'KMDW': 'KORD',  # Chicago Midway hourly → O'Hare ACIS
    'KSFO': 'KSFO',
}

# Station to LOWT ticker
STATION_TO_SERIES = {
    'KLAX': 'KXLOWTLAX',
    'KMDW': 'KXLOWTCHI',
    'KSFO': 'KXLOWTSFO',
}

# Map hourly station name to coefficient station name
HOURLY_TO_COEF = {
    'KLAX': 'KLAX',
    'KMDW': 'KORD',  # hourly KMDW uses KORD coefficients
    'KSFO': 'KSFO',
}

HOURLY_DIR = ROOT / "data" / "external" / "ensemble_hourly"

def compute_daily_min_from_hourly(station):
    """Load hourly ensemble data and compute daily min for each model."""
    path = HOURLY_DIR / f"ensemble_{station}_hourly.csv"
    if not path.exists():
        print(f"  No hourly data for {station} at {path}")
        return None
    
    hourly = pd.read_csv(path)
    hourly['datetime'] = pd.to_datetime(hourly['datetime'])
    hourly['date'] = pd.to_datetime(hourly['date']).dt.date
    
    # Per-model daily minimum
    daily = hourly.groupby('date').agg({
        'temp_gfs_seamless_f': 'min',
        'temp_icon_global_f': 'min',
        'temp_gem_global_f': 'min',
    }).reset_index()
    
    daily.columns = ['date', 'gfs_min_f', 'icon_min_f', 'gem_min_f']
    return daily

# Compute daily min for all LOWT cities
daily_min_data = {}
for st_name in ['KLAX', 'KMDW', 'KSFO']:
    dm = compute_daily_min_from_hourly(st_name)
    if dm is not None:
        daily_min_data[st_name] = dm
        print(f"  {st_name}: {len(dm)} daily records, {dm['date'].min()} to {dm['date'].max()}")

# ============================================================
# STEP 3: Load ACIS ground truth
# ============================================================
print("\n" + "=" * 60)
print("STEP 3: Load ACIS Ground Truth")
print("=" * 60)

ACIS_DIR = ROOT / "data" / "external"

def load_acis_mint(station):
    """Load ACIS daily data and extract min temperature."""
    path = ACIS_DIR / f"acis_{station}_daily.csv"
    if not path.exists():
        print(f"  No ACIS data for {station}")
        return None
    acis = pd.read_csv(path)
    acis['date'] = pd.to_datetime(acis['date']).dt.date
    acis = acis[['date', 'mint']].dropna()
    acis.columns = ['date', 'actual_min_f']
    return acis

acis_data = {}
for st_name in ['KLAX', 'KMDW', 'KSFO']:
    acis_st = HOURY_TO_ACIS[st_name]  # map hourly station to ACIS station
    acis = load_acis_mint(acis_st)
    if acis is not None:
        acis_data[st_name] = acis
        print(f"  {st_name} (ACIS from {acis_st}): {len(acis)} records, {acis['date'].min()} to {acis['date'].max()}")

# ============================================================
# STEP 4: Compute ensemble min-temp predictions and sigma
# ============================================================
print("\n" + "=" * 60)
print("STEP 4: Compute Ensemble Predictions and Sigma")
print("=" * 60)

def compute_ensemble_prediction(station, daily_min, acis):
    """Apply ridge coefficients to get ensemble min-temp prediction.
    Returns merged dataframe with ensemble prediction, actual, and error."""
    coef_st = HOURLY_TO_COEF[station]  # map hourly station to coefficient station
    if coef_st not in lowt_coefs:
        print(f"  No LOWT coefficients for {station} (looking up {coef_st})")
        return None
    
    c = lowt_coefs[coef_st]
    
    merged = daily_min.merge(acis, on='date', how='inner')
    merged = merged.dropna(subset=['gfs_min_f', 'icon_min_f', 'gem_min_f', 'actual_min_f'])
    
    # Apply Ridge: y = w1*gfs + w2*icon + w3*gem + intercept
    merged['ensemble_pred_f'] = (
        c['gfs'] * merged['gfs_min_f'] +
        c['icon'] * merged['icon_min_f'] +
        c['gem'] * merged['gem_min_f'] +
        c['intercept']
    )
    
    merged['error_f'] = merged['actual_min_f'] - merged['ensemble_pred_f']
    merged['abs_error_f'] = np.abs(merged['error_f'])
    
    return merged

ensemble_data = {}
for st_name in ['KLAX', 'KMDW', 'KSFO']:
    if st_name in daily_min_data and st_name in acis_data:
        edf = compute_ensemble_prediction(st_name, daily_min_data[st_name], acis_data[st_name])
        if edf is not None:
            ensemble_data[st_name] = edf
            mae = edf['abs_error_f'].mean()
            print(f"  {st_name}: {len(edf)} merged rows, Ridge MAE={mae:.3f}F")

# Compute sigma per city from 2024-2025 training data (OOS for 2026 events)
sigma_city = {}
for st_name, edf in ensemble_data.items():
    train = edf[edf['date'] < pd.Timestamp('2026-01-01').date()]
    sigma = train['error_f'].std()
    sigma_city[st_name] = max(sigma, 1.0)  # floor at 1.0F
    print(f"  {st_name}: sigma={sigma:.2f}F from {len(train)} training days")

# ============================================================
# STEP 5: Load LOWT market prices (T-24h)
# ============================================================
print("\n" + "=" * 60)
print("STEP 5: Load LOWT T-24h Market Prices")
print("=" * 60)

def load_lowt_t24h(series_ticker):
    """Load LOWT CSV and filter to T-24h snapshots."""
    path = ROOT / "data" / "raw" / f"{series_ticker}_prices.csv"
    if not path.exists():
        print(f"  No data for {series_ticker}")
        return None
    
    df = pd.read_csv(path)
    
    # Try target_hours_before first, then hours_from_close
    t24 = df[df['target_hours_before'] == 24].copy()
    
    if len(t24) == 0:
        print(f"  {series_ticker}: No T-24h data found. Skipping.")
        return None
    
    # Parse
    t24['event_date_dt'] = pd.to_datetime(t24['event_date']).dt.date
    t24['yes_mid'] = (t24['yes_bid'] + t24['yes_ask']) / 2
    
    # Also track bid/ask/volume
    t24['spread'] = t24['yes_ask'] - t24['yes_bid']
    t24['total_volume_f'] = pd.to_numeric(t24['volume_fp'], errors='coerce').fillna(0)
    t24['open_interest_f'] = pd.to_numeric(t24['open_interest'], errors='coerce').fillna(0)
    
    n_events = t24['event_ticker'].nunique()
    n_resolved = t24[t24['actual_temp'].notna()]['event_ticker'].nunique()
    print(f"  {series_ticker}: {len(t24)} rows, {n_events} events, {n_resolved} resolved")
    
    return t24

lowt_market = {}
for st in ['KXLOWTLAX', 'KXLOWTCHI', 'KXLOWTSFO']:
    md = load_lowt_t24h(st)
    if md is not None:
        lowt_market[st] = md

# ============================================================
# STEP 6: Estimate market mu_k from bracket prices
# ============================================================
print("\n" + "=" * 60)
print("STEP 6: Estimate Market mu_k (Probability-Weighted Mean)")
print("=" * 60)

def estimate_mu_k_lowt(ranked_brackets):
    """Estimate market-implied temperature from LOWT bracket prices.
    
    LOWT bracket semantics:
    - B prefix: between floor and cap. Center = (floor + cap) / 2
    - T prefix with less: "temp < xx". Center = xx - 0.5 (just below threshold)
    - T prefix with greater: "temp >= xx". Center = xx (at threshold)
    
    Uses probability-weighted mean from v86 (best method).
    """
    if not ranked_brackets:
        return None
    
    # Compute probability weights from midpoint prices
    total_prob = sum(b['midpoint'] for b in ranked_brackets if b['midpoint'] > 0)
    if total_prob <= 0:
        # Fall back to highest-midpoint (R1)
        r1 = ranked_brackets[0]
        return bracket_center(r1)
    
    # Probability-weighted mean
    mu = 0.0
    for b in ranked_brackets:
        center = bracket_center(b)
        if center is not None and b['midpoint'] > 0:
            mu += center * (b['midpoint'] / total_prob)
    
    return mu

def bracket_center(b):
    """Get the center temperature of a bracket."""
    st = b.get('strike_type', '')
    try:
        if st == 'between' or st == 'Between':
            floor = float(b.get('floor_strike', 'nan'))
            cap = float(b.get('cap_strike', 'nan'))
            if not np.isnan(floor) and not np.isnan(cap):
                return (floor + cap) / 2
        elif st == 'less' or st == 'Less':
            cap = float(b.get('cap_strike', 'nan'))
            if not np.isnan(cap):
                return cap - 0.5  # just below threshold
        elif st == 'greater' or st == 'Greater':
            floor = float(b.get('floor_strike', 'nan'))
            if not np.isnan(floor):
                return floor  # at threshold
    except (ValueError, TypeError):
        pass
    return None

def compute_mu_k_for_events(market_df):
    """Compute mu_k for each event from T-24h bracket prices."""
    events = defaultdict(list)
    for _, row in market_df.iterrows():
        ev = row['event_ticker']
        b = {
            'ticker': row['bracket_ticker'],
            'strike_type': str(row['strike_type']).strip(),
            'floor_strike': row['floor_strike'],
            'cap_strike': row['cap_strike'],
            'midpoint': row['yes_mid'],
            'yes_bid': row['yes_bid'],
            'yes_ask': row['yes_ask'],
            'actual_temp': row['actual_temp'],  # include for resolved event tracking
        }
        events[ev].append(b)
    
    results = []
    for ev, brackets in events.items():
        brackets.sort(key=lambda x: x['midpoint'], reverse=True)
        mu_k = estimate_mu_k_lowt(brackets)
        actual = brackets[0].get('actual_temp')  # from first row
        
        # Also get the baseline (highest midpoint center)
        r1_center = bracket_center(brackets[0])
        
        results.append({
            'event_ticker': ev,
            'mu_k': mu_k,
            'mu_k_baseline': r1_center,
            'actual_temp': actual,
            'n_brackets': len(brackets),
            'total_mid_sum': sum(b['midpoint'] for b in brackets),
        })
    
    return pd.DataFrame(results)

mu_k_results = {}
for st, md in lowt_market.items():
    mkdf = compute_mu_k_for_events(md)
    # Compute error columns
    resolved_mask = mkdf['actual_temp'].notna()
    mkdf['abs_error'] = np.nan
    mkdf['abs_error_baseline'] = np.nan
    mkdf.loc[resolved_mask, 'abs_error'] = np.abs(mkdf.loc[resolved_mask, 'actual_temp'] - mkdf.loc[resolved_mask, 'mu_k'])
    mkdf.loc[resolved_mask, 'abs_error_baseline'] = np.abs(mkdf.loc[resolved_mask, 'actual_temp'] - mkdf.loc[resolved_mask, 'mu_k_baseline'])
    
    n_resolved = resolved_mask.sum()
    if n_resolved > 0:
        mae = mkdf.loc[resolved_mask, 'abs_error'].mean()
        mae_baseline = mkdf.loc[resolved_mask, 'abs_error_baseline'].mean()
        print(f"  {st}: {n_resolved} resolved, mu_k MAE={mae:.3f}F (baseline={mae_baseline:.3f}F)")
    mu_k_results[st] = mkdf

# ============================================================
# STEP 7: Section C Gate — Does ensemble beat market?
# ============================================================
print("\n" + "=" * 60)
print("STEP 7: Section C Gate — Ensemble MAE vs Market MAE")
print("=" * 60)

gate_results = []
for st_name, series_ticker in [('KMDW', 'KXLOWTCHI'), ('KSFO', 'KXLOWTSFO')]:
    if st_name in ensemble_data and series_ticker in mu_k_results:
        # Ensemble MAE — use 2026 OOS data (same period as market data)
        edf = ensemble_data[st_name]
        market_dates = set(mu_k_results[series_ticker]['event_ticker'].apply(
            lambda x: pd.to_datetime(x.split('-')[-1], format='%y%b%d').date()))
        
        # Filter ensemble to market dates
        ensemble_on_event_dates = edf[edf['date'].isin(market_dates)]
        ensemble_mae = ensemble_on_event_dates['abs_error_f'].mean()
        
        # Market MAE
        mkdf = mu_k_results[series_ticker]
        resolved_mask = mkdf['actual_temp'].notna()
        market_mae = mkdf.loc[resolved_mask, 'abs_error'].mean()
        
        advantage = ensemble_mae - market_mae  # positive = ensemble worse
        
        print(f"  {series_ticker} ({st_name}):")
        print(f"    Ensemble MAE: {ensemble_mae:.3f}F (on {len(ensemble_on_event_dates)} event dates)")
        print(f"    Market MAE:   {market_mae:.3f}F (mu_k pw_mean, {resolved_mask.sum()} events)")
        print(f"    Advantage:    {advantage:+.3f}F (ensemble {'worse' if advantage > 0 else 'better'})")
        
        # Also check with baseline mu_k
        market_mae_bl = mkdf.loc[resolved_mask, 'abs_error_baseline'].mean()
        advantage_bl = ensemble_mae - market_mae_bl
        print(f"    Market MAE (baseline): {market_mae_bl:.3f}F → advantage {advantage_bl:+.3f}F")
        
        gate_results.append({
            'station': st_name,
            'series_ticker': series_ticker,
            'n_events': int(resolved_mask.sum()),
            'ensemble_mae_f': round(float(ensemble_mae), 3),
            'market_mae_f': round(float(market_mae), 3),
            'market_mae_baseline_f': round(float(market_mae_bl), 3),
            'advantage_f': round(float(advantage), 3),
            'advantage_baseline_f': round(advantage_bl, 3),
            'gate_pass': advantage < 0,  # ensemble MAE < market MAE
        })

gate_df = pd.DataFrame(gate_results)
print(f"\nGate results:\n{gate_df.to_string(index=False)}")
gate_df.to_csv(OUT / "lowt_section_c_gate.csv", index=False)
print(f"Saved to {OUT / 'lowt_section_c_gate.csv'}")

# ============================================================
# STEP 8: EV Pipeline — CDF-based bracket selection
# ============================================================
print("\n" + "=" * 60)
print("STEP 8: EV Pipeline — CDF Bracket Selection")
print("=" * 60)

def compute_bracket_ev(bracket_row, ensemble_mu, sigma):
    """Compute EV for a bracket given ensemble prediction and sigma.
    
    For each bracket type:
    - between (B): P(floor <= temp < cap) = CDF(cap, mu, sigma) - CDF(floor, mu, sigma)
    - greater (T): P(temp >= floor) = 1 - CDF(floor, mu, sigma)  
    - less (T): P(temp < cap) = CDF(cap, mu, sigma)
    """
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

def run_ev_pipeline(market_df, series_ticker, station, ensemble_edf, sigma):
    """Run the full EV pipeline for a LOWT series."""
    
    # Map event_ticker to date
    market_df['event_date_parsed'] = pd.to_datetime(market_df['event_date']).dt.date
    
    # Get ensemble predictions for each event date
    ensemble_preds = {}
    for _, row in ensemble_edf.iterrows():
        d = row['date']
        if hasattr(d, 'to_pydatetime'):
            d = d.date() if hasattr(d, 'date') else d
        ensemble_preds[d] = row['ensemble_pred_f']
    
    trades = []
    for ev_ticker, group in market_df.groupby('event_ticker'):
        ev_date = pd.to_datetime(ev_ticker.split('-')[-1], format='%y%b%d').date()
        
        if ev_date not in ensemble_preds:
            continue
        
        ensemble_mu = ensemble_preds[ev_date]
        actual_temp = group['actual_temp'].iloc[0]
        result = group['result'].iloc[0]
        
        # Compute EV for each bracket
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
                    'spread': row['spread'],
                    'volume': row['total_volume_f'],
                    'open_interest': row['open_interest_f'],
                    'p_hit': ev_result['p_hit'],
                    'fair_value': ev_result['fair_value'],
                    'ev': ev_result['ev'],
                    'ev_pct': ev_result['ev_pct'],
                })
        
        if not bracket_evs:
            continue
        
        # Sort by |EV| descending
        bracket_evs.sort(key=lambda x: abs(x['ev']), reverse=True)
        best = bracket_evs[0]
        
        trades.append({
            'event_ticker': ev_ticker,
            'series_ticker': series_ticker,
            'station': station,
            'event_date': ev_date,
            'ensemble_mu': ensemble_mu,
            'actual_temp': actual_temp,
            'result': result,
            'selected_bracket': best['bracket_ticker'],
            'strike_type': best['strike_type'],
            'floor_strike': best['floor_strike'],
            'cap_strike': best['cap_strike'],
            'yes_bid': best['yes_bid'],
            'yes_ask': best['yes_ask'],
            'yes_mid': best['yes_mid'],
            'spread': best['spread'],
            'volume': best['volume'],
            'p_hit': best['p_hit'],
            'fair_value': best['fair_value'],
            'ev': best['ev'],
            'ev_pct': best['ev_pct'],
        })
    
    return pd.DataFrame(trades)

# Run pipeline for each city
all_trades_list = []
for st_name, series_ticker in [('KMDW', 'KXLOWTCHI'), ('KSFO', 'KXLOWTSFO')]:
    if st_name not in ensemble_data or series_ticker not in lowt_market:
        print(f"  Skipping {series_ticker}: missing data")
        continue
    
    sigma = sigma_city[st_name]
    trades_df = run_ev_pipeline(
        lowt_market[series_ticker].copy(),
        series_ticker,
        st_name,
        ensemble_data[st_name],
        sigma
    )
    
    print(f"  {series_ticker}: {len(trades_df)} trades selected")
    if len(trades_df) > 0:
        print(f"    Mean |EV|: {trades_df['ev'].abs().mean():.4f}")
        print(f"    Mean spread: {trades_df['spread'].mean():.4f}")
        print(f"    Mean midpoint: {trades_df['yes_mid'].mean():.4f}")
    
    all_trades_list.append(trades_df)

if all_trades_list:
    all_trades = pd.concat(all_trades_list, ignore_index=True)
else:
    all_trades = pd.DataFrame()

print(f"\n  Total combined trades: {len(all_trades)}")
all_trades.to_csv(OUT / "lowt_ev_trades.csv", index=False)
print(f"  Saved to {OUT / 'lowt_ev_trades.csv'}")

# ============================================================
# STEP 9: Execution Simulation
# ============================================================
print("\n" + "=" * 60)
print("STEP 9: Execution Simulation")
print("=" * 60)

MAKER_REBATE = 0.0025  # Kalshi maker rebate per contract
TAKER_FEE = 0.0055     # Kalshi taker fee per contract

def simulate_execution(trades_df, min_ev_threshold=0.02):
    """Simulate taker, maker, and inside-spread execution."""
    if len(trades_df) == 0:
        return {}
    
    results = []
    for _, trade in trades_df.iterrows():
        if abs(trade['ev']) < min_ev_threshold:
            continue
        
        bid = trade['yes_bid']
        ask = trade['yes_ask']
        mid = trade['yes_mid']
        spread = trade['spread']
        
        result_yes = (trade['result'] == 'yes')
        
        if trade['ev'] > 0:
            # BUY YES: pay premium, receive $1 if hit
            taker_fill = ask + TAKER_FEE
            maker_fill = mid - MAKER_REBATE
            inside_fill = (bid + spread / 3) - MAKER_REBATE
            
            taker_profit = 1.0 - taker_fill if result_yes else 0.0 - taker_fill
            maker_profit = 1.0 - maker_fill if result_yes else 0.0 - maker_fill
            inside_profit = 1.0 - inside_fill if result_yes else 0.0 - inside_fill
            
        else:
            # SELL YES: collect premium, pay $1 if hit
            # Sell at bid (taker) or mid (maker), add rebate when resting
            taker_proceeds = bid - TAKER_FEE
            maker_proceeds = mid + MAKER_REBATE
            inside_sell = ask - spread / 3
            inside_proceeds = inside_sell + MAKER_REBATE
            
            taker_profit = taker_proceeds - 1.0 if result_yes else taker_proceeds
            maker_profit = maker_proceeds - 1.0 if result_yes else maker_proceeds
            inside_profit = inside_proceeds - 1.0 if result_yes else inside_proceeds
        
        results.append({
            'event_ticker': trade['event_ticker'],
            'series_ticker': trade['series_ticker'],
            'station': trade['station'],
            'selected_bracket': trade['selected_bracket'],
            'direction': 'BUY_YES' if trade['ev'] > 0 else 'SELL_YES',
            'ev': trade['ev'],
            'midpoint': mid,
            'spread': spread,
            'result': trade['result'],
            'actual_temp': trade['actual_temp'],
            'ensemble_mu': trade['ensemble_mu'],
            'taker_pnl': taker_profit,
            'maker_pnl': maker_profit,
            'inside_pnl': inside_profit,
        })
    
    return pd.DataFrame(results)

all_exec = simulate_execution(all_trades)
if len(all_exec) > 0:
    print(f"  Trades after EV >= $0.02 threshold: {len(all_exec)}")
    
    # Summary by execution model
    for exec_type, col in [('Taker', 'taker_pnl'), ('Maker', 'maker_pnl'), ('Inside', 'inside_pnl')]:
        total = all_exec[col].sum()
        n = len(all_exec)
        avg = all_exec[col].mean()
        win_rate = (all_exec[col] > 0).mean() * 100
        print(f"  {exec_type:8s}: Total={total:+.2f}  Avg={avg:+.4f}  WR={win_rate:.1f}%  N={n}")
    
    # Per-city breakdown
    for st in all_exec['station'].unique():
        sub = all_exec[all_exec['station'] == st]
        print(f"\n  {st}:")
        for exec_type, col in [('Maker', 'maker_pnl')]:
            total = sub[col].sum()
            n = len(sub)
            avg = sub[col].mean()
            wr = (sub[col] > 0).mean() * 100
            print(f"    {exec_type}: Total={total:+.2f}  Avg={avg:+.4f}  WR={wr:.1f}%  N={n}")
    
    all_exec.to_csv(OUT / "lowt_ev_execution_results.csv", index=False)
    print(f"\n  Saved to {OUT / 'lowt_ev_execution_results.csv'}")
else:
    print("  NO TRADES after threshold — EV signals too weak or no data")

# ============================================================
# STEP 10: Summary & Conclusions
# ============================================================
print("\n" + "=" * 60)
print("SUMMARY")
print("=" * 60)

print(f"  Cities analyzed: {len(gate_results)}")
for _, g in gate_df.iterrows():
    print(f"  {g['series_ticker']} ({g['station']}): Gate PASS={g['gate_pass']}, "
          f"Ensemble MAE={g['ensemble_mae_f']:.3f}F vs Market MAE={g['market_mae_f']:.3f}F")

if len(all_exec) > 0:
    maker_total = all_exec['maker_pnl'].sum()
    taker_total = all_exec['taker_pnl'].sum()
    inside_total = all_exec['inside_pnl'].sum()
    print(f"\n  EV Pipeline Results:")
    print(f"    Maker:  ${maker_total:+.2f}")
    print(f"    Taker:  ${taker_total:+.2f}")
    print(f"    Inside: ${inside_total:+.2f}")
    print(f"    Total trades: {len(all_exec)}")
else:
    print("\n  No trades — EV pipeline produced no actionable signals.")

print(f"\nDone. Results saved to {OUT}")
