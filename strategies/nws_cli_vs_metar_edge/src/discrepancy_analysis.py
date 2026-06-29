"""
nws_vs_wu_discrepancy.py
========================
Test whether the NWS Climate Report (what Kalshi settles against) differs 
systematically from Weather Underground (what Polymarket/IBKR/Robinhood settle 
against) for KLAX daily high temperature.

Hypothesis: The NWS CLI captures intra-hour temperature spikes that hourly 
METARs (used by WU) miss. If we can predict when these discrepancies occur, 
we can predict Kalshi settlement outcomes differently from other platforms.

This is a testable edge because:
- ACIS data = NWS source (what Kalshi uses)
- IEM hourly METAR max = what Weather Underground would report
- Difference = NWS - METAR_max = the 'CLI premium' that other platforms miss
"""
import pandas as pd
import numpy as np
from pathlib import Path
from scipy import stats

ROOT = Path(__file__).parent.parent.parent.parent
DATA = ROOT / "strategies" / "weather_model_error_lax_t24h" / "data" / "processed"
ML = ROOT / "strategies" / "weather_model_error_lax_t24h" / "data" / "processed"

# Load ACIS = NWS daily high (Kalshi settlement source)
acis = pd.read_csv(DATA / "acis_lax_daily.csv")
acis['date'] = pd.to_datetime(acis['event_date'])

# Load IEM hourly METARs
metar = pd.read_csv(DATA / "iem_klax_metar.csv")
metar['date'] = pd.to_datetime(metar['date'])

# Compute daily max from hourly METARs (= what WU would show)
metar_daily = metar.groupby('date').agg(
    max_temp_metar=('temp_f', 'max'),
    n_obs=('temp_f', 'count'),
    min_temp_metar=('temp_f', 'min'),
    mean_temp_metar=('temp_f', 'mean'),
    std_temp_metar=('temp_f', 'std'),
).reset_index()

# Merge with ACIS
df = acis.merge(metar_daily, on='date', how='inner')
df['nws_minus_metar'] = df['actual_temp'] - df['max_temp_metar']

print("=" * 70)
print("NWS vs WEATHER UNDERGROUND DISCREPANCY ANALYSIS")
print("=" * 70)

# 1. How often does NWS differ from METAR max?
print("\n1. BASIC STATISTICS")
print("-" * 50)
print(f"  Total matching days: {len(df)}")
print(f"  NWS == METAR max:  {(df['nws_minus_metar'] == 0).sum()} ({(df['nws_minus_metar'] == 0).mean()*100:.1f}%)")
print(f"  NWS > METAR max:   {(df['nws_minus_metar'] > 0).sum()} ({(df['nws_minus_metar'] > 0).mean()*100:.1f}%)")
print(f"  NWS < METAR max:   {(df['nws_minus_metar'] < 0).sum()} ({(df['nws_minus_metar'] < 0).mean()*100:.1f}%)")
print(f"  Mean difference:   {df['nws_minus_metar'].mean():+.3f}F")
print(f"  Max NWS > METAR:   {df['nws_minus_metar'].max():+.1f}F")
print(f"  Max NWS < METAR:   {df['nws_minus_metar'].min():+.1f}F")
print(f"  Std of difference: {df['nws_minus_metar'].std():.3f}F")

# 2. How many of these differences are >= 2F (enough to flip a Kalshi bucket)?
print("\n\n2. DISCREPANCIES LARGE ENOUGH TO MATTER")
print("-" * 50)
for threshold in [1, 2, 3]:
    n = (df['nws_minus_metar'].abs() >= threshold).sum()
    pct = n / len(df) * 100
    print(f"  |NWS - METAR| >= {threshold}F: {n}/{len(df)} ({pct:.1f}%)")

# 3. Can we predict when NWS > METAR max?
print("\n\n3. PREDICTING NWS > METAR DISCREPANCIES")
print("-" * 50)

# Feature: does the hourly temperature show a sharp spike?
# If the std of hourly temps is high, there might be intra-hour spikes
# If the range (max-min) is high, METARs might miss the peak
df['metar_range'] = df['max_temp_metar'] - df['min_temp_metar']
df['metar_cv'] = df['std_temp_metar'] / df['mean_temp_metar']  # coefficient of variation

# Does range predict NWS > METAR?
print("  By METAR temperature range (max-min):")
df['range_q'] = pd.qcut(df['metar_range'], 4, labels=['Q1(low)','Q2','Q3','Q4(high)'], duplicates='drop')
if df['range_q'].notna().any():
    for q, grp in df.groupby('range_q', observed=True):
        nws_higher = (grp['nws_minus_metar'] > 0).mean()
        mean_diff = grp['nws_minus_metar'].mean()
        print(f"    {q:>10}: N={len(grp):3d}  NWS>METAR={nws_higher:.0%}  mean_diff={mean_diff:+.3f}F")

# 4. Does model_spread_24h predict discrepancy?
print("\n  By model spread (from ML dataset):")
ml = pd.read_csv(ML / "ml_dataset.csv")
ml['date'] = pd.to_datetime(ml['event_date'])
df2 = df.merge(ml[['date', 'model_spread_24h']], on='date', how='inner')
if len(df2) > 0:
    df2['spread_q'] = pd.qcut(df2['model_spread_24h'], 4, labels=['Q1(low)','Q2','Q3','Q4(high)'], duplicates='drop')
    for q, grp in df2.groupby('spread_q', observed=True):
        nws_higher = (grp['nws_minus_metar'] > 0).mean()
        mean_diff = grp['nws_minus_metar'].mean()
        print(f"    {q:>10}: N={len(grp):3d}  NWS>METAR={nws_higher:.0%}  mean_diff={mean_diff:+.3f}F")

# 5. Most importantly: does this create a KALSHI-SPECIFIC edge?
# If on a given day, NWS > METAR_max (Kalshi says higher temp than WU platforms),
# then Kalshi's settlement will be warmer than what the METAR-based price implies.
print("\n\n4. KALSHI-SPECIFIC EDGE FROM NWS/METAR DISCREPANCY")
print("-" * 50)

# Merge with Kalshi prices and bracket data
raw = ROOT / "strategies" / "weather_model_error_lax_t24h" / "data" / "raw"
df1 = pd.read_csv(raw / "kalshi_lax_t24h_prices.csv")
df2 = pd.read_csv(raw / "kalshi_lax_t24h_prices_2026.csv")
kalshi = pd.concat([df1, df2], ignore_index=True)
kalshi['event_date'] = pd.to_datetime(kalshi['event_date'])
kalshi['kalshi_won'] = (kalshi['result'] == 'yes').astype(float)

# Merge discrepancy data
kalshi = kalshi.merge(df[['date', 'nws_minus_metar', 'max_temp_metar']], 
                       left_on='event_date', right_on='date', how='left')
kalshi['nws_higher'] = (kalshi['nws_minus_metar'] > 0).astype(int)

# Check: on days where NWS > METAR_max, does Kalshi settle YES more often
# for warmer brackets? i.e., Kalshi's actual temp is higher than METAR implies,
# so Kalshi YES contracts for warm brackets should win more often.
kalshi['t24h_midpoint'] = pd.to_numeric(kalshi['t24h_midpoint'], errors='coerce')
kalshi_good = kalshi.dropna(subset=['t24h_midpoint', 'kalshi_won', 'nws_minus_metar']).copy()

# For brackets where temperature is the question:
# We need to check: for each bracket, is the NWS temp more likely
# to push the result YES compared to what the METAR temp would have given?
# This is complex bracket-by-bracket, so let's do it at the EVENT level.

# Event level: compare NWS temp vs METAR max
event_level = kalshi_good.groupby('event_date').first().reset_index()
n_nws_higher = (event_level['nws_minus_metar'] > 0).sum()
n_nws_equal = (event_level['nws_minus_metar'] == 0).sum()
n_nws_lower = (event_level['nws_minus_metar'] < 0).sum()
print(f"  Events where NWS > METAR: {n_nws_higher} (could advantage Kalshi warm-side YES)")
print(f"  Events where NWS = METAR: {n_nws_equal}")
print(f"  Events where NWS < METAR: {n_nws_lower} (could advantage Kalshi cool-side YES)")

# The real edge: if Kalshi uses NWS data, and Polymarket/etc use METAR data,
# then same-named contracts on different platforms settle at different temps.
# We can't test this without Polymarket price data.
# But we CAN say: Kalshi contracts are priced as if the resolution temp
# is the METAR max, when it's actually the NWS CLI. The discrepancy is:
# avg 0.0F but with significant tail events (some days differ by 3F+).
print(f"\n  Mean NWS-METAR discrepancy: {event_level['nws_minus_metar'].mean():+.3f}F")
print(f"  This is small on average but has fat tails:")

# Bin the discrepancies
bins = [-999, -3, -2, -1, 0, 1, 2, 3, 999]
labels = ['<-3F', '-3F', '-2F', '-1F', '0F', '+1F', '+2F', '+3F+']
event_level['disc_bin'] = pd.cut(event_level['nws_minus_metar'], bins=bins, labels=labels)
bin_counts = event_level['disc_bin'].value_counts().sort_index()
for lbl, cnt in bin_counts.items():
    bar = '#' * cnt
    print(f"    {lbl:>5}: {cnt:3d} events {bar}")
