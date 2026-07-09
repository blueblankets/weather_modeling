"""
Fast: test GFS h14 (best hour from KSFO) across ALL cities as the single predictor.
Compare with daily-max baseline.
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
    
    def rolling_eval(feature_cols):
        preds, actuals = [], []
        ts = ROLLING_WINDOW + GAP
        while ts + TEST_WINDOW <= n:
            train = final.iloc[ts - ROLLING_WINDOW - GAP : ts - GAP]
            test = final.iloc[ts : ts + TEST_WINDOW]
            X_tr, y_tr = train[feature_cols].values, train['actual_max'].values
            X_te, y_te = test[feature_cols].values, test['actual_max'].values
            scaler = StandardScaler()
            m = Ridge(alpha=1.0)
            m.fit(scaler.fit_transform(X_tr), y_tr)
            preds.extend(m.predict(scaler.transform(X_te)).tolist())
            actuals.extend(y_te.tolist())
            ts += 1
        return np.array(preds), np.array(actuals)
    
    # Baseline: gfs_max + icon_max
    preds_b, actuals_b = rolling_eval(['gfs_max', 'icon_max'])
    baseline_mae = mean_absolute_error(actuals_b, preds_b)
    
    # GFS h14
    preds_g14, actuals_g14 = rolling_eval(['gfs_h14'])
    gfs_14_mae = mean_absolute_error(actuals_g14, preds_g14)
    
    # GFS h15
    preds_g15, actuals_g15 = rolling_eval(['gfs_h15'])
    gfs_15_mae = mean_absolute_error(actuals_g15, preds_g15)
    
    # Best single hour (gfs or icon)
    best_mae = float('inf')
    best_name = ''
    all_hours = [f'gfs_h{h}' for h in range(24)] + [f'icon_h{h}' for h in range(24)]
    col_in_data = [c for c in all_hours if c in final.columns]
    
    for col in col_in_data:
        p, a = rolling_eval([col])
        m = mean_absolute_error(a, p)
        if m < best_mae:
            best_mae = m
            best_name = col
    
    best_type = 'GFS' if 'gfs' in best_name else 'ICON'
    best_hour = int(best_name.split('_h')[-1])
    
    delta = baseline_mae - best_mae
    
    print(f'{city}: base={baseline_mae:.4f}F  gfs14={gfs_14_mae:.4f}F  gfs15={gfs_15_mae:.4f}F  '
          f'best={best_type}h{best_hour}:{best_mae:.4f}F (Δ={delta:+.4f})')
    
    results.append({
        'city': city,
        'baseline_mae': round(baseline_mae, 4),
        'gfs_h14_mae': round(gfs_14_mae, 4),
        'gfs_h15_mae': round(gfs_15_mae, 4),
        'best_single_model': best_type,
        'best_single_hour': best_hour,
        'best_single_mae': round(best_mae, 4),
        'delta_mae': round(delta, 4),
        'beats_baseline': best_mae < baseline_mae,
    })

print(f'\n{"="*70}')
print('SINGLE HOUR vs DAILY MAX — Per City')
print(f'{"="*70}')
print(f'  {"City":>6s} {"Base":>7s} {"GFS14":>7s} {"GFS15":>7s} {"Best":>8s} {"Hour":>4s} {"BestM":>7s} {"ΔMAE":>8s} {"Beats?":>6s}')
print(f'  {"-"*67}')
beats = sum(1 for r in results if r['beats_baseline'])
for r in sorted(results, key=lambda x: x['delta_mae'], reverse=True):
    flag = 'YES' if r['beats_baseline'] else ''
    print(f'  {r["city"]:>6s} {r["baseline_mae"]:>6.3f}F {r["gfs_h14_mae"]:>6.3f}F {r["gfs_h15_mae"]:>6.3f}F '
          f'{r["best_single_model"]:>4s}h{r["best_single_hour"]:>2d} {r["best_single_mae"]:>6.3f}F {r["delta_mae"]:+7.4f}F {flag:>6s}')

print(f'\nBest single hour beats daily-max baseline for {beats}/{len(results)} cities')
if results:
    mean_d = np.mean([r['delta_mae'] for r in results])
    print(f'Mean ΔMAE: {mean_d:+.4f}°F')
    base_mean = np.mean([r['baseline_mae'] for r in results])
    best_mean = np.mean([r['best_single_mae'] for r in results])
    print(f'Mean baseline MAE: {base_mean:.4f}F vs mean best single MAE: {best_mean:.4f}F')

pd.DataFrame(results).to_csv(OUT_DIR / 'single_hour_best_all_cities.csv', index=False)
print('\nDone.')
