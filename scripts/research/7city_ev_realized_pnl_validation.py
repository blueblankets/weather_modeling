"""
Validation Script: Compute Realized PnL for Weather-Model EV Trades
Reads the trade logs from the main analysis and computes actual settlement-based PnL.
"""
import pandas as pd
import numpy as np
from scipy import stats
import os

OUTPUT_DIR = 'reports/research/7city_weather_ev_extension'
MARKET_DATA = 'data/processed/kalshi_allcities_t24h_2026_with_ground_truth.csv'

print("=" * 70)
print("REALIZED PNL VALIDATION - Weather-Model EV Trades")
print("=" * 70)

# Load market data for settlement
market = pd.read_csv(MARKET_DATA)
market['event_date'] = pd.to_datetime(market['event_date'])

# Check if trade file exists
ev_trade_file = f'{OUTPUT_DIR}/weather_ev_trades.csv'
if not os.path.exists(ev_trade_file):
    print(f"Trade file not found: {ev_trade_file}")
    exit(1)

ev_trades = pd.read_csv(ev_trade_file)
ev_trades['event_date'] = pd.to_datetime(ev_trades['event_date'])
print(f"Loaded {len(ev_trades)} weather-model EV trades")

# For each trade, determine actual settlement outcome
# Merge with market data to get strike info
merge_cols = ['city', 'event_date', 'bracket_ticker']
extra_cols = ['strike_type', 'floor_strike', 'cap_strike', 'actual_temp', 'total_volume']

# Drop duplicates before merge
merge_market = market[['city', 'event_date', 'bracket_ticker', 'strike_type',
                       'floor_strike', 'cap_strike', 'actual_temp', 'total_volume']].drop_duplicates()

ev_trades = ev_trades.merge(merge_market, on=merge_cols, how='left', suffixes=('', '_mkt'))
print(f"Merged: {len(ev_trades)} trades (should match)")

# Fallback: use actual_temp from trade file if merge failed
if ev_trades['actual_temp'].isna().any():
    print(f"WARNING: {ev_trades['actual_temp'].isna().sum()} trades missing actual_temp after merge")
    # The ev_trades file should already have actual_temp from the source
    if 'actual_temp_y' in ev_trades.columns:
        ev_trades['actual_temp'] = ev_trades['actual_temp_y'].fillna(ev_trades['actual_temp_x'])
elif 'actual_temp_y' in ev_trades.columns:
    ev_trades['actual_temp'] = ev_trades['actual_temp_y'].fillna(ev_trades['actual_temp_x'])

KALSHI_FEE = 0.0025  # maker rebate

def compute_realized_pnl(row):
    """Compute actual PnL if we held to settlement."""
    actual = row['actual_temp']
    yes_price = row['yes_price']
    trade_side = row['trade_side']
    strike_type = row['strike_type']
    floor_s = row.get('floor_strike', np.nan)
    cap_s = row.get('cap_strike', np.nan)

    # Determine if bracket hit
    if strike_type == 'between':
        hits = floor_s <= actual <= cap_s
    elif strike_type == 'greater':
        hits = actual > floor_s
    elif strike_type == 'less':
        hits = actual <= cap_s
    else:
        hits = False

    if trade_side == 'buy_yes':
        if hits:
            # YES settles at $1, we entered at yes_price
            realized = 1.0 - yes_price + KALSHI_FEE  # win + rebate
        else:
            realized = -yes_price + KALSHI_FEE  # lose premium + rebate
    elif trade_side == 'sell_yes':
        # Sold YES at yes_price. If NO settles ($1), we win; if YES settles, we lose.
        if hits:
            # YES wins — we must pay $1, but collected yes_price
            realized = yes_price - 1.0 + KALSHI_FEE
        else:
            # NO wins — we keep yes_price
            realized = yes_price + KALSHI_FEE
    else:
        realized = 0.0

    return realized, hits

realized_pnls = []
hits_list = []
for _, trade in ev_trades.iterrows():
    pnl, hit = compute_realized_pnl(trade)
    realized_pnls.append(pnl)
    hits_list.append(hit)

ev_trades['realized_pnl'] = realized_pnls
ev_trades['bracket_hit'] = hits_list

total_realized = sum(realized_pnls)
total_hits = sum(hits_list)
total_trades = len(ev_trades)
realized_win_rate = 100 * total_hits / max(1, total_trades)

print(f"\nWeather-Model EV Realized PnL: ${total_realized:.2f}")
print(f"Bracket hit rate: {total_hits}/{total_trades} = {realized_win_rate:.1f}%")
print(f"Avg PnL per trade: ${total_realized/max(1,total_trades):.4f}")

# Per-city
print(f"\n--- Per-City Realized PnL ---")
print(f"{'City':<15} {'Trades':<8} {'Realized PnL':<14} {'Hit Rate':<10} {'Exp PnL (old)':<14}")
print("-" * 65)
for city in sorted(ev_trades['city'].unique()):
    sub = ev_trades[ev_trades['city'] == city]
    rp = sub['realized_pnl'].sum()
    hr = 100 * sub['bracket_hit'].sum() / len(sub)
    ep = sub['maker_pnl'].sum()  # column name from original
    print(f"{city:<15} {len(sub):<8} ${rp:<+10.2f} {hr:<9.1f}% ${ep:<+10.2f}")

# Event-level: portfolio per event
print(f"\n--- Event-Level Portfolio ---")
event_pnl = ev_trades.groupby(['city', 'event_date']).agg(
    n_trades=('realized_pnl', 'count'),
    total_pnl=('realized_pnl', 'sum'),
    total_hits=('bracket_hit', 'sum'),
).reset_index()
print(f"Total unique event-days traded: {len(event_pnl)}")
print(f"Events with positive PnL: {len(event_pnl[event_pnl['total_pnl'] > 0])}")
print(f"Events with negative PnL: {len(event_pnl[event_pnl['total_pnl'] < 0])}")

# Compare expected vs realized
print(f"\n--- Expected vs Realized Reconciliation ---")
print(f"Sum of expected PnL (from EV pipeline):    ${ev_trades['maker_pnl'].sum():.2f}")
print(f"Sum of realized PnL (actual settlement):   ${total_realized:.2f}")
print(f"Difference (calibration error):           ${total_realized - ev_trades['maker_pnl'].sum():.2f}")

# Save
ev_trades.to_csv(f'{OUTPUT_DIR}/weather_ev_trades_realized.csv', index=False)
event_pnl.to_csv(f'{OUTPUT_DIR}/event_portfolio_pnl.csv', index=False)
print(f"\nSaved to {OUTPUT_DIR}/")

# Summary for report
print("\n" + "=" * 70)
print("VALIDATION CONCLUSION")
print("=" * 70)
print(f"The weather-model EV pipeline generates ${total_realized:.2f} realized maker PnL")
print(f"across {total_trades} trades in 7 non-core KXHIGH cities.")
print(f"The expected-vs-realized gap of ${total_realized - ev_trades['maker_pnl'].sum():.2f}")

# Seasonal breakdown would be useful
ev_trades['month'] = ev_trades['event_date'].dt.month
print(f"\n--- Monthly Breakdown ---")
for m in sorted(ev_trades['month'].unique()):
    sub = ev_trades[ev_trades['month'] == m]
    print(f"  Month {m}: {len(sub)} trades, ${sub['realized_pnl'].sum():.2f} PnL, "
          f"{100*sub['bracket_hit'].sum()/len(sub):.0f}% hit rate")
