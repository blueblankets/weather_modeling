"""
cross_city_acis_merge.py — Clean version
Merge ACIS weather data with multi-city Kalshi data.
"""
import pandas as pd, numpy as np, os

ROOT = r"E:\Projects\kalshi_weather_agent_loops"
DATA = ROOT + r"\data\processed"
EXT = ROOT + r"\data\external"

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
    a = a.rename(columns={'maxt':'a_max','mint':'a_min','pcpn':'a_pcpn'})
    acis_data[st] = a

kdf['a_station'] = kdf['nws_station'].map(station_map)
kdf['a_max'] = np.nan
kdf['a_min'] = np.nan
kdf['a_pcpn'] = np.nan

for city, grp in kdf.groupby('city'):
    nws = grp['nws_station'].iloc[0]
    acis_st = station_map.get(nws)
    if acis_st is None or acis_st not in acis_data:
        continue
    adf = acis_data[acis_st]
    merged = grp.merge(adf, left_on='event_date', right_on='date', how='left', suffixes=('','_a'))
    nn = merged['a_max'].notna().sum()
    if nn > 0:
        kdf.loc[grp.index, 'a_max'] = merged['a_max'].values
        kdf.loc[grp.index, 'a_min'] = merged['a_min'].values
        kdf.loc[grp.index, 'a_pcpn'] = merged['a_pcpn'].values

has = kdf.dropna(subset=['a_max'])
print(f"ACIS merged: {has['city'].nunique()} cities, {len(has)} rows")
print(f"Missing: {set(kdf['city'].unique()) - set(has['city'].unique())}")

# NWS vs Kalshi actual comparison
ev = kdf.groupby(['city','event_date'], as_index=False).first()
ev = ev.dropna(subset=['a_max'])
ev['nws_diff'] = ev['a_max'] - ev['actual_temp']
print(f"\nNWS discrepancy (ACIS - Kalshi): mean={ev['nws_diff'].mean():+.2f}F, std={ev['nws_diff'].std():.2f}F")
print(f"ACIS > Kalshi: {(ev['nws_diff']>0).mean()*100:.1f}%")
print(f"ACIS = Kalshi: {(ev['nws_diff']==0).mean()*100:.1f}%")
print(f"ACIS < Kalshi: {(ev['nws_diff']<0).mean()*100:.1f}%")

# Per city breakdown
print("\nPer city:")
for city, g in ev.groupby('city'):
    d = g['nws_diff']
    print(f"  {city:20s}: mean={d.mean():+.2f}F  N={len(d)}")
