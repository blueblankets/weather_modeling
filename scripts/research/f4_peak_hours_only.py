"""
Ultra-fast test: GFS h14 vs daily-max baseline for all cities.
Also tests: GFS h12, h13, h14, h15, h16 (peak hours).
"""
import pandas as pd
import numpy as np
from pathlib import Path
from sklearn.linear_model import Ridge
from sklearn.preprocessing import StandardScaler
from sklearn.metrics import mean_absolute_error

CITIES = ['KATL', 'KBOS', 'KDCA', 'KDEN', 'KHOU', 'KLAX', 'KMIA', 'KNYC', 'KORD', 'KPHL', 'KPHX', 'KSEA', 'KSFO']
HOURO_DIR = Path('data/external/ensemble_hourly')
ACIS_DIR = Path('data/external')
OUT_DIR = Path('reports/research/multi_hour_ensemble_prediction')

ROLLING_WINDOW = 120
TEST_WINDOW = 30
GAP = 60

# Test peak hours: GFS h10 to h18 (typical max temp range) + ICON same
TEST_COLS = [f'gfs_h{h}' for h in range(10, 19)] + [f'icon_h{h}' for h in range(10, 19)]

results = []

for city in CITIES:
    path = HOURO_DIR / f'ensemble_{city}_hourly.csv'
    if not path.exists():
        print(f'{city}: SKIP')
        continue
    
    df = pd.read_csv(path)
    df['date'] = pd.to_datetime(df['date'])
    rename = {'temp_gfs_seamless_f': 'temp_gfs', 'temp_icon_global_f': 'temp_icon'}
    df = df.rename(columns=rename)
    df = df[['date', 'hour', 'temp_gfs', 'temp_icon']]
    
    daily_max = df.groupby('date').agg(gfs_max=('temp_gfs', 'max'), icon_max=('temp_icon', 'max')).reset_index()
    gfs_wide = df.pivot_table(index='date', columns='hour', values='temp_gfs', aggfunc='first').add_prefix('gfs_h')
    icon_wide = df.pivot_table(index='date', columns='hour', values='temp_icon', aggfunc='first').add_prefix('icon_h')
    merged = daily_max.merge(gfs_wide, on='date').merge(icon_wide, on='date')
    
    acis = pd.read_csv(ACIS_DIR / f'acis_{city}_daily.csv')
    acis['date'] = pd.to_datetime(acis['date'])
    acis = acis[['date', 'maxt']].rename(columns={'maxt': 'actual_max'})
    final = merged.merge(acis, on='date', how='inner').dropna().reset_index(drop=True)
    
    n = len(final)
    if n < ROLLING_WINDOW + GAP + TEST_WINDOW:
        print(f'{city}: insufficient ({n})')
        continue
    
    # Single rolling eval helper
    def eval_features(cols):
        preds, actuals = [], []
        ts = ROLLING_WINDOW + GAP
        while ts + TEST_WINDOW <= n:
            train = final.iloc[ts - ROLLING_WINDOW - GAP : ts - GAP]
            test = final.iloc[ts : ts + TEST_WINDOW]
            X_tr, y_tr = train[cols].values, train['actual_max'].values
            X_te, y_te = test[cols].values, test['actual_max'].values
            scaler = StandardScaler()
            m = Ridge(alpha=1.0)
            m.fit(scaler.fit_transform(X_tr), y_tr)
            preds.extend(m.predict(scaler.transform(X_te)).tolist())
            actuals.extend(y_te.tolist())
            ts += 1
        return np.array(preds), np.array(actuals)
    
    # Baseline
    pb, ab = eval_features(['gfs_max', 'icon_max'])
    baseline_mae = mean_absolute_error(ab, pb)
    
    # Test each peak hour
    results_city = {'city': city, 'baseline_mae': round(baseline_mae, 4)}
    for col in TEST_COLS:
        if col not in final.columns:
            continue
        p, a = eval_features([col])
        m = mean_absolute_error(a, p)
        short = col.replace('gfs_h', 'gh').replace('icon_h', 'ih')
        results_city[short] = round(m, 4)
    
    # Find best among tested
    mae_vals = {k: v for k, v in results_city.items() if k.startswith('gh') or k.startswith('ih')}
    best_col = min(mae_vals, key=mae_vals.get) if mae_vals else ''
    best_mae = mae_vals.get(best_col, baseline_mae)
    delta = baseline_mae - best_mae
    results_city['best_col'] = best_col
    results_city['best_mae'] = round(best_mae, 4)
    results_city['delta_mae'] = round(delta, 4)
    results_city['beats_baseline'] = best_mae < baseline_mae
    
    results.append(results_city)
    
    print(f'{city}: base={baseline_mae:.4f}F  best_peak_hour={best_col}={best_mae:.4f}F  Δ={delta:+.4f}F')

print(f'\n{"="*70}')
beats = sum(1 for r in results if r['beats_baseline'])
if results:
    mean_d = np.mean([r['delta_mae'] for r in results])
    print(f'Best peak-hour beats daily-max baseline: {beats}/{len(results)} cities')
    print(f'Mean ΔMAE: {mean_d:+.4f}°F')

pd.DataFrame(results).to_csv(OUT_DIR / 'peak_hour_vs_baseline.csv', index=False)
print('\nSaved.')
