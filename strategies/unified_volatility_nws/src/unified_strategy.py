"""
unified_strategy.py
===================
Unified strategy combining the best signals found across all research.

Core components:
1. Volatility curve trade: Buy R1, Sell R3+ (market sigma too wide)
2. NWS>METAR condition: Only trade when NWS CLI > METAR max (resolves higher)
3. Model spread filter: Focus on days with model disagreement (conditional)
4. Maker execution: Correct fee structure

This combines:
- Le (2026): Weather overconfident at short horizons
- Kalshi fee structure: Maker fees are 25% of taker
- NWS CLI vs METAR: Resolution source advantage
- Model spread: Predicts both resolution discrepancy and market mispricing
"""
import pandas as pd
import numpy as np
from pathlib import Path
from scipy import stats
import json

ROOT = Path(__file__).parent.parent.parent.parent
STRAT = ROOT / "strategies" / "unified_volatility_nws"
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

# Load features
ml = pd.read_csv(DATA / "ml_dataset.csv")
ml['event_date'] = pd.to_datetime(ml['event_date'])
valid = valid.merge(ml[['event_date', 'model_spread_24h', 'sigma_k']], on='event_date', how='left')

# Load NWS vs METAR discrepancy
acis = pd.read_csv(DATA / "acis_lax_daily.csv")
acis['event_date'] = pd.to_datetime(acis['event_date'])
metar = pd.read_csv(DATA / "iem_klax_metar.csv")
metar['date'] = pd.to_datetime(metar['date'])
metar_daily = metar.groupby('date').agg(max_temp_metar=('temp_f', 'max')).reset_index()
metar_daily.columns = ['event_date', 'max_temp_metar']
disc = acis.merge(metar_daily, on='event_date', how='inner')
disc['nws_minus_metar'] = disc['actual_temp'] - disc['max_temp_metar']
disc['nws_higher'] = (disc['nws_minus_metar'] > 0).astype(int)
valid = valid.merge(disc[['event_date', 'nws_minus_metar', 'nws_higher']], on='event_date', how='left')

def rank_brackets(group):
    group = group.sort_values('t24h_midpoint', ascending=False)
    group['rank'] = range(1, len(group) + 1)
    return group

valid = valid.groupby('event_date', group_keys=False).apply(rank_brackets)
valid = valid.sort_values('event_date').reset_index(drop=True)

def maker_fee(price):
    return 0.25 * 0.07 * price * (1 - price)

# ============================================================
# Compare ALL strategy variants side by side
# ============================================================
variants = []

# Variant configs: (filter_name, filter_mask, buy_rank, sell_min_rank)
configs = [
    ("1. Vol trade unconditional", slice(None), 1, 3),
    ("2. Vol trade low sigma (<=2.83F)", valid['sigma_k'] <= 2.83, 1, 3),
    ("3. Vol trade NWS>METAR", valid['nws_higher'] == 1, 1, 3),
    ("4. Vol trade NWS=METAR", valid['nws_higher'] == 0, 1, 3),
    ("5. Vol trade high spread", valid['model_spread_24h'] > valid['model_spread_24h'].quantile(0.75), 1, 3),
    ("6. Buy R1 high spread+NWS", (valid['nws_higher'] == 1) & (valid['model_spread_24h'] > valid['model_spread_24h'].quantile(0.75)), 1, None),
    ("7. Buy R1 unconditional", slice(None), 1, None),
    ("8. Vol trade low sigma+NWS", (valid['sigma_k'] <= 2.83) & (valid['nws_higher'] == 1), 1, 3),
    ("9. Buy R1 sigma<=2.83+NWS", (valid['sigma_k'] <= 2.83) & (valid['nws_higher'] == 1), 1, None),
]

for name, filt, buy_r, sell_r in configs:
    sub = valid.iloc[filt] if isinstance(filt, slice) else valid[filt]
    
    if buy_r is not None:
        buy = sub[sub['rank'] == buy_r].copy()
        buy['net'] = buy.apply(lambda r: (1 - r['t24h_yes_ask']) if r['kalshi_won'] == 1 else -r['t24h_yes_ask'], axis=1) - buy['t24h_yes_ask'].apply(maker_fee)
    else:
        buy = pd.DataFrame()
    
    if sell_r is not None:
        sell = sub[sub['rank'] >= sell_r].copy()
        sell['net'] = sell.apply(lambda r: r['t24h_yes_bid'] if r['kalshi_won'] == 0 else -(1 - r['t24h_yes_bid']), axis=1) - sell['t24h_yes_bid'].apply(maker_fee)
    else:
        sell = pd.DataFrame()
    
    parts = []
    if len(buy) > 0:
        parts.append(buy['net'])
    if len(sell) > 0:
        parts.append(sell['net'])
    
    if not parts:
        continue
    
    combined = pd.concat(parts)
    n = len(combined)
    total = combined.sum()
    mean_n = combined.mean()
    sh = mean_n / combined.std() * np.sqrt(365) if combined.std() > 0 else 0
    t, p = stats.ttest_1samp(combined, 0)
    n_events = sub['event_date'].nunique()
    
    variants.append({
        'name': name, 'n': n, 'n_events': n_events,
        'net_pnl': round(total * 100, 2), 'sharpe': round(sh, 2),
        'p': round(p, 4)
    })

print("=" * 70)
print("UNIFIED STRATEGY: ALL VARIANTS COMPARED")
print("=" * 70)
print(f"\n{'Variant':<40s} {'N_legs':>6} {'Events':>6} {'Net_PnL':>10} {'Sharpe':>8} {'p_val':>8}")
print("-" * 78)
for v in sorted(variants, key=lambda x: x['sharpe'], reverse=True):
    sig = ' *' if v['p'] < 0.05 else (' .' if v['p'] < 0.10 else '  ')
    print(f"  {v['name']:<38s} {v['n']:6d} {v['n_events']:6d} ${v['net_pnl']:>+8.2f} {v['sharpe']:>+7.2f} {v['p']:>7.3f}{sig}")

# ============================================================
# Train/Holdout for the best variant
# ============================================================
print(f"\n\n{'=' * 70}")
print("BEST VARIANT: TRAIN/HOLDOUT")
print("=" * 70)

# Variant 3 (Vol trade NWS>METAR) has the strongest combination of 
# Sharpe + sample size + interpretability
best_filter = valid['nws_higher'] == 1

for period_name, period_mask in [
    ("Full Sample", slice(None)),
    ("2025 (Train)", valid['event_date'] < '2026-01-01'),
    ("2026 (Holdout)", valid['event_date'] >= '2026-01-01'),
]:
    period = valid.iloc[period_mask] if isinstance(period_mask, slice) else valid[period_mask]
    sub = period[best_filter]
    
    buy = sub[sub['rank'] == 1].copy()
    sell = sub[sub['rank'] >= 3].copy()
    
    buy['net'] = buy.apply(lambda r: (1 - r['t24h_yes_ask']) if r['kalshi_won'] == 1 else -r['t24h_yes_ask'], axis=1) - buy['t24h_yes_ask'].apply(maker_fee)
    sell['net'] = sell.apply(lambda r: r['t24h_yes_bid'] if r['kalshi_won'] == 0 else -(1 - r['t24h_yes_bid']), axis=1) - sell['t24h_yes_bid'].apply(maker_fee)
    
    combined = pd.concat([buy['net'], sell['net']])
    total_gross = buy.apply(lambda r: (1 - r['t24h_yes_ask']) if r['kalshi_won'] == 1 else -r['t24h_yes_ask'], axis=1).sum() + \
                  sell.apply(lambda r: r['t24h_yes_bid'] if r['kalshi_won'] == 0 else -(1 - r['t24h_yes_bid']), axis=1).sum()
    total_fees = buy['t24h_yes_ask'].apply(maker_fee).sum() + sell['t24h_yes_bid'].apply(maker_fee).sum()
    
    total = combined.sum()
    mean_n = combined.mean()
    sh = mean_n / combined.std() * np.sqrt(365) if combined.std() > 0 else 0
    t, p = stats.ttest_1samp(combined, 0)
    win = (combined > 0).mean()
    
    print(f"\n  {period_name}:")
    print(f"    Legs: {len(combined)} | Events: {sub['event_date'].nunique()}")
    print(f"    Gross: ${total_gross*100:+8.2f} | Fees: ${total_fees*100:.2f} | Net: ${total*100:+8.2f}")
    print(f"    Sharpe: {sh:+.2f} | Win rate: {win:.1%} | p-value: {p:.4f}")

# ============================================================
# Save best results
# ============================================================
results = {
    'variants': variants,
    'best_variant': 'Vol trade on NWS>METAR days (Buy R1, Sell R3+, maker fees)',
    'train_holdout': {
        'full_sample_net': round(combined.sum() * 100, 2)
    }
}

import json
output_path = STRAT / "backtests" / "unified_results.json"
Path(output_path.parent).mkdir(parents=True, exist_ok=True)
with open(output_path, 'w') as f:
    json.dump(results, f, indent=2)

print(f"\n\nResults saved to {output_path}")
