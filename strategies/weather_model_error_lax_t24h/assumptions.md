# Assumptions

- T-24h Kalshi bid/ask snapshots are the relevant market price input.
- `t24h_midpoint` is acceptable for market-implied moments during research, but PnL must use realistic bid/ask/fill assumptions.
- ACIS KLAX daily maximum temperature is the settlement-compatible ground truth proxy.
- Precipitation features must be lagged so same-day precipitation is not leaked.
- METAR-derived features must be timestamp-aligned to only use observations available before the trading decision.
- Open-Meteo forecast features must represent information available before the T-24h decision time.
- NDBC buoy 46025 is an imperfect but useful offshore SST proxy for the LAX marine-layer regime.
- Any live trading or deployment requires explicit authorization.
