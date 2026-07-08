"""Debug LOWT EV pipeline for one event."""
import pandas as pd
import numpy as np
from scipy import stats

# Load hourly ensemble for KMDW
hourly = pd.read_csv('E:/Projects/kalshi_weather_agent_loops/data/external/ensemble_hourly/ensemble_KMDW_hourly.csv')
hourly['date'] = pd.to_datetime(hourly['date']).dt.date
daily_min = hourly.groupby('date').agg({
    'temp_gfs_seamless_f': 'min',
    'temp_icon_global_f': 'min',
    'temp_gem_global_f': 'min',
}).reset_index()
daily_min.columns = ['date', 'gfs_min_f', 'icon_min_f', 'gem_min_f']

# Event: 2026-05-23
row = daily_min[daily_min['date'] == pd.Timestamp('2026-05-23').date()]
print('2026-05-23 raw hourly min forecast:')
print(f'  GFS: {row["gfs_min_f"].values[0]:.1f}F')
print(f'  ICON: {row["icon_min_f"].values[0]:.1f}F')
print(f'  GEM: {row["gem_min_f"].values[0]:.1f}F')

c = {'gfs': 0.4958, 'icon': 0.3609, 'gem': 0.1386, 'intercept': -0.23}
pred = c['gfs'] * row['gfs_min_f'].values[0] + c['icon'] * row['icon_min_f'].values[0] + c['gem'] * row['gem_min_f'].values[0] + c['intercept']
print(f'  Ridge pred: {pred:.1f}F')

sigma = 2.24
actual = 55.0

print(f'\nEnsemble mu={pred:.1f}F, sigma={sigma:.1f}F')
print(f'Actual min temp: {actual}F')
print()

brackets = [
    ('B48.5', 'between', 48, 49, 0.0100),
    ('B50.5', 'between', 50, 51, 0.0200),
    ('B52.5', 'between', 52, 53, 0.0450),
    ('B54.5', 'between', 54, 55, 0.2750),
    ('T55',   'greater', 55, None, 0.6300),
    ('T48',   'less', None, 48, 0.0050),
]

print('Bracket EV (corrected P(hit) formula):')
print(f'{"Ticker":6s} {"P(hit)":>8s} {"Price":>6s} {"EV":>8s} {"|EV|":>6s} {"Action":>8s}')
for ticker, st, floor, cap, price in brackets:
    if st == 'between':
        p_hit = stats.norm.cdf(cap, pred, sigma) - stats.norm.cdf(floor, pred, sigma)
    elif st == 'greater':
        # LOWT: T55 means temp >= 55. P(hit) = 1 - CDF(55)
        p_hit = 1 - stats.norm.cdf(floor, pred, sigma)
    elif st == 'less':
        p_hit = stats.norm.cdf(cap, pred, sigma)
    
    ev = p_hit - price
    abs_ev = abs(ev)
    action = 'BUY' if ev > 0 else 'SELL'
    print(f'{ticker:6s} {p_hit:8.4f} ${price:.3f} {ev:8.4f} {abs_ev:6.4f} {action:8s}')

# The issue: the ensemble pred is way off. Let's check what ACTUALLY happened.
# actual=55, so the correct bracket is B54.5 ([54,55]) which pays.
# The ensemble says pred=50.3F, meaning it thinks min temp will be ~50F.
# At temp=50F, the most likely bracket is B50.5 or B48.5.
# 
# The market priced B54.5 at $0.275. If the ensemble thinks P(hit) for B54.5 is only ~4%,
# then EV = 0.04 - 0.275 = -0.235 = we should SELL B54.5.
# But actual=55 and B54.5 pays! So SELLING loses $0.275.
# 
# REVERSE: what if we BUY the bracket the ensemble says is most likely?
# B48.5: P(hit)=0.24, price=0.01 → EV=+0.23 → BUY. But actual=55, B48.5 doesn't pay → lose $0.01.
# B50.5: P(hit)=0.35, price=0.02 → EV=+0.33 → BUY. But actual=55, B50.5 doesn't pay → lose $0.02.
# 
# The ensemble was wrong! For this event, the ensemble was 5F off.
# This is a case where the ensemble MAE of 1.6F means 1.6F on average, 
# but individual events can be off by 5F.
#
# The broader question: Is the ensemble's error correlated with the market's error?
# If both are wrong in the same direction, no edge. If they're wrong in different directions, there's an edge.
