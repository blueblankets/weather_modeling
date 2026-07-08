import pandas as pd
import numpy as np
from pathlib import Path

ROOT = Path("E:/Projects/kalshi_weather_agent_loops")

# Load combined LOWT EV trades
tdf = pd.read_csv(ROOT / "strategies/diurnal_range_arbitrage/lowt_ev_trades_combined.csv")
print(f'Total trades: {len(tdf)}')
print(f'Total PnL: ${tdf["pnl_maker"].sum():+.2f}')
print(f'WR: {tdf["pnl_maker"].gt(0).mean()*100:.1f}%')
print()

# Permutation test on PnL
np.random.seed(42)
pnl = tdf['pnl_maker'].values
true_pnl = pnl.sum()
n_shuffles = 500
null = []
for i in range(n_shuffles):
    np.random.shuffle(pnl)
    null.append(pnl.sum())
null = np.array(null)

p_val = (null >= true_pnl).mean()
print(f'Permutation test (shuffled PnL):')
print(f'  True PnL: ${true_pnl:+.2f}')
print(f'  Null mean: ${null.mean():+.2f} +/- ${null.std():+.2f}')
print(f'  p-value (one-sided): {p_val:.4f}')
print(f'  Significant at 5%: {p_val < 0.05}')
print()

# Per-city permutation tests
for city in tdf['city'].unique():
    c = tdf[tdf['city'] == city]
    pnl_c = c['pnl_maker'].values
    true_pnl_c = pnl_c.sum()
    null_c = []
    for i in range(500):
        np.random.shuffle(pnl_c)
        null_c.append(pnl_c.sum())
    null_c = np.array(null_c)
    p_c = (null_c >= true_pnl_c).mean()
    print(f'{city:20s}: PnL=${true_pnl_c:+7.2f}, n={len(c):4d}, p={p_c:.4f}')

print()

# KXHIGH cross-market trades
print('KMDW (Chicago) KXHIGH cross-market + KXLOWT breakdown:')
kxhigh_trades = pd.read_csv(ROOT / "strategies/diurnal_range_arbitrage/trade_log_KMDW.csv")
kxl_pnl = kxhigh_trades['pnl_maker'].sum()
print(f'  KXHIGH (range-filtered): {len(kxhigh_trades)} trades, ${kxl_pnl:+.2f} PnL')

lowt_trades = tdf[tdf['station'] == 'KMDW']
lwt_pnl = lowt_trades['pnl_maker'].sum()
print(f'  KXLOWT (min-temp EV):   {len(lowt_trades)} trades, ${lwt_pnl:+.2f} PnL')
print(f'  COMBINED:               {len(kxhigh_trades)+len(lowt_trades)} trades, ${kxl_pnl+lwt_pnl:+.2f} PnL')

# KXHIGH permutation test
np.random.seed(42)
pnl_kx = kxhigh_trades['pnl_maker'].values
true_kx = pnl_kx.sum()
null_kx = []
for i in range(500):
    np.random.shuffle(pnl_kx)
    null_kx.append(pnl_kx.sum())
null_kx = np.array(null_kx)
p_kx = (null_kx >= true_kx).mean()
print(f'  KXHIGH perm test p={p_kx:.4f}')

# LOWT permutation test
pnl_lw = lowt_trades['pnl_maker'].values
true_lw = pnl_lw.sum()
null_lw = []
for i in range(500):
    np.random.shuffle(pnl_lw)
    null_lw.append(pnl_lw.sum())
null_lw = np.array(null_lw)
p_lw = (null_lw >= true_lw).mean()
print(f'  KXLOWT perm test p={p_lw:.4f}')
