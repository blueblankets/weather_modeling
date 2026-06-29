"""
rank_calibration_backtest.py
=============================
Proper backtest for the rank-based calibration edge strategy.

Key design:
- Rolling train/test windows (not just 2025/2026 split)
- Multiple signal variants tested
- Proper PnL at bid/ask
- Fee modeling at varying rates
- Combined spread strategy
- Statistical significance tests
"""
import pandas as pd
import numpy as np
from pathlib import Path
from scipy import stats
import json
import sys

ROOT = Path(__file__).parent.parent.parent  # strategies/
STRAT = ROOT / "rank_calibration_edge"
DATA = ROOT / "weather_model_error_lax_t24h" / "data" / "processed"
RAW = ROOT / "weather_model_error_lax_t24h" / "data" / "raw"

# Load data
df1 = pd.read_csv(RAW / "kalshi_lax_t24h_prices.csv")
df2 = pd.read_csv(RAW / "kalshi_lax_t24h_prices_2026.csv")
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

# Filter to valid rows
valid = df.dropna(subset=['t24h_midpoint', 'result', 'actual_temp']).copy()
valid['kalshi_won'] = (valid['result'] == 'yes').astype(int)
valid['event_date'] = pd.to_datetime(valid['event_date'])

# Keep between brackets
between = valid[valid['strike_type'] == 'between'].copy()

# Load sigma_k
ml = pd.read_csv(DATA / "ml_dataset.csv")
ml['event_date'] = pd.to_datetime(ml['event_date'])
between = between.merge(ml[['event_date', 'sigma_k']], on='event_date', how='left')

# Rank brackets within each event
def rank_brackets(group):
    group = group.sort_values('t24h_midpoint', ascending=False)
    group['rank'] = range(1, len(group) + 1)
    return group

between = between.groupby('event_date', group_keys=False).apply(rank_brackets)
between = between.sort_values('event_date').reset_index(drop=True)

print("=" * 70)
print("RANK CALIBRATION EDGE: PROPER BACKTEST")
print("=" * 70)

# ============================================================
# Backtest engine
# ============================================================
def run_backtest(df, buy_yes_ranks, buy_no_ranks, min_sigma=0, max_sigma=999,
                 fee=0.01, label="Strategy"):
    """
    Run a backtest.
    
    buy_yes_ranks: list of ranks to buy YES (pay ask, win if bracket hits)
    buy_no_ranks: list of ranks to buy NO (sell YES at bid, win if bracket misses)
    min_sigma, max_sigma: filter by sigma_k
    fee: fee per winning contract
    
    Returns: dict with results
    """
    # Filter by rank
    mask_yes = df['rank'].isin(buy_yes_ranks) if buy_yes_ranks else pd.Series(False, index=df.index)
    mask_no = df['rank'].isin(buy_no_ranks) if buy_no_ranks else pd.Series(False, index=df.index)
    
    # Filter by sigma_k
    if df['sigma_k'].notna().any():
        mask_sigma = (df['sigma_k'] >= min_sigma) & (df['sigma_k'] <= max_sigma)
    else:
        mask_sigma = pd.Series(True, index=df.index)
    
    sub = df[(mask_yes | mask_no) & mask_sigma].copy()
    
    if len(sub) == 0:
        return {"n": 0, "total_pnl": 0, "sharpe": 0, "win_rate": 0}
    
    # Compute PnL for each leg
    sub['pnl'] = 0.0
    sub['fee'] = 0.0
    
    for rank in buy_yes_ranks:
        mask = (sub['rank'] == rank) & mask_yes
        sub.loc[mask, 'pnl'] = sub.loc[mask].apply(
            lambda r: (1 - r['t24h_yes_ask']) if r['kalshi_won'] == 1 else -r['t24h_yes_ask'],
            axis=1
        )
        sub.loc[mask, 'fee'] = sub.loc[mask].apply(
            lambda r: fee if r['kalshi_won'] == 1 else 0,
            axis=1
        )
    
    for rank in buy_no_ranks:
        mask = (sub['rank'] == rank) & mask_no
        sub.loc[mask, 'pnl'] = sub.loc[mask].apply(
            lambda r: r['t24h_yes_bid'] if r['kalshi_won'] == 0 else -(1 - r['t24h_yes_bid']),
            axis=1
        )
        sub.loc[mask, 'fee'] = sub.loc[mask].apply(
            lambda r: fee if r['kalshi_won'] == 0 else 0,
            axis=1
        )
    
    sub['pnl_net'] = sub['pnl'] - sub['fee']
    
    n = len(sub)
    total_gross = sub['pnl'].sum()
    total_fees = sub['fee'].sum()
    total_net = sub['pnl_net'].sum()
    mean_pnl = sub['pnl_net'].mean()
    std_pnl = sub['pnl_net'].std()
    sharpe = mean_pnl / std_pnl * np.sqrt(365) if std_pnl > 0 else 0
    win_rate = (sub['pnl_net'] > 0).mean()
    
    # Max drawdown
    cum = sub.sort_values('event_date')['pnl_net'].cumsum()
    running_max = cum.cummax()
    drawdown = cum - running_max
    max_dd = drawdown.min()
    
    # T-test: is mean PnL significantly different from 0?
    t_stat, p_val = stats.ttest_1samp(sub['pnl_net'], 0)
    
    return {
        "label": label,
        "n": n,
        "total_gross": total_gross,
        "total_fees": total_fees,
        "total_net": total_net,
        "mean_pnl": mean_pnl,
        "std_pnl": std_pnl,
        "sharpe": sharpe,
        "win_rate": win_rate,
        "max_dd": max_dd,
        "t_stat": t_stat,
        "p_value": p_val,
        "significant_5pct": p_val < 0.05,
    }


def print_result(r):
    if r["n"] == 0:
        print(f"  {r['label']:45s}: No trades")
        return
    sig = " *" if r.get("significant_5pct") else ""
    print(f"  {r['label']:45s}: N={r['n']:4d}  "
          f"Gross=${r['total_gross']*100:+7.2f}  Net=${r['total_net']*100:+7.2f}  "
          f"Sharpe={r['sharpe']:+.2f}{sig}  "
          f"WR={r['win_rate']:.1%}  "
          f"DD=${r['max_dd']*100:.2f}")


# ============================================================
# Strategy variants
# ============================================================
print("\n--- STRATEGY VARIANTS (Full Sample) ---\n")

variants = [
    # Single leg strategies
    run_backtest(between, buy_yes_ranks=[1], buy_no_ranks=[], label="1. Buy YES Rank 1"),
    run_backtest(between, buy_yes_ranks=[], buy_no_ranks=[3], label="2. Buy NO Rank 3"),
    run_backtest(between, buy_yes_ranks=[], buy_no_ranks=[4], label="3. Buy NO Rank 4"),
    
    # Combined spread
    run_backtest(between, buy_yes_ranks=[1], buy_no_ranks=[3], label="4. Spread: YES R1 + NO R3"),
    run_backtest(between, buy_yes_ranks=[1], buy_no_ranks=[3,4], label="5. Spread: YES R1 + NO R3+R4"),
    
    # Conditional on low sigma
    run_backtest(between, buy_yes_ranks=[1], buy_no_ranks=[], min_sigma=0, max_sigma=2.35,
                 label="6. Buy YES R1 (low sigma)"),
    run_backtest(between, buy_yes_ranks=[], buy_no_ranks=[3], min_sigma=0, max_sigma=2.35,
                 label="7. Buy NO R3 (low sigma)"),
    run_backtest(between, buy_yes_ranks=[1], buy_no_ranks=[3], min_sigma=0, max_sigma=2.35,
                 label="8. Spread YES R1+NO R3 (low sigma)"),
    
    # Conditional on high sigma
    run_backtest(between, buy_yes_ranks=[1], buy_no_ranks=[], min_sigma=2.35, max_sigma=999,
                 label="9. Buy YES R1 (high sigma)"),
    
    # Without fees
    run_backtest(between, buy_yes_ranks=[1], buy_no_ranks=[3], fee=0,
                 label="10. Spread YES R1+NO R3 (no fees)"),
    
    # With higher fees
    run_backtest(between, buy_yes_ranks=[1], buy_no_ranks=[3], fee=0.02,
                 label="11. Spread YES R1+NO R3 (2c fee)"),
]

for r in variants:
    print_result(r)

# ============================================================
# Rolling window analysis
# ============================================================
print("\n\n--- ROLLING WINDOW ANALYSIS (6-month train, 1-month test) ---\n")

# Strategy to test: Buy YES Rank 1 + Buy NO Rank 3 spread, low sigma only
min_date = between['event_date'].min()
max_date = between['event_date'].max()

rolling_results = []
current_train_start = min_date

while True:
    train_end = current_train_start + pd.DateOffset(months=6)
    test_start = train_end
    test_end = test_start + pd.DateOffset(months=1)
    
    if test_end > max_date:
        break
    
    # Train: compute optimal sigma threshold on training period
    train = between[(between['event_date'] >= current_train_start) & (between['event_date'] < train_end)].copy()
    test = between[(between['event_date'] >= test_start) & (between['event_date'] < test_end)].copy()
    
    if len(train) < 50 or len(test) < 10:
        current_train_start += pd.DateOffset(months=1)
        continue
    
    # Compute sigma threshold from train: median split
    train_sigma = train['sigma_k'].dropna()
    if len(train_sigma) < 10:
        sigma_thresh = 2.35  # fallback
    else:
        # Find optimal threshold that maximizes sharpe on train
        candidates = np.percentile(train_sigma, np.linspace(20, 80, 13))
        best_sharpe = -999
        best_thresh = 2.35
        for thresh in candidates:
            sub = train[train['sigma_k'] <= thresh]
            r1 = sub[sub['rank'] == 1].copy()
            r3 = sub[sub['rank'] == 3].copy()
            if len(r1) < 5 or len(r3) < 5:
                continue
            # Compute net PnL for spread on train
            r1['pnl'] = r1.apply(lambda x: (1 - x['t24h_yes_ask']) if x['kalshi_won'] == 1 else -x['t24h_yes_ask'], axis=1)
            r3['pnl'] = r3.apply(lambda x: x['t24h_yes_bid'] if x['kalshi_won'] == 0 else -(1 - x['t24h_yes_bid']), axis=1)
            r3['fee'] = r3.apply(lambda x: 0.01 if x['kalshi_won'] == 0 else 0, axis=1)
            r1['fee'] = r1.apply(lambda x: 0.01 if x['kalshi_won'] == 1 else 0, axis=1)
            combined_pnl = list(r1['pnl'] - r1['fee']) + list(r3['pnl'] - r3['fee'])
            if len(combined_pnl) < 10:
                continue
            s = np.mean(combined_pnl) / np.std(combined_pnl) * np.sqrt(365) if np.std(combined_pnl) > 0 else 0
            if s > best_sharpe:
                best_sharpe = s
                best_thresh = thresh
        
        sigma_thresh = best_thresh
    
    # Apply on test with trained threshold
    test_filtered = test[test['sigma_k'] <= sigma_thresh].copy()
    r1_test = test_filtered[test_filtered['rank'] == 1].copy()
    r3_test = test_filtered[test_filtered['rank'] == 3].copy()
    
    r1_test['pnl'] = r1_test.apply(lambda x: (1 - x['t24h_yes_ask']) if x['kalshi_won'] == 1 else -x['t24h_yes_ask'], axis=1)
    r1_test['fee'] = r1_test.apply(lambda x: 0.01 if x['kalshi_won'] == 1 else 0, axis=1)
    r3_test['pnl'] = r3_test.apply(lambda x: x['t24h_yes_bid'] if x['kalshi_won'] == 0 else -(1 - x['t24h_yes_bid']), axis=1)
    r3_test['fee'] = r3_test.apply(lambda x: 0.01 if x['kalshi_won'] == 0 else 0, axis=1)
    
    combined = pd.concat([r1_test, r3_test])
    if len(combined) < 5:
        current_train_start += pd.DateOffset(months=1)
        continue
    
    total_pnl = combined['pnl'].sum()
    total_fee = combined['fee'].sum()
    net_pnl = total_pnl - total_fee
    mean_pnl = combined['pnl'].mean()
    std_pnl = combined['pnl'].std()
    test_sharpe = mean_pnl / std_pnl * np.sqrt(365) if std_pnl > 0 else 0
    
    rolling_results.append({
        'test_start': test_start,
        'test_end': test_end,
        'n': len(combined),
        'n_yes': len(r1_test),
        'n_no': len(r3_test),
        'sigma_thresh': sigma_thresh,
        'train_sharpe': best_sharpe,
        'test_pnl_gross': total_pnl,
        'test_pnl_net': net_pnl,
        'test_sharpe': test_sharpe,
    })
    
    current_train_start += pd.DateOffset(months=1)

# Print rolling results
if rolling_results:
    results_df = pd.DataFrame(rolling_results)
    positive_windows = (results_df['test_pnl_net'] > 0).sum()
    total_windows = len(results_df)
    avg_test_sharpe = results_df['test_sharpe'].mean()
    
    print(f"  Rolling windows: {total_windows}")
    print(f"  Positive net PnL windows: {positive_windows}/{total_windows} ({positive_windows/total_windows*100:.0f}%)")
    print(f"  Average test Sharpe: {avg_test_sharpe:.2f}")
    
    # Sum over all windows (not additive but informative)
    total_pnl = results_df['test_pnl_net'].sum()
    print(f"  Total net PnL across all windows: ${total_pnl*100:+.2f}")
    
    print(f"\n  Window details (first 10):")
    for i, r in enumerate(rolling_results[:10]):
        print(f"    {r['test_start'].strftime('%Y-%m-%d'):>10} to {r['test_end'].strftime('%Y-%m-%d'):>10}  "
              f"N={r['n']:3d}  sigma_thresh={r['sigma_thresh']:.2f}  "
              f"PnL=${r['test_pnl_net']*100:+7.2f}  Sharpe={r['test_sharpe']:+.2f}")

# ============================================================
# Statistical rigor: is the Rank 1 buy YES edge real?
# ============================================================
print("\n\n--- STATISTICAL SIGNIFICANCE TESTS ---\n")

# Test: Rank 1 buy YES, full sample
r1 = between[between['rank'] == 1].dropna(subset=['t24h_yes_ask', 'kalshi_won']).copy()
r1['pnl'] = r1.apply(lambda x: (1 - x['t24h_yes_ask']) if x['kalshi_won'] == 1 else -x['t24h_yes_ask'], axis=1)
r1['fee'] = r1.apply(lambda x: 0.01 if x['kalshi_won'] == 1 else 0, axis=1)
r1['pnl_net'] = r1['pnl'] - r1['fee']

t_stat, p_val = stats.ttest_1samp(r1['pnl_net'], 0)
print(f"  Rank 1 buy YES (w/ fees): N={len(r1)}, mean_pnl=${r1['pnl_net'].mean()*100:+.4f}")
print(f"    t-stat={t_stat:.3f}, p-value={p_val:.4f}")
print(f"    Significant at 5%: {'YES' if p_val < 0.05 else 'NO'}")
print(f"    Significant at 10%: {'YES' if p_val < 0.10 else 'NO'}")

# Test: Rank 1 low sigma
r1_low = r1[r1['sigma_k'].notna() & (r1['sigma_k'] <= 2.35)]
if len(r1_low) > 10:
    t_stat2, p_val2 = stats.ttest_1samp(r1_low['pnl_net'], 0)
    print(f"\n  Rank 1 buy YES (low sigma, w/ fees): N={len(r1_low)}, mean_pnl=${r1_low['pnl_net'].mean()*100:+.4f}")
    print(f"    t-stat={t_stat2:.3f}, p-value={p_val2:.4f}")
    print(f"    Significant at 5%: {'YES' if p_val2 < 0.05 else 'NO'}")

# Test: Rank 3 buy NO
r3 = between[between['rank'] == 3].dropna(subset=['t24h_yes_bid', 'kalshi_won']).copy()
r3['pnl'] = r3.apply(lambda x: x['t24h_yes_bid'] if x['kalshi_won'] == 0 else -(1 - x['t24h_yes_bid']), axis=1)
r3['fee'] = r3.apply(lambda x: 0.01 if x['kalshi_won'] == 0 else 0, axis=1)
r3['pnl_net'] = r3['pnl'] - r3['fee']

t_stat3, p_val3 = stats.ttest_1samp(r3['pnl_net'], 0)
print(f"\n  Rank 3 buy NO (w/ fees): N={len(r3)}, mean_pnl=${r3['pnl_net'].mean()*100:+.4f}")
print(f"    t-stat={t_stat3:.3f}, p-value={p_val3:.4f}")

# Spread: buy YES R1 + buy NO R3
combined_pnl = list(r1['pnl_net']) + list(r3['pnl_net'])
t_stat4, p_val4 = stats.ttest_1samp(combined_pnl, 0)
print(f"\n  Spread: YES R1 + NO R3 (w/ fees): N={len(combined_pnl)}, mean_pnl=${np.mean(combined_pnl)*100:+.4f}")
print(f"    t-stat={t_stat4:.3f}, p-value={p_val4:.4f}")
print(f"    Significant at 5%: {'YES' if p_val4 < 0.05 else 'NO'}")

# ============================================================
# Save results
# ============================================================
print("\n\n--- SAVING RESULTS ---\n")
results_summary = {
    "strategy": "rank_calibration_edge",
    "data_range": f"{between['event_date'].min().strftime('%Y-%m-%d')} to {between['event_date'].max().strftime('%Y-%m-%d')}",
    "n_events": between['event_date'].nunique(),
    "n_brackets": len(between),
    "variants": [
        {"label": r["label"], "n": r["n"], "total_pnl_gross": float(r["total_gross"]),
         "total_pnl_net": float(r["total_net"]), "sharpe": float(r["sharpe"]),
         "win_rate": float(r["win_rate"]), "max_dd": float(r["max_dd"]),
         "p_value": float(r["p_value"]), "significant": r["significant_5pct"]}
        for r in variants
    ],
    "rolling_window": {
        "n_windows": len(rolling_results),
        "positive_windows": positive_windows if rolling_results else 0,
        "avg_test_sharpe": float(avg_test_sharpe) if rolling_results else 0,
        "total_pnl_all_windows": float(results_df['test_pnl_net'].sum()) if rolling_results else 0,
    },
    "statistical_tests": {
        "rank1_buy_yes": {"n": len(r1), "mean_pnl": float(r1['pnl_net'].mean()), "p_value": float(p_val)},
        "rank3_buy_no": {"n": len(r3), "mean_pnl": float(r3['pnl_net'].mean()), "p_value": float(p_val3)},
        "spread_r1_r3": {"n": len(combined_pnl), "mean_pnl": float(np.mean(combined_pnl)), "p_value": float(p_val4)},
    }
}

# Save
output_path = STRAT / "backtests" / "initial_backtest_results.json"
with open(output_path, 'w') as f:
    json.dump(results_summary, f, indent=2, default=str)
print(f"  Saved to {output_path}")
