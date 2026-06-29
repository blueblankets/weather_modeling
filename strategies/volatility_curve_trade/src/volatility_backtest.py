"""
volatility_curve_trade.py
=========================
Test whether the market's implied volatility (sigma_k) is systematically overpriced.

Hypothesis: The market-implied sigma_k (~2.4F) is wider than the realized 
sigma of forecast errors (~1.9F). This is a structural overpricing of 
uncertainty — the market prices options as if the world is more uncertain 
than it actually is.

Strategy: For each event, construct a trade that profits from sigma compression
without taking a directional view:
  - Buy the highest-probability bracket(s) — they are cheap because sigma is too wide
  - Sell the lowest-probability bracket(s) — they are expensive because sigma is too wide
  - Net delta-neutral (or as close as possible given discrete brackets)
"""
import pandas as pd
import numpy as np
from pathlib import Path
from scipy import stats

ROOT = Path(__file__).parent.parent.parent.parent  # kalshi_weather_agent_loops/
STRAT = ROOT / "strategies" / "volatility_curve_trade"
RAW = ROOT / "strategies" / "weather_model_error_lax_t24h" / "data" / "raw"

# Load data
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

print("=" * 70)
print("VOLATILITY CURVE TRADE")
print("=" * 70)

# ============================================================
# 1. Compute the market's implied sigma and the realized sigma
# ============================================================
print("\n1. MARKET SIGMA vs REALIZED SIGMA")
print("-" * 50)

# Compute implied sigma from bracket prices for each event
def compute_moments(group):
    """Compute market-implied mu and sigma from bracket prices."""
    brackets = []
    for _, r in group.iterrows():
        mid = r['t24h_midpoint']
        st = r['strike_type']
        f = r['floor_strike']
        c = r['cap_strike']
        
        if pd.isna(mid) or mid <= 0:
            continue
        
        if st == 'between' and pd.notna(f) and pd.notna(c):
            midpoint = (f + c) / 2.0
            brackets.append((midpoint, mid))
        elif st == 'less' and pd.notna(c):
            brackets.append((c - 2.0, mid))
        elif st == 'greater' and pd.notna(f):
            brackets.append((f + 2.0, mid))
    
    if len(brackets) < 3:
        return None, None, None
    
    prob_sum = sum(b for _, b in brackets)
    if prob_sum < 0.8 or prob_sum > 1.2:
        return None, None, prob_sum
    
    mu = sum(m * p for m, p in brackets) / prob_sum
    var = sum(p * (m - mu) ** 2 for m, p in brackets) / prob_sum
    sigma = np.sqrt(var)
    
    return mu, sigma, prob_sum


# Compute per-event
events = []
for date, grp in valid.groupby('event_date'):
    actual = grp['actual_temp'].dropna()
    if len(actual) == 0:
        continue
    actual_temp = actual.iloc[0]
    
    mu_k, sigma_k, prob_sum = compute_moments(grp)
    if mu_k is None:
        continue
    
    delta_mu = actual_temp - mu_k
    events.append({
        'event_date': date,
        'mu_k': mu_k,
        'sigma_k': sigma_k,
        'actual_temp': actual_temp,
        'delta_mu': delta_mu,
    })

event_df = pd.DataFrame(events)
event_df = event_df.dropna(subset=['sigma_k', 'delta_mu'])

# Overall stats
implied_sigma_mean = event_df['sigma_k'].mean()
realized_sigma = event_df['delta_mu'].std()
print(f"  Mean market-implied sigma_k: {implied_sigma_mean:.3f}F")
print(f"  Realized sigma (delta_mu std): {realized_sigma:.3f}F")
print(f"  Ratio (realized / implied): {realized_sigma / implied_sigma_mean:.3f}")
print(f"  N events: {len(event_df)}")

# Test: is realized sigma significantly less than mean implied sigma?
# Bootstrap the distribution of sigma_k
bootstraps = 10000
implied_samples = np.random.choice(event_df['sigma_k'].values, (bootstraps, min(100, len(event_df))), replace=True)
implied_means = implied_samples.mean(axis=1)
pct_below = np.mean(implied_means < realized_sigma)
print(f"  Bootstrap: fraction of implied sigma means < realized sigma: {pct_below:.3f}")

# ============================================================
# 2. Does higher sigma_k mean worse calibration?
# ============================================================
print("\n2. CALIBRATION BY SIGMA_K QUANTILE")
print("-" * 50)

event_df['sigma_q'] = pd.qcut(event_df['sigma_k'], 4, labels=['Q1(low)','Q2','Q3','Q4(high)'], duplicates='drop')
print(f"{'Quantile':>10} {'N':>5} {'mean_sigma':>12} {'realized_sigma':>16} {'ratio':>7} {'mean_dmu':>10}")
for q, grp in event_df.groupby('sigma_q', observed=True):
    rs = grp['delta_mu'].std()
    ratio = rs / grp['sigma_k'].mean() if grp['sigma_k'].mean() > 0 else 0
    print(f"  {q:>10}: {len(grp):5d}  sigma={grp['sigma_k'].mean():.2f}F  realized={rs:.2f}F  {ratio:.2f}  dmu={grp['delta_mu'].mean():+.2f}F")

# ============================================================
# 3. The Volatility Trade
# ============================================================
print("\n3. VOLATILITY TRADE: Buy high-prob, sell low-prob brackets")
print("-" * 50)
print("Idea: If market sigma is too wide, the high-probability bracket is")
print("underpriced (too cheap) and the low-probability brackets are overpriced.")
print("(too expensive). Buy the center, sell the wings = short volatility.")
print()

# For each event, rank brackets by price
def rank_brackets(group):
    group = group.sort_values('t24h_midpoint', ascending=False)
    group['rank'] = range(1, len(group) + 1)
    return group

valid = valid.groupby('event_date', group_keys=False).apply(rank_brackets)
valid = valid.sort_values('event_date')

# Strategy: Buy the modal bracket (rank 1), sell (buy NO on) the tail brackets (rank 3+)
# This is a short-vol position: you profit if the actual temperature lands in the center
# (which happens more often than the market expects because sigma is too wide)

for fee_str, fee in [("Gross (no fees)", 0), ("Net ($0.01 fee)", 0.01)]:
    print(f"\n  --- {fee_str} ---")
    
    for period_name, mask in [
        ("Full Sample", slice(None)),
        ("2025 (Train)", valid['event_date'] < '2026-01-01'),
        ("2026 (Holdout)", valid['event_date'] >= '2026-01-01'),
    ]:
        sub = valid.iloc[mask] if isinstance(mask, slice) else valid[mask]
        
        # Buy YES on rank 1 (pay ask)
        buy = sub[sub['rank'] == 1].copy()
        buy['pnl'] = buy.apply(lambda r: (1 - r['t24h_yes_ask']) if r['kalshi_won'] == 1 else -r['t24h_yes_ask'], axis=1)
        
        # Buy NO on ranks 3+ (sell YES at bid)
        sell = sub[sub['rank'] >= 3].copy()
        sell['pnl'] = sell.apply(lambda r: r['t24h_yes_bid'] if r['kalshi_won'] == 0 else -(1 - r['t24h_yes_bid']), axis=1)
        
        # Combined portfolio (one unit of each leg)
        combined = pd.concat([buy[['event_date', 'pnl']], sell[['event_date', 'pnl']]])
        n = len(combined)
        total_gross = combined['pnl'].sum()
        total_net = total_gross - n * fee
        mean_net = combined['pnl'].mean() - fee
        std_net = combined['pnl'].std()
        sharpe = mean_net / std_net * np.sqrt(365) if std_net > 0 else 0
        win = (combined['pnl'] > fee).mean()
        t, p = stats.ttest_1samp(combined['pnl'] - fee, 0)
        
        print(f"    {period_name:20s}: N={n:4d}  "
              f"Total=${total_net*100:+8.2f}  Sharpe={sharpe:+.2f}  "
              f"WR={win:.1%}  p={p:.4f} {'*' if p < 0.05 else ' '}")

# Try different rank cutoffs
print("\n\n4. DIFFERENT RANK CUTOFFS (full sample, net of $0.01 fee)")
print("-" * 50)
for buy_rank, sell_min_rank in [(1, 3), (1, 2), (1, 4), (2, 4)]:
    buy = valid[valid['rank'] == buy_rank].copy()
    sell = valid[valid['rank'] >= sell_min_rank].copy()
    
    buy['pnl'] = buy.apply(lambda r: (1 - r['t24h_yes_ask']) if r['kalshi_won'] == 1 else -r['t24h_yes_ask'], axis=1)
    sell['pnl'] = sell.apply(lambda r: r['t24h_yes_bid'] if r['kalshi_won'] == 0 else -(1 - r['t24h_yes_bid']), axis=1)
    
    combined = pd.concat([buy[['event_date', 'pnl']], sell[['event_date', 'pnl']]])
    n = len(combined)
    total = combined['pnl'].sum() - n * 0.01
    mean_net = combined['pnl'].mean() - 0.01
    sharpe = mean_net / combined['pnl'].std() * np.sqrt(365) if combined['pnl'].std() > 0 else 0
    t, p = stats.ttest_1samp(combined['pnl'] - 0.01, 0)
    print(f"  Buy R{buy_rank}, Sell R>={sell_min_rank}: N={n:4d}  Total=${total*100:+8.2f}  Sharpe={sharpe:+.2f}  p={p:.4f}")

# ============================================================
# 5. Balanced approach: trade each event as one portfolio
# ============================================================
print("\n\n5. EVENT-LEVEL PORTFOLIO (buy modal, sell tails, net per event)")
print("-" * 50)

def event_portfolio_pnl(group):
    """For a single event: buy rank 1, sell ranks 3+."""
    r1 = group[group['rank'] == 1]
    r3plus = group[group['rank'] >= 3]
    
    # Cost of buying YES on rank 1
    if len(r1) == 0:
        buy_pnl = 0
    else:
        r = r1.iloc[0]
        buy_pnl = (1 - r['t24h_yes_ask']) if r['kalshi_won'] == 1 else -r['t24h_yes_ask']
    
    # Revenue from selling YES (buying NO) on ranks 3+
    sell_pnl = 0
    for _, r in r3plus.iterrows():
        pnl = r['t24h_yes_bid'] if r['kalshi_won'] == 0 else -(1 - r['t24h_yes_bid'])
        sell_pnl += pnl
    
    # Number of legs
    n_legs = 1 + len(r3plus)
    
    return buy_pnl + sell_pnl, n_legs


portfolio_pnls = []
portfolio_legs = []
for date, grp in valid.groupby('event_date'):
    if len(grp) < 4:
        continue
    pnl, legs = event_portfolio_pnl(grp)
    portfolio_pnls.append(pnl)
    portfolio_legs.append(legs)

portfolio_pnls = np.array(portfolio_pnls)
portfolio_legs = np.array(portfolio_legs)

total_gross = portfolio_pnls.sum()
total_fees = portfolio_legs.sum() * 0.01
total_net = total_gross - total_fees
n_events = len(portfolio_pnls)
mean_per_event = portfolio_pnls.mean() - portfolio_legs.mean() * 0.01
std_per_event = portfolio_pnls.std()
sharpe = mean_per_event / std_per_event * np.sqrt(365) if std_per_event > 0 else 0
t, p = stats.ttest_1samp(portfolio_pnls - portfolio_legs * 0.01, 0)

print(f"  Events: {n_events}")
print(f"  Total gross PnL: ${total_gross*100:+8.2f}")
print(f"  Total fees ({portfolio_legs.sum()} legs x $0.01): ${total_fees*100:.2f}")
print(f"  Total net PnL:   ${total_net*100:+8.2f}")
print(f"  Sharpe (per event): {sharpe:+.2f}")
print(f"  p-value (mean net != 0): {p:.4f}")
print(f"  Significant at 5%: {'YES' if p < 0.05 else 'NO'}")
