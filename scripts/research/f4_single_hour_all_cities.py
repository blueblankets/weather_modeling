"""
Fast per-city single-hour analysis for ALL 13 cities.
Tests whether a single hourly value (e.g., GFS at 14h) outperforms
the model-supplied daily max as a Ridge predictor of ACIS max temp.

Focus: find which single hour per city beats the daily-max baseline.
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

all_results = []

for city in CITIES:
    path = HOURO_DIR / f'ensemble_{city}_hourly.csv'
    if not path.exists():
        print(f'{city}: SKIP - no hourly data')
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
    
    # Test single gfs hours (faster)
    gfs_single = []
    for col in gfs_hours:
        preds, actuals = rolling_eval([col])
        mae = mean_absolute_error(actuals, preds)
        hour = int(col.split('_h')[-1])
        gfs_single.append({'model': 'GFS', 'hour': hour, 'mae': mae})
    
    icon_single = []
    for col in icon_hours:
        preds, actuals = rolling_eval([col])
        mae = mean_absolute_error(actuals, preds)
        hour = int(col.split('_h')[-1])
        icon_single.append({'model': 'ICON', 'hour': hour, 'mae': mae})
    
    singles = gfs_single + icon_single
    singles.sort(key=lambda x: x['mae'])
    best = singles[0]
    
    # Count how many single hours beat baseline
    beats_baseline = [s for s in singles if s['mae'] < baseline_mae]
    
    print(f'{city}: baseline_mae={baseline_mae:.4f}F  best_single={best["model"]}h{best["hour"]:>2d} MAE={best["mae"]:.4f}F  '
          f'beats_baseline={len(beats_baseline)}/48  delta={baseline_mae - best["mae"]:+.4f}F')
    
    all_results.append({
        'city': city,
        'baseline_mae': round(baseline_mae, 4),
        'best_model': best['model'],
        'best_hour': best['hour'],
        'best_single_mae': round(best['mae'], 4),
        'delta_mae': round(baseline_mae - best['mae'], 4),
        'delta_pct': round((baseline_mae - best['mae']) / baseline_mae * 100, 2),
        'beats_baseline_count': len(beats_baseline),
        'best_beats_baseline': best['mae'] < baseline_mae,
    })

print(f'\n{"="*70}')
print(f'SUMMARY — Single Hour vs Daily Max Baseline')
print(f'{"="*70}')
print(f'  {"City":>6s} {"BaseMAE":>8s} {"Best":>8s} {"Hour":>4s} {"SingleM":>8s} {"ΔMAE":>8s} {"%Δ":>7s} {"BeatCt":>6s} {"Beats?":>6s}')
print(f'  {"-"*67}')
improves = sum(1 for r in all_results if r['best_beats_baseline'])
for r in sorted(all_results, key=lambda x: x['delta_mae'], reverse=True):
    flag = 'YES' if r['best_beats_baseline'] else ''
    print(f'  {r["city"]:>6s} {r["baseline_mae"]:>7.4f}F {r["best_model"]:>4s}h{r["best_hour"]:>2d}  {r["best_single_mae"]:>7.4f}F {r["delta_mae"]:+7.4f}F {r["delta_pct"]:+6.2f}% {r["beats_baseline_count"]:>5d} {flag:>6s}')

print(f'\nSingle best hour beats daily-max baseline for {improves}/{len(all_results)} cities')

if all_results:
    mean_delta = np.mean([r['delta_mae'] for r in all_results])
    print(f'Mean ΔMAE: {mean_delta:+.4f}°F')

pd.DataFrame(all_results).to_csv(OUT_DIR / 'single_hour_vs_baseline_all_cities.csv', index=False)
print('\nSaved.')
