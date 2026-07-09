"""
F4 analysis: single-hour approach. Fast — runs only KPHX and KSFO
(the 2 cities where 48-hour set showed improvement in v121 main test).
"""
import pandas as pd
import numpy as np
from pathlib import Path
from sklearn.linear_model import Ridge
from sklearn.preprocessing import StandardScaler
from sklearn.metrics import mean_absolute_error

CITIES = ['KPHX', 'KSFO']
HOURO_DIR = Path('data/external/ensemble_hourly')
ACIS_DIR = Path('data/external')
OUT_DIR = Path('reports/research/multi_hour_ensemble_prediction')
OUT_DIR.mkdir(parents=True, exist_ok=True)

ROLLING_WINDOW = 120
TEST_WINDOW = 30
GAP = 60

all_results = []

for city in CITIES:
    print(f'\n{"="*60}')
    print(f'{city}')
    print(f'{"="*60}')
    
    path = HOURO_DIR / f'ensemble_{city}_hourly.csv'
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
    print(f'  Total samples: {n}')
    
    gfs_hours = [c for c in final.columns if c.startswith('gfs_h')]
    icon_hours = [c for c in final.columns if c.startswith('icon_h')]
    
    def rolling_eval(feature_cols):
        preds, actuals = [], []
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
    
    # Baseline
    preds_b, actuals_b = rolling_eval(['gfs_max', 'icon_max'])
    baseline_mae = mean_absolute_error(actuals_b, preds_b)
    print(f'  Baseline (gfs_max+icon_max) MAE: {baseline_mae:.4f}°F')
    
    # Multi-hour (48 features) from main script
    preds_48, actuals_48 = rolling_eval(gfs_hours + icon_hours)
    multi_mae = mean_absolute_error(actuals_48, preds_48)
    print(f'  48-hour feature MAE: {multi_mae:.4f}°F (Δ={baseline_mae - multi_mae:+.4f})')
    
    # Single best hour
    print(f'  Testing 48 single-hour models...')
    single_results = []
    for col in gfs_hours + icon_hours:
        preds, actuals = rolling_eval([col])
        mae = mean_absolute_error(actuals, preds)
        model_type = 'GFS' if 'gfs' in col else 'ICON'
        hour = int(col.split('_h')[-1])
        single_results.append({'col': col, 'model': model_type, 'hour': hour, 'mae': mae})
    
    single_results.sort(key=lambda x: x['mae'])
    best = single_results[0]
    worst = single_results[-1]
    
    print(f'  Best single hour:  {best["model"]} h{best["hour"]}: MAE={best["mae"]:.4f}°F (Δ={baseline_mae - best["mae"]:+.4f})')
    print(f'  Worst single hour: {worst["model"]} h{worst["hour"]}: MAE={worst["mae"]:.4f}°F')
    
    # Top 5
    print(f'  Top 5 hours:')
    for sr in single_results[:5]:
        b_flag = 'BEATS BASELINE' if sr['mae'] < baseline_mae else ''
        print(f'    {sr["model"]:>4s} h{sr["hour"]:>2d}: MAE={sr["mae"]:.4f}°F {b_flag}')
    
    # Does single-best-hour beat baseline?
    best_beats_baseline = best['mae'] < baseline_mae
    print(f'  Best single hour beats baseline: {"YES" if best_beats_baseline else "NO"}')
    
    # Does single-best-hour beat 48-hour set?
    best_beats_48 = best['mae'] < multi_mae
    print(f'  Best single hour beats 48-hour set: {"YES" if best_beats_48 else "NO"}')
    
    all_results.append({
        'city': city,
        'baseline_mae': round(baseline_mae, 4),
        'multi_hour_mae': round(multi_mae, 4),
        'best_single_mae': round(best['mae'], 4),
        'best_single_model': best['model'],
        'best_single_hour': best['hour'],
        'best_beats_baseline': best_beats_baseline,
        'best_beats_48': best_beats_48,
    })
    
    # Save per-city detail
    pd.DataFrame(single_results).to_csv(OUT_DIR / f'{city}_single_hour_detail.csv', index=False)

print(f'\n{"="*60}')
print('F4 SUMMARY')
print(f'{"="*60}')
for r in all_results:
    print(f'{r["city"]}: best_single={r["best_single_model"]}h{r["best_single_hour"]} MAE={r["best_single_mae"]}F  '
          f'baseline={r["baseline_mae"]}F  48hr={r["multi_hour_mae"]}F  '
          f'single_beats_baseline={r["best_beats_baseline"]}  single_beats_48={r["best_beats_48"]}')

pd.DataFrame(all_results).to_csv(OUT_DIR / 'f4_summary.csv', index=False)
print('\nDone.')
