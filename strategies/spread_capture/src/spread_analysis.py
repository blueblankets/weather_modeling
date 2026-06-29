"""
spread_capture.py
==================
Test whether we can capture the bid/ask spread on Kalshi.

Check if the dataset has multi-snapshot data that would let us
see intraday price movements.
"""
import pandas as pd
import numpy as np
from pathlib import Path

ROOT = Path(__file__).parent.parent.parent.parent
RAW = ROOT / "strategies" / "weather_model_error_lax_t24h" / "data" / "raw"

df1 = pd.read_csv(RAW / "kalshi_lax_t24h_prices.csv")
df2 = pd.read_csv(RAW / "kalshi_lax_t24h_prices_2026.csv")
df = pd.concat([df1, df2], ignore_index=True)

df['event_date'] = pd.to_datetime(df['event_date'])
df['candle_ts_utc'] = pd.to_datetime(df['candle_ts_utc'], errors='coerce')

# How many brackets have multiple snapshots?
snap_counts = df.groupby(['event_date', 'bracket_ticker']).agg(
    n_snapshots=('candle_ts_utc', 'nunique')
).reset_index()

multi = snap_counts[snap_counts['n_snapshots'] > 1]
print(f'Total bracket-date combos: {len(snap_counts)}')
print(f'With multiple snapshots: {len(multi)} ({len(multi)/len(snap_counts)*100:.1f}%)')
print()

# Show sample of multi-snapshot data
if len(multi) > 0:
    sample = df.merge(multi.head(3)[['event_date', 'bracket_ticker']], on=['event_date', 'bracket_ticker'])
    for (ed, bt), grp in sample.groupby(['event_date', 'bracket_ticker']):
        print(f'{ed.date()} {bt}:')
        for _, r in grp.iterrows():
            print(f'  ts={r["candle_ts_utc"]} mid={r["t24h_midpoint"]} bid={r["t24h_yes_bid"]} ask={r["t24h_yes_ask"]}')

# What about the hours_from_close field?
print(f'\nhours_from_close distribution:')
hfc = df['hours_from_close'].dropna().unique()
print(f'  Unique values: {sorted(hfc)[:20]}')
print(f'  Most common: {df["hours_from_close"].value_counts().head(10).to_dict()}')
