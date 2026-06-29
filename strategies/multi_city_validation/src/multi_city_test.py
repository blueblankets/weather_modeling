"""
multi_city_validation.py
========================
Test the volume-filtered microstructure strategy on KXHIGHNY data
collected from the historical collector.

This is the first out-of-sample test of the strategy on a different city.
"""
import pandas as pd
import numpy as np
from pathlib import Path
from scipy import stats
import json

ROOT = Path(__file__).parent.parent.parent.parent
RAW = ROOT / "data" / "raw"
OUT = ROOT / "strategies" / "multi_city_validation"

def maker_fee(price):
    return 0.25 * 0.07 * price * (1 - price)

def test_city(series, label):
    path = RAW / f"{series}_historical.csv"
    if not path.exists():
        print(f"{label}: no data file")
        return None
    
    df = pd.read_csv(path)
    
    # Clean
    df['event_date'] = pd.to_datetime(df['event_date'])
    df['kalshi_won'] = (df['result'] == 'yes').astype(int)
    for c in ['yes_bid', 'yes_ask', 'yes_mid', 'volume_fp', 'no_bid', 'no_ask']:
        if c in df.columns:
            df[c] = pd.to_numeric(df[c], errors='coerce')
    
    # Use yes_mid as proxy for t24h_midpoint if available
    if 'yes_mid' in df.columns:
        df['midpoint'] = df['yes_mid']
    else:
        df['midpoint'] = (df['yes_bid'] + df['yes_ask']) / 2
    
    df = df.dropna(subset=['midpoint', 'kalshi_won'])
    
    # Volume — use volume_fp as proxy for total_volume
    if 'volume_fp' in df.columns:
        df['volume'] = df['volume_fp']
    else:
        df['volume'] = 1  # default
    
    if len(df) < 50:
        print(f"{label}: only {len(df)} rows — insufficient")
        return None
    
    # Rank brackets
    def rank_brackets(group):
        group = group.sort_values('midpoint', ascending=False)
        group['rank'] = range(1, len(group) + 1)
        return group
    
    df = df.groupby('event_date', group_keys=False).apply(rank_brackets)
    low_vol = df['volume'] <= df['volume'].median()
    
    print(f"\n{'=' * 60}")
    print(f"{label} — {len(df)} rows, {df['event_date'].nunique()} dates")
    print(f"=" * 60)
    
    # Test: vol trade (Buy R1, Sell R3+), low volume
    for cond_name, vmask in [
        ("All volume", slice(None)),
        ("Low volume", low_vol),
        ("High volume", ~low_vol),
    ]:
        sub = df.iloc[vmask] if isinstance(vmask, slice) else df[vmask]
        if len(sub) < 10:
            continue
        
        buy = sub[sub['rank'] == 1].copy()
        sell = sub[sub['rank'] >= 3].copy()
        
        # Use yes_ask for buy, yes_bid for sell (maker execution)
        if 'yes_ask' in buy.columns:
            buy['net'] = buy.apply(lambda r: (1 - r['yes_ask']) if r['kalshi_won'] == 1 else -r['yes_ask'], axis=1) - buy['yes_ask'].apply(maker_fee)
        else:
            continue
        
        if 'yes_bid' in sell.columns:
            sell['net'] = sell.apply(lambda r: r['yes_bid'] if r['kalshi_won'] == 0 else -(1 - r['yes_bid']), axis=1) - sell['yes_bid'].apply(maker_fee)
        else:
            continue
        
        combined = pd.concat([buy['net'], sell['net']])
        total = combined.sum()
        mean_n = combined.mean()
        sh = mean_n / combined.std() * np.sqrt(365) if combined.std() > 0 else 0
        t, p = stats.ttest_1samp(combined, 0)
        sig = '*' if p < 0.05 else '. ' if p < 0.10 else '  '
        print(f"  {cond_name:25s}: N={len(combined):4d}  Net=${total*100:+8.2f}  Sharpe={sh:+.2f}  p={p:.4f}{sig}")
    
    # Also test: buy NO on longshots (|z| >= 1.5) low volume
    # Need mu_k/sigma_k — not in historical data, skip for now
    # Instead test: buy NO on rank 4 (deep longshots), low volume
    print(f"\n  Sub-strategies (low volume only):")
    for s_label, s_buy_r, s_sell_r in [
        ("Buy R1, Sell R4+", 1, 4),
        ("Buy R1-2, Sell R3+", None, 3),  # complex
        ("Buy NO on Rank 4", None, None),
    ]:
        lv = df[low_vol]
        if s_label == "Buy NO on Rank 4":
            trade = lv[lv['rank'] == 4].copy()
            trade['net'] = trade.apply(lambda r: r['yes_bid'] if r['kalshi_won'] == 0 else -(1 - r['yes_bid']), axis=1) - trade['yes_bid'].apply(maker_fee)
            combined_s = trade['net']
        elif s_buy_r and s_sell_r:
            buy_s = lv[lv['rank'] == s_buy_r].copy()
            sell_s = lv[lv['rank'] >= s_sell_r].copy()
            buy_s['net'] = buy_s.apply(lambda r: (1 - r['yes_ask']) if r['kalshi_won'] == 1 else -r['yes_ask'], axis=1) - buy_s['yes_ask'].apply(maker_fee)
            sell_s['net'] = sell_s.apply(lambda r: r['yes_bid'] if r['kalshi_won'] == 0 else -(1 - r['yes_bid']), axis=1) - sell_s['yes_bid'].apply(maker_fee)
            combined_s = pd.concat([buy_s['net'], sell_s['net']])
        else:
            continue
        
        total_s = combined_s.sum()
        sh_s = combined_s.mean() / combined_s.std() * np.sqrt(365) if combined_s.std() > 0 else 0
        t_s, p_s = stats.ttest_1samp(combined_s, 0)
        print(f"    {s_label:25s}: N={len(combined_s):4d}  Net=${total_s*100:+8.2f}  Sharpe={sh_s:+.2f}  p={p_s:.4f}")

test_city("KXHIGHLAX", "LAX HIGH (historical collector)")
test_city("KXHIGHNY", "NYC HIGH (historical collector)")
