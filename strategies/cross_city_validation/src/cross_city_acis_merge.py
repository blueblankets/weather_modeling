"""
cross_city_acis_merge.py
========================
Merge ACIS weather data with multi-city Kalshi data.

Key fix: don't pre-initialize target columns before merge, 
or use merge suffixes correctly.
"""

import pandas as pd, numpy as np, os

ROOT = r"E:\Projects\kalshi_weather_agent_loops"
DATA = ROOT + r"\data\processed"
EXT = ROOT + r"\data\external"
OUT = ROOT + r"\strategies\cross_city_validation"

station_map = {
    'KLAX':'KLAX','KNYC':'KNYC','KMDW':'KORD',
    'KMIA':'KMIA','KDEN':'KDEN','KPHL':'KPHL',
    'KAUS':None,'KHOU':'KHOU','KDFW':None,
    'KATL':'KATL','KSEA':'KSEA','KPHX':'KPHX',
    'KBOS':'KBOS','KDCA':'KDCA','KSFO':'KSFO',
    'KOKC':None,'KMSY':None,'KLAS':None,
    'KMSP':None,'KSAT':None,
}

kdf = pd.read_csv(DATA + r"\kalshi_allcities_t24h_2026_with_ground_truth.csv")
kdf['event_date'] = pd.to_datetime(kdf['event_date'])

acis_data = {}
for fname in os.listdir(EXT):
    if not fname.startswith('acis_') or not fname.endswith('.csv'):
        continue
    st = fname.replace('acis_','').replace('_daily.csv','')
    a = pd.read_csv(os.path.join(EXT, fname))
    a['date'] = pd.to_datetime(a['date'])
    a = a.rename(columns={'maxt':'acis_maxt', 'mint':'acis_mint', 'pcpn':'acis_pcpn'})
    acis_data[st] = a

# Initialize target columns
kdf['acis_maxt'] = np.nan
kdf['acis_mint'] = np.nan
kdf['acis_pcpn'] = np.nan

# Merge ACIS into kdf
# Strategy: merge, pick the suffixed column, rename it
for city, grp in kdf.groupby('city'):
    nws = grp['nws_station'].iloc[0]
    acis_st = station_map.get(nws)
    if acis_st is None or acis_st not in acis_data:
        continue
    adf = acis_data[acis_st]
    merged = grp.merge(adf, left_on='event_date', right_on='date', how='left', suffixes=('','_acis'))
    # The right-side acis_maxt gets suffixed to acis_maxt_acis (because left has same column init as NaN)
    # acis_mint and acis_pcpn exist only on right, so they don't get suffixed
    if 'acis_maxt_acis' in merged.columns:
        kdf.loc[grp.index, 'acis_maxt'] = merged['acis_maxt_acis'].values
    else:
        kdf.loc[grp.index, 'acis_maxt'] = merged['acis_maxt'].values
    kdf.loc[grp.index, 'acis_mint'] = merged['acis_mint'].values
    kdf.loc[grp.index, 'acis_pcpn'] = merged['acis_pcpn'].values

has = kdf.dropna(subset=['acis_maxt'])
print(f"ACIS merged: {has['city'].nunique()} cities, {len(has)} rows")
missing = set(kdf['city'].unique()) - set(has['city'].unique())
print(f"Missing (no ACIS): {missing}")

# NWS vs Kalshi actual comparison
ev = kdf.groupby(['city','event_date'], as_index=False).first()
ev = ev.dropna(subset=['acis_maxt'])
ev['nws_diff'] = ev['acis_maxt'] - ev['actual_temp']
print(f"\nNWS (ACIS) vs Kalshi actual_temp:")
print(f"  Mean diff: {ev['nws_diff'].mean():+.2f}F  Std: {ev['nws_diff'].std():.2f}F")
print(f"  ACIS > Kalshi: {(ev['nws_diff']>0).mean()*100:.1f}%")
print(f"  ACIS = Kalshi: {(ev['nws_diff']==0).mean()*100:.1f}%")
print(f"  ACIS < Kalshi: {(ev['nws_diff']<0).mean()*100:.1f}%")
print(f"  N events: {len(ev)}")

# Per city
print("\nPer city:")
for city, g in ev.groupby('city'):
    d = g['nws_diff']
    print(f"  {city:20s}: mean={d.mean():+.2f}F  std={d.std():.2f}F  N={len(d)}  ACIS>={(d>0).mean()*100:.0f}%  ACIS<={(d<0).mean()*100:.0f}%")

# --- Now run the NWS>METAR conditional on tail selling ---
print("\n" + "=" * 70)
print("NWS>METAR CONDITIONAL ON LOW-VOLUME TAIL SELLING")
print("=" * 70)

# Rank brackets
def rank_brackets(g):
    g = g.sort_values('t24h_midpoint', ascending=False)
    g['rank'] = range(1, len(g) + 1)
    return g

kdf = kdf.dropna(subset=['acis_maxt'])
kdf = kdf.groupby(['city', 'event_date'], group_keys=False).apply(rank_brackets)
kdf['won'] = (kdf['result'] == 'yes').astype(int)
kdf['spread'] = kdf['t24h_yes_ask'] - kdf['t24h_yes_bid']
kdf['nws_diff'] = kdf['acis_maxt'] - kdf['actual_temp']

def maker_fee(p):
    return 0.25 * 0.07 * p * (1 - p)

def sell_tail_pnl(r):
    if r['won'] == 0:
        return r['t24h_yes_bid'] - maker_fee(r['t24h_yes_bid'])
    else:
        return -(1 - r['t24h_yes_bid']) - maker_fee(r['t24h_yes_bid'])

from scipy import stats

# Low-volume tail sell R3
vol_med = kdf['total_volume'].median()
lv = kdf[kdf['total_volume'] <= vol_med]

for label, mask in [
    ("NWS > Kalshi (diff > 0.5F)", kdf['nws_diff'] > 0.5),
    ("NWS ~ Kalshi (|diff| <= 0.5F)", kdf['nws_diff'].abs() <= 0.5),
    ("NWS < Kalshi (diff < -0.5F)", kdf['nws_diff'] < -0.5),
]:
    sub = kdf[mask & (kdf['total_volume'] <= vol_med)]
    sell_r3 = sub[sub['rank'] == 3].copy()
    if len(sell_r3) < 20:
        print(f"  {label:40s}: N={len(sell_r3):5d} — too few")
        continue
    sell_r3['pnl'] = sell_r3.apply(sell_tail_pnl, axis=1)
    total = sell_r3['pnl'].sum()
    n = len(sell_r3)
    avg = sell_r3['pnl'].mean()
    std = sell_r3['pnl'].std()
    sh = avg / std * np.sqrt(365) if std > 0 else 0
    t, p = stats.ttest_1samp(sell_r3['pnl'], 0)
    wr = (sell_r3['pnl'] > 0).mean()
    print(f"  {label:40s}: N={n:5d}  PnL=\${total*100:+7.2f}  Sharpe={sh:+5.2f}  p={p:.4f}  WR={wr:.2f}")

# By discrepancy magnitude
print("\nBy |disc| magnitude (low vol, sell R3):")
disc = kdf['nws_diff'].abs()
for label, lo, hi in [("|disc| <= 0.5F", 0, 0.5), ("0.5 < |disc| <= 1.5F", 0.5, 1.5), ("|disc| > 1.5F", 1.5, 999)]:
    sub = kdf[(disc > lo) & (disc <= hi) & (kdf['total_volume'] <= vol_med)]
    sell_r3 = sub[sub['rank'] == 3].copy()
    if len(sell_r3) < 10:
        print(f"  {label:30s}: N={len(sell_r3):5d} — too few")
        continue
    sell_r3['pnl'] = sell_r3.apply(sell_tail_pnl, axis=1)
    total = sell_r3['pnl'].sum()
    n = len(sell_r3)
    avg = sell_r3['pnl'].mean()
    std = sell_r3['pnl'].std()
    sh = avg / std * np.sqrt(365) if std > 0 else 0
    t, p = stats.ttest_1samp(sell_r3['pnl'], 0)
    wr = (sell_r3['pnl'] > 0).mean()
    print(f"  {label:30s}: N={n:5d}  PnL=\${total*100:+7.2f}  Sharpe={sh:+5.2f}  p={p:.4f}  WR={wr:.2f}")

print("\nDone.")
