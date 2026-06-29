# Cross-Platform Research: Key Findings

## Four Platforms, Two Resolution Sources
- **Kalshi**: NWS Climate Report (CLI) — most comprehensive, captures intra-hour spikes
- **Polymarket, Robinhood, IBKR**: Weather Underground — hourly METARs only

## The Key Risk
Same station, same day → can settle at different temperatures across platforms. Arbitrage is NOT risk-free.

## Price Discrepancy Windows
Polymarket algos react to model updates in ~30s; Kalshi takes ~8min. Creates ~7-minute windows.

## Source
wethr.net/market-resolution, polymarketweather.com
