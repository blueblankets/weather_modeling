"""
nws_cli_strategy.py
===================
Backtest a strategy that exploits the NWS CLI vs METAR discrepancy.

The core insight: Kalshi's resolution source (NWS CLI) reports a daily high
that is systematically +0.77F higher than the max of hourly METARs (which is 
what Weather Underground and thus Polymarket/IBKR/Robinhood use).

On Kalshi specifically, warm-side YES contracts are undervalued because 
market participants implicitly price using METAR-accessible data, not 
realizing NWS CLI reports a higher temperature.

Strategy: On high model-spread days (where discrepancy is largest), 
buy YES on the warmest brackets (rank 1 = modal, or the "greater" tail).
"""
import pandas as pd
import numpy as np
from pathlib import Path
from scipy import stats

ROOT = Path(__file__).parent.parent.parent.parent
STRAT = ROOT / "strategies" / "nws_cli_vs_metar_edge"
RAW = ROOT / "strategies" / "weather_model_error_lax_t24h" / "data" / "raw"
DATA = ROOT / "strategies" / "weather_model_error_lax_t24h" / "data" / "processed"

# Load Kalshi data
df1 = pd.read_csv(RAW / "kalshi_lax_t24h_prices.csv")
df2 = pd.read_csv(RAW / "kalshi_lax_t24h_prices_2026.csv")
df = pd.concat([df1, df2], ignore_index=True)

# Fix NaN strike_type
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

# Load model spread
ml = pd.read_csv(DATA / "ml_dataset.csv")
ml['event_date'] = pd.to_datetime(ml['event_date'])
valid = valid.merge(ml[['event_date', 'model_spread_24h', 'sigma_k']], on='event_date', how='left')

# Load discrepancy data
acis = pd.read_csv(DATA / "acis_lax_daily.csv")
acis['event_date'] = pd.to_datetime(acis['event_date'])

metar = pd.read_csv(DATA / "iem_klax_metar.csv")
metar['date'] = pd.to_datetime(metar['date'])
metar_daily = metar.groupby('date').agg(max_temp_metar=('temp_f', 'max')).reset_index()
metar_daily.columns = ['event_date', 'max_temp_metar']

disc = acis.merge(metar_daily, on='event_date', how='inner')
disc['nws_minus_metar'] = disc['actual_temp'] - disc['max_temp_metar']
disc['nws_higher'] = (disc['nws_minus_metar'] > 0).astype(int)

valid = valid.merge(disc[['event_date', 'nws_minus_metar', 'nws_higher', 'max_temp_metar']], on='event_date', how='left')

def rank_brackets(group):
    group = group.sort_values('t24h_midpoint', ascending=False)
    group['rank'] = range(1, len(group) + 1)
    return group

valid = valid.groupby('event_date', group_keys=False).apply(rank_brackets)
valid = valid.sort_values('event_date').reset_index(drop=True)

def maker_fee(price):
    return 0.25 * 0.07 * price * (1 - price)

print("=" * 70)
print("NWS CLI vs METAR EDGE: BACKTEST")
print("=" * 70)

print("\nThe NWS CLI reports +0.77F higher than METAR max on average.")
print("On high-spread days: +1.00F. Only 3.5% of days have NWS < METAR.")
print("This means Kalshi warm-side YES contracts are systematically undervalued.")
print()

# ============================================================
# Strategy 1: Buy YES on the "greater" tail bracket (warmest)
# The greater tail resolves YES when actual >= floor_strike
# If NWS is +0.77F higher than METAR, the actual temp is more likely
# to exceed the greater threshold than the METAR data would imply.
# ============================================================
print("--- STRATEGY 1: Buy YES on 'greater' tail bracket ---")

greater = valid[valid['strike_type'] == 'greater'].dropna(subset=['t24h_yes_ask', 'kalshi_won', 'nws_minus_metar']).copy()
greater['pnl'] = greater.apply(lambda r: (1 - r['t24h_yes_ask']) if r['kalshi_won'] == 1 else -r['t24h_yes_ask'], axis=1)
greater['fee'] = greater['t24h_yes_ask'].apply(maker_fee)
greater['net'] = greater['pnl'] - greater['fee']

for label, mask in [
    ("All greater brackets", slice(None)),
    ("NWS > METAR days", greater['nws_higher'] == 1),
    ("NWS = METAR days", greater['nws_higher'] == 0),
    ("High spread days", greater['model_spread_24h'] > greater['model_spread_24h'].quantile(0.75)),
    ("High spread + NWS>METAR", (greater['model_spread_24h'] > greater['model_spread_24h'].quantile(0.75)) & (greater['nws_higher'] == 1)),
]:
    sub = greater.iloc[mask] if isinstance(mask, slice) else greater[mask]
    if len(sub) < 5:
        print(f"  {label:40s}: N={len(sub):3d}  [insufficient data]")
        continue
    total = sub['net'].sum()
    mean_n = sub['net'].mean()
    sh = mean_n / sub['net'].std() * np.sqrt(365) if sub['net'].std() > 0 else 0
    t, p = stats.ttest_1samp(sub['net'], 0)
    print(f"  {label:40s}: N={len(sub):3d}  Net=${total*100:+8.2f}  Sharpe={sh:+.2f}  p={p:.4f}")

# ============================================================
# Strategy 2: Buy YES on the warmest "between" bracket (rank 1)
# Combined with the NWS>METAR condition.
# ============================================================
print(f"\n\n--- STRATEGY 2: Buy YES on Rank 1 (warmest between) ---")

r1 = valid[valid['rank'] == 1].dropna(subset=['t24h_yes_ask', 'kalshi_won', 'nws_minus_metar']).copy()
r1['pnl'] = r1.apply(lambda r: (1 - r['t24h_yes_ask']) if r['kalshi_won'] == 1 else -r['t24h_yes_ask'], axis=1)
r1['fee'] = r1['t24h_yes_ask'].apply(maker_fee)
r1['net'] = r1['pnl'] - r1['fee']

for label, mask in [
    ("All rank 1", slice(None)),
    ("NWS > METAR days", r1['nws_higher'] == 1),
    ("NWS = METAR days", r1['nws_higher'] == 0),
    ("High spread days", r1['model_spread_24h'] > r1['model_spread_24h'].quantile(0.75)),
    ("High spread + NWS>METAR", (r1['model_spread_24h'] > r1['model_spread_24h'].quantile(0.75)) & (r1['nws_higher'] == 1)),
]:
    sub = r1.iloc[mask] if isinstance(mask, slice) else r1[mask]
    if len(sub) < 5:
        print(f"  {label:40s}: N={len(sub):3d}  [insufficient data]")
        continue
    total = sub['net'].sum()
    mean_n = sub['net'].mean()
    sh = mean_n / sub['net'].std() * np.sqrt(365) if sub['net'].std() > 0 else 0
    t, p = stats.ttest_1samp(sub['net'], 0)
    print(f"  {label:40s}: N={len(sub):3d}  Net=${total*100:+8.2f}  Sharpe={sh:+.2f}  p={p:.4f}")

# ============================================================
# Strategy 3: Combined — Buy greater tail OR rank 1 on NWS>METAR + high spread
# ============================================================
print(f"\n\n--- STRATEGY 3: COMBINED (Greater tail + Rank 1) on NWS>METAR + High spread ---")

high_nws = valid[
    (valid['nws_higher'] == 1) & 
    (valid['model_spread_24h'] > valid['model_spread_24h'].quantile(0.75))
].copy()

buy_greater = high_nws[high_nws['strike_type'] == 'greater'].copy()
buy_r1 = high_nws[high_nws['rank'] == 1].copy()

buy_greater['pnl'] = buy_greater.apply(lambda r: (1 - r['t24h_yes_ask']) if r['kalshi_won'] == 1 else -r['t24h_yes_ask'], axis=1)
buy_greater['net'] = buy_greater['pnl'] - buy_greater['t24h_yes_ask'].apply(maker_fee)
buy_r1['pnl'] = buy_r1.apply(lambda r: (1 - r['t24h_yes_ask']) if r['kalshi_won'] == 1 else -r['t24h_yes_ask'], axis=1)
buy_r1['net'] = buy_r1['pnl'] - buy_r1['t24h_yes_ask'].apply(maker_fee)

combined_nws = pd.concat([buy_greater['net'], buy_r1['net']])
if len(combined_nws) > 0:
    total = combined_nws.sum()
    sh = combined_nws.mean() / combined_nws.std() * np.sqrt(365) if combined_nws.std() > 0 else 0
    t, p = stats.ttest_1samp(combined_nws, 0)
    print(f"  Combined: N={len(combined_nws):3d}  Net=${total*100:+8.2f}  Sharpe={sh:+.2f}  p={p:.4f}")

# ============================================================
# Strategy 4: Volatility curve trade, but only on NWS>METAR days
# (combining our two strongest signals)
# ============================================================
print(f"\n\n--- STRATEGY 4: Volatility trade on NWS>METAR days ---")

nws_higher_days = valid[valid['nws_higher'] == 1].copy()

buy = nws_higher_days[nws_higher_days['rank'] == 1].copy()
sell = nws_higher_days[nws_higher_days['rank'] >= 3].copy()

buy['net'] = buy.apply(lambda r: (1 - r['t24h_yes_ask']) if r['kalshi_won'] == 1 else -r['t24h_yes_ask'], axis=1) - buy['t24h_yes_ask'].apply(maker_fee)
sell['net'] = sell.apply(lambda r: r['t24h_yes_bid'] if r['kalshi_won'] == 0 else -(1 - r['t24h_yes_bid']), axis=1) - sell['t24h_yes_bid'].apply(maker_fee)

combined = pd.concat([buy['net'], sell['net']])
total = combined.sum()
sh = combined.mean() / combined.std() * np.sqrt(365) if combined.std() > 0 else 0
t, p = stats.ttest_1samp(combined, 0)
print(f"  Vol trade (Buy R1, Sell R3+) on NWS>METAR days:")
print(f"    N={len(combined):4d}  Net=${total*100:+8.2f}  Sharpe={sh:+.2f}  p={p:.4f}")

# Compare to NWS= METAR days
nws_equal = valid[valid['nws_higher'] == 0].copy()
buy_e = nws_equal[nws_equal['rank'] == 1].copy()
sell_e = nws_equal[nws_equal['rank'] >= 3].copy()
buy_e['net'] = buy_e.apply(lambda r: (1 - r['t24h_yes_ask']) if r['kalshi_won'] == 1 else -r['t24h_yes_ask'], axis=1) - buy_e['t24h_yes_ask'].apply(maker_fee)
sell_e['net'] = sell_e.apply(lambda r: r['t24h_yes_bid'] if r['kalshi_won'] == 0 else -(1 - r['t24h_yes_bid']), axis=1) - sell_e['t24h_yes_bid'].apply(maker_fee)
combined_e = pd.concat([buy_e['net'], sell_e['net']])
total_e = combined_e.sum()
sh_e = combined_e.mean() / combined_e.std() * np.sqrt(365) if combined_e.std() > 0 else 0
print(f"  Vol trade on NWS=METAR days:")
print(f"    N={len(combined_e):4d}  Net=${total_e*100:+8.2f}  Sharpe={sh_e:+.2f}")
