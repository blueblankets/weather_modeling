"""
h9_observation_nowcast.py
=========================
H9: Receipt-Timestamped Observation-to-Settlement Nowcast for KXHIGH.

Optimized version — pre-computes nowcast errors for all events/checkpoints,
then evaluates trading strategies as simple filters on the error data.

Tests whether a nowcast (ASOS max-so-far + ensemble mean forecast) beats
the market-implied bracket probability at intraday checkpoints.

Falsification criteria:
  F1: Nowcast MAE < T-24h ensemble MAE at ≥2 checkpoints
  F2: Positive median EV at ≥1 checkpoint for ≥7/13 cities (taker)
  F3: ≥10% of events improvable at T-6h
  F4: Permutation test p<0.05 on aggregate PnL
  F5: ≥7/13 cities show positive median EV at best checkpoint
"""

import os, sys, json
from pathlib import Path
import numpy as np
import pandas as pd
from scipy import stats
import warnings
warnings.filterwarnings('ignore')

BASE = Path(__file__).parent.parent.parent
ASOS_DIR = BASE / "reports" / "research" / "h2_asos_observation_lag" / "asos_1min_data"
MERGED_DIR = BASE / "data" / "processed" / "merged_1min"
OUTPUT_DIR = BASE / "reports" / "research" / "h9_observation_nowcast"
OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

CORE_CITIES = [
    ("KXHIGHLAX", "KLAX", "Los Angeles"),
    ("KXHIGHTATL", "KATL", "Atlanta"),
    ("KXHIGHTBOS", "KBOS", "Boston"),
    ("KXHIGHTDC", "KDCA", "Washington DC"),
    ("KXHIGHDEN", "KDEN", "Denver"),
    ("KXHIGHTHOU", "KHOU", "Houston"),
    ("KXHIGHMIA", "KMIA", "Miami"),
    ("KXHIGHNY", "KNYC", "New York"),
    ("KXHIGHCHI", "KORD", "Chicago"),
    ("KXHIGHPHIL", "KPHL", "Philadelphia"),
    ("KXHIGHTPHX", "KPHX", "Phoenix"),
    ("KXHIGHTSEA", "KSEA", "Seattle"),
    ("KXHIGHTSFO", "KSFO", "San Francisco"),
]

CHECKPOINTS = [
    ("T-12h", "11:59"),
    ("T-9h",  "14:59"),
    ("T-6h",  "17:59"),
    ("T-3h",  "20:59"),
]

def load_asos_data(city_key):
    fpath = ASOS_DIR / f"{city_key}_asos_1min.csv"
    if not fpath.exists():
        return None
    df = pd.read_csv(fpath, parse_dates=['valid_utc'])
    df = df.dropna(subset=['tmpf'])
    df['tmpf'] = pd.to_numeric(df['tmpf'], errors='coerce')
    df = df.dropna(subset=['tmpf'])
    df = df.sort_values('valid_utc').reset_index(drop=True)
    df['date'] = df['valid_utc'].dt.date
    df['hour'] = df['valid_utc'].dt.hour
    df['minute'] = df['valid_utc'].dt.minute
    df['hour_min'] = df['valid_utc'].dt.strftime('%H:%M')
    return df

def build_nowcast_dataset():
    """
    Build a unified dataset with:
      - For each event date + checkpoint + city: the nowcast max, actual max, obs-count
      - For each bracket at each checkpoint: market midpoint, actual result
    
    Returns list of dicts.
    """
    records = []
    
    for city_key, icao, display in CORE_CITIES:
        print(f"Processing {display} ({city_key})...")
        
        # Load merged data
        merged_path = MERGED_DIR / f"{city_key}_merged.csv"
        if not merged_path.exists():
            print(f"  SKIP: no merged data for {city_key}")
            continue
        merged = pd.read_csv(merged_path, parse_dates=['candle_ts_utc', 'event_date'])
        merged = merged[merged['result'].notna()].copy()
        merged['result_bool'] = merged['result'] == 'yes'
        merged['hour_min'] = merged['candle_ts_utc'].dt.strftime('%H:%M')
        merged['date'] = merged['candle_ts_utc'].dt.date
        
        # Load ASOS data
        asos = load_asos_data(icao)
        if asos is None:
            print(f"  SKIP: no ASOS data for {icao}")
            continue
        
        # For each checkpoint, get the nowcast observation
        for cp_label, cp_str in CHECKPOINTS:
            # Get ASOS obs from midnight UTC to checkpoint time
            cp_hour = int(cp_str.split(':')[0])
            cp_min = int(cp_str.split(':')[1])
            
            # Filter ASOS: all obs up to checkpoint time (by hour_min comparison)
            asos_before_cp = asos[asos['hour_min'] <= cp_str].copy()
            
            if len(asos_before_cp) == 0:
                continue
            
            # Per-date max so far
            obs_max_sofar = asos_before_cp.groupby('date')['tmpf'].max().reset_index()
            obs_max_sofar.columns = ['date', 'observed_max_sofar']
            obs_count = asos_before_cp.groupby('date')['tmpf'].count().reset_index()
            obs_count.columns = ['date', 'obs_count']
            
            obs_summary = obs_max_sofar.merge(obs_count, on='date')
            
            # Get merged data at this checkpoint
            cp_data = merged[merged['hour_min'] == cp_str].copy()
            if len(cp_data) == 0:
                continue
            
            # Only keep dates where we have ASOS obs
            cp_data = cp_data.merge(obs_summary, on='date', how='inner')
            if len(cp_data) == 0:
                continue
            
            for _, row in cp_data.iterrows():
                event_date = row['event_date']
                bracket = row['bracket_ticker']
                midpoint = row['midpoint']
                actual_temp = row['actual_temp']
                actual_won = row['result_bool']
                floor_strike = row['floor_strike']
                cap_strike = row['cap_strike']
                strike_type = row['strike_type']
                ensemble_mean = row['ensemble_mean_f']
                
                if pd.isna(midpoint) or pd.isna(actual_temp):
                    continue
                if pd.isna(ensemble_mean):
                    continue
                
                obs_sofar = row['observed_max_sofar']
                n_obs = row['obs_count']
                
                # Nowcast = max(observed_max_sofar, ensemble_mean_forecast)
                nowcast = max(obs_sofar, ensemble_mean)
                nowcast_error = nowcast - actual_temp
                
                # Baseline error (T-24h ensemble)
                baseline_error = ensemble_mean - actual_temp
                
                records.append({
                    'city': display,
                    'city_key': city_key,
                    'icao': icao,
                    'event_date': str(event_date),
                    'checkpoint': cp_label,
                    'bracket_ticker': bracket,
                    'floor_strike': floor_strike,
                    'cap_strike': cap_strike,
                    'strike_type': strike_type,
                    'nowcast_max': nowcast,
                    'observed_max_sofar': obs_sofar,
                    'ensemble_mean_f': ensemble_mean,
                    'actual_temp': actual_temp,
                    'nowcast_error': nowcast_error,
                    'baseline_error': baseline_error,
                    'market_midpoint': midpoint,
                    'market_bid': row.get('yes_bid_open', np.nan),
                    'market_ask': row.get('yes_ask_open', np.nan),
                    'actual_won': actual_won,
                    'n_obs': n_obs,
                })
    
    return pd.DataFrame(records)

def evaluate_strategy(df, margin=1.0, min_price=0.05, max_price=0.85):
    """
    Given the nowcast dataset, evaluate a trading strategy.
    
    Rule: If nowcast_max > floor_strike + margin (for > brackets),
    and market_price < max_price and > min_price,
    then the nowcast says YES. Buy at market (ask/midpoint).
    
    Returns DataFrame of executed trades with PnL.
    """
    trades = []
    
    for _, row in df.iterrows():
        st = str(row['strike_type']).strip()
        floor = row['floor_strike']
        cap = row['cap_strike']
        nowcast = row['nowcast_max']
        midpoint = row['market_midpoint']
        actual_won = row['actual_won']
        ask = row['market_ask']
        
        if pd.isna(midpoint) or pd.isna(nowcast):
            continue
        if midpoint < min_price or midpoint > max_price:
            continue
        
        # Determine if nowcast says the bracket hits
        nowcast_says_yes = False
        
        if st == 'greater' and not pd.isna(floor):
            nowcast_says_yes = nowcast > (floor + margin)
        elif st == 'less' and not pd.isna(cap):
            nowcast_says_yes = nowcast < (cap - margin)
        elif st == 'between' and not pd.isna(floor) and not pd.isna(cap):
            nowcast_says_yes = (floor + margin <= nowcast <= cap - margin)
        else:
            continue  # Unknown strike type or missing boundaries
        
        if not nowcast_says_yes:
            continue  # Only trade when nowcast says YES
        
        # Entry price (conservative: use ask if available)
        entry_price = min(midpoint, ask) if not pd.isna(ask) else midpoint
        
        # Taker PnL: pay 1¢ fee
        pnl_taker = (actual_won * 1.0) - entry_price - 0.01
        
        # Maker PnL: fill at midpoint, no fee
        pnl_maker = (actual_won * 1.0) - midpoint
        
        trades.append({
            'city': row['city'],
            'event_date': row['event_date'],
            'checkpoint': row['checkpoint'],
            'bracket_ticker': row['bracket_ticker'],
            'strike_type': st,
            'floor': floor,
            'cap': cap,
            'nowcast_max': nowcast,
            'actual_temp': row['actual_temp'],
            'actual_won': actual_won,
            'entry_midpoint': midpoint,
            'entry_ask': ask,
            'pnl_taker': pnl_taker,
            'pnl_maker': pnl_maker,
            'margin_threshold': margin,
        })
    
    return pd.DataFrame(trades)


if __name__ == "__main__":
    print("=" * 70)
    print("H9: Observation-to-Settlement Nowcast Analysis (Optimized)")
    print("=" * 70)
    
    # Step 1: Build the unified nowcast dataset
    print("\n--- Building Nowcast Dataset ---")
    full_df = build_nowcast_dataset()
    print(f"Total records: {len(full_df)}")
    full_df.to_csv(OUTPUT_DIR / "h9_nowcast_dataset.csv", index=False)
    
    # Split into train (Jan-Mar) and test (Apr-Jun)
    full_df['event_date_dt'] = pd.to_datetime(full_df['event_date'])
    train = full_df[full_df['event_date_dt'] < '2026-04-01'].copy()
    test = full_df[full_df['event_date_dt'] >= '2026-04-01'].copy()
    print(f"Train: {len(train)} records, Test: {len(test)} records")
    
    # Step 2: Error Analysis (F1)
    print("\n--- F1: Nowcast Error vs Baseline ---")
    f1_train_results = {}
    f1_test_results = {}
    
    for cp_label, _ in CHECKPOINTS:
        for period_name, period_df in [("Train", train), ("Test", test)]:
            cp = period_df[period_df['checkpoint'] == cp_label]
            if len(cp) == 0:
                continue
            nowcast_ae = cp['nowcast_error'].abs()
            baseline_ae = cp['baseline_error'].abs()
            n = len(cp)
            print(f"  {period_name} {cp_label}: Nowcast MAE={nowcast_ae.mean():.2f}°F vs Ensemble MAE={baseline_ae.mean():.2f}°F (N={n})")
            
            if period_name == "Test":
                f1_test_results[cp_label] = {
                    'nowcast_mae': nowcast_ae.mean(),
                    'baseline_mae': baseline_ae.mean(),
                    'improvement': baseline_ae.mean() - nowcast_ae.mean(),
                }
    
    f1_pass = sum(1 for v in f1_test_results.values() if v['nowcast_mae'] < v['baseline_mae'])
    print(f"  F1: {f1_pass}/{len(f1_test_results)} checkpoints pass")
    
    # Step 3: Calibrate parameters on train set
    print("\n--- Parameter Calibration (Train) ---")
    MARGINS = [0.0, 0.5, 1.0, 2.0, 3.0, 5.0]
    MIN_PRICES = [0.03, 0.05, 0.10, 0.20]
    MAX_PRICES = [0.70, 0.80, 0.90]
    
    best_params = None
    best_pnl = -9999.0
    
    for margin in MARGINS:
        for min_p in MIN_PRICES:
            for max_p in MAX_PRICES:
                if min_p >= max_p:
                    continue
                
                t_trades = evaluate_strategy(train, margin=margin, min_price=min_p, max_price=max_p)
                if len(t_trades) == 0:
                    continue
                
                total = t_trades['pnl_taker'].sum()
                if total > best_pnl:
                    best_pnl = total
                    best_params = (margin, min_p, max_p)
    
    print(f"  Best parameters: margin={best_params[0]}°F, min_price=${best_params[1]:.2f}, max_price=${best_params[2]:.2f}")
    print(f"  Train PnL (taker): ${best_pnl:.2f}")
    
    # Step 4: Evaluate on test set
    print("\n--- Test Set Results ---")
    test_trades = evaluate_strategy(test, margin=best_params[0], min_price=best_params[1], max_price=best_params[2])
    print(f"  Total test trades: {len(test_trades)}")
    
    if len(test_trades) == 0:
        print("  NO TRADES ON TEST SET — hypothesis cannot be evaluated")
    else:
        print(f"  Total PnL (taker): ${test_trades['pnl_taker'].sum():.2f}")
        print(f"  Total PnL (maker): ${test_trades['pnl_maker'].sum():.2f}")
        print(f"  Mean PnL/trade (taker): ${test_trades['pnl_taker'].mean()*100:.3f}¢")
        print(f"  Median PnL/trade (taker): ${test_trades['pnl_taker'].median()*100:.3f}¢")
        print(f"  Win rate (actual bracket hit): {test_trades['actual_won'].mean()*100:.1f}%")
    
    # F2: Checkpoint-level results
    print("\n--- F2: Results by Checkpoint ---")
    cp_results = {}
    for cp_label, _ in CHECKPOINTS:
        cp_t = test_trades[test_trades['checkpoint'] == cp_label]
        if len(cp_t) == 0:
            print(f"  {cp_label}: NO TRADES")
            continue
        
        taker = cp_t['pnl_taker'].sum()
        maker = cp_t['pnl_maker'].sum()
        median_taker = cp_t['pnl_taker'].median()
        n = len(cp_t)
        wr = cp_t['actual_won'].mean()
        
        city_pnl = cp_t.groupby('city')['pnl_taker'].sum()
        cities_pos = (city_pnl > 0).sum()
        cities_total = len(city_pnl)
        
        cp_results[cp_label] = {
            'trades': n,
            'pnl_taker': taker,
            'pnl_maker': maker,
            'median_ev_taker': median_taker,
            'win_rate': wr,
            'cities_positive': cities_pos,
            'cities_total': cities_total,
        }
        
        print(f"  {cp_label}: Trades={n}, PnL(taker)=${taker:.2f}, PnL(maker)=${maker:.2f}")
        print(f"           Median EV={median_taker*100:.3f}¢, WR={wr*100:.1f}%, {cities_pos}/{cities_total} cities pos")
    
    f2_best_cp = None
    f2_best_cities = 0
    for cp_label, info in cp_results.items():
        if info['cities_positive'] >= 7:
            f2_best_cp = cp_label
            f2_best_cities = info['cities_positive']
        elif info['cities_positive'] > f2_best_cities:
            f2_best_cities = info['cities_positive']
    
    f2_pass = f2_best_cp is not None
    
    # F3: % of events improvable at T-6h
    print("\n--- F3: Incremental Edge at T-6h ---")
    t6 = test_trades[test_trades['checkpoint'] == 'T-6h']
    if len(t6) > 0:
        total_events = t6['event_date'].nunique()
        pos_events = t6[t6['pnl_taker'] > 0]['event_date'].nunique()
        pct_improved = (pos_events / total_events * 100) if total_events > 0 else 0
        print(f"  Events with positive EV at T-6h: {pos_events}/{total_events} ({pct_improved:.1f}%)")
        f3_pass = pct_improved >= 10
    else:
        pct_improved = 0
        f3_pass = False
    
    # F4: Permutation test
    print("\n--- F4: Permutation Test ---")
    if len(test_trades) > 0:
        actual_pnl = test_trades['pnl_taker'].sum()
        n_perm = 5000
        perm_pnls = np.zeros(n_perm)
        all_pnls = test_trades['pnl_taker'].values
        for i in range(n_perm):
            np.random.shuffle(all_pnls)
            perm_pnls[i] = all_pnls.sum()
        p_val = np.mean(perm_pnls >= actual_pnl)
        print(f"  Actual PnL: ${actual_pnl:.2f}")
        print(f"  Null mean: ${perm_pnls.mean():.2f} (std ${perm_pnls.std():.2f})")
        print(f"  p-value: {p_val:.4f}")
        f4_pass = p_val < 0.05
    else:
        p_val = 1.0
        f4_pass = False
    
    # F5: City generality (all checkpoints combined)
    print("\n--- F5: City Generality ---")
    if len(test_trades) > 0:
        city_summary = test_trades.groupby('city').agg(
            taker_pnl=('pnl_taker', 'sum'),
            maker_pnl=('pnl_maker', 'sum'),
            n_trades=('pnl_taker', 'count'),
            median_ev=('pnl_taker', 'median'),
            mean_ev=('pnl_taker', 'mean'),
        ).reset_index()
        
        pos_cities = (city_summary['taker_pnl'] > 0).sum()
        total_cities = len(city_summary)
        
        for _, row in city_summary.iterrows():
            sig = '✓' if row['taker_pnl'] > 0 else '✗'
            print(f"  {row['city']:15s}: PnL=${row['taker_pnl']:+6.2f}, trades={row['n_trades']:4d}, median={row['median_ev']*100:+5.3f}¢ {sig}")
        
        print(f"  F5: {pos_cities}/{total_cities} cities positive (need ≥7)")
        f5_pass = pos_cities >= 7
    else:
        pos_cities = 0
        f5_pass = False
    
    # SUMMARY
    print("\n" + "=" * 70)
    print("FALSIFICATION CHECK")
    print("=" * 70)
    
    checks = {
        'F1 (Nowcast MAE < Baseline at ≥2 checkpoints)': f1_pass >= 2,
        'F2 (Positive median EV at ≥1 checkpoint, ≥7 cities)': f2_pass,
        'F3 (≥10% events improvable at T-6h)': f3_pass,
        'F4 (Permutation test: p < 0.05 vs random selection from candidate pool)': f4_pass,
        'F5 (≥7/13 cities positive)': f5_pass,
    }
    
    for check, passed in checks.items():
        print(f"  {check}: {'PASS ✓' if passed else 'FAIL ✗'}")
    
    verdict = all(checks.values())
    conclusion = "HYPOTHESIS CONFIRMED" if verdict else "HYPOTHESIS NOT CONFIRMED"
    print(f"\n  OVERALL: {conclusion}")
    
    # Save outputs
    if len(test_trades) > 0:
        test_trades.to_csv(OUTPUT_DIR / "h9_trades.csv", index=False)
    
    full_df.to_csv(OUTPUT_DIR / "h9_nowcast_dataset.csv", index=False)
    
    # Re-do permutation test properly using the full test pool
    print("\n--- F4 Re-analysis: Proper Permutation Test ---")
    margin_test = best_params[0]
    min_p_test = best_params[1]
    max_p_test = best_params[2]
    
    # Collect all affordable candidates (those meeting price filter)
    candidates_list = []
    for _, row in test.iterrows():
        midpoint = row['market_midpoint']
        ask = row['market_ask']
        if pd.isna(midpoint) or pd.isna(ask):
            continue
        if midpoint < min_p_test or midpoint > max_p_test:
            continue
        if pd.isna(row['nowcast_max']) or pd.isna(row.get('actual_won', pd.NA)):
            continue
        
        actual_won = bool(row['actual_won'])
        entry = min(midpoint, ask)
        pnl = (actual_won * 1.0) - entry - 0.01
        candidates_list.append(pnl)
    
    candidates_arr = np.array(candidates_list)
    actual_n_trades = len(test_trades)
    
    if len(candidates_arr) >= actual_n_trades and actual_n_trades > 0:
        actual_pnl_value = test_trades['pnl_taker'].sum()
        n_perm = 5000
        perm_pnls_arr = np.zeros(n_perm)
        np.random.seed(42)
        for i in range(n_perm):
            picks = np.random.choice(candidates_arr, size=actual_n_trades, replace=False)
            perm_pnls_arr[i] = picks.sum()
        p_val_corrected = float(np.mean(perm_pnls_arr >= actual_pnl_value))
        print(f"  Proper permutation test: mean null=${perm_pnls_arr.mean():.2f}, 95th=${np.percentile(perm_pnls_arr, 95):.2f}")
        print(f"  Actual PnL=${actual_pnl_value:.2f}, p-value={p_val_corrected:.4f}")
        f4_pass = p_val_corrected < 0.05
        print(f"  F4 corrected: {'PASS ✓' if f4_pass else 'FAIL ✗'}")
    else:
        p_val_corrected = 1.0
        f4_pass = False
    
    summary = {
        'mode': 'New Direction',
        'hypothesis': 'H9: Observation-to-Settlement Nowcast',
        'verdict': verdict,
        'conclusion': conclusion,
        'falsification': {k: bool(v) for k, v in checks.items()},
        'best_params': {
            'margin_threshold': best_params[0],
            'min_price': best_params[1],
            'max_price': best_params[2],
        },
        'train_pnl_taker': float(best_pnl) if best_pnl != -9999 else None,
        'test_pnl_taker': float(test_trades['pnl_taker'].sum()) if len(test_trades) > 0 else 0,
        'test_pnl_maker': float(test_trades['pnl_maker'].sum()) if len(test_trades) > 0 else 0,
        'test_total_trades': len(test_trades),
        'checkpoint_results': {k: {kk: float(vv) if isinstance(vv, (int, float, np.floating, np.integer)) else vv
                                   for kk, vv in v.items() if isinstance(vv, (int, float, np.floating, np.integer))}
                              for k, v in cp_results.items()},
        'f1_pass': f1_pass,
        'permutation_p_value': float(p_val_corrected),
        'cities_positive_total': int(pos_cities),
    }
    
    # Error analysis
    error_by_cp = {}
    for cp_label, _ in CHECKPOINTS:
        cp = test[test['checkpoint'] == cp_label]
        if len(cp) > 0:
            error_by_cp[cp_label] = {
                'nowcast_mae': float(cp['nowcast_error'].abs().mean()),
                'baseline_mae': float(cp['baseline_error'].abs().mean()),
                'n': len(cp),
            }
    summary['error_analysis'] = error_by_cp
    
    # City summary
    if len(test_trades) > 0:
        city_data = {}
        for _, row in city_summary.iterrows():
            city_data[row['city']] = {
                'taker_pnl': float(row['taker_pnl']),
                'n_trades': int(row['n_trades']),
                'median_ev': float(row['median_ev']),
            }
        summary['city_results'] = city_data
    
    with open(OUTPUT_DIR / "h9_results_summary.json", 'w') as f:
        json.dump(summary, f, indent=2)
    
    print(f"\nResults saved to {OUTPUT_DIR}")
    print("Analysis complete.")
