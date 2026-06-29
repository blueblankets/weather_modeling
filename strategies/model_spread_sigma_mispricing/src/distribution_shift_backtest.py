"""
model_spread_distribution_strategy.py
=====================================
Proper distribution-level strategy using model_spread_24h.

Key insight from research:
- On high-spread days (model_spread_24h > 6.18F, Q4): delta_mu = -0.86F with p=0.0003
- This means the market-implied distribution is ~0.86F too warm on high-spread days
- The correct approach: shift the distribution cooler by the predicted delta_mu,
  then compare shifted probabilities vs market prices to find edges.

Algorithm per event:
1. Compute market-implied distribution (bracket prices)
2. If model_spread_24h > threshold:
   a. Predict delta_mu = -0.86F (or use regression prediction)
   b. Shift: mu_corrected = mu_k + delta_mu_predicted
   c. Keep sigma_k unchanged
   d. Compute corrected probability for each bracket
   e. Edge = corrected_prob - market_price
   f. Trade brackets where |edge| > threshold AND fills are favorable
"""
import pandas as pd
import numpy as np
from pathlib import Path
from scipy import stats

ROOT = Path(__file__).parent.parent.parent
STRAT = ROOT / "model_spread_sigma_mispricing"
SRC_RAW = ROOT / "weather_model_error_lax_t24h" / "data" / "raw"
SRC_DATA = ROOT / "weather_model_error_lax_t24h" / "data" / "processed"

# Load ML dataset
ml = pd.read_csv(SRC_DATA / "ml_dataset.csv")
ml['event_date'] = pd.to_datetime(ml['event_date'])
ml = ml.dropna(subset=['mu_k', 'sigma_k', 'model_spread_24h', 'delta_mu', 'actual_temp']).copy()

print("=" * 70)
print("DISTRIBUTION-LEVEL STRATEGY: MODEL SPREAD SHIFT")
print("=" * 70)

# ============================================================
# Step 1: Train a simple predictor: delta_mu = f(model_spread_24h)
# ============================================================
print("\n1. TRAINING SIMPLE DELTA_MU PREDICTOR")
print("-" * 50)

train = ml[ml['event_date'] < '2026-01-01'].copy()
holdout = ml[ml['event_date'] >= '2026-01-01'].copy()

# Simple rule: on high-spread days, predict -0.86F shift
spread_threshold = ml['model_spread_24h'].quantile(0.75)  # Q4 cutoff
print(f"Spread threshold (75th percentile): {spread_threshold:.2f}F")

# On train, compute mean delta_mu for high-spread and low-spread regimes
high_train = train[train['model_spread_24h'] > spread_threshold]
low_train = train[train['model_spread_24h'] <= spread_threshold]

high_mean_dmu = high_train['delta_mu'].mean()
low_mean_dmu = low_train['delta_mu'].mean()
print(f"Train low-spread mean delta_mu: {low_mean_dmu:+.3f}F (N={len(low_train)})")
print(f"Train high-spread mean delta_mu: {high_mean_dmu:+.3f}F (N={len(high_train)})")

# ============================================================
# Step 2: Apply the shift and trade
# ============================================================
print(f"\n2. DISTRIBUTION SHIFT BACKTEST")
print("-" * 50)

def compute_corrected_probs(row, shift):
    """Compute corrected bracket probabilities after shifting mu by `shift`."""
    mu_orig = row['mu_k']
    sigma = row['sigma_k']
    mu_corrected = mu_orig + shift
    n_brackets = int(row['n_brackets'])
    
    # We need to reconstruct bracket boundaries from the original data
    # For now, return the corrected mu and sigma for analysis
    return mu_corrected, sigma


def prob_bracket(floor, cap, mu, sigma):
    """CDF difference for a bracket given normal distribution."""
    if pd.isna(floor) and pd.isna(cap):
        return np.nan
    if pd.isna(floor):  # less bracket (actual < cap)
        return stats.norm.cdf(cap, mu, sigma)
    if pd.isna(cap):  # greater bracket (actual >= floor)
        return 1 - stats.norm.cdf(floor, mu, sigma)
    # between bracket
    return stats.norm.cdf(cap, mu, sigma) - stats.norm.cdf(floor, mu, sigma)


# Load bracket-level data and compute distribution-based trades
df1 = pd.read_csv(SRC_RAW / "kalshi_lax_t24h_prices.csv")
df2 = pd.read_csv(SRC_RAW / "kalshi_lax_t24h_prices_2026.csv")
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

# Merge with ML features
valid = valid.merge(ml[['event_date', 'model_spread_24h', 'sigma_k', 'mu_k', 'delta_mu']],
                    on='event_date', how='left')

# For each bracket, compute:
# 1. Market price (midpoint)
# 2. Corrected probability (after shifting mu by predicted delta_mu)
# 3. Edge = corrected_prob - market_price
# 4. If edge > threshold, trade

# Simple predictor: on high-spread days, shift = high_mean_dmu (trained on 2025)
# On low-spread days, shift = 0 (no directional adjustment)
valid['predicted_shift'] = np.where(
    valid['model_spread_24h'] > spread_threshold,
    high_mean_dmu,  # negative = market too warm, shift cooler
    0.0
)

# Compute corrected probability
def compute_corrected_prob(row):
    mu = row['mu_k']
    sigma = row['sigma_k']
    shift = row['predicted_shift']
    floor = row['floor_strike']
    cap = row['cap_strike']
    
    if pd.isna(mu) or pd.isna(sigma):
        return np.nan
    
    mu_corrected = mu + shift
    
    if pd.isna(floor) and pd.isna(cap):
        return np.nan
    if pd.isna(floor):  # less
        return stats.norm.cdf(cap, mu_corrected, sigma)
    if pd.isna(cap):  # greater
        return 1 - stats.norm.cdf(floor, mu_corrected, sigma)
    # between
    return stats.norm.cdf(cap, mu_corrected, sigma) - stats.norm.cdf(floor, mu_corrected, sigma)

valid['corrected_prob'] = valid.apply(compute_corrected_prob, axis=1)
valid['edge'] = valid['corrected_prob'] - valid['t24h_midpoint']

# ============================================================
# Step 3: Trade the edge
# ============================================================
print(f"\n3. TRADING RESULTS (edge > 2 cent threshold, fee = $0.01)")

# PnL: if edge > 0.02 AND corrected_prob > market_price -> buy YES (it's underpriced)
# if edge < -0.02 AND corrected_prob < market_price -> buy NO (it's overpriced)

edge_threshold = 0.02  # 2 cent edge minimum

buy_yes = valid[(valid['edge'] > edge_threshold) & valid['t24h_yes_ask'].notna()].copy()
buy_no = valid[(valid['edge'] < -edge_threshold) & valid['t24h_yes_bid'].notna()].copy()

buy_yes['pnl'] = buy_yes.apply(
    lambda r: (1 - r['t24h_yes_ask']) if r['kalshi_won'] == 1 else -r['t24h_yes_ask'],
    axis=1
)
buy_no['pnl'] = buy_no.apply(
    lambda r: r['t24h_yes_bid'] if r['kalshi_won'] == 0 else -(1 - r['t24h_yes_bid']),
    axis=1
)

for period_name, mask in [
    ("Full Sample", slice(None)),
]:
    buy_yes_p = buy_yes.iloc[mask] if isinstance(mask, slice) else buy_yes[mask]
    buy_no_p = buy_no.iloc[mask] if isinstance(mask, slice) else buy_no[mask]
    
    if len(buy_yes_p) > 0:
        n = len(buy_yes_p)
        gross = buy_yes_p['pnl'].sum()
        net = gross - n * 0.01
        mean_net = buy_yes_p['pnl'].mean() - 0.01
        sharpe = mean_net / buy_yes_p['pnl'].std() * np.sqrt(365) if buy_yes_p['pnl'].std() > 0 else 0
        print(f"  Buy YES (underpriced): N={n:4d}  Gross=${gross*100:+7.2f}  Net=${net*100:+7.2f}  Sharpe={sharpe:+.2f}  Avg edge={buy_yes_p['edge'].mean():+.4f}")
    
    if len(buy_no_p) > 0:
        n = len(buy_no_p)
        gross = buy_no_p['pnl'].sum()
        net = gross - n * 0.01
        mean_net = buy_no_p['pnl'].mean() - 0.01
        sharpe = mean_net / buy_no_p['pnl'].std() * np.sqrt(365) if buy_no_p['pnl'].std() > 0 else 0
        print(f"  Buy NO (overpriced):  N={n:4d}  Gross=${gross*100:+7.2f}  Net=${net*100:+7.2f}  Sharpe={sharpe:+.2f}  Avg edge={buy_no_p['edge'].mean():+.4f}")

# Combined
combined = pd.concat([buy_yes, buy_no])
if len(combined) > 0:
    n = len(combined)
    gross = combined['pnl'].sum()
    net = gross - n * 0.01
    mean_net = combined['pnl'].mean() - 0.01
    sharpe = mean_net / combined['pnl'].std() * np.sqrt(365) if combined['pnl'].std() > 0 else 0
    print(f"\n  COMBINED:           N={n:4d}  Gross=${gross*100:+7.2f}  Net=${net*100:+7.2f}  Sharpe={sharpe:+.2f}")
    
    # Train/holdout split
    for period_name, mask in [
        ("2025 Train", combined['event_date'] < '2026-01-01'),
        ("2026 Holdout", combined['event_date'] >= '2026-01-01'),
    ]:
        sub = combined[mask]
        if len(sub) < 5:
            continue
        sg = sub['pnl'].sum()
        sn = sg - len(sub) * 0.01
        ms = sub['pnl'].mean() - 0.01
        ss = ms / sub['pnl'].std() * np.sqrt(365) if sub['pnl'].std() > 0 else 0
        print(f"    {period_name:20s}: N={len(sub):4d}  Gross=${sg*100:+7.2f}  Net=${sn*100:+7.2f}  Sharpe={ss:+.2f}")

# ============================================================
# Step 4: Compare with raw rank-based strategy
# ============================================================
print(f"\n\n4. COMPARISON: Simple 'Buy NO Rank 1 on High Spread'")
print("-" * 50)

# Simple benchmark: just buy NO on rank 1 on high-spread days
r1_high = valid[(valid['model_spread_24h'] > spread_threshold) & (valid['rank'] == 1)].copy()
r1_high['pnl'] = r1_high.apply(
    lambda r: r['t24h_yes_bid'] if r['kalshi_won'] == 0 else -(1 - r['t24h_yes_bid']),
    axis=1
)
if len(r1_high) > 0:
    n = len(r1_high)
    gross = r1_high['pnl'].sum()
    net = gross - n * 0.01
    print(f"  Simple Buy NO R1 high spread: N={n:4d}  Gross=${gross*100:+7.2f}  Net=${net*100:+7.2f}")

# What about: buy NO on ALL high-spread brackets?
all_high = valid[valid['model_spread_24h'] > spread_threshold].copy()
all_high['pnl'] = all_high.apply(
    lambda r: r['t24h_yes_bid'] if r['kalshi_won'] == 0 else -(1 - r['t24h_yes_bid']),
    axis=1
)
if len(all_high) > 0:
    n = len(all_high)
    gross = all_high['pnl'].sum()
    net = gross - n * 0.01
    print(f"  Buy NO ALL high spread:      N={n:4d}  Gross=${gross*100:+7.2f}  Net=${net*100:+7.2f}")
