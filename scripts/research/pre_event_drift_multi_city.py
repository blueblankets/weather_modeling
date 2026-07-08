"""
Pre-Event Price Drift Detection — Multi-City Analysis

Runs the drift detection on all 10 gate-passing cities.
"""
import pandas as pd
import numpy as np
from datetime import datetime, timedelta
from scipy.stats import binomtest
import os

DATA_DIR = r"E:\Projects\kalshi_weather_agent_loops\data\processed\merged_1min"
OUT_DIR = r"E:\Projects\kalshi_weather_agent_loops\reports\research\pre_event_price_drift"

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

def analyze_city(fname, city_code):
    fpath = os.path.join(DATA_DIR, fname)
    if not os.path.exists(fpath):
        print(f"  {city_code}: FILE NOT FOUND at {fpath}")
        return None
    
    size_mb = os.path.getsize(fpath) / (1024*1024)
    print(f"\n=== {city_code} ({size_mb:.0f} MB) ===")
    
    df = pd.read_csv(fpath, low_memory=False)
    print(f"  Loaded {len(df):,} rows")
    
    events = df[df['actual_temp'].notna()][['event_date', 'actual_temp']].drop_duplicates()
    n_events = len(events)
    print(f"  Events with actual_temp: {n_events}")
    
    if n_events < 10:
        print(f"  SKIP: too few events")
        return None
    
    # Pre-compute bracket info per event to avoid repeated lookups
    bracket_info_cache = {}
    for date in events['event_date'].unique():
        ev = df[df['event_date'] == date]
        bracket_info_cache[date] = ev[['bracket_ticker', 'strike_type', 'floor_strike', 'cap_strike']].drop_duplicates()
    
    horizons_h = [8, 6, 4, 3, 2, 1]
    all_results = []
    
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
        
        # For each horizon
        for h in horizons_h:
            dt_cutoff = dt_last - timedelta(hours=h)
            cutoff_str = dt_cutoff.strftime('%Y-%m-%d %H:%M')
            
            bracket_drifts = {}
            for bt, bd in bracket_data.items():
                mids = bd['mids']
                if len(mids) == 0:
                    continue
                
                early = mids[mids['candle_ts_utc'] <= cutoff_str]
                if len(early) == 0:
                    continue
                
                first_mid = early['midpoint'].iloc[0]
                last_mid = early['midpoint'].iloc[-1]
                drift = last_mid - first_mid
                bracket_drifts[bt] = {
                    'drift': drift, 'is_correct': bd['is_correct'],
                    'first_mid': first_mid, 'last_mid': last_mid,
                    'strike_type': bd['strike_type'], 'floor': bd['floor'], 'cap': bd['cap']
                }
            
            if len(bracket_drifts) < 3:
                continue
            
            max_drift_bt = max(bracket_drifts, key=lambda k: bracket_drifts[k]['drift'])
            md = bracket_drifts[max_drift_bt]
            
            all_results.append({
                'city': city_code,
                'event_date': date,
                'actual_temp': actual,
                'horizon_h': h,
                'n_brackets': len(bracket_drifts),
                'max_drift_correct': md['is_correct'],
                'max_drift_val': round(md['drift'], 4),
                'max_drift_first_mid': round(md['first_mid'], 4)
            })
    
    result_df = pd.DataFrame(all_results)
    
    # Summary stats
    print(f"  Total observations: {len(result_df)}")
    print(f"  === Max-Drift Accuracy ===")
    for h in horizons_h:
        hd = result_df[result_df['horizon_h'] == h]
        if len(hd) < 5:
            continue
        acc = hd['max_drift_correct'].mean()
        n = len(hd)
        # Expected: 1/n_brackets per event (not exactly 1/6 if n_brackets varies)
        p_val = binomtest(int(round(acc * n)), n=n, p=1/6).pvalue
        print(f"    T-{h}h: {acc:.1%} ({n} events, p={p_val:.6f})")
    
    return result_df


if __name__ == "__main__":
    all_city_results = {}
    
    for fname, city in CITIES.items():
        result = analyze_city(f"{fname}_merged.csv", city)
        if result is not None:
            all_city_results[city] = result
    
    # Cross-city summary
    print("\n\n=========================================")
    print("CROSS-CITY SUMMARY")
    print("=========================================")
    print(f"\n{'City':<6} | {'Events':<7} | {'T-8h':<10} | {'T-6h':<10} | {'T-4h':<10} | {'T-2h':<10} | {'T-1h':<10}")
    print("-" * 70)
    
    summary_rows = []
    for city, result_df in all_city_results.items():
        events_count = result_df['event_date'].nunique()
        row = {'city': city, 'events': events_count}
        for h in [8, 6, 4, 2, 1]:
            hd = result_df[result_df['horizon_h'] == h]
            if len(hd) >= 5:
                acc = hd['max_drift_correct'].mean()
                n = len(hd)
                row[f'T-{h}h'] = (acc, n)
            else:
                row[f'T-{h}h'] = None
        summary_rows.append(row)
    
    for r in summary_rows:
        parts = [f"{r['city']:<6} | {r['events']:<7}"]
        for h in [8, 6, 4, 2, 1]:
            val = r.get(f'T-{h}h')
            if val:
                acc, n = val
                parts.append(f"{acc:.1%}({n:<4})")
            else:
                parts.append(f"{'N/A':<10}")
        print(" | ".join(parts))
    
    # Save consolidated results
    combined = pd.concat(all_city_results.values(), ignore_index=True)
    out_path = os.path.join(OUT_DIR, "pre_event_drift_multi_city_results.csv")
    combined.to_csv(out_path, index=False)
    print(f"\nConsolidated results saved to {out_path}")
    print(f"Total rows: {len(combined)}")
