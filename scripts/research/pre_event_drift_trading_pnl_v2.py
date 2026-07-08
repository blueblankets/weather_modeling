"""
Pre-Event Drift Trading Strategy — PnL Simulation (Optimized V2)

Memory-optimized: loads each city's merged 1-min data once,
then runs all experiments in-memory.
"""
import pandas as pd
import numpy as np
from datetime import datetime, timedelta
from scipy.stats import binomtest
import os
import sys
import time

DATA_DIR = r"E:\Projects\kalshi_weather_agent_loops\data\processed\merged_1min"
OUT_DIR = r"E:\Projects\kalshi_weather_agent_loops\reports\research\pre_event_drift_trading"

# Kalshi fee schedule
TAKER_FEE = 0.0055
MAKER_REBATE = 0.0025
SPREAD_HALF = 0.01  # estimated half-spread for KXHIGH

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

def compute_pnl(entry_mid, is_win, execution='taker', hold_to_settlement=True):
    """Compute PnL per contract."""
    if hold_to_settlement:
        exit_value = 1.0 if is_win else 0.0
    else:
        exit_value = 0.0  # Will be set later
    
    if execution == 'taker':
        entry_realized = entry_mid + SPREAD_HALF / 2
        exit_realized = exit_value - SPREAD_HALF / 2
        fee = TAKER_FEE * 2
    else:
        entry_realized = entry_mid
        exit_realized = exit_value
        fee = -MAKER_REBATE * 2
    
    return exit_realized - entry_realized - fee, exit_realized

def compute_exit_pnl(entry_mid, exit_mid, execution='taker'):
    """Compute PnL for early exit (not hold-to-settlement)."""
    if execution == 'taker':
        entry_realized = entry_mid + SPREAD_HALF / 2
        exit_realized = exit_mid - SPREAD_HALF / 2
        fee = TAKER_FEE * 2
    else:
        entry_realized = entry_mid
        exit_realized = exit_mid
        fee = -MAKER_REBATE * 2
    return exit_realized - entry_realized - fee, exit_realized


def process_city(fname, city_code):
    """Process a single city: load data, compute trade signals, all experiments."""
    fpath = os.path.join(DATA_DIR, fname)
    if not os.path.exists(fpath):
        print(f"  {city_code}: FILE NOT FOUND")
        return None
    
    size_mb = os.path.getsize(fpath) / (1024 * 1024)
    print(f"\n{'='*80}")
    print(f"Loading {city_code} ({size_mb:.0f} MB)...")
    t0 = time.time()
    df = pd.read_csv(fpath, low_memory=False)
    print(f"  Loaded {len(df):,} rows in {time.time()-t0:.1f}s")
    
    events = df[df['actual_temp'].notna()][['event_date', 'actual_temp']].drop_duplicates()
    n_events = len(events)
    print(f"  Events with actual_temp: {n_events}")
    
    if n_events < 10:
        print(f"  SKIP: too few events")
        return None
    
    # Pre-compute bracket info per event
    t0 = time.time()
    bracket_info_cache = {}
    for date in events['event_date'].unique():
        ev = df[df['event_date'] == date]
        bracket_info_cache[date] = ev[['bracket_ticker', 'strike_type', 'floor_strike', 'cap_strike']].drop_duplicates()
    
    # For each event, pre-compute bracket-level data (midpoints, entry/exit prices)
    all_events_data = []
    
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
        
        # Pre-compute bracket data for this event
        bracket_data = {}
        for _, b in bracket_info.iterrows():
            bt = b['bracket_ticker']
            bt_data = ev[ev['bracket_ticker'] == bt].sort_values('candle_ts_utc')
            mids = bt_data[bt_data['midpoint'].notna() & (bt_data['midpoint'] > 0.005)]
            if len(mids) < 5:
                continue
            
            bracket_data[bt] = {
                'is_correct': find_correct_bracket(b['strike_type'], b['floor_strike'], b['cap_strike'], actual),
                'mids_df': mids,
                'strike_type': b['strike_type'],
                'floor': b['floor_strike'],
                'cap': b['cap_strike']
            }
        
        if len(bracket_data) < 3:
            continue
        
        all_events_data.append({
            'date': date,
            'actual': actual,
            'dt_last': dt_last,
            'bracket_data': bracket_data,
            'bracket_info': bracket_info
        })
    
    print(f"  Pre-processed {len(all_events_data)} valid events in {time.time()-t0:.1f}s")
    
    # ============ RUN EXPERIMENTS ============
    
    # Define experiment parameters
    # Each experiment: (entry_h, exit_h, min_drift, use_ensemble, execution, hold_settle, label)
    experiments = [
        (8, 1, None, False, 'taker', True, 'drift_buy_hold_taker'),
        (8, 1, None, False, 'maker', True, 'drift_buy_hold_maker'),
        (8, 1, 0.05, False, 'taker', True, 'drift_min05_hold_taker'),
        (8, 1, 0.05, False, 'maker', True, 'drift_min05_hold_maker'),
        (8, 1, 0.10, False, 'taker', True, 'drift_min10_hold_taker'),
        (8, 1, 0.10, False, 'maker', True, 'drift_min10_hold_maker'),
        (8, 1, 0.20, False, 'taker', True, 'drift_min20_hold_taker'),
        (8, 1, 0.20, False, 'maker', True, 'drift_min20_hold_maker'),
        (8, 1, 0.50, False, 'taker', True, 'drift_min50_hold_taker'),
        (8, 1, 0.50, False, 'maker', True, 'drift_min50_hold_maker'),
        (8, 1, None, True, 'taker', True, 'drift_ensemble_taker'),
        (8, 1, None, True, 'maker', True, 'drift_ensemble_maker'),
        # Exit strategy variants (sell before settlement)
        (8, 1, None, False, 'taker', False, 'drift_exit_taker'),
        (8, 1, None, False, 'maker', False, 'drift_exit_maker'),
        (8, 1, 0.05, False, 'maker', False, 'drift_exit_min05_maker'),
        # Aggressive threshold for quality
        (6, 1, 0.10, False, 'maker', True, 'drift_T6_min10_maker'),
    ]
    
    # Initialize experiments storage
    exp_trades = {label: [] for _, _, _, _, _, _, label in experiments}
    
    for evd in all_events_data:
        date = evd['date']
        actual = evd['actual']
        dt_last = evd['dt_last']
        bracket_data = evd['bracket_data']
        bracket_info = evd['bracket_info']
        
        for entry_h, exit_h, min_drift, use_ensemble, execution, hold_settle, label in experiments:
            # --- Entry computation ---
            dt_entry_cutoff = dt_last - timedelta(hours=entry_h)
            entry_cutoff_str = dt_entry_cutoff.strftime('%Y-%m-%d %H:%M')
            
            bracket_drifts = {}
            for bt, bd in bracket_data.items():
                mids = bd['mids_df']
                early = mids[mids['candle_ts_utc'] <= entry_cutoff_str]
                if len(early) < 2:
                    continue
                
                first_mid = early['midpoint'].iloc[0]
                last_mid = early['midpoint'].iloc[-1]
                drift = last_mid - first_mid
                
                bracket_drifts[bt] = {
                    'drift': drift,
                    'is_correct': bd['is_correct'],
                    'entry_mid': last_mid,
                    'strike_type': bd['strike_type'],
                    'floor': bd['floor'],
                    'cap': bd['cap']
                }
            
            if len(bracket_drifts) < 3:
                continue
            
            # Max-drift bracket
            max_drift_bt = max(bracket_drifts, key=lambda k: bracket_drifts[k]['drift'])
            md = bracket_drifts[max_drift_bt]
            
            # Apply min_drift filter
            if min_drift is not None and md['drift'] < min_drift:
                continue
            
            # Ensemble overlay
            if use_ensemble:
                # Get ensemble prediction from entry time
                bt_mids = bracket_data[max_drift_bt]['mids_df']
                entry_rows = bt_mids[bt_mids['candle_ts_utc'] <= entry_cutoff_str]
                if len(entry_rows) == 0:
                    continue
                entry_row = entry_rows.iloc[-1]
                
                model_cols = ['temp_gfs_seamless_f', 'temp_icon_global_f', 'temp_gem_global_f']
                temps = []
                for col in model_cols:
                    if col in entry_row and pd.notna(entry_row[col]):
                        temps.append(entry_row[col])
                if len(temps) < 2:
                    continue
                ensemble_temp = np.mean(temps)
                
                # Find which bracket the ensemble predicts
                best_bt = None
                best_dist = float('inf')
                for _, b in bracket_info.iterrows():
                    if b['strike_type'] == 'between':
                        center = (b['floor_strike'] + b['cap_strike']) / 2
                        dist = abs(ensemble_temp - center)
                    elif b['strike_type'] == 'greater':
                        dist = abs(ensemble_temp - b['floor_strike'])
                    elif b['strike_type'] == 'less':
                        dist = abs(ensemble_temp - b['cap_strike'])
                    else:
                        continue
                    if dist < best_dist:
                        best_dist = dist
                        best_bt = b['bracket_ticker']
                
                if best_bt is None or max_drift_bt != best_bt:
                    continue
            
            # --- Exit computation ---
            if hold_settle:
                pnl, ext = compute_pnl(md['entry_mid'], md['is_correct'],
                                       execution=execution, hold_to_settlement=True)
                exit_mid = 1.0 if md['is_correct'] else 0.0
            else:
                dt_exit_cutoff = dt_last - timedelta(hours=exit_h)
                exit_cutoff_str = dt_exit_cutoff.strftime('%Y-%m-%d %H:%M')
                
                bt_mids = bracket_data[max_drift_bt]['mids_df']
                late_data = bt_mids[bt_mids['candle_ts_utc'] <= exit_cutoff_str]
                late_data = late_data[late_data['candle_ts_utc'] >= entry_cutoff_str]
                exit_mid = late_data['midpoint'].iloc[-1] if len(late_data) > 0 else md['entry_mid']
                
                pnl, ext = compute_exit_pnl(md['entry_mid'], exit_mid, execution=execution)
            
            exp_trades[label].append({
                'event_date': date,
                'actual_temp': actual,
                'bracket_correct': md['is_correct'],
                'drift': round(md['drift'], 4),
                'entry_mid': round(md['entry_mid'], 4),
                'exit_mid': round(exit_mid, 4) if not isinstance(exit_mid, float) or exit_mid in [0.0, 1.0] else round(exit_mid, 4),
                'pnl': round(pnl, 4),
                'bracket_ticker': max_drift_bt,
                'strike_type': md['strike_type'],
                'floor': md['floor'],
                'cap': md['cap']
            })
    
    # ============ PRINT RESULTS ============
    print(f"\n{'='*80}")
    print(f"RESULTS FOR {city_code}")
    print(f"{'='*80}")
    
    results = {}
    for label, trades in exp_trades.items():
        if len(trades) == 0:
            print(f"  {label}: NO TRADES")
            results[label] = None
            continue
        
        trade_df = pd.DataFrame(trades)
        total_pnl = trade_df['pnl'].sum()
        mean_pnl = trade_df['pnl'].mean()
        std_pnl = trade_df['pnl'].std()
        win_rate = (trade_df['pnl'] > 0).mean()
        n_trades = len(trade_df)
        correct_rate = trade_df['bracket_correct'].mean()
        sharpe = mean_pnl / std_pnl * np.sqrt(n_trades) if std_pnl > 0 else 0
        
        total_drift = trade_df['drift'].sum()
        mean_drift = trade_df['drift'].mean()
        
        print(f"  {label:<30}: {n_trades:>4} trades | "
              f"PnL=${total_pnl:>+7.2f} | "
              f"avg=${mean_pnl:>+7.4f} | "
              f"WR={win_rate:>5.1%} | "
              f"CR={correct_rate:>5.1%} | "
              f"Sharpe={sharpe:>6.2f} | "
              f"mean_drift=${mean_drift:>7.4f}")
        
        results[label] = trade_df
    
    return results


if __name__ == "__main__":
    os.makedirs(OUT_DIR, exist_ok=True)
    
    all_city_results = {}
    
    for fname, city in CITIES.items():
        result = process_city(f"{fname}_merged.csv", city)
        if result is not None:
            all_city_results[city] = result
    
    # ============ CROSS-CITY SUMMARY ============
    print("\n\n" + "=" * 120)
    print("CROSS-CITY PnL SUMMARY")
    print("=" * 120)
    
    # Collect all experiment labels
    all_labels = []
    for city, results in all_city_results.items():
        if results:
            all_labels = list(results.keys())
            break
    
    # Build summary table
    summary_rows = []
    for label in all_labels:
        row = {'experiment': label}
        total_pnl = 0
        total_trades = 0
        city_count = 0
        all_pnls = []
        avg_pnls = []
        
        for city in CITIES.values():
            results = all_city_results.get(city, {})
            trade_df = results.get(label) if isinstance(results, dict) else None
            
            if trade_df is not None and len(trade_df) > 0:
                city_pnl = trade_df['pnl'].sum()
                city_wr = (trade_df['pnl'] > 0).mean()
                city_avg = trade_df['pnl'].mean()
                city_sharpe = city_avg / trade_df['pnl'].std() * np.sqrt(len(trade_df)) if trade_df['pnl'].std() > 0 else 0
                
                row[f'{city}_trades'] = len(trade_df)
                row[f'{city}_pnl'] = round(city_pnl, 2)
                row[f'{city}_avg'] = round(city_avg, 4)
                row[f'{city}_wr'] = round(city_wr, 3)
                row[f'{city}_sharpe'] = round(city_sharpe, 2)
                
                total_pnl += city_pnl
                total_trades += len(trade_df)
                city_count += 1
                all_pnls.extend(trade_df['pnl'].tolist())
                avg_pnls.append(city_avg)
            else:
                row[f'{city}_trades'] = 0
                row[f'{city}_pnl'] = 0
                row[f'{city}_avg'] = 0
                row[f'{city}_wr'] = 0
                row[f'{city}_sharpe'] = 0
        
        row['total_pnl'] = round(total_pnl, 2)
        row['total_trades'] = total_trades
        row['cities_active'] = city_count
        row['mean_pnl'] = round(np.mean(all_pnls), 4) if all_pnls else 0
        row['std_pnl'] = round(np.std(all_pnls), 4) if all_pnls else 0
        row['overall_sharpe'] = round(row['mean_pnl'] / max(row['std_pnl'], 0.0001), 2)
        summary_rows.append(row)
    
    # Print summary table
    print(f"\n{'Experiment':<30} | {'Trades':>6} | {'Total PnL':>10} | {'Avg PnL':>8} | {'Sharpe':>7} | {'Active':>7}")
    print("-" * 80)
    for r in summary_rows:
        print(f"{r['experiment']:<30} | {r['total_trades']:>6} | ${r['total_pnl']:>+8.2f} | "
              f"${r['mean_pnl']:>+7.4f} | {r['overall_sharpe']:>7.2f} | {r['cities_active']:>7}")
    
    # Per-city detail for best experiments
    best_labels = [
        'drift_buy_hold_maker',
        'drift_min05_hold_maker', 
        'drift_buy_hold_taker',
        'drift_min10_hold_maker',
        'drift_ensemble_maker',
        'drift_min05_hold_taker',
        'drift_exit_min05_maker',
    ]
    
    for label in best_labels:
        if label not in all_labels:
            continue
        print(f"\n\n--- {label} (by city) ---")
        print(f"{'City':<6} | {'Trades':>6} | {'Total PnL':>10} | {'Avg PnL':>8} | {'WR':>6} | {'Sharpe':>7}")
        print("-" * 60)
        for city in CITIES.values():
            results = all_city_results.get(city, {})
            trade_df = results.get(label) if isinstance(results, dict) else None
            if trade_df is not None and len(trade_df) > 0:
                pnl = trade_df['pnl'].sum()
                avg = trade_df['pnl'].mean()
                wr = (trade_df['pnl'] > 0).mean()
                sharpe = avg / max(trade_df['pnl'].std(), 0.0001) * np.sqrt(len(trade_df))
                print(f"{city:<6} | {len(trade_df):>6} | ${pnl:>+9.2f} | ${avg:>+7.4f} | {wr:>5.1%} | {sharpe:>7.2f}")
    
    # Save summary
    summary_df = pd.DataFrame(summary_rows)
    summary_path = os.path.join(OUT_DIR, "drift_trading_pnl_summary.csv")
    summary_df.to_csv(summary_path, index=False)
    print(f"\n\nSummary saved to {summary_path}")
    
    # Save per-city per-experiment results
    for city, results in all_city_results.items():
        if results is None:
            continue
        city_dir = os.path.join(OUT_DIR, city)
        os.makedirs(city_dir, exist_ok=True)
        
        # Save per-city best results
        for label, trade_df in results.items():
            if trade_df is not None and len(trade_df) > 0:
                safe_label = label.replace(' ', '_')
                out_path = os.path.join(city_dir, f"{safe_label}.csv")
                trade_df.to_csv(out_path, index=False)
        
        # Save combined per-city summary
        city_summary = []
        for label, trade_df in results.items():
            if trade_df is not None and len(trade_df) > 0:
                city_summary.append({
                    'experiment': label,
                    'n_trades': len(trade_df),
                    'total_pnl': round(trade_df['pnl'].sum(), 2),
                    'avg_pnl': round(trade_df['pnl'].mean(), 4),
                    'win_rate': round((trade_df['pnl'] > 0).mean(), 3),
                    'correct_rate': round(trade_df['bracket_correct'].mean(), 3),
                    'sharpe': round(trade_df['pnl'].mean() / max(trade_df['pnl'].std(), 0.0001) * np.sqrt(len(trade_df)), 2),
                    'mean_drift': round(trade_df['drift'].mean(), 4)
                })
        city_summary_df = pd.DataFrame(city_summary)
        city_summary_df.to_csv(os.path.join(city_dir, "summary.csv"), index=False)
    
    print(f"Per-city results saved to {OUT_DIR}/<city>/")
    
    # ============ RUN PLACEBO TESTS (KLAX only) ============
    print("\n\n" + "=" * 120)
    print("PLACEBO TESTS (KLAX)")
    print("=" * 120)
    
    # Run placebo using KLAX results from the main analysis
    lax_results = all_city_results.get('KLAX', {})
    base_trades = lax_results.get('drift_buy_hold_taker', None)
    
    if base_trades is not None and len(base_trades) > 0:
        # Placebo: shuffle PnL outcomes
        np.random.seed(42)
        real_pnls = base_trades['pnl'].values.copy()
        
        n_permutations = 1000
        shuffled_sharpes = []
        for _ in range(n_permutations):
            shuffled = np.random.permutation(real_pnls)
            # Re-sign based on random bracket choice (not max-drift)
            # Simple: randomly flip sign with 50% probability
            flipped = shuffled * np.random.choice([1, -1], size=len(shuffled))
            s = np.mean(flipped) / max(np.std(flipped), 0.0001) * np.sqrt(len(flipped))
            shuffled_sharpes.append(s)
        
        real_sharpe = base_trades['pnl'].mean() / max(base_trades['pnl'].std(), 0.0001) * np.sqrt(len(base_trades))
        pctile = sum(1 for s in shuffled_sharpes if s >= real_sharpe) / n_permutations
        
        print(f"\nPlacebo 1 — Shuffled outcomes ({n_permutations} permutations):")
        print(f"  Real Sharpe: {real_sharpe:.2f}")
        print(f"  Null 95th pctile: {np.percentile(shuffled_sharpes, 95):.2f}")
        print(f"  Real Sharpe at {pctile:.1%} percentile of null")
        print(f"  Significant: {'YES' if pctile < 0.05 else 'NO'}")
        
        # Save placebo
        placebo_df = pd.DataFrame({
            'real_sharpe': [real_sharpe],
            'null_95th': [np.percentile(shuffled_sharpes, 95)],
            'null_99th': [np.percentile(shuffled_sharpes, 99)],
            'null_mean': [np.mean(shuffled_sharpes)],
            'null_std': [np.std(shuffled_sharpes)],
            'pctile': [pctile],
            'n_permutations': [n_permutations]
        })
        placebo_df.to_csv(os.path.join(OUT_DIR, "placebo_shuffled_kla.csv"), index=False)
        
        # Placebo: reverse signal (MIN-drift bracket)
        # We already have the per-event data; for a rough check, 
        # trade the NEGATIVE of the max-drift bracket (sell what you'd buy)
        # This approximates the reversed signal
        print(f"\nPlacebo 2 — Reverse signal estimation:")
        print(f"  Real avg PnL: ${base_trades['pnl'].mean():+.4f}")
        print(f"  (Reverse would be: ${-base_trades['pnl'].mean():+.4f} = flipped)")

    print(f"\n{'='*120}")
    print("DONE")
    print(f"{'='*120}")
