"""
volatility_backtest_correct_fees.py
====================================
Re-run the volatility curve trade with the CORRECT Kalshi fee structure.

Previous analysis used flat $0.01/leg which is WRONG.
Actual fees (as of 2025):
  Taker fee = $0.07 * C * (1-C) per contract
  Maker fee = 25% of taker fee = $0.0175 * C * (1-C)

For a typical bracket at 22¢: taker=1.2¢, maker=0.3¢
For rank 1 at 42¢: taker=1.7¢, maker=0.4¢
For rank 3 at 13¢: taker=0.8¢, maker=0.2¢

This changes everything.
"""
import pandas as pd
import numpy as np
from pathlib import Path
from scipy import stats

ROOT = Path(__file__).parent.parent.parent.parent
RAW = ROOT / "strategies" / "weather_model_error_lax_t24h" / "data" / "raw"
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

# Correct fee functions
def taker_fee(price):
    return 0.07 * price * (1 - price)

def maker_fee(price):
    return 0.25 * taker_fee(price)

def rank_brackets(group):
    group = group.sort_values('t24h_midpoint', ascending=False)
    group['rank'] = range(1, len(group) + 1)
    return group

valid = valid.groupby('event_date', group_keys=False).apply(rank_brackets)

print("=" * 70)
print("VOLATILITY CURVE TRADE: CORRECT FEES")
print("=" * 70)
print("\nBefore: assumed flat $0.01/leg fee")
print("After:  actual maker fee = $0.0175 * C * (1-C)")
print("        actual taker fee = $0.07 * C * (1-C)")
print()

for exec_label, fee_fn in [
    ("Taker (worst-case)", taker_fee),
    ("Maker (limit order)", maker_fee),
]:
    print(f"\n  --- {exec_label} ---")
    
    for period_name, mask in [
        ("Full Sample", slice(None)),
        ("2025 (Train)", valid['event_date'] < '2026-01-01'),
        ("2026 (Holdout)", valid['event_date'] >= '2026-01-01'),
    ]:
        sub = valid.iloc[mask] if isinstance(mask, slice) else valid[mask]
        
        # Buy YES on rank 1 at ask
        buy = sub[sub['rank'] == 1].copy()
        buy['gross_pnl'] = buy.apply(
            lambda r: (1 - r['t24h_yes_ask']) if r['kalshi_won'] == 1 else -r['t24h_yes_ask'], axis=1
        )
        buy['fee'] = buy['t24h_yes_ask'].apply(fee_fn)
        buy['net_pnl'] = buy['gross_pnl'] - buy['fee']
        
        # Buy NO on ranks 3+ at bid
        sell = sub[sub['rank'] >= 3].copy()
        sell['gross_pnl'] = sell.apply(
            lambda r: r['t24h_yes_bid'] if r['kalshi_won'] == 0 else -(1 - r['t24h_yes_bid']), axis=1
        )
        # For buy NO: fee on the NO transaction. NO price = 1 - YES_bid
        # But fee is based on the contract price which is (1 - YES_bid) when buying NO
        # Actually simpler: when buying NO, the fee is on the NO position
        # NO price = 1 - YES_bid. Fee = 0.07 * NO_price * (1 - NO_price)
        # But actually the fee on the transaction is at the execution price.
        # For buying NO (selling YES): the trade price is (1 - YES_bid)
        # So: NO_price_executed = 1 - YES_bid
        # fee = 0.07 * NO_price * (1 - NO_price) = 0.07 * (1-YES_bid) * YES_bid
        # Which is SYMMETRIC: fee on buying NO at (1-bid) = fee on buying YES at bid!
        sell['fee'] = sell['t24h_yes_bid'].apply(fee_fn)
        sell['net_pnl'] = sell['gross_pnl'] - sell['fee']
        
        # Combined
        combined = pd.concat([buy['net_pnl'], sell['net_pnl']])
        n = len(combined)
        total = combined.sum()
        mean_n = combined.mean()
        std_n = combined.std()
        sharpe = mean_n / std_n * np.sqrt(365) if std_n > 0 else 0
        win = (combined > 0).mean()
        t, p = stats.ttest_1samp(combined, 0)
        
        total_fees = buy['fee'].sum() + sell['fee'].sum()
        total_gross = buy['gross_pnl'].sum() + sell['gross_pnl'].sum()
        
        print(f"    {period_name:20s}: N={n:4d}  "
              f"Gross=${total_gross*100:+8.2f}  Fees=${total_fees*100:.2f}  "
              f"Net=${total*100:+8.2f}  Sharpe={sharpe:+.2f}  "
              f"WR={win:.1%}  p={p:.4f} {'*' if p < 0.05 else ''}")

# Also test: Buy YES rank 1, Buy NO rank 3 (1+1 legs) vs Buy YES rank 1, Buy NO rank 3+4 (1+2 legs)
print(f"\n\n  --- COMPARING LEG COUNTS (Maker fees) ---")
for buy_rank, sell_min_rank, label in [(1, 3, "Buy R1, Sell R3+"), (1, 4, "Buy R1, Sell R4+"), (1, 3, "Buy R1, Sell R3 only")]:
    buy = valid[valid['rank'] == buy_rank].copy()
    buy['gross'] = buy.apply(lambda r: (1 - r['t24h_yes_ask']) if r['kalshi_won'] == 1 else -r['t24h_yes_ask'], axis=1)
    buy['fee'] = buy['t24h_yes_ask'].apply(maker_fee)
    
    if sell_min_rank == 3 and label == "Buy R1, Sell R3 only":
        sell = valid[valid['rank'] == 3].copy()
    else:
        sell = valid[valid['rank'] >= sell_min_rank].copy()
    
    sell['gross'] = sell.apply(lambda r: r['t24h_yes_bid'] if r['kalshi_won'] == 0 else -(1 - r['t24h_yes_bid']), axis=1)
    sell['fee'] = sell['t24h_yes_bid'].apply(maker_fee)
    
    combined = pd.concat([buy['gross'] - buy['fee'], sell['gross'] - sell['fee']])
    total = combined.sum()
    mean_n = combined.mean()
    sharpe = mean_n / combined.std() * np.sqrt(365) if combined.std() > 0 else 0
    t, p = stats.ttest_1samp(combined, 0)
    print(f"    {label:25s}: N={len(combined):4d}  Net=${total*100:+8.2f}  Sharpe={sharpe:+.2f}  p={p:.4f}")

# HOWEVER: the paper says makers paid NO fees pre-2025
# If we're executing as makers, and fees changed in 2025...
# Let me check what the paper says about fee timing
print(f"\n\n  --- NOTE: Pre-2025 makers paid NO fees ---")
print(f"  The Bürgi paper states 'pre-2025: Makers pay nothing'")
print(f"  Our data is Feb 2025 - Apr 2026 (mostly post-fee-change)")
print(f"  If fees changed during our sample period, we need to account for that")
