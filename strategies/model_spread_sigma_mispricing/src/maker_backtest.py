"""
maker_model_spread_backtest.py
==============================
Proper maker execution backtest for the model spread / sigma mispricing strategy.

Instead of testing taker fills (hit bid / lift ask), this models
RESTING LIMIT ORDERS placed inside the spread.

Three execution models:
1. Taker (worst case): fill at bid/ask immediately
2. Midpoint (aggressive maker): place order at midpoint, ~20% fill rate
3. Inside spread (conservative maker): place order 1/3 of spread inside, ~60% fill rate

For each, compute expected PnL accounting for fill probability.
"""
import pandas as pd
import numpy as np
from pathlib import Path
from scipy import stats
import json

ROOT = Path(__file__).parent.parent.parent.parent  # kalshi_weather_agent_loops/
STRAT = ROOT / "strategies" / "model_spread_sigma_mispricing"
RAW = ROOT / "strategies" / "weather_model_error_lax_t24h" / "data" / "raw"
DATA = ROOT / "strategies" / "weather_model_error_lax_t24h" / "data" / "processed"

# Load and prepare data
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

# Load model spread
ml = pd.read_csv(DATA / "ml_dataset.csv")
ml['event_date'] = pd.to_datetime(ml['event_date'])
valid = valid.merge(ml[['event_date', 'model_spread_24h', 'sigma_k']], on='event_date', how='left')

# Rank brackets
def rank_brackets(group):
    group = group.sort_values('t24h_midpoint', ascending=False)
    group['rank'] = range(1, len(group) + 1)
    return group

valid = valid.groupby('event_date', group_keys=False).apply(rank_brackets)
valid = valid.sort_values('event_date').reset_index(drop=True)

print("=" * 70)
print("MAKER EXECUTION BACKTEST: MODEL SPREAD STRATEGIES")
print("=" * 70)

spread_threshold = valid['model_spread_24h'].quantile(0.75)

# ============================================================
# Execution Models
# ============================================================
def taker_pnl(row, action):
    """Immediate fill at worst price."""
    if action == 'buy_yes':
        return (1 - row['t24h_yes_ask']) if row['kalshi_won'] == 1 else -row['t24h_yes_ask']
    else:  # buy_no = sell YES at bid
        return row['t24h_yes_bid'] if row['kalshi_won'] == 0 else -(1 - row['t24h_yes_bid'])

def midpoint_pnl(row, action, fill_rate=0.3):
    """Place resting order at midpoint. Fill rate = probability of fill.
    Expected PnL = fill_rate * (PnL if filled) + (1-fill_rate) * 0 (no fill = no PnL)"""
    spread = row['t24h_yes_ask'] - row['t24h_yes_bid']
    mid = (row['t24h_yes_bid'] + row['t24h_yes_ask']) / 2
    
    if action == 'buy_yes':
        fill_pnl = (1 - mid) if row['kalshi_won'] == 1 else -mid
    else:
        fill_pnl = mid if row['kalshi_won'] == 0 else -(1 - mid)
    
    return fill_pnl * fill_rate

def inside_spread_pnl(row, action, fraction=0.3, fill_rate=0.6):
    """Place resting order fraction of the way through the spread.
    E.g., fraction=0.33 means 1/3 of the way from bid to ask."""
    spread = row['t24h_yes_ask'] - row['t24h_yes_bid']
    
    if action == 'buy_yes':
        # Pay less than ask = better price
        price = row['t24h_yes_bid'] + spread * fraction
        fill_pnl = (1 - price) if row['kalshi_won'] == 1 else -price
    else:
        # Sell at better than bid = sell NO cheaper
        price = row['t24h_yes_bid'] + spread * fraction
        fill_pnl = price if row['kalshi_won'] == 0 else -(1 - price)
    
    return fill_pnl * fill_rate


def run_backtest(df, buy_yes_ranks, buy_no_ranks, spread_filter, 
                 execution='taker', fill_rate=1.0, fee=0.01,
                 label=""):
    """Generic backtest with configurable execution model."""
    
    if spread_filter == 'high':
        sub = df[df['model_spread_24h'] > spread_threshold].copy()
    elif spread_filter == 'low':
        sub = df[df['model_spread_24h'] <= spread_threshold].copy()
    else:
        sub = df.copy()
    
    mask_yes = sub['rank'].isin(buy_yes_ranks) if buy_yes_ranks else pd.Series(False, index=sub.index)
    mask_no = sub['rank'].isin(buy_no_ranks) if buy_no_ranks else pd.Series(False, index=sub.index)
    sub = sub[mask_yes | mask_no].copy()
    
    if len(sub) == 0:
        return {"label": label, "n": 0}
    
    sub['pnl'] = 0.0
    sub['fill'] = 1.0
    
    for rank in (buy_yes_ranks or []):
        mask = sub['rank'] == rank
        if execution == 'taker':
            sub.loc[mask, 'pnl'] = sub.loc[mask].apply(lambda r: taker_pnl(r, 'buy_yes'), axis=1)
        elif execution == 'midpoint':
            sub.loc[mask, 'pnl'] = sub.loc[mask].apply(lambda r: midpoint_pnl(r, 'buy_yes', fill_rate), axis=1)
        elif execution == 'inside':
            sub.loc[mask, 'pnl'] = sub.loc[mask].apply(lambda r: inside_spread_pnl(r, 'buy_yes', 0.33, fill_rate), axis=1)
    
    for rank in (buy_no_ranks or []):
        mask = sub['rank'] == rank
        if execution == 'taker':
            sub.loc[mask, 'pnl'] = sub.loc[mask].apply(lambda r: taker_pnl(r, 'buy_no'), axis=1)
        elif execution == 'midpoint':
            sub.loc[mask, 'pnl'] = sub.loc[mask].apply(lambda r: midpoint_pnl(r, 'buy_no', fill_rate), axis=1)
        elif execution == 'inside':
            sub.loc[mask, 'pnl'] = sub.loc[mask].apply(lambda r: inside_spread_pnl(r, 'buy_no', 0.33, fill_rate), axis=1)
    
    sub['pnl_net'] = sub['pnl'] - fee
    
    n = len(sub)
    if n == 0:
        return {"label": label, "n": 0}
    
    total_gross = sub['pnl'].sum()
    total_fees = n * fee
    total_net = sub['pnl_net'].sum()
    mean_net = sub['pnl_net'].mean()
    std_net = sub['pnl_net'].std()
    sharpe = mean_net / std_net * np.sqrt(365) if std_net > 0 else 0
    win = (sub['pnl_net'] > 0).mean()
    t_stat, p_val = stats.ttest_1samp(sub['pnl_net'], 0)
    
    cum = sub.sort_values('event_date')['pnl_net'].cumsum()
    max_dd = (cum - cum.cummax()).min()
    
    return {
        "label": label, "n": n, "total_gross": round(total_gross * 100, 2),
        "total_fees": round(total_fees * 100, 2), "total_net": round(total_net * 100, 2),
        "sharpe": round(sharpe, 2), "win_rate": round(win, 3),
        "max_dd": round(max_dd * 100, 2), "p_value": round(p_val, 4),
    }


def print_result(r):
    if r["n"] == 0:
        print(f"  {r['label']:65s}: No trades")
        return
    sig = " *" if r.get("p_value", 1) < 0.05 else ""
    print(f"  {r['label']:65s}: N={r['n']:4d}  "
          f"Net=${r['total_net']:>+8.2f}  Sharpe={r['sharpe']:+.2f}{sig}  "
          f"WR={r['win_rate']:.1%}  DD=${r['max_dd']:.2f}")


# ============================================================
# Main: Test all strategy x execution combinations
# ============================================================
configs = [
    # (buy_yes_ranks, buy_no_ranks, spread_filter, label_key)
    ([], [1], 'high', "High spread: Buy NO R1"),
    ([], [1], 'all', "All days: Buy NO R1"),
    ([], [1,3], 'high', "High spread: Buy NO R1+R3"),
    ([3], [], 'high', "High spread: Buy YES R3 (cooler bracket)"),
    ([], [2,3], 'low', "Low spread: Buy NO R2+R3 (sigma too wide)"),
    ([1], [], 'all', "All days: Buy YES R1"),
    ([], [3], 'all', "All days: Buy NO R3"),
]

executions = [
    ("taker", 1.0, "Taker (100% fill at bid/ask)"),
    ("midpoint", 0.3, "Maker: Midpoint (30% fill)"),
    ("midpoint", 0.5, "Maker: Midpoint (50% fill)"),
    ("inside", 0.6, "Maker: 1/3 inside spread (60% fill)"),
    ("inside", 0.4, "Maker: 1/3 inside spread (40% fill)"),
]

print(f"\nSpread threshold (75th pctile): {spread_threshold:.2f}F\n")

for exec_mode, fill_rate, exec_label in executions:
    print(f"\n--- Execution: {exec_label} ---")
    for yes_ranks, no_ranks, spread_filter, label_key in configs:
        label = f"{exec_label[:25]:25s} | {label_key}"
        r = run_backtest(valid, yes_ranks, no_ranks, spread_filter,
                         exec_mode, fill_rate, fee=0.01, label=label)
        print_result(r)

# ============================================================
# Train/Holdout for best strategy
# ============================================================
print(f"\n\n{'=' * 70}")
print("BEST STRATEGY: TRAIN/HOLDOUT (High spread Buy NO R1, inside spread)")
print("=" * 70)

best = valid[valid['model_spread_24h'] > spread_threshold].copy()
best_r1 = best[best['rank'] == 1].copy()

for period_name, mask in [
    ("2025 (Train)", best_r1['event_date'] < '2026-01-01'),
    ("2026 (Holdout)", best_r1['event_date'] >= '2026-01-01'),
]:
    sub = best_r1[mask].copy()
    if len(sub) == 0:
        continue
    
    for exec_mode, fill_rate, exec_label in executions:
        sub['pnl'] = 0.0
        if exec_mode == 'taker':
            sub['pnl'] = sub.apply(lambda r: taker_pnl(r, 'buy_no'), axis=1)
        elif exec_mode == 'midpoint':
            sub['pnl'] = sub.apply(lambda r: midpoint_pnl(r, 'buy_no', fill_rate), axis=1)
        elif exec_mode == 'inside':
            sub['pnl'] = sub.apply(lambda r: inside_spread_pnl(r, 'buy_no', 0.33, fill_rate), axis=1)
        
        sub['pnl_net'] = sub['pnl'] - 0.01
        n = len(sub)
        total = sub['pnl_net'].sum()
        mean_n = sub['pnl_net'].mean()
        std_n = sub['pnl_net'].std()
        sh = mean_n / std_n * np.sqrt(365) if std_n > 0 else 0
        t, p = stats.ttest_1samp(sub['pnl_net'], 0)
        sig = " *" if p < 0.05 else ""
        
        print(f"  {period_name:20s} | {exec_label:30s}: N={n:3d}  "
              f"Net=${total*100:+8.2f}  Sharpe={sh:+.2f}{sig}  p={p:.4f}")

print(f"\n{'=' * 70}")
print("SUMMARY: Best maker strategies")
print("=" * 70)

# Compare all variants side by side
best_results = []
for exec_mode, fill_rate, exec_label in executions:
    r = run_backtest(valid, [], [1], 'high', exec_mode, fill_rate, 0.01,
                     f"{exec_label}")
    best_results.append(r)

for r in best_results:
    if r["n"] > 0:
        print(f"  High spread Buy NO R1, {r['label']:30s}: Net=${r['total_net']:>+8.2f}  Sharpe={r['sharpe']:+.2f}")

# Save results
output_path = STRAT / "backtests" / "maker_execution_results.json"
with open(output_path, 'w') as f:
    json.dump(best_results, f, indent=2)
print(f"\nSaved to {output_path}")
