"""
Pre-Event Price Drift Detection — KLAX Initial Analysis

Tests whether the bracket with maximum positive drift in the first N hours
is the bracket that will eventually settle YES (correct).
"""
import pandas as pd
import numpy as np
from datetime import datetime, timedelta
from scipy import stats

DATA_DIR = r"E:\Projects\kalshi_weather_agent_loops\data\processed\merged_1min"
CITY = "KXHIGHLAX"

def load_data():
    fpath = f"{DATA_DIR}/{CITY}_merged.csv"
    df = pd.read_csv(fpath, low_memory=False)
    print(f"Loaded {len(df):,} rows")
    return df

def get_events_with_temp(df):
    events = df[df['actual_temp'].notna()][['event_date', 'actual_temp']].drop_duplicates()
    print(f"Events with actual_temp: {len(events)}")
    return events

def find_correct_bracket(strike_type, floor_strike, cap_strike, actual_temp):
    if strike_type == 'between':
        return floor_strike <= actual_temp < cap_strike
    elif strike_type == 'greater':
        return floor_strike <= actual_temp
    elif strike_type == 'less':
        return actual_temp < cap_strike
    return False

def analyze_drift_at_horizons(df, events):
    horizons_h = [8, 6, 4, 3, 2, 1]
    results = []
    
    for _, ev_row in events.iterrows():
        date = ev_row['event_date']
        actual = ev_row['actual_temp']
        
        ev = df[df['event_date'] == date]
        
        # Get all unique sorted timestamps
        all_times = sorted(ev['candle_ts_utc'].unique())
        if len(all_times) < 60:
            continue
        
        last_time = all_times[-1]
        
        for fmt in ['%Y-%m-%d %H:%M:%S', '%Y-%m-%d %H:%M']:
            try:
                dt_last = datetime.strptime(last_time, fmt)
                break
            except ValueError:
                continue
        else:
            continue  # skip this event if no format works
        
        # Get bracket info
        bracket_info = ev[['bracket_ticker', 'strike_type', 'floor_strike', 'cap_strike']].drop_duplicates()
        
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
            
            # Max drift bracket
            max_drift_bt = max(bracket_drifts, key=lambda k: bracket_drifts[k]['drift'])
            md = bracket_drifts[max_drift_bt]
            
            # Max abs drift bracket
            max_abs_bt = max(bracket_drifts, key=lambda k: abs(bracket_drifts[k]['drift']))
            mad = bracket_drifts[max_abs_bt]
            
            # Min drift bracket (most negative)
            min_drift_bt = min(bracket_drifts, key=lambda k: bracket_drifts[k]['drift'])
            mind = bracket_drifts[min_drift_bt]
            
            # Ensemble prediction at cutoff
            ev_cutoff = ev[ev['candle_ts_utc'] <= cutoff_str]
            if len(ev_cutoff) > 0 and ev_cutoff['ensemble_mean_f'].notna().any():
                ensemble_at_cutoff = ev_cutoff['ensemble_mean_f'].dropna().iloc[-1]
            else:
                ensemble_at_cutoff = None
            
            # Does the ensemble align with max drift?
            ensemble_matches_max = None
            if ensemble_at_cutoff is not None:
                for bt, bd in bracket_data.items():
                    if find_correct_bracket(bd['strike_type'], bd['floor'], bd['cap'], ensemble_at_cutoff):
                        ensemble_matches_max = (bt == max_drift_bt)
                        break
            
            results.append({
                'event_date': date,
                'actual_temp': actual,
                'horizon_h': h,
                'n_brackets': len(bracket_drifts),
                'max_drift_correct': md['is_correct'],
                'max_drift_val': round(md['drift'], 4),
                'max_drift_first_mid': round(md['first_mid'], 4),
                'max_drift_type': md['strike_type'],
                'max_abs_correct': mad['is_correct'],
                'max_abs_val': round(mad['drift'], 4),
                'min_drift_correct': mind['is_correct'],
                'min_drift_val': round(mind['drift'], 4),
                'ensemble_at_cutoff': round(ensemble_at_cutoff, 2) if ensemble_at_cutoff else None,
                'ensemble_matches_max': ensemble_matches_max
            })
    
    return pd.DataFrame(results)


if __name__ == "__main__":
    df = load_data()
    events = get_events_with_temp(df)
    result_df = analyze_drift_at_horizons(df, events)
    
    print(f"\nTotal drift-event-horizon observations: {len(result_df)}")
    
    print("\n=== Max-Drift Accuracy by Horizon ===")
    for h in [8, 6, 4, 3, 2, 1]:
        h_data = result_df[result_df['horizon_h'] == h]
        if len(h_data) < 5:
            continue
        acc = h_data['max_drift_correct'].mean()
        n = len(h_data)
        # Expected by chance: 1/6 (6 brackets per event)
        expected = 1/6
        from scipy.stats import binomtest
        p_binom = binomtest(int(acc * n), n=n, p=expected).pvalue
        print(f"  T-{h}h: acc={acc:.1%} ({n} events, expected {expected:.1%}, p={p_binom:.6f})")
    
    print("\n=== Max-Abs-Drift Accuracy by Horizon ===")
    for h in [8, 6, 4, 3, 2, 1]:
        h_data = result_df[result_df['horizon_h'] == h]
        if len(h_data) < 5:
            continue
        acc = h_data['max_abs_correct'].mean()
        n = len(h_data)
        from scipy.stats import binomtest
        p_binom = binomtest(int(acc * n), n=n, p=1/6).pvalue
        print(f"  T-{h}h: acc={acc:.1%} ({n} events, expected {1/6:.1%}, p={p_binom:.6f})")
    
    print("\n=== Min-Drift Accuracy by Horizon ===")
    for h in [8, 6, 4, 3, 2, 1]:
        h_data = result_df[result_df['horizon_h'] == h]
        if len(h_data) < 5:
            continue
        acc = h_data['min_drift_correct'].mean()
        n = len(h_data)
        from scipy.stats import binomtest
        p_binom = binomtest(int(acc * n), n=n, p=1/6).pvalue
        print(f"  T-{h}h: acc={acc:.1%} ({n} events)")
    
    print("\n=== Mean Max-Drift Value by Horizon & Correctness ===")
    for h in [8, 6, 4, 3, 2, 1]:
        h_data = result_df[result_df['horizon_h'] == h]
        if len(h_data) < 5:
            continue
        correct = h_data[h_data['max_drift_correct'] == True]['max_drift_val']
        incorrect = h_data[h_data['max_drift_correct'] == False]['max_drift_val']
        if len(correct) > 0 and len(incorrect) > 0:
            print(f"  T-{h}h: correct=${correct.mean():.4f}, incorrect=${incorrect.mean():.4f}, diff=${correct.mean() - incorrect.mean():.4f}")
    
    print("\n=== Ensemble Alignment ===")
    ens_match = result_df[result_df['ensemble_matches_max'].notna()]
    if len(ens_match) > 0:
        for h in [8, 6, 4, 3, 2, 1]:
            h_data = ens_match[ens_match['horizon_h'] == h]
            if len(h_data) < 5:
                continue
            match_rate = h_data['ensemble_matches_max'].mean()
            print(f"  T-{h}h: ensemble matches max-drift bracket: {match_rate:.1%} ({len(h_data)} events)")
    
    print("\n=== Max-Drift First Midpoint (T-6h) ===")
    t6 = result_df[result_df['horizon_h'] == 6]
    if len(t6) > 0:
        c = t6[t6['max_drift_correct'] == True]['max_drift_first_mid']
        ic = t6[t6['max_drift_correct'] == False]['max_drift_first_mid']
        if len(c) > 0 and len(ic) > 0:
            print(f"  Correct: mean first_mid=${c.mean():.4f}, median={c.median():.4f}")
            print(f"  Incorrect: mean first_mid=${ic.mean():.4f}, median={ic.median():.4f}")
    
    # Save results
    out_path = r"E:\Projects\kalshi_weather_agent_loops\reports\research\pre_event_price_drift\kla_drift_initial_results.csv"
    result_df.to_csv(out_path, index=False)
    print(f"\nResults saved to {out_path}")
