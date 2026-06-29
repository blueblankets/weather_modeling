"""
model_spread_backtest.py
========================
Backtest for the Model Spread / Sigma Mispricing strategy.

Two testable patterns:
1. HIGH SPREAD days (model_spread_24h > threshold):
   - Market is ~1F too warm → shift probability mass cooler
   - Test: buy NO on warm-side brackets, buy YES on cool-side brackets
   
2. LOW SPREAD days (model_spread_24h < threshold):
   - Market sigma is too wide → market overpays for uncertainty
   - Test: sell tail brackets (buy NO on moderate-probability brackets)

3. COMBINED: use the rank-based signal conditional on spread regime
"""
import pandas as pd
import numpy as np
from pathlib import Path
from scipy import stats

ROOT = Path(__file__).parent.parent.parent
STRAT = ROOT / "model_spread_sigma_mispricing"
SRC_RAW = ROOT / "weather_model_error_lax_t24h" / "data" / "raw"
SRC_DATA = ROOT / "weather_model_error_lax_t24h" / "data" / "processed"

# Load bracket-level data
df1 = pd.read_csv(SRC_RAW / "kalshi_lax_t24h_prices.csv")
df2 = pd.read_csv(SRC_RAW / "kalshi_lax_t24h_prices_2026.csv")
df = pd.concat([df1, df2], ignore_index=True)

# Fix NaN strike_type rows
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

# Load ML dataset for features
ml = pd.read_csv(SRC_DATA / "ml_dataset.csv")
ml['event_date'] = pd.to_datetime(ml['event_date'])
valid = valid.merge(ml[['event_date', 'model_spread_24h', 'sigma_k', 'mu_k', 'delta_mu']],
                    on='event_date', how='left')

# Rank brackets within each event
def rank_brackets(group):
    group = group.sort_values('t24h_midpoint', ascending=False)
    group['rank'] = range(1, len(group) + 1)
    return group

valid = valid.groupby('event_date', group_keys=False).apply(rank_brackets)
valid = valid.sort_values('event_date').reset_index(drop=True)

print("=" * 70)
print("MODEL SPREAD / SIGMA MISPRICING: BACKTEST")
print("=" * 70)

# ============================================================
# First: confirm findings exist in the merged dataset
# ============================================================
print("\n--- CONFIRM FINDINGS IN MERGED DATA ---\n")

event_level = valid[valid['rank'] == 1].dropna(subset=['model_spread_24h', 'sigma_k', 'delta_mu']).copy()
event_level['spread_q'] = pd.qcut(event_level['model_spread_24h'], 4, 
                                    labels=['Q1(low)','Q2','Q3','Q4(high)'])

print(f"{'Quartile':>10} {'N':>5} {'market_sigma':>14} {'realized_sigma':>16} {'ratio':>6} {'mean_delta_mu':>14}")
for q, grp in event_level.groupby('spread_q', observed=True):
    market_sig = grp['sigma_k'].mean()
    realized_sig = grp['delta_mu'].std()
    mean_dmu = grp['delta_mu'].mean()
    ratio = realized_sig / market_sig if market_sig > 0 else 0
    print(f"  {q:>10}: {len(grp):5d}  market_sigma={market_sig:.2f}F  realized_sigma={realized_sig:.2f}F  {ratio:.2f}  mean_dmu={mean_dmu:+.2f}F")

# Test: is Q4 delta_mu significantly different from 0?
q4 = event_level[event_level['spread_q'] == 'Q4(high)']['delta_mu']
q1 = event_level[event_level['spread_q'] == 'Q1(low)']['delta_mu']
t_q4, p_q4 = stats.ttest_1samp(q4, 0)
t_diff, p_diff = stats.ttest_ind(q1, q4, alternative='two-sided')
print(f"\n  Q4 delta_mu vs 0: mean={q4.mean():+.3f}F, t={t_q4:.3f}, p={p_q4:.4f}")
print(f"  Q1 vs Q4 difference: t={t_diff:.3f}, p={p_diff:.4f}")

# ============================================================
# Backtest helpers
# ============================================================
def compute_pnl(bracket_data, action='buy_yes', price_col='t24h_yes_ask'):
    """Compute PnL for a set of bracket trades."""
    if action == 'buy_yes':
        bracket_data['pnl'] = bracket_data.apply(
            lambda r: (1 - r[price_col]) if r['kalshi_won'] == 1 else -r[price_col],
            axis=1
        )
    elif action == 'buy_no':
        bracket_data['pnl'] = bracket_data.apply(
            lambda r: r['t24h_yes_bid'] if r['kalshi_won'] == 0 else -(1 - r['t24h_yes_bid']),
            axis=1
        )
    bracket_data['fee'] = 0.01  # flat fee per trade
    bracket_data['pnl_net'] = bracket_data['pnl'] - bracket_data['fee']
    return bracket_data


def report(sub, label):
    if len(sub) == 0:
        print(f"  {label:55s}: No trades")
        return
    
    total_gross = sub['pnl'].sum()
    total_fees = len(sub) * 0.01
    total_net = sub['pnl_net'].sum()
    mean_net = sub['pnl_net'].mean()
    std_net = sub['pnl_net'].std()
    sharpe = mean_net / std_net * np.sqrt(365) if std_net > 0 else 0
    win_rate = (sub['pnl_net'] > 0).mean()
    n = len(sub)
    
    t_stat, p_val = stats.ttest_1samp(sub['pnl_net'], 0)
    sig = " *" if p_val < 0.05 else ""
    
    print(f"  {label:55s}: N={n:4d}  "
          f"Gross=${total_gross*100:+7.2f}  Net=${total_net*100:+7.2f}  "
          f"Sharpe={sharpe:+.2f}{sig}  WR={win_rate:.1%}  "
          f"p={p_val:.4f}")
    return sub


print("\n\n--- STRATEGY 1: DIRECTIONAL CORRECTION ON HIGH SPREAD ---\n")
print("(When model_spread_24h is high, the market is ~1F too warm.")
print(" Buy NO on the warmest brackets, Buy YES on the coolest brackets)\n")

# On high-spread days: market is too warm by ~1F
# Strategy: within each high-spread event, buy NO on the warm-side brackets
# and buy YES on the cool-side brackets

high_spread = valid[valid['model_spread_24h'] > valid['model_spread_24h'].quantile(0.75)].copy()

# Buy NO on Rank 1 (warmest/most likely bracket) on high-spread days
r1_high = high_spread[high_spread['rank'] == 1].copy()
r1_high = compute_pnl(r1_high, 'buy_no', 't24h_yes_bid')

# But also: buy YES on cool-side brackets (ranks 3-4 on high spread days)
r3_high = high_spread[high_spread['rank'] == 3].copy()
r4_high = high_spread[high_spread['rank'] == 4].copy()
r3_high = compute_pnl(r3_high, 'buy_yes', 't24h_yes_ask')
r4_high = compute_pnl(r4_high, 'buy_yes', 't24h_yes_ask')

report(r1_high, "High spread: Buy NO Rank 1 (market too warm)")
report(r3_high, "High spread: Buy YES Rank 3 (cool-side)")
report(r4_high, "High spread: Buy YES Rank 4 (cool-side)")

# Combined: buy NO on R1 + buy YES on R3 on high spread days
combined_high = pd.concat([r1_high, r3_high])
report(combined_high, "High spread spread: NO R1 + YES R3")


print("\n\n--- STRATEGY 2: SIGMA OVERPRICING ON LOW SPREAD ---\n")
print("(When model_spread_24h is low, market sigma is too wide.")
print(" The market overpays for uncertainty. Sell tail-ish brackets.)\n")

low_spread = valid[valid['model_spread_24h'] <= valid['model_spread_24h'].quantile(0.25)].copy()

# On low-spread days: market sigma is too wide by ~30%
# This means middle brackets (rank 2-3) are overpriced
# Strategy: buy NO on ranks 2-3 on low spread days
r2_low = low_spread[low_spread['rank'] == 2].copy()
r3_low = low_spread[low_spread['rank'] == 3].copy()
r2_low = compute_pnl(r2_low, 'buy_no', 't24h_yes_bid')
r3_low = compute_pnl(r3_low, 'buy_no', 't24h_yes_bid')

report(r2_low, "Low spread: Buy NO Rank 2 (sigma too wide)")
report(r3_low, "Low spread: Buy NO Rank 3 (sigma too wide)")

combined_low = pd.concat([r2_low, r3_low])
report(combined_low, "Low spread: Buy NO R2+R3 (sigma too wide)")


print("\n\n--- STRATEGY 3: BASELINE — SIMPLE RANK 1 BUY NO ---\n")
print("(All days, unconditionally: buy NO on Rank 1. For comparison.)\n")

all_r1 = valid[valid['rank'] == 1].copy()
all_r1 = compute_pnl(all_r1, 'buy_no', 't24h_yes_bid')
report(all_r1, "All days: Buy NO Rank 1 (baseline)")

# Also try: buy YES on rank 3 unconditionally
all_r3 = valid[valid['rank'] == 3].copy()
all_r3 = compute_pnl(all_r3, 'buy_yes', 't24h_yes_ask')
report(all_r3, "All days: Buy YES Rank 3 (baseline)")


print("\n\n--- STRATEGY 4: TRAIN/HOLDOUT FOR BEST COMBINATION ---\n")

# Best candidate: High spread -> buy NO on R1 (shift cooler)
# Split into 2025 train, 2026 holdout
for period_name, mask in [
    ("2025 (Train)", high_spread['event_date'] < '2026-01-01'),
    ("2026 (Holdout)", high_spread['event_date'] >= '2026-01-01'),
]:
    sub = high_spread[mask]
    r1 = sub[sub['rank'] == 1].copy()
    r1 = compute_pnl(r1, 'buy_no', 't24h_yes_bid')
    report(r1, f"High spread buy NO R1: {period_name}")

print("\n\n--- STRATEGY 5: OPTIMAL THRESHOLD ANALYSIS ---\n")

# Don't use Q1/Q4 fixed. Use rolling quantiles?
# Test: what spread threshold maximizes the Q4 directional bias signal?
spread_vals = event_level['model_spread_24h'].dropna().values
percentiles = np.percentile(spread_vals, [50, 60, 70, 75, 80, 85, 90])

print(f"{'Threshold':>12} {'N_high':>8} {'mean_dmu':>10} {'p_val':>8}")
for pct, thresh in zip([50, 60, 70, 75, 80, 85, 90], percentiles):
    high = event_level[event_level['model_spread_24h'] > thresh]
    if len(high) < 5:
        continue
    t, p = stats.ttest_1samp(high['delta_mu'], 0)
    print(f"  >{pct:2.0f}% ({thresh:.2f}F): N={len(high):4d}  mean={high['delta_mu'].mean():+.2f}F  p={p:.4f}")


print("\n\n--- SUMMARY ---\n")
print("Key trades (net of $0.01 fee):")
print(f"  High spread buy NO R1: N={len(r1_high)}  Net=${r1_high['pnl_net'].sum()*100:.2f}  Sharpe={r1_high['pnl_net'].mean()/r1_high['pnl_net'].std()*np.sqrt(365) if r1_high['pnl_net'].std()>0 else 0:.2f}")
print(f"  High spread buy YES R3: N={len(r3_high)}  Net=${r3_high['pnl_net'].sum()*100:.2f}")
print(f"  Low spread buy NO R2: N={len(r2_low)}  Net=${r2_low['pnl_net'].sum()*100:.2f}")
print(f"  Low spread buy NO R3: N={len(r3_low)}  Net=${r3_low['pnl_net'].sum()*100:.2f}")
print(f"  All days buy NO R1: N={len(all_r1)}  Net=${all_r1['pnl_net'].sum()*100:.2f}")
