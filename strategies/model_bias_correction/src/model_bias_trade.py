"""
model_bias_correction.py
========================
Test whether model bias (GFS ensemble) predicts market bias at LAX.

GFS has +1.47F warm bias at LAX on average.
Market partially corrects this to +0.18F.
But when model is most biased (Q4: +4.43F warm), market is still +1.43F warm.
This means: on very warm-biased model days, buy the cooler side.
"""
import pandas as pd, numpy as np
from pathlib import Path
from scipy import stats

ROOT = Path(__file__).parent.parent.parent.parent
RAW = ROOT / "strategies" / "weather_model_error_lax_t24h" / "data" / "raw"
DATA = ROOT / "strategies" / "weather_model_error_lax_t24h" / "data" / "processed"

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

ml = pd.read_csv(DATA / "ml_dataset.csv")
ml['event_date'] = pd.to_datetime(ml['event_date'])
valid = valid.merge(ml[['event_date','model_mean_24h','mu_k','sigma_k']], on='event_date', how='left')

def rank_brackets(group):
    group = group.sort_values('t24h_midpoint', ascending=False)
    group['rank'] = range(1, len(group) + 1)
    return group

valid = valid.groupby('event_date', group_keys=False).apply(rank_brackets)
valid['model_bias'] = valid['model_mean_24h'] - valid['mu_k']

def maker_fee(price):
    return 0.25 * 0.07 * price * (1 - price)

print("MODEL BIAS CORRECTION TRADE")
print("=" * 60)

# When model is much warmer than market
warm_mask = valid['model_bias'] > valid['model_bias'].quantile(0.75)
warm = valid[warm_mask]
r1 = warm[warm['rank'] == 1].copy()
r1['net'] = r1.apply(lambda r: r['t24h_yes_bid'] if r['kalshi_won'] == 0 else -(1 - r['t24h_yes_bid']), axis=1) - r1['t24h_yes_bid'].apply(maker_fee)
sh_w = r1['net'].mean() / r1['net'].std() * np.sqrt(365) if r1['net'].std() > 0 else 0
t_w, p_w = stats.ttest_1samp(r1['net'], 0)
print(f"Model warm, Buy NO R1:  N={len(r1):3d}  Net=${r1['net'].sum()*100:+8.2f}  Sharpe={sh_w:+.2f}  p={p_w:.4f}")

# When model is much colder than market
cold_mask = valid['model_bias'] < valid['model_bias'].quantile(0.25)
cold = valid[cold_mask]
r1c = cold[cold['rank'] == 1].copy()
r1c['net'] = r1c.apply(lambda r: (1 - r['t24h_yes_ask']) if r['kalshi_won'] == 1 else -r['t24h_yes_ask'], axis=1) - r1c['t24h_yes_ask'].apply(maker_fee)
sh_c = r1c['net'].mean() / r1c['net'].std() * np.sqrt(365) if r1c['net'].std() > 0 else 0
t_c, p_c = stats.ttest_1samp(r1c['net'], 0)
print(f"Model cold, Buy YES R1: N={len(r1c):3d}  Net=${r1c['net'].sum()*100:+8.2f}  Sharpe={sh_c:+.2f}  p={p_c:.4f}")

combined = pd.concat([r1['net'], r1c['net']])
total = combined.sum()
sh = combined.mean() / combined.std() * np.sqrt(365) if combined.std() > 0 else 0
t, p = stats.ttest_1samp(combined, 0)
print(f"Combined:                N={len(combined):3d}  Net=${total*100:+8.2f}  Sharpe={sh:+.2f}  p={p:.4f}")
