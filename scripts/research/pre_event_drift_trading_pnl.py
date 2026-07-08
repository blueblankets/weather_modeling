"""
Pre-Event Drift Trading Strategy — PnL Simulation

Uses the drift detection methodology from pre_event_drift_multi_city.py,
then adds realistic PnL with spread costs and execution constraints.

Strategy: At T-8h before each event's last candle, identify the bracket
with maximum positive midpoint drift (since the "first" candle for the
event). Buy that bracket and hold to settlement (or exit at T-1h).
Compare simple drift-only vs ensemble-enhanced bracket selection.
"""
import pandas as pd
import numpy as np
from datetime import datetime, timedelta
from scipy.stats import binomtest
import os
import json

DATA_DIR = r"E:\Projects\kalshi_weather_agent_loops\data\processed\merged_1min"
OUT_DIR = r"E:\Projects\kalshi_weather_agent_loops\reports\research\pre_event_drift_trading"
RIDGE_PATH = r"E:\Projects\kalshi_weather_agent_loops\strategies\weather_modeling\ridge_coefficients_safe.json"

# Kalshi fee schedule (from kalshi.com/help/fees)
TAKER_FEE = 0.0055   # $/contract
MAKER_REBATE = 0.0025  # $/contract (paid to maker)
SPREAD_COST_TAKER = 0.02  # estimated avg half-spread for KXHIGH (0.02 midpoint → ~0.01 each side)
SPREAD_COST_MAKER = 0.0   # maker captures spread at midpoint

CITIES = {
    "KXHIGHLAX": "KLAX",
    "KXHIGHNY": "KNYC",
    "KXHIGHTATL": "KATL",
    "KXHIGHMIA": "KMIA",
    "KXHIGHTPHX": "KPHX",
    "KXHIGHTSFO": "KSFO",
    "KXHIGHTHOU": "KHOU",
    "KXHIGHTSEA": "KSEA",
    "KXHIGHTDC": "KDCA",
    "KXHIGHTBOS": "KBOS",
}

def find_correct_bracket(strike_type, floor_strike, cap_strike, actual_temp):
    if strike_type == 'between':
        return floor_strike <= actual_temp < cap_strike
    elif strike_type == 'greater':
        return floor_strike <= actual_temp
    elif strike_type == 'less':
        return actual_temp < cap_strike
    return False

def parse_datetime(ts_str):
    for fmt in ['%Y-%m-%d %H:%M:%S', '%Y-%m-%d %H:%M']:
        try:
            return datetime.strptime(ts_str, fmt)
        except ValueError:
            continue
    return None

def get_ensemble_prediction(mids_row):
    """Get ensemble temperature prediction from model temps in a row."""
    # Uses the ridge coefficients approach from the existing weather model
    # Simple: take the mean of available model temps as a proxy
    model_cols = ['temp_gfs_seamless_f', 'temp_icon_global_f', 'temp_gem_global_f']
    temps = []
    for col in model_cols:
        if col in mids_row and pd.notna(mids_row[col]):
            temps.append(mids_row[col])
    if len(temps) >= 2:
        return np.mean(temps)
    return None

def find_bracket_for_temp(bracket_info, temp_f):
    """Given an ensemble temperature prediction, find which bracket
    the ensemble thinks is most likely."""
    best_bracket = None
    best_dist = float('inf')
    for _, b in bracket_info.iterrows():
        if b['strike_type'] == 'between':
            center = (b['floor_strike'] + b['cap_strike']) / 2
            dist = abs(temp_f - center)
        elif b['strike_type'] == 'greater':
            dist = abs(temp_f - b['floor_strike'])
        elif b['strike_type'] == 'less':
            dist = abs(temp_f - b['cap_strike'])
        else:
            continue
        if dist < best_dist:
            best_dist = dist
            best_bracket = b['bracket_ticker']
    return best_bracket

def compute_trade_pnl(entry_mid, exit_mid, is_win, hold_to_settlement=False, execution='taker'):
    """
    Compute PnL for a single trade.
    
    entry_mid: midpoint price at entry (T-8h)
    exit_mid: midpoint price at exit if not holding to settlement
    is_win: True if the bracket actually won (paid $1)
    hold_to_settlement: if True, exit at $1 (win) or $0 (lose), not at exit_mid
    
    execution: 'taker' or 'maker'
    
    Returns: (pnl_per_contract, realized_price)
    """
    if hold_to_settlement:
        # Hold position until settlement resolution
        if is_win:
            exit_value = 1.0  # contract pays $1
        else:
            exit_value = 0.0  # contract expires worthless
    else:
        exit_value = exit_mid  # sell at T-1h midpoint
    
    entry_cost = entry_mid
    exit_proceeds = exit_value
    
    # Apply execution costs
    if execution == 'taker':
        # Entry: buy at ask (entry_mid + half-spread)
        # Exit: sell at bid (exit_mid - half-spread)
        entry_realized = entry_mid + SPREAD_COST_TAKER / 2
        exit_realized = exit_value - SPREAD_COST_TAKER / 2
        fee = TAKER_FEE * 2  # entry + exit fees
    else:  # maker
        # Entry: buy at midpoint - rebate (maker)
        # Exit: sell at midpoint + rebate
        entry_realized = entry_mid  # fill at midpoint
        exit_realized = exit_value  # fill at midpoint
        fee = -MAKER_REBATE * 2  # rebate income (negative cost)
    
    pnl = exit_realized - entry_realized - fee
    return pnl, exit_realized


def analyze_city_pnl(fname, city_code, entry_horizon=8, exit_horizon=1,
                     min_drift=None, use_ensemble_overlay=False, execution='taker',
                     hold_to_settlement=True):
    """
    Simulate trading the max-drift bracket at entry_horizon hours before
    the last candle, holding to settlement.
    
    Parameters:
    - entry_horizon: hours before last candle to enter (default 8)
    - exit_horizon: hours before last candle to exit (used only if hold_to_settlement=False)
    - min_drift: minimum drift magnitude (at entry) to trigger a trade. None = no filter.
    - use_ensemble_overlay: if True, only trade when max-drift bracket matches ensemble bracket
    - execution: 'taker' or 'maker'
    - hold_to_settlement: if True, hold to settlement (exit at $1/$0).
                          if False, exit at T-exit_horizon
    
    Returns: DataFrame of trades with PnL
    """
    fpath = os.path.join(DATA_DIR, fname)
    if not os.path.exists(fpath):
        print(f"  {city_code}: FILE NOT FOUND")
        return None
    
    size_mb = os.path.getsize(fpath) / (1024 * 1024)
    print(f"  Loading {city_code} ({size_mb:.0f} MB)...")
    df = pd.read_csv(fpath, low_memory=False)
    
    events = df[df['actual_temp'].notna()][['event_date', 'actual_temp']].drop_duplicates()
    n_events = len(events)
    print(f"  Events with actual_temp: {n_events}")
    
    if n_events < 10:
        print(f"  SKIP: too few events")
        return None
    
    # Pre-compute bracket info
    bracket_info_cache = {}
    for date in events['event_date'].unique():
        ev = df[df['event_date'] == date]
        bracket_info_cache[date] = ev[['bracket_ticker', 'strike_type', 'floor_strike', 'cap_strike']].drop_duplicates()
    
    all_trades = []
    
    for _, ev_row in events.iterrows():
        date = ev_row['event_date']
        actual = ev_row['actual_temp']
        
        ev = df[df['event_date'] == date]
        all_times = sorted(ev['candle_ts_utc'].unique())
        if len(all_times) < 60:
            continue
        
        last_time = all_times[-1]
        dt_last = parse_datetime(last_time)
        if dt_last is None:
            continue
        
        bracket_info = bracket_info_cache[date]
        
        # Build bracket data
        bracket_data = {}
        for _, b in bracket_info.iterrows():
            bt = b['bracket_ticker']
            bt_data = ev[ev['bracket_ticker'] == bt].sort_values('candle_ts_utc')
            mids = bt_data[bt_data['midpoint'].notna() & (bt_data['midpoint'] > 0.005)]
            
            bracket_data[bt] = {
                'is_correct': find_correct_bracket(b['strike_type'], b['floor_strike'], b['cap_strike'], actual),
                'mids': mids,
                'strike_type': b['strike_type'],
                'floor': b['floor_strike'],
                'cap': b['cap_strike']
            }
        
        # --- ENTRY: at entry_horizon ---
        dt_entry_cutoff = dt_last - timedelta(hours=entry_horizon)
        entry_cutoff_str = dt_entry_cutoff.strftime('%Y-%m-%d %H:%M')
        
        bracket_drifts = {}
        for bt, bd in bracket_data.items():
            mids = bd['mids']
            if len(mids) == 0:
                continue
            
            # Data up to entry time
            early = mids[mids['candle_ts_utc'] <= entry_cutoff_str]
            if len(early) < 2:  # need at least 2 observations to compute drift
                continue
            
            first_mid = early['midpoint'].iloc[0]
            last_mid = early['midpoint'].iloc[-1]
            
            # Also get the bid/ask at entry time for more realistic entry
            entry_row = early.iloc[-1]
            
            drift = last_mid - first_mid
            bracket_drifts[bt] = {
                'drift': drift,
                'is_correct': bd['is_correct'],
                'first_mid': first_mid,
                'entry_mid': last_mid,  # midpoint at entry time
                'entry_bid': entry_row.get('yes_bid_close', last_mid) if 'yes_bid_close' in entry_row else last_mid,
                'entry_ask': entry_row.get('yes_ask_close', last_mid) if 'yes_ask_close' in entry_row else last_mid,
                'strike_type': bd['strike_type'],
                'floor': bd['floor'],
                'cap': bd['cap'],
                'bracket_ticker': bt
            }
        
        if len(bracket_drifts) < 3:
            continue
        
        # Find max-drift bracket
        max_drift_bt = max(bracket_drifts, key=lambda k: bracket_drifts[k]['drift'])
        md = bracket_drifts[max_drift_bt]
        
        # Apply min_drift filter
        if min_drift is not None and md['drift'] < min_drift:
            continue
        
        # --- Ensemble overlay ---
        if use_ensemble_overlay:
            # Get ensemble prediction from the entry row
            entry_row = bracket_data[max_drift_bt]['mids']
            entry_row = entry_row[entry_row['candle_ts_utc'] <= entry_cutoff_str]
            if len(entry_row) == 0:
                continue
            last_entry = entry_row.iloc[-1]
            
            ensemble_temp = get_ensemble_prediction(last_entry)
            if ensemble_temp is None:
                continue
            
            # Find which bracket the ensemble predicts
            ensemble_bracket = find_bracket_for_temp(bracket_info, ensemble_temp)
            if ensemble_bracket is None:
                continue
            
            # Only trade if max-drift and ensemble agree
            if max_drift_bt != ensemble_bracket:
                continue
        
        # --- EXIT: at exit_horizon or settlement ---
        dt_exit_cutoff = dt_last - timedelta(hours=exit_horizon)
        exit_cutoff_str = dt_exit_cutoff.strftime('%Y-%m-%d %H:%M')
        
        # Get exit midpoint (for the case where we sell before settlement)
        bt_data = bracket_data[max_drift_bt]['mids']
        late_data = bt_data[bt_data['candle_ts_utc'] >= entry_cutoff_str]
        exit_data = late_data[late_data['candle_ts_utc'] <= exit_cutoff_str]
        
        if len(exit_data) > 0:
            exit_mid = exit_data['midpoint'].iloc[-1]
        else:
            exit_mid = md['entry_mid']  # no exit data means no change
        
        # Compute PnL
        pnl, realized_exit = compute_trade_pnl(
            entry_mid=md['entry_mid'],
            exit_mid=exit_mid,
            is_win=md['is_correct'],
            hold_to_settlement=hold_to_settlement,
            execution=execution
        )
        
        all_trades.append({
            'city': city_code,
            'event_date': date,
            'actual_temp': actual,
            'bracket_ticker': max_drift_bt,
            'bracket_correct': md['is_correct'],
            'drift': round(md['drift'], 4),
            'entry_mid': round(md['entry_mid'], 4),
            'exit_mid': round(exit_mid, 4),
            'pnl': round(pnl, 4),
            'execution_type': execution,
            'hold_to_settlement': hold_to_settlement,
            'min_drift': min_drift,
            'ensemble_overlay': use_ensemble_overlay,
            'strike_type': md['strike_type'],
            'floor': md['floor'],
            'cap': md['cap']
        })
    
    trade_df = pd.DataFrame(all_trades)
    
    if len(trade_df) == 0:
        print(f"  {city_code}: NO TRADES")
        return None
    
    # Summary stats
    total_pnl = trade_df['pnl'].sum()
    mean_pnl = trade_df['pnl'].mean()
    win_rate = (trade_df['pnl'] > 0).mean()
    n_trades = len(trade_df)
    sharpe = mean_pnl / trade_df['pnl'].std() * np.sqrt(n_trades) if trade_df['pnl'].std() > 0 else 0
    
    correct_rate = trade_df['bracket_correct'].mean()
    
    print(f"  {city_code}: {n_trades} trades, Total=${total_pnl:.2f}, "
          f"Avg=${mean_pnl:.4f}, WR={win_rate:.1%}, "
          f"Correct={correct_rate:.1%}, Sharpe={sharpe:.2f}")
    
    return trade_df


if __name__ == "__main__":
    os.makedirs(OUT_DIR, exist_ok=True)
    
    # Parameter combinations to test
    experiments = [
        # (entry_horizon, exit_horizon, min_drift, use_ensemble, execution, hold_to_settlement, label)
        (8, 1, None, False, 'taker', True, 'drift_buy_hold_taker'),
        (8, 1, None, False, 'maker', True, 'drift_buy_hold_maker'),
        (8, 1, 0.05, False, 'taker', True, 'drift_min05_hold_taker'),
        (8, 1, 0.10, False, 'taker', True, 'drift_min10_hold_taker'),
        (8, 1, 0.20, False, 'taker', True, 'drift_min20_hold_taker'),
        (8, 1, None, True, 'taker', True, 'drift_ensemble_taker'),
        (8, 1, None, True, 'maker', True, 'drift_ensemble_maker'),
        (8, 1, 0.05, False, 'maker', True, 'drift_min05_hold_maker'),
        (8, 1, 0.10, False, 'maker', True, 'drift_min10_hold_maker'),
        # Exit at T-1h (don't hold to settlement)
        (8, 1, None, False, 'taker', False, 'drift_exit_taker'),
        (8, 1, None, False, 'maker', False, 'drift_exit_maker'),
        (8, 1, 0.05, False, 'maker', False, 'drift_exit_min05_maker'),
        (8, 1, 0.05, False, 'taker', False, 'drift_exit_min05_taker'),
        # Larger threshold
        (8, 1, 0.50, False, 'taker', True, 'drift_min50_hold_taker'),
        (8, 1, 0.50, False, 'maker', True, 'drift_min50_hold_maker'),
    ]
    
    all_city_results = {}
    
    for fname, city in CITIES.items():
        all_results = {}
        
        # Run all experiments for this city
        for entry_h, exit_h, min_d, ens, exec_type, hold_settle, label in experiments:
            result = analyze_city_pnl(
                f"{fname}_merged.csv", city,
                entry_horizon=entry_h,
                exit_horizon=exit_h,
                min_drift=min_d,
                use_ensemble_overlay=ens,
                execution=exec_type,
                hold_to_settlement=hold_settle
            )
            if result is not None:
                all_results[label] = result
            else:
                all_results[label] = None
        
        all_city_results[city] = all_results
    
    # === Cross-city summary ===
    print("\n\n" + "=" * 100)
    print("CROSS-CITY PnL SUMMARY")
    print("=" * 100)
    
    # Build summary table
    summary_rows = []
    for label in [e[-1] for e in experiments]:
        row = {'experiment': label}
        total_pnl = 0
        total_trades = 0
        city_count = 0
        
        for city in CITIES.values():
            result = all_city_results.get(city, {}).get(label)
            if result is not None and len(result) > 0:
                row[f'{city}_trades'] = len(result)
                row[f'{city}_pnl'] = round(result['pnl'].sum(), 2)
                row[f'{city}_avg'] = round(result['pnl'].mean(), 4)
                row[f'{city}_wr'] = round((result['pnl'] > 0).mean(), 3)
                total_pnl += result['pnl'].sum()
                total_trades += len(result)
                city_count += 1
            else:
                row[f'{city}_trades'] = 0
                row[f'{city}_pnl'] = 0
                row[f'{city}_avg'] = 0
                row[f'{city}_wr'] = 0
        
        row['total_pnl'] = round(total_pnl, 2)
        row['total_trades'] = total_trades
        row['cities_active'] = city_count
        summary_rows.append(row)
    
    # Print
    for r in summary_rows:
        print(f"\n--- {r['experiment']} ---")
        print(f"  Total PnL: ${r['total_pnl']:.2f} | Trades: {r['total_trades']} | Active cities: {r['cities_active']}")
        for city in CITIES.values():
            if r.get(f'{city}_trades', 0) > 0:
                print(f"    {city}: {r[f'{city}_trades']} tr, ${r[f'{city}_pnl']:.2f}, "
                      f"${r[f'{city}_avg']:.4f}/tr, WR={r[f'{city}_wr']:.1%}")
    
    # Save detailed results
    summary_df = pd.DataFrame(summary_rows)
    summary_path = os.path.join(OUT_DIR, "drift_trading_pnl_summary.csv")
    summary_df.to_csv(summary_path, index=False)
    print(f"\nSummary saved to {summary_path}")
    
    # Save per-city per-experiment results
    for city, results in all_city_results.items():
        for label, result in results.items():
            if result is not None and len(result) > 0:
                city_dir = os.path.join(OUT_DIR, city)
                os.makedirs(city_dir, exist_ok=True)
                out_path = os.path.join(city_dir, f"{label}.csv")
                result.to_csv(out_path, index=False)
    
    print(f"\nPer-city results saved to {OUT_DIR}/<city>/")
    
    # === Placebo tests (on KLAX only for speed) ===
    print("\n\n" + "=" * 100)
    print("PLACEBO TESTS (KLAX)")
    print("=" * 100)
    
    # Try KLAX
    lax_fname = "KXHIGHLAX_merged.csv"
    fpath = os.path.join(DATA_DIR, lax_fname)
    df = pd.read_csv(fpath, low_memory=False)
    
    # Get all events
    events = df[df['actual_temp'].notna()][['event_date', 'actual_temp']].drop_duplicates()
    
    # Placebo 1: Randomized bracket selection (shuffle which bracket is "max-drift")
    # For each event, pick a random bracket instead of max-drift
    np.random.seed(42)
    random_trades = []
    
    for _, ev_row in events.iterrows():
        date = ev_row['event_date']
        actual = ev_row['actual_temp']
        
        ev = df[df['event_date'] == date]
        all_times = sorted(ev['candle_ts_utc'].unique())
        if len(all_times) < 60:
            continue
        
        last_time = all_times[-1]
        dt_last = parse_datetime(last_time)
        if dt_last is None:
            continue
        
        bracket_info = df[df['event_date'] == date][['bracket_ticker', 'strike_type', 'floor_strike', 'cap_strike']].drop_duplicates()
        
        # Pick random bracket
        rand_bt = np.random.choice(bracket_info['bracket_ticker'].values)
        b = bracket_info[bracket_info['bracket_ticker'] == rand_bt].iloc[0]
        is_correct = find_correct_bracket(b['strike_type'], b['floor_strike'], b['cap_strike'], actual)
        
        # Get entry price at T-8h
        cutoff = dt_last - timedelta(hours=8)
        cutoff_str = cutoff.strftime('%Y-%m-%d %H:%M')
        
        bt_data = ev[ev['bracket_ticker'] == rand_bt].sort_values('candle_ts_utc')
        early = bt_data[bt_data['candle_ts_utc'] <= cutoff_str]
        if len(early) < 2:
            continue
        
        entry_mid = early['midpoint'].iloc[-1]
        
        # Hold to settlement
        pnl_taker, _ = compute_trade_pnl(entry_mid, entry_mid, is_correct, hold_to_settlement=True, execution='taker')
        
        random_trades.append({
            'event_date': date,
            'actual_temp': actual,
            'bracket_correct': is_correct,
            'entry_mid': entry_mid,
            'pnl_taker': pnl_taker
        })
    
    rand_df = pd.DataFrame(random_trades)
    print(f"Placebo 1 (random bracket): {len(rand_df)} trades")
    print(f"  Total PnL (taker): ${rand_df['pnl_taker'].sum():.2f}")
    print(f"  Avg PnL: ${rand_df['pnl_taker'].mean():.4f}")
    print(f"  Win rate: {(rand_df['pnl_taker'] > 0).mean():.1%}")
    print(f"  Correct rate: {rand_df['bracket_correct'].mean():.1%}")
    
    # Placebo 2: Trade the MIN-drift bracket (reverse signal)
    min_drift_trades = []
    
    for _, ev_row in events.iterrows():
        date = ev_row['event_date']
        actual = ev_row['actual_temp']
        
        ev = df[df['event_date'] == date]
        all_times = sorted(ev['candle_ts_utc'].unique())
        if len(all_times) < 60:
            continue
        
        last_time = all_times[-1]
        dt_last = parse_datetime(last_time)
        if dt_last is None:
            continue
        
        bracket_info = df[df['event_date'] == date][['bracket_ticker', 'strike_type', 'floor_strike', 'cap_strike']].drop_duplicates()
        
        cutoff = dt_last - timedelta(hours=8)
        cutoff_str = cutoff.strftime('%Y-%m-%d %H:%M')
        
        bracket_drifts = {}
        for _, b in bracket_info.iterrows():
            bt = b['bracket_ticker']
            bt_data = ev[ev['bracket_ticker'] == bt].sort_values('candle_ts_utc')
            mids = bt_data[bt_data['midpoint'].notna() & (bt_data['midpoint'] > 0.005)]
            early = mids[mids['candle_ts_utc'] <= cutoff_str]
            if len(early) < 2:
                continue
            drift = early['midpoint'].iloc[-1] - early['midpoint'].iloc[0]
            bracket_drifts[bt] = {
                'drift': drift,
                'is_correct': find_correct_bracket(b['strike_type'], b['floor_strike'], b['cap_strike'], actual),
                'entry_mid': early['midpoint'].iloc[-1]
            }
        
        if len(bracket_drifts) < 3:
            continue
        
        # Pick min-drift bracket (reverse of max-drift signal)
        min_drift_bt = min(bracket_drifts, key=lambda k: bracket_drifts[k]['drift'])
        md = bracket_drifts[min_drift_bt]
        
        pnl_taker, _ = compute_trade_pnl(md['entry_mid'], md['entry_mid'], md['is_correct'], hold_to_settlement=True, execution='taker')
        
        min_drift_trades.append({
            'event_date': date,
            'actual_temp': actual,
            'bracket_correct': md['is_correct'],
            'entry_mid': md['entry_mid'],
            'drift': md['drift'],
            'pnl_taker': pnl_taker
        })
    
    min_df = pd.DataFrame(min_drift_trades)
    print(f"\nPlacebo 2 (MIN-drift bracket — reverse signal): {len(min_df)} trades")
    print(f"  Total PnL (taker): ${min_df['pnl_taker'].sum():.2f}")
    print(f"  Avg PnL: ${min_df['pnl_taker'].mean():.4f}")
    print(f"  Win rate: {(min_df['pnl_taker'] > 0).mean():.1%}")
    print(f"  Correct rate: {min_df['bracket_correct'].mean():.1%}")
    
    # Save placebo results
    rand_out = os.path.join(OUT_DIR, "placebo_random_bracket_kla.csv")
    rand_df.to_csv(rand_out, index=False)
    min_out = os.path.join(OUT_DIR, "placebo_min_drift_kla.csv")
    min_df.to_csv(min_out, index=False)
    print(f"\nPlacebo results saved to {OUT_DIR}/")
