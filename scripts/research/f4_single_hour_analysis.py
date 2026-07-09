"""
F4: Single-best-hour approach. For each city, find which single hour per
model has the LOWEST MAE when used as the sole Ridge predictor.
Compare with daily-max baseline (2 features: gfs_max, icon_max).
"""
import pandas as pd
import numpy as np
from pathlib import Path
from sklearn.linear_model import Ridge
from sklearn.preprocessing import StandardScaler
from sklearn.metrics import mean_absolute_error

CITIES = ['KATL', 'KBOS', 'KDCA', 'KDEN', 'KHOU', 'KLAX', 'KMIA', 'KNYC', 'KPHL', 'KPHX', 'KSEA', 'KSFO']
HOURO_DIR = Path('data/external/ensemble_hourly')
ACIS_DIR = Path('data/external')
ROLLING_WINDOW = 120
TEST_WINDOW = 30
GAP = 60

results = []

for city in CITIES:
    path = HOURO_DIR / f'ensemble_{city}_hourly.csv'
    if not path.exists():
        print(f'{city}: No hourly data')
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
        print(f'{city}: insufficient data ({n})')
        continue
    
    gfs_hours = [c for c in final.columns if c.startswith('gfs_h')]
    icon_hours = [c for c in final.columns if c.startswith('icon_h')]
    
    def rolling_eval(feature_cols):
        """Run rolling Ridge with given feature columns, return (predictions, actuals) arrays."""
        preds = []
        actuals = []
        ts = ROLLING_WINDOW + GAP
        while ts + TEST_WINDOW <= n:
            train = final.iloc[ts - ROLLING_WINDOW - GAP : ts - GAP]
            test = final.iloc[ts : ts + TEST_WINDOW]
            X_tr = train[feature_cols].values
            y_tr = train['actual_max'].values
            X_te = test[feature_cols].values
            y_te = test['actual_max'].values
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
    
    # Test each single hour
    single_maes = {}
    for col in gfs_hours + icon_hours:
        preds, actuals = rolling_eval([col])
        single_maes[col] = mean_absolute_error(actuals, preds)
    
    best_col = min(single_maes, key=single_maes.get)
    best_mae = single_maes[best_col]
    
    model_type = 'GFS' if 'gfs' in best_col else 'ICON'
    hour = best_col.split('_h')[-1]
    
    print(f'{city}: best_single={best_col} ({model_type} h{hour}) mae={best_mae:.4f}F  baseline_mae={baseline_mae:.4f}F  delta={baseline_mae - best_mae:+.4f}F')
    
    results.append({
        'city': city,
        'best_single_hour_col': best_col,
        'best_single_model': model_type,
        'best_single_hour': int(hour),
        'best_single_mae': round(best_mae, 4),
        'baseline_mae': round(baseline_mae, 4),
        'delta_mae': round(baseline_mae - best_mae, 4),
        'single_hour_beats_baseline': best_mae < baseline_mae,
    })

print(f'\nSummary:')
improves = sum(1 for r in results if r['single_hour_beats_baseline'])
if results:
    mean_delta = np.mean([r['delta_mae'] for r in results])
    print(f'Single best hour beats daily-max baseline: {improves}/{len(results)} cities')
    print(f'Mean ΔMAE: {mean_delta:+.4f}°F')
    
    print(f'\nPer-city table:')
    print(f'  {"City":>6s} {"Best":>12s} {"Hour":>4s} {"SingleM":>8s} {"BaseM":>8s} {"ΔMAE":>8s} {"Beats?":>6s}')
    print(f'  {"-"*52}')
    for r in sorted(results, key=lambda x: x['best_single_hour']):
        flag = 'YES' if r['single_hour_beats_baseline'] else ''
        print(f'  {r["city"]:>6s} {r["best_single_model"]:>4s}h{r["best_single_hour"]:>2d}    {r["best_single_mae"]:>7.4f}F {r["baseline_mae"]:>7.4f}F {r["delta_mae"]:+7.4f}F {flag:>6s}')

pd.DataFrame(results).to_csv('reports/research/multi_hour_ensemble_prediction/single_hour_best_results.csv', index=False)
print('\nSaved.')
