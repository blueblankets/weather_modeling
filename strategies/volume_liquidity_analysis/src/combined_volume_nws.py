"""
combined_volume_nws.py
======================
Combine the volume filter with the NWS>METAR condition.

Key findings so far:
1. Low-volume brackets: Net +$2,799, Sharpe 2.88, p < 0.0001
2. NWS>METAR days: Vol trade Sharpe 0.97 vs NWS=METAR days: Sharpe -0.18

Hypothesis: The two conditions are independent and additive.
Trading low-volume brackets on NWS>METAR days should be the strongest.
"""
import pandas as pd
import numpy as np
from pathlib import Path
from scipy import stats
import json

ROOT = Path(__file__).parent.parent.parent.parent
RAW = ROOT / "strategies" / "weather_model_error_lax_t24h" / "data" / "raw"
DATA = ROOT / "strategies" / "weather_model_error_lax_t24h" / "data" / "processed"
STRAT = ROOT / "strategies" / "volume_liquidity_analysis"

df1 = pd.read_csv(RAW / "kalshi_lax_t24h_prices.csv")
df2 = pd.read_csv(RAW / "kalshi_lax_t24h_prices_2026.csv")
df = pd.concat([df1, df2], ignore_index=True)

for idx, row in df.iterrows():
    if pd.isna(row['strike_type']) and pd.notna(row['bracket_ticker']):
        bt = str(row['bracket_ticker'])
        if '-B' in bt:
            num = float(bt.split('-B')[-1])
            df.at[idx, 'strike_type'] = 'between'
            df.at[idx, 'floor_strike'] = int(np.floor(num))
            df.at[idx, 'cap_strike'] = int(np.floor(num)) + 1
        elif '-T' in bt:
            num = float(bt.split('-T')[-1])
            if pd.notna(row['result']) and pd.notna(row['actual_temp']):
                if row['actual_temp'] >= num:
                    df.at[idx, 'strike_type'] = 'greater'
                    df.at[idx, 'floor_strike'] = num
                else:
                    df.at[idx, 'strike_type'] = 'less'
                    df.at[idx, 'cap_strike'] = num

valid = df.dropna(subset=['t24h_midpoint', 'result', 'actual_temp']).copy()
valid['kalshi_won'] = (valid['result'] == 'yes').astype(int)
valid['event_date'] = pd.to_datetime(valid['event_date'])
valid['t24h_yes_bid'] = pd.to_numeric(valid['t24h_yes_bid'], errors='coerce')
valid['t24h_yes_ask'] = pd.to_numeric(valid['t24h_yes_ask'], errors='coerce')
valid['total_volume'] = pd.to_numeric(valid['total_volume'], errors='coerce')

# Load NWS discrepancy data
acis = pd.read_csv(DATA / "acis_lax_daily.csv")
acis['event_date'] = pd.to_datetime(acis['event_date'])
metar = pd.read_csv(DATA / "iem_klax_metar.csv")
metar['date'] = pd.to_datetime(metar['date'])
metar_daily = metar.groupby('date').agg(max_temp_metar=('temp_f', 'max')).reset_index()
metar_daily.columns = ['event_date', 'max_temp_metar']
disc = acis.merge(metar_daily, on='event_date', how='inner')
disc['nws_minus_metar'] = disc['actual_temp'] - disc['max_temp_metar']
disc['nws_higher'] = (disc['nws_minus_metar'] > 0).astype(int)
valid = valid.merge(disc[['event_date', 'nws_higher']], on='event_date', how='left')

def maker_fee(price):
    return 0.25 * 0.07 * price * (1 - price)

def rank_brackets(group):
    group = group.sort_values('t24h_midpoint', ascending=False)
    group['rank'] = range(1, len(group) + 1)
    return group

valid = valid.groupby('event_date', group_keys=False).apply(rank_brackets)
valid = valid.sort_values('event_date').reset_index(drop=True)

low_vol = valid['total_volume'] <= valid['total_volume'].median()

print("=" * 70)
print("COMBINED: VOLUME FILTER + NWS>METAR CONDITION")
print("=" * 70)

# All combinations of conditions
conditions = [
    ("All brackets", None, None),
    ("Low volume only", low_vol, None),
    ("High volume only", ~low_vol, None),
    ("NWS>METAR only", None, valid['nws_higher'] == 1),
    ("NWS=METAR only", None, valid['nws_higher'] == 0),
    ("Low vol + NWS>METAR", low_vol, valid['nws_higher'] == 1),
    ("Low vol + NWS=METAR", low_vol, valid['nws_higher'] == 0),
    ("High vol + NWS>METAR", ~low_vol, valid['nws_higher'] == 1),
    ("High vol + NWS=METAR", ~low_vol, valid['nws_higher'] == 0),
]

results = []
for label, vmask, nmask in conditions:
    if vmask is None and nmask is None:
        sub = valid
    elif vmask is None:
        sub = valid[nmask]
    elif nmask is None:
        sub = valid[vmask]
    else:
        sub = valid[vmask & nmask]
    
    buy = sub[sub['rank'] == 1].copy()
    sell = sub[sub['rank'] >= 3].copy()
    
    buy['net'] = buy.apply(lambda r: (1 - r['t24h_yes_ask']) if r['kalshi_won'] == 1 else -r['t24h_yes_ask'], axis=1) - buy['t24h_yes_ask'].apply(maker_fee)
    sell['net'] = sell.apply(lambda r: r['t24h_yes_bid'] if r['kalshi_won'] == 0 else -(1 - r['t24h_yes_bid']), axis=1) - sell['t24h_yes_bid'].apply(maker_fee)
    
    combined = pd.concat([buy['net'], sell['net']])
    if len(combined) < 5:
        continue
    total = combined.sum()
    mean_n = combined.mean()
    sh = mean_n / combined.std() * np.sqrt(365) if combined.std() > 0 else 0
    t, p = stats.ttest_1samp(combined, 0)
    
    results.append({'label': label, 'n': len(combined), 'net': round(total*100, 2), 
                    'sharpe': round(sh, 2), 'p': round(p, 4)})
    sig = '*' if p < 0.05 else '. ' if p < 0.10 else '  '
    print(f"  {label:25s}: N={len(combined):4d}  Net=${total*100:+8.2f}  Sharpe={sh:+.2f}  p={p:.4f}{sig}")

# Save
best = max(results, key=lambda x: x['sharpe'])
print(f"\nBest: {best['label']} — Sharpe {best['sharpe']}, Net ${best['net']}, p={best['p']}")

output_path = STRAT / "backtests" / "volume_nws_combined.json"
with open(output_path, 'w') as f:
    json.dump(results, f, indent=2)
print(f"Results saved to {output_path}")
