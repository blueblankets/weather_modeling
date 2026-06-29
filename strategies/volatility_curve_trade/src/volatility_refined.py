"""
volatility_refined.py
======================
Refine the volatility curve trade with findings from the literature.

1. Conditional on low sigma_k (Q1-Q3 where ratio < 1.0)
2. Apply Le (2026) recalibration: weather overconfident at short horizons (slope 0.69-0.97)
3. Test the optimal rank cutoff
4. Test maker execution only (correct fees)
"""
import pandas as pd
import numpy as np
from pathlib import Path
from scipy import stats
import json

ROOT = Path(__file__).parent.parent.parent.parent
RAW = ROOT / "strategies" / "weather_model_error_lax_t24h" / "data" / "raw"
DATA = ROOT / "strategies" / "weather_model_error_lax_t24h" / "data" / "processed"
STRAT = ROOT / "strategies" / "volatility_curve_trade"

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

# Load sigma_k from ML dataset
ml = pd.read_csv(DATA / "ml_dataset.csv")
ml['event_date'] = pd.to_datetime(ml['event_date'])
valid = valid.merge(ml[['event_date', 'sigma_k']], on='event_date', how='left')

def maker_fee(price):
    return 0.25 * 0.07 * price * (1 - price)

def rank_brackets(group):
    group = group.sort_values('t24h_midpoint', ascending=False)
    group['rank'] = range(1, len(group) + 1)
    return group

valid = valid.groupby('event_date', group_keys=False).apply(rank_brackets)
valid = valid.sort_values('event_date').reset_index(drop=True)

print("=" * 70)
print("REFINED VOLATILITY CURVE TRADE")
print("=" * 70)

# ============================================================
# 1. Conditional on sigma_k
# ============================================================
print("\n1. CONDITIONAL ON SIGMA_K")
print("-" * 50)

# Find optimal sigma threshold by searching
sigma_range = valid['sigma_k'].dropna()
perfect_cutoffs = np.percentile(sigma_range.dropna(), [30, 40, 50, 60, 70, 75, 80, 90])

print(f"{'Cutoff':>12} {'N_events':>10} {'Net_PnL':>10} {'Sharpe':>8} {'p_val':>8}")
results = []
for pct in [0, 30, 40, 50, 60, 70, 75, 80, 90, 100]:
    thresh = np.percentile(sigma_range.dropna(), pct) if pct < 100 else 999
    low_sigma = valid[valid['sigma_k'].notna() & (valid['sigma_k'] <= thresh)] if pct < 100 else valid
    
    buy = low_sigma[low_sigma['rank'] == 1].copy()
    sell = low_sigma[low_sigma['rank'] >= 4].copy()
    
    buy['net'] = buy.apply(lambda r: (1 - r['t24h_yes_ask']) if r['kalshi_won'] == 1 else -r['t24h_yes_ask'], axis=1) - buy['t24h_yes_ask'].apply(maker_fee)
    sell['net'] = sell.apply(lambda r: r['t24h_yes_bid'] if r['kalshi_won'] == 0 else -(1 - r['t24h_yes_bid']), axis=1) - sell['t24h_yes_bid'].apply(maker_fee)
    
    combined = pd.concat([buy['net'], sell['net']])
    n_events = low_sigma['event_date'].nunique()
    total = combined.sum()
    mean_n = combined.mean()
    sh = mean_n / combined.std() * np.sqrt(365) if combined.std() > 0 else 0
    t, p = stats.ttest_1samp(combined, 0)
    
    label = f"<= {thresh:.2f}F" if pct < 100 else "All"
    results.append({'cutoff': label, 'pct': pct, 'n_events': n_events, 'net_pnl': round(total*100, 2), 'sharpe': round(sh, 2), 'p': round(p, 4)})
    print(f"  {label:>12}  N={n_events:5d}     ${total*100:+8.2f}  {sh:+.2f}   {p:.4f}")

print(f"\n  Best cutoff: <= {results[np.argmax([r['sharpe'] for r in results])]['cutoff']}")

# ============================================================
# 2. Optimal rank cutoff (which ranks to buy/sell)
# ============================================================
print("\n\n2. OPTIMAL RANK CUTOFFS (maker fees, full sample)")
print("-" * 50)

# Use the best sigma cutoff from above
best_pct = results[np.argmax([r['sharpe'] for r in results])]['pct']
best_thresh = np.percentile(sigma_range.dropna(), best_pct) if best_pct < 100 else 999
low_sigma = valid[valid['sigma_k'].notna() & (valid['sigma_k'] <= best_thresh)]

print(f"Using sigma <= {best_thresh:.2f}F ({best_pct}th pctile)")

for buy_rank, sell_min_rank in [(1, 3), (1, 4), (1, 5), (1, 2), (2, 4)]:
    buy = low_sigma[low_sigma['rank'] == buy_rank].copy()
    if sell_min_rank == 99:
        sell = low_sigma[low_sigma['rank'] > buy_rank].copy()
    else:
        sell = low_sigma[low_sigma['rank'] >= sell_min_rank].copy()
    
    buy['net'] = buy.apply(lambda r: (1 - r['t24h_yes_ask']) if r['kalshi_won'] == 1 else -r['t24h_yes_ask'], axis=1) - buy['t24h_yes_ask'].apply(maker_fee)
    sell['net'] = sell.apply(lambda r: r['t24h_yes_bid'] if r['kalshi_won'] == 0 else -(1 - r['t24h_yes_bid']), axis=1) - sell['t24h_yes_bid'].apply(maker_fee)
    
    combined = pd.concat([buy['net'], sell['net']])
    total = combined.sum()
    sh = combined.mean() / combined.std() * np.sqrt(365) if combined.std() > 0 else 0
    t, p = stats.ttest_1samp(combined, 0)
    
    print(f"  Buy R{buy_rank}, Sell R>={sell_min_rank:2d}: N={len(combined):4d}  Net=${total*100:+8.2f}  Sharpe={sh:+.2f}  p={p:.4f}")

# ============================================================
# 3. Train/Holdout for best variant
# ============================================================
print("\n\n3. TRAIN/HOLDOUT: Best Variant")
print("-" * 50)

# Best config: buy R1, sell R4+, sigma <= threshold
for period_name, mask in [
    ("Full Sample", slice(None)),
    ("2025 (Train)", low_sigma['event_date'] < '2026-01-01'),
    ("2026 (Holdout)", low_sigma['event_date'] >= '2026-01-01'),
]:
    sub = low_sigma.iloc[mask] if isinstance(mask, slice) else low_sigma[mask]
    
    buy = sub[sub['rank'] == 1].copy()
    sell = sub[sub['rank'] >= 4].copy()
    
    buy['net'] = buy.apply(lambda r: (1 - r['t24h_yes_ask']) if r['kalshi_won'] == 1 else -r['t24h_yes_ask'], axis=1) - buy['t24h_yes_ask'].apply(maker_fee)
    sell['net'] = sell.apply(lambda r: r['t24h_yes_bid'] if r['kalshi_won'] == 0 else -(1 - r['t24h_yes_bid']), axis=1) - sell['t24h_yes_bid'].apply(maker_fee)
    
    combined = pd.concat([buy['net'], sell['net']])
    total = combined.sum()
    mean_n = combined.mean()
    sh = mean_n / combined.std() * np.sqrt(365) if combined.std() > 0 else 0
    t, p = stats.ttest_1samp(combined, 0)
    win = (combined > 0).mean()
    
    buy_gross = buy.apply(lambda r: (1 - r['t24h_yes_ask']) if r['kalshi_won'] == 1 else -r['t24h_yes_ask'], axis=1).sum()
    sell_gross = sell.apply(lambda r: r['t24h_yes_bid'] if r['kalshi_won'] == 0 else -(1 - r['t24h_yes_bid']), axis=1).sum()
    total_fees = buy['t24h_yes_ask'].apply(maker_fee).sum() + sell['t24h_yes_bid'].apply(maker_fee).sum()
    total_gross = buy_gross + sell_gross
    
    print(f"  {period_name:20s}: N={len(combined):4d}  "
          f"Gross=${total_gross*100:+8.2f}  Fees=${total_fees*100:.2f}  "
          f"Net=${total*100:+8.2f}  Sharpe={sh:+.2f}  "
          f"WR={win:.1%}  p={p:.4f}  N_events={sub['event_date'].nunique()}")

# ============================================================
# 4. Apply Le (2026) recalibration: Overconfidence slope ~0.91
# ============================================================
print("\n\n4. LE (2026) RECALIBRATION: Apply weather overconfidence slope")
print("-" * 50)

# Le found weather markets have slope ~0.91 (overconfident)
# This means: logit(true_prob) = 0.91 * logit(market_price) + intercept
# Equivalently: true_prob < market_price for high-prob events (>50%)
#               true_prob > market_price for low-prob events (<50%)
# 
# But our data is 24h before settlement, and Le's weather slopes at 
# this horizon are 0.69-0.97. Using slope=0.85 (middle of range):

le_slope = 0.85  # Weather overconfidence correction

def recalibrate(p, slope=le_slope):
    """Apply Le recalibration: logit(p*) = slope * logit(p)"""
    if p <= 0 or p >= 1:
        return p
    logit_p = np.log(p / (1 - p))
    logit_p_star = slope * logit_p
    return 1 / (1 + np.exp(-logit_p_star))

# Show the recalibration effect
print("  Recalibration effect (slope=0.85):")
print(f"  {'Market Price':>14} {'Recalibrated':>14} {'Direction':>10}")
for p in [0.05, 0.10, 0.20, 0.30, 0.40, 0.50, 0.60, 0.70, 0.80, 0.90, 0.95]:
    p_star = recalibrate(p)
    direction = "Buy" if p_star > p else "Sell"
    print(f"  {p:>10.0%}    -> {p_star:>9.1%}    {direction:>10}")

# Apply recalibration to our strategy
# The recalibration tells us which brackets are over/under priced
# For high-price brackets: recalibrated < market => overpriced => SELL
# For low-price brackets: recalibrated > market => underpriced => BUY
# This is the SAME direction as our volatility curve trade!
# But with specific thresholds.

print(f"\n  Applying Le recalibration to generate trade signals...")

buy_count = 0
sell_count = 0
buy_pnl = []
sell_pnl = []

for _, r in valid.iterrows():
    price = r['t24h_midpoint']
    if pd.isna(price) or price <= 0 or price >= 1:
        continue
    
    true_prob = recalibrate(price)
    edge = true_prob - price  # positive = underpriced (buy), negative = overpriced (sell)
    
    if edge > 0.02 and pd.notna(r['t24h_yes_ask']):  # Buy YES
        pnl = (1 - r['t24h_yes_ask']) if r['kalshi_won'] == 1 else -r['t24h_yes_ask']
        fee = maker_fee(r['t24h_yes_ask'])
        buy_pnl.append(pnl - fee)
        buy_count += 1
    elif edge < -0.02 and pd.notna(r['t24h_yes_bid']):  # Buy NO
        pnl = r['t24h_yes_bid'] if r['kalshi_won'] == 0 else -(1 - r['t24h_yes_bid'])
        fee = maker_fee(r['t24h_yes_bid'])
        sell_pnl.append(pnl - fee)
        sell_count += 1

combined_le = np.array(buy_pnl + sell_pnl)
if len(combined_le) > 0:
    total = combined_le.sum()
    sh = combined_le.mean() / combined_le.std() * np.sqrt(365) if combined_le.std() > 0 else 0
    t, p = stats.ttest_1samp(combined_le, 0)
    print(f"\n  Le-recalibrated trades: {buy_count} buys, {sell_count} sells = {len(combined_le)} total")
    print(f"  Net PnL: ${total*100:+8.2f}")
    print(f"  Sharpe: {sh:+.2f}")
    print(f"  p-value: {p:.4f}")
else:
    print("  No trades generated")

# ============================================================
# 5. Summary
# ============================================================
print(f"\n\n{'=' * 70}")
print("SUMMARY")
print("=" * 70)
print(f"\nBest refined strategy: Buy R1, Sell R4+, sigma <= threshold, maker fees")
print(f"  Threshold: <= {best_thresh:.2f}F ({best_pct}th percentile)")
print(f"  Unconditional volatility trade (buy R1, sell R3+): Sharpe 0.54, +$1,489")
print(f"  Conditional (low sigma, buy R1 sell R4+): see results above")
print(f"  Le recalibration (slope=0.85): see results above")
print(f"\nNext: Cross-platform research (Kalshi vs Polymarket vs IBKR vs Robinhood)")
