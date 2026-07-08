import pandas as pd
import numpy as np
from pathlib import Path

ROOT = Path("E:/Projects/kalshi_weather_agent_loops")

print("=" * 70)
print("ROBUSTNESS CHECKS — KXHIGH Cross-Market Range-Filtered EV")
print("=" * 70)

# Load all three city trade logs
city_pnls = {}
for station in ['KMDW', 'KSFO', 'KLAX']:
    tdf = pd.read_csv(ROOT / f"strategies/diurnal_range_arbitrage/trade_log_{station}.csv")
    city_pnls[station] = tdf['pnl_maker'].values
    
print(f"\nCombined results:")
all_pnl = np.concatenate(list(city_pnls.values()))
total = all_pnl.sum()
total_n = len(all_pnl)
print(f"  Total trades: {total_n}")
print(f"  Total PnL: ${total:+.2f}")
print(f"  Avg/trade: ${total/total_n:+.4f}")
print(f"  WR: {(all_pnl > 0).mean()*100:.1f}%")

# 1. Placebo test: shuffle PnL
np.random.seed(42)
n_perm = 1000
null_pnl = []
for i in range(n_perm):
    np.random.shuffle(all_pnl)
    null_pnl.append(all_pnl.sum())
null_pnl = np.array(null_pnl)

p_combined = (null_pnl >= total).mean()
print(f"  Permutation p={p_combined:.4f}")
print(f"  Null: ${null_pnl.mean():+.2f} +/- ${null_pnl.std():+.2f}")

# 2. Per-city permutation
for station, pnl in city_pnls.items():
    true = pnl.sum()
    null = []
    for i in range(500):
        np.random.shuffle(pnl)
        null.append(pnl.sum())
    null = np.array(null)
    p = (null >= true).mean()
    print(f"  {station}: {len(pnl)} trades, ${true:+.2f}, p={p:.4f}")

# 3. Time-split test (first half vs second half)
print(f"\n--- Time Split ---")
for station, pnl in city_pnls.items():
    n = len(pnl)
    h1 = pnl[:n//2].sum()
    h2 = pnl[n//2:].sum()
    print(f"  {station}: H1=${h1:+.2f}, H2=${h2:+.2f}")

# 4. Direction breakdown
print(f"\n--- Direction Breakdown ---")
for station, pnl in city_pnls.items():
    tdf = pd.read_csv(ROOT / f"strategies/diurnal_range_arbitrage/trade_log_{station}.csv")
    buys = tdf[tdf['direction'] == 'BUY']['pnl_maker'].sum()
    sells = tdf[tdf['direction'] == 'SELL']['pnl_maker'].sum()
    print(f"  {station}: BUY=${buys:+.2f}, SELL=${sells:+.2f}")

# 5. Range delta sign breakdown
print(f"\n--- Range Delta Sign Breakdown ---")
for station in ['KMDW', 'KSFO', 'KLAX']:
    tdf = pd.read_csv(ROOT / f"strategies/diurnal_range_arbitrage/trade_log_{station}.csv")
    pos = tdf[tdf['range_delta'] > 0]['pnl_maker'].sum()
    neg = tdf[tdf['range_delta'] < 0]['pnl_maker'].sum()
    zero = tdf[tdf['range_delta'] == 0]['pnl_maker'].sum()
    print(f"  {station}: pos_delta=${pos:+.2f}, neg_delta=${neg:+.2f}, zero=${zero:+.2f}")

# 6. Placebo: reversed signals
print(f"\n--- Placebo: Reversed Signals ---")
all_pnl_rev = -1 * all_pnl
rev_total = all_pnl_rev.sum()
print(f"  Reversed PnL: ${rev_total:+.2f}")
np.random.seed(42)
null_rev = []
for i in range(500):
    np.random.shuffle(all_pnl_rev)
    null_rev.append(all_pnl_rev.sum())
null_rev = np.array(null_rev)
p_rev = (null_rev >= rev_total).mean()
print(f"  Reversed perm p={p_rev:.4f}")
print(f"  Note: if strategy+symmetric reverse sum ~0, no systematic bias")
print(f"  Combined sum: ${total + rev_total:+.2f}")

# 7. Key finding: KMDW alone
print(f"\n--- Key Signal: KMDW Chicago (strongest) ---")
kx_mdw = pd.read_csv(ROOT / f"strategies/diurnal_range_arbitrage/trade_log_KMDW.csv")
print(f"  KMDW KXHIGH trades: {len(kx_mdw)}")
print(f"  PnL: ${kx_mdw['pnl_maker'].sum():+.2f}")
print(f"  WR: {kx_mdw['pnl_maker'].gt(0).mean()*100:.1f}%")
print(f"  Avg/trade: ${kx_mdw['pnl_maker'].mean():+.4f}")

# 8. High-range-delta only (top quartile)
print(f"\n--- High Range Delta (top 25%) vs Low (bottom 25%) ---")
for station in ['KMDW', 'KSFO', 'KLAX']:
    tdf = pd.read_csv(ROOT / f"strategies/diurnal_range_arbitrage/trade_log_{station}.csv")
    tdf['abs_delta'] = tdf['range_delta'].abs()
    high = tdf[tdf['abs_delta'] > tdf['abs_delta'].quantile(0.75)]
    low = tdf[tdf['abs_delta'] <= tdf['abs_delta'].quantile(0.25)]
    mid = tdf[(tdf['abs_delta'] > tdf['abs_delta'].quantile(0.25)) & (tdf['abs_delta'] <= tdf['abs_delta'].quantile(0.75))]
    print(f"  {station}: high_delta={len(high)} trades ${high['pnl_maker'].sum():+.2f}, "
          f"mid={len(mid)} trades ${mid['pnl_maker'].sum():+.2f}, "
          f"low={len(low)} trades ${low['pnl_maker'].sum():+.2f}")

print("\n" + "=" * 70)
print("ROBUSTNESS CHECKS COMPLETE")
print("=" * 70)
