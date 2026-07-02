"""
cross_city_volatility.py
========================
Run the volatility curve trade (Buy R1, Sell R3+) across all 20 cities
in the multi-city dataset. Test both maker and taker execution at
correct Kalshi fee levels.

Output: JSON summary per city + aggregate results.
"""

import pandas as pd
import numpy as np
from pathlib import Path
from scipy import stats
import json, sys

ROOT = Path(__file__).parent.parent.parent.parent  # goes up to project root
DATA = ROOT / "data" / "processed"
OUT = ROOT / "strategies" / "cross_city_validation"

# Load multi-city dataset
df = pd.read_csv(DATA / "kalshi_allcities_t24h_2026_with_ground_truth.csv")
df['event_date'] = pd.to_datetime(df['event_date'])

def maker_fee(price):
    """Kalshi maker fee: 25% of 7% of price*(1-price)"""
    return 0.25 * 0.07 * price * (1 - price)

def taker_fee(price):
    """Kalshi taker fee: 7% of price*(1-price)"""
    return 0.07 * price * (1 - price)

def run_city(city_name):
    sub = df[df['city'] == city_name].copy()
    if len(sub) < 100:
        return None
    
    events = sub['event_date'].nunique()
    
    # Rank brackets within each event by midpoint price (highest = rank 1 = most likely)
    def rank_brackets(group):
        group = group.sort_values('t24h_midpoint', ascending=False)
        group['rank'] = range(1, len(group) + 1)
        return group
    
    sub = sub.groupby('event_date', group_keys=False).apply(rank_brackets)
    sub['won'] = (sub['result'] == 'yes').astype(int)
    
    results = {}
    
    # --- Vol Trade: Buy R1, Sell R3+ ---
    for exec_label, use_bid, use_ask, fee_fn in [
        ("maker", False, True, maker_fee),   # buy at ask (maker)
        ("taker", True, False, taker_fee),   # buy at ask_taker = ask (worst case)
    ]:
        buy_r1 = sub[sub['rank'] == 1].copy()
        sell_r3plus = sub[sub['rank'] >= 3].copy()
        
        # Buy R1 (YES): pay premium, win = 1 - premium
        if exec_label == "maker":
            buy_r1['entry_price'] = buy_r1['t24h_yes_ask']
        else:
            buy_r1['entry_price'] = buy_r1['t24h_yes_ask']
        
        buy_r1['pnl'] = buy_r1.apply(
            lambda r: (1 - r['entry_price']) - maker_fee(r['entry_price']) if r['won'] == 1 
            else -r['entry_price'] - maker_fee(r['entry_price']),
            axis=1
        ) if exec_label == "maker" else buy_r1.apply(
            lambda r: (1 - r['entry_price']) - taker_fee(r['entry_price']) if r['won'] == 1
            else -r['entry_price'] - taker_fee(r['entry_price']),
            axis=1
        )
        
        # Sell R3+ (sell YES = buy NO): collect premium, win = premium when NO wins
        if exec_label == "maker":
            sell_r3plus['entry_price'] = sell_r3plus['t24h_yes_bid']  # sell at bid (maker)
        else:
            sell_r3plus['entry_price'] = sell_r3plus['t24h_yes_bid']
        
        sell_r3plus['pnl'] = sell_r3plus.apply(
            lambda r: r['entry_price'] - maker_fee(r['entry_price']) if r['won'] == 0
            else -(1 - r['entry_price']) - maker_fee(r['entry_price']),
            axis=1
        ) if exec_label == "maker" else sell_r3plus.apply(
            lambda r: r['entry_price'] - taker_fee(r['entry_price']) if r['won'] == 0
            else -(1 - r['entry_price']) - taker_fee(r['entry_price']),
            axis=1
        )
        
        combined = pd.concat([buy_r1['pnl'], sell_r3plus['pnl']])
        
        total_pnl = combined.sum()
        n_legs = len(combined)
        avg_pnl = combined.mean()
        std_pnl = combined.std()
        sharpe = avg_pnl / std_pnl * np.sqrt(365) if std_pnl > 0 else 0.0
        t_stat, p_val = stats.ttest_1samp(combined, 0)
        win_rate = (combined > 0).mean()
        
        # Separate buy/sell stats
        buy_pnl = buy_r1['pnl']
        sell_pnl = sell_r3plus['pnl']
        buy_sum = buy_pnl.sum()
        sell_sum = sell_pnl.sum()
        
        results[exec_label] = {
            'n_legs': n_legs,
            'gross_pnl_cents': round(total_pnl * 100, 2),
            'buy_pnl_cents': round(buy_sum * 100, 2),
            'sell_pnl_cents': round(sell_sum * 100, 2),
            'sharpe': round(sharpe, 3),
            'p_value': round(p_val, 4),
            'win_rate': round(win_rate, 4),
            'avg_pnl_cents_per_leg': round(avg_pnl * 100, 3),
        }
    
    # --- R1 only (buy the most likely bracket) ---
    for exec_label, fee_fn in [("maker", maker_fee), ("taker", taker_fee)]:
        r1 = sub[sub['rank'] == 1].copy()
        if exec_label == "maker":
            r1['entry'] = r1['t24h_yes_ask']
        else:
            r1['entry'] = r1['t24h_yes_ask']
        
        r1['pnl'] = r1.apply(
            lambda r: (1 - r['entry']) - fee_fn(r['entry']) if r['won'] == 1
            else -r['entry'] - fee_fn(r['entry']),
            axis=1
        )
        
        total = r1['pnl'].sum()
        n = len(r1)
        avg = r1['pnl'].mean()
        std = r1['pnl'].std()
        sh = avg / std * np.sqrt(365) if std > 0 else 0
        t, p = stats.ttest_1samp(r1['pnl'], 0)
        
        results[f'r1_only_{exec_label}'] = {
            'n_events': n,
            'pnl_cents': round(total * 100, 2),
            'sharpe': round(sh, 3),
            'p_value': round(p, 4),
            'win_rate': round((r1['pnl'] > 0).mean(), 4),
        }
    
    # --- Vol Trade: Buy R1, Sell R4+ (deeper tails) ---
    buy_r1 = sub[sub['rank'] == 1].copy()
    sell_r4plus = sub[sub['rank'] >= 4].copy()
    
    buy_r1['pnl_maker'] = buy_r1.apply(
        lambda r: (1 - r['t24h_yes_ask']) - maker_fee(r['t24h_yes_ask']) if r['won'] == 1
        else -r['t24h_yes_ask'] - maker_fee(r['t24h_yes_ask']), axis=1
    )
    sell_r4plus['pnl_maker'] = sell_r4plus.apply(
        lambda r: r['t24h_yes_bid'] - maker_fee(r['t24h_yes_bid']) if r['won'] == 0
        else -(1 - r['t24h_yes_bid']) - maker_fee(r['t24h_yes_bid']), axis=1
    )
    
    comb = pd.concat([buy_r1['pnl_maker'], sell_r4plus['pnl_maker']])
    total_pnl = comb.sum()
    avg_pnl = comb.mean()
    std_pnl = comb.std()
    sh = avg_pnl / std_pnl * np.sqrt(365) if std_pnl > 0 else 0
    t, p = stats.ttest_1samp(comb, 0)
    
    results['vol_r1_sell_r4_maker'] = {
        'n_legs': len(comb),
        'pnl_cents': round(total_pnl * 100, 2),
        'sharpe': round(sh, 3),
        'p_value': round(p, 4),
    }
    
    return {
        'city': city_name,
        'nws_station': sub['nws_station'].iloc[0],
        'series_ticker': sub['series_ticker'].iloc[0],
        'events': events,
        'total_brackets': len(sub),
        'results': results,
    }

# Run all cities
cities = sorted(df['city'].unique())
all_results = []

for city in cities:
    result = run_city(city)
    if result:
        all_results.append(result)
        r = result['results']
        m = r.get('maker', {})
        t = r.get('taker', {})
        print(f"{city:20s} | events={result['events']:3d} | brackets={result['total_brackets']:4d}")
        print(f"  Maker:  N={m.get('n_legs',0):4d}  PnL=${m.get('gross_pnl_cents',0)/100:+8.2f}  Sharpe={m.get('sharpe',0):+5.2f}  p={m.get('p_value',1):.4f}")
        print(f"  Taker:  N={t.get('n_legs',0):4d}  PnL=${t.get('gross_pnl_cents',0)/100:+8.2f}  Sharpe={t.get('sharpe',0):+5.2f}  p={t.get('p_value',1):.4f}")
        print(f"  R1+Buy: N={r.get('r1_only_maker',{}).get('n_events',0):4d}  PnL=${r.get('r1_only_maker',{}).get('pnl_cents',0)/100:+8.2f}  Sharpe={r.get('r1_only_maker',{}).get('sharpe',0):+5.2f}")
        print()

# Save results
OUT.mkdir(parents=True, exist_ok=True)
with open(OUT / 'cross_city_results.json', 'w') as f:
    json.dump(all_results, f, indent=2)

# --- Aggregate across cities ---
print("=" * 70)
print("AGGREGATE RESULTS")
print("=" * 70)

maker_pnls = [r['results']['maker']['gross_pnl_cents']/100 for r in all_results if 'maker' in r['results']]
taker_pnls = [r['results']['taker']['gross_pnl_cents']/100 for r in all_results if 'taker' in r['results']]
sharpe_m = [r['results']['maker']['sharpe'] for r in all_results if 'maker' in r['results']]
sharpe_t = [r['results']['taker']['sharpe'] for r in all_results if 'taker' in r['results']]

print(f"\nMaker executions across {len(maker_pnls)} cities:")
print(f"  Total PnL: ${sum(maker_pnls):+.2f}")
print(f"  Mean PnL per city: ${np.mean(maker_pnls):+.2f}")
print(f"  Median PnL per city: ${np.median(maker_pnls):+.2f}")
print(f"  Std PnL per city: ${np.std(maker_pnls):+.2f}")
print(f"  Mean Sharpe: {np.mean(sharpe_m):+.3f}")
print(f"  Median Sharpe: {np.median(sharpe_m):+.3f}")
print(f"  Positive PnL cities: {sum(1 for p in maker_pnls if p > 0)}/{len(maker_pnls)}")
print(f"  Positive Sharpe cities: {sum(1 for s in sharpe_m if s > 0)}/{len(sharpe_m)}")

print(f"\nTaker executions across {len(taker_pnls)} cities:")
print(f"  Total PnL: ${sum(taker_pnls):+.2f}")
print(f"  Mean PnL per city: ${np.mean(taker_pnls):+.2f}")
print(f"  Median PnL per city: ${np.median(taker_pnls):+.2f}")
print(f"  Mean Sharpe: {np.mean(sharpe_t):+.3f}")
print(f"  Median Sharpe: {np.median(sharpe_t):+.3f}")
print(f"  Positive PnL cities: {sum(1 for p in taker_pnls if p > 0)}/{len(taker_pnls)}")

# Distribution test: is mean maker PnL > 0?
t_stat, p_val = stats.ttest_1samp(maker_pnls, 0)
print(f"\n  H0: Mean city PnL = 0 -> t={t_stat:.3f}, p={p_val:.4f}")
print(f"  Significant at 5%: {'YES' if p_val < 0.05 else 'NO'}")

# Save aggregate
agg = {
    'n_cities': len(all_results),
    'maker_total_pnl': round(sum(maker_pnls), 2),
    'maker_mean_pnl': round(np.mean(maker_pnls), 2),
    'maker_median_pnl': round(np.median(maker_pnls), 2),
    'maker_mean_sharpe': round(np.mean(sharpe_m), 3),
    'maker_median_sharpe': round(np.median(sharpe_m), 3),
    'maker_positive_cities': sum(1 for p in maker_pnls if p > 0),
    'maker_p_value': round(p_val, 4),
    'taker_total_pnl': round(sum(taker_pnls), 2),
    'taker_mean_pnl': round(np.mean(taker_pnls), 2),
    'taker_median_pnl': round(np.median(taker_pnls), 2),
    'taker_mean_sharpe': round(np.mean(sharpe_t), 3),
    'taker_median_sharpe': round(np.median(sharpe_t), 3),
    'taker_positive_cities': sum(1 for p in taker_pnls if p > 0),
}

with open(OUT / 'aggregate_results.json', 'w') as f:
    json.dump(agg, f, indent=2)

print(f"\nSaved to {OUT / 'cross_city_results.json'}")
print(f"Saved to {OUT / 'aggregate_results.json'}")
