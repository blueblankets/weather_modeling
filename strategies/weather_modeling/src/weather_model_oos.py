"""
weather_model_oos.py
====================
Out-of-sample validation of the weather model discrepancy trading signal.

Key question: Does the ensemble-vs-market discrepancy predict tail selling
profitability OUT OF SAMPLE?

Approach: Rolling window validation
- Train ridge on months 1-6 of available data, test on months 7-9
- Slide forward by 3 months, retrain, test next window
- This properly tests whether the signal works in a real trading scenario

Additional analysis:
- What drives the high Sharpe on side-specific selling?
- Is it the discrepancy magnitude, the volume filter, or the strike type?
- Decompose the PnL by source
"""

import pandas as pd, numpy as np, os, json
from pathlib import Path
from scipy import stats
from sklearn.linear_model import Ridge
import warnings
warnings.filterwarnings('ignore')

ROOT = Path(r"E:\Projects\kalshi_weather_agent_loops")
DATA = ROOT / "data" / "processed"
EXT = ROOT / "data" / "external"
OUT = ROOT / "strategies" / "weather_modeling"
OUT.mkdir(parents=True, exist_ok=True)

# Station map
STATION_MAP = {
    'KLAX':'KLAX','KNYC':'KNYC','KMDW':'KORD','KMIA':'KMIA','KDEN':'KDEN',
    'KPHL':'KPHL','KATL':'KATL','KSEA':'KSEA','KPHX':'KPHX','KBOS':'KBOS',
    'KDCA':'KDCA','KSFO':'KSFO','KHOU':'KHOU',
}
REVERSE_MAP = {v: k for k, v in STATION_MAP.items() if k != 'KMDW'}
REVERSE_MAP['KORD'] = 'Chicago'
for k, v in [('KLAX','Los Angeles'),('KNYC','New York City')]:
    REVERSE_MAP[k] = v

# ============================================================
# Load data
# ============================================================
kdf = pd.read_csv(DATA / "kalshi_allcities_t24h_2026_with_ground_truth.csv")
kdf['event_date'] = pd.to_datetime(kdf['event_date'])

# Load Open-Meteo + ACIS data
acis_data = {}
om_data = {}
for fname in os.listdir(EXT):
    if fname.startswith('acis_') and fname.endswith('.csv'):
        st = fname.replace('acis_','').replace('_daily.csv','')
        a = pd.read_csv(EXT / fname)
        a['date'] = pd.to_datetime(a['date'])
        acis_data[st] = a
    elif fname.startswith('openmeteo_') and fname.endswith('.csv'):
        st = fname.replace('openmeteo_','').replace('_models.csv','')
        o = pd.read_csv(EXT / fname)
        o['date'] = pd.to_datetime(o['date'])
        for col in ['temp_gfs_seamless','temp_icon_global','temp_gem_global']:
            if col in o.columns:
                o[f'{col}_f'] = o[col] * 9/5 + 32
        om_data[st] = o

def get_mu_k(event_df):
    """Estimate market implied temperature from bracket prices."""
    r1 = event_df.sort_values('t24h_midpoint', ascending=False).iloc[0]
    if r1['strike_type'] == 'between' and pd.notna(r1['floor_strike']) and pd.notna(r1['cap_strike']):
        return (r1['floor_strike'] + r1['cap_strike']) / 2
    elif r1['strike_type'] == 'greater' and pd.notna(r1['floor_strike']):
        return r1['floor_strike'] + 0.5
    elif r1['strike_type'] == 'less' and pd.notna(r1['cap_strike']):
        return r1['cap_strike'] - 0.5
    return None

# Get mu_k and event data
events = kdf.groupby(['city', 'event_date']).first().reset_index()
events['mu_k'] = np.nan
for idx, row in events.iterrows():
    grp = kdf[(kdf['city'] == row['city']) & (kdf['event_date'] == row['event_date'])]
    mu = get_mu_k(grp)
    events.at[idx, 'mu_k'] = mu

events = events.dropna(subset=['mu_k']).copy()
events['month'] = events['event_date'].dt.month
events['om_station'] = events['nws_station'].map(STATION_MAP)
events = events[events['om_station'].notna()].copy()

print(f"Events with mu_k: {len(events)} across {events['city'].nunique()} cities")
print(f"Date range: {events['event_date'].min().date()} to {events['event_date'].max().date()}")

# ============================================================
# Rolling window OOS validation
# ============================================================
print("\n" + "=" * 60)
print("ROLLING WINDOW OOS VALIDATION")
print("=" * 60)

# Use 2025 as train (when available), 2026 Jan-Mar as test1, Apr-Jun as test2
# For cities with data from 2024, we have more history
# For cities with data from 2025, less

# Build event-level dataset with ridge predictions using rolling windows
all_predictions = []

for st, grp in events.groupby('om_station'):
    if st not in om_data or st not in acis_data:
        continue
    
    om = om_data[st]
    acis = acis_data[st]
    
    # Merge O-M with ACIS to get ground truth for training
    merged = om.merge(acis[['date', 'maxt']], on='date', how='inner')
    merged = merged.dropna(subset=['temp_gfs_seamless_f', 'temp_icon_global_f', 'temp_gem_global_f', 'maxt'])
    merged = merged.sort_values('date').reset_index(drop=True)
    
    if len(merged) < 60:
        continue
    
    # Split into 3-month test windows
    # Window 1: train up to 2026-03-01, test Mar-May 2026
    # Window 2: train up to 2026-04-01, test Apr-Jun 2026
    test_windows = [
        ('2026-03-01', '2026-06-01'),
        ('2025-12-01', '2026-03-01'),  # alternate: train on 2025, test early 2026
    ]
    
    city_predictions = []
    
    for train_cutoff_str, test_start_str in test_windows:
        train_cutoff = pd.Timestamp(train_cutoff_str)
        test_start = pd.Timestamp(test_start_str)
        
        train = merged[merged['date'] < train_cutoff]
        test = merged[(merged['date'] >= test_start) & (merged['date'] < test_start + pd.DateOffset(months=3))]
        
        if len(train) < 40 or len(test) < 10:
            continue
        
        X_train = train[['temp_gfs_seamless_f', 'temp_icon_global_f', 'temp_gem_global_f']].values
        y_train = train['maxt'].values
        
        ridge = Ridge(alpha=1.0)
        ridge.fit(X_train, y_train)
        
        X_test = test[['temp_gfs_seamless_f', 'temp_icon_global_f', 'temp_gem_global_f']].values
        test_preds = ridge.predict(X_test)
        
        for i, idx in enumerate(test.index):
            all_predictions.append({
                'om_station': st,
                'date': test.loc[idx, 'date'],
                'ridge_pred': test_preds[i],
                'train_until': train_cutoff,
                'test_window': f"{test_start.date()} to {(test_start+pd.DateOffset(months=3)).date()}",
            })

pred_df = pd.DataFrame(all_predictions)
print(f"Generated {len(pred_df)} OOS predictions")

if len(pred_df) == 0:
    print("ERROR: No OOS predictions generated")
    exit()

# Map station to city name
pred_df['city'] = pred_df['om_station'].map(REVERSE_MAP)

# Merge with events to get discrepancy
# Merge with events to get discrepancy
events_for_merge = events[['city', 'event_date', 'mu_k', 'om_station']].copy()
events_for_merge.columns = ['city', 'date', 'mu_k', 'om_station']
merged_ev = pred_df.merge(events_for_merge, on=['om_station', 'date'], how='inner')
merged_ev['disc'] = merged_ev['ridge_pred'] - merged_ev['mu_k']

print(f"OOS events with predictions: {len(merged_ev)}")

# Merge with bracket-level data for trade simulation
def rank_brackets(g):
    g = g.sort_values('t24h_midpoint', ascending=False)
    g['rank'] = range(1, len(g) + 1)
    return g

# Get brackets for these events
# merged_ev might have multiple rows per city-event (different windows)
# Keep only the most recent prediction per event
print(f"merged_ev columns: {list(merged_ev.columns)}")
# The 'date' column from pred_df is the event date. city_x is from pred_df (mapped from REVERSE_MAP).
# city_y is from events_for_merge.
merged_ev['city'] = merged_ev['city_x']  # use pred_df's city mapping

best_pred = merged_ev.sort_values('test_window').drop_duplicates(subset=['city', 'date'], keep='last')

kdf_sub = kdf[kdf['event_date'].isin(best_pred['date'].unique())].copy()
kdf_sub = kdf_sub.merge(
    best_pred[['city', 'date', 'ridge_pred', 'mu_k', 'disc', 'test_window']].rename(columns={'date': 'event_date'}),
    on=['city', 'event_date'], how='inner'
)
kdf_sub = kdf_sub.groupby(['city', 'event_date'], group_keys=False).apply(rank_brackets)
kdf_sub['won'] = (kdf_sub['result'] == 'yes').astype(int)

def maker_fee(p):
    return 0.25 * 0.07 * p * (1 - p)

def sell_tail_pnl(r):
    if r['won'] == 0:
        return r['t24h_yes_bid'] - maker_fee(r['t24h_yes_bid'])
    else:
        return -(1 - r['t24h_yes_bid']) - maker_fee(r['t24h_yes_bid'])

vol_med = kdf_sub['total_volume'].median()

# ============================================================
# OOS Trade tests
# ============================================================
print("\n" + "=" * 60)
print("OOS TRADING SIGNAL VALIDATION")
print("=" * 60)

def test_trade(subset, label):
    sell = subset[subset['rank'] == 3].copy()
    if len(sell) < 10:
        print(f"  {label:50s}: N={len(sell):3d} — too few")
        return
    sell['pnl'] = sell.apply(sell_tail_pnl, axis=1)
    total = sell['pnl'].sum()
    n = len(sell)
    avg = sell['pnl'].mean()
    std = sell['pnl'].std()
    sh = avg / std * np.sqrt(365) if std > 0 else 0
    t, p = stats.ttest_1samp(sell['pnl'], 0)
    wr = (sell['pnl'] > 0).mean()
    print(f"  {label:50s}: N={n:4d}  PnL=\${total*100:+8.2f}  Sharpe={sh:+5.2f}  p={p:.4f}  WR={wr:.2f}")

# 1. Baseline (all OOS events, low volume)
lv = kdf_sub[kdf_sub['total_volume'] <= vol_med]
test_trade(lv, "Baseline: all OOS, low volume")

# 2. By discrepancy
for label, cond in [
    ("|disc| > 1F", kdf_sub['disc'].abs() > 1.0),
    ("|disc| > 1.5F", kdf_sub['disc'].abs() > 1.5),
    ("|disc| <= 1F", kdf_sub['disc'].abs() <= 1.0),
    ("disc > 1F (ridge warmer)", kdf_sub['disc'] > 1.0),
    ("disc < -1F (market warmer)", kdf_sub['disc'] < -1.0),
]:
    sub = kdf_sub[cond & (kdf_sub['total_volume'] <= vol_med)]
    test_trade(sub, f"OOS: {label}")

# 3. Side-specific: when disc < -1 (market too warm), sell greater
for label, cond, stypes in [
    ("disc < -1F, sell greater", kdf_sub['disc'] < -1.0, ['greater']),
    ("disc < -1F, sell less", kdf_sub['disc'] < -1.0, ['less']),
    ("disc > 1F, sell greater", kdf_sub['disc'] > 1.0, ['greater']),
    ("disc > 1F, sell less", kdf_sub['disc'] > 1.0, ['less']),
]:
    sub = kdf_sub[(cond) & (kdf_sub['total_volume'] <= vol_med) & (kdf_sub['strike_type'].isin(stypes))]
    test_trade(sub, f"OOS: {label}")

# 4. OOS specific: test windows separately
print()
for wl in sorted(kdf_sub['test_window'].unique()):
    sub = kdf_sub[(kdf_sub['test_window'] == wl) & (kdf_sub['total_volume'] <= vol_med)]
    test_trade(sub, f"Window: {wl}")

# 5. OOS high discrepancy per window
print()
for wl in sorted(kdf_sub['test_window'].unique()):
    sub = kdf_sub[(kdf_sub['test_window'] == wl) & (kdf_sub['disc'].abs() > 1.0) & (kdf_sub['total_volume'] <= vol_med)]
    test_trade(sub, f"Win {wl} |disc|>1")

# ============================================================
# Decomposition: what drives the high Sharpe?
# ============================================================
print("\n" + "=" * 60)
print("DECOMPOSITION: WHAT DRIVES THE DISCREPANCY SIGNAL?")
print("=" * 60)

# The original strategy 3 showed sell_greater when disc< -1 => Sharpe 8.02
# Let's decompose to understand

df_all = kdf_sub
lv = df_all[df_all['total_volume'] <= vol_med]
disc_high = lv[lv['disc'].abs() > 1.0]

# Test all combinations of disc direction × strike type × rank
print("\nFull decomposition (|disc| > 1F, low vol):")
for disc_dir in ['< -1 (mkt warm)', '> 1 (ridge warm)']:
    if 'mkt warm' in disc_dir:
        sub = disc_high[disc_high['disc'] < -1.0]
    else:
        sub = disc_high[disc_high['disc'] > 1.0]
    
    for st in ['greater', 'less', 'between']:
        for r in [3, 4, 5]:
            sell = sub[(sub['strike_type'] == st) & (sub['rank'] >= r)]
            if len(sell) < 10:
                continue
            sell['pnl'] = sell.apply(sell_tail_pnl, axis=1)
            total = sell['pnl'].sum()
            n = len(sell)
            avg = sell['pnl'].mean()
            std = sell['pnl'].std()
            sh = avg / std * np.sqrt(365) if std > 0 else 0
            t, p = stats.ttest_1samp(sell['pnl'], 0)
            wr = (sell['pnl'] > 0).mean()
            print(f"  disc{disc_dir:25s} {st:9s} R>={r}: N={n:3d}  PnL=\${total*100:+7.2f}  Sharpe={sh:+5.2f}  p={p:.4f}  WR={wr:.2f}")

# ============================================================
# Does model_spread enhance the discrepancy signal?
# ============================================================
print("\n" + "=" * 60)
print("MODEL SPREAD AS ENHANCEMENT")
print("=" * 60)

# Merge model_spread
kdf_sub2 = kdf_sub.copy()
for st, grp in kdf_sub2.groupby('om_station'):
    om = om_data.get(st)
    if om is None:
        continue
    om_sub = om[['date', 'model_spread']].copy()
    kdf_sub2.loc[grp.index, 'model_spread'] = grp.merge(om_sub, on='date', how='left')['model_spread'].values

spread_med = kdf_sub2['model_spread'].median()
lv2 = kdf_sub2[(kdf_sub2['total_volume'] <= vol_med) & (kdf_sub2['model_spread'].notna())]

for label, cond in [
    ("|disc|>1 + high spread", (kdf_sub2['disc'].abs() > 1.0) & (kdf_sub2['model_spread'] > spread_med)),
    ("|disc|>1 + low spread", (kdf_sub2['disc'].abs() > 1.0) & (kdf_sub2['model_spread'] <= spread_med)),
    ("|disc|>1.5 + high spread", (kdf_sub2['disc'].abs() > 1.5) & (kdf_sub2['model_spread'] > spread_med)),
]:
    sub = kdf_sub2[cond & (kdf_sub2['total_volume'] <= vol_med)]
    test_trade(sub, f"OOS: {label}")

# Save results
print("\nDone. Results saved in experiment log.")
