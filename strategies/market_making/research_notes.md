# Market Making Research — Kalshi Weather Markets

## Status: Preliminary / Data Required

Started: 2026-07-05

This folder will contain research into market making strategies for Kalshi weather markets.

## What We Know

### Existing Prior Work Reviewed
- **spread_capture/src/spread_analysis.py**: Analyzes multi-snapshot data in KXHIGHLAX T-24h dataset.
  - Most bracket-date combos have only 1 snapshot → intraday spread capture infeasible with current data
  - Would need higher-frequency data (minute-level or tick-level)
- **volume_liquidity_analysis/src/volume_analysis.py**: Tests whether volume predicts mispricing in LAX.
  - Focuses on maker fee structure (0.25 × 0.07 × price × (1-price))
  - Uses bracket ranking by midpoint to find tail mispricing

### What We Need

Per RESEARCH_DIRECTIONS.md and user's explicit request:

**Higher-frequency data:**
1. Tick-level or minutely snapshots of the Kalshi order book (not just T-24h snapshots)
2. Bid/ask sizes, order book depth, trade flow
3. Time-stamped trade data (not just market snapshot)

**API access:**
4. Live WebSocket order book monitoring
5. Maker/taker fee schedule

## Starter Projects (Even Without Live Data)

1. **Simulated MM**: Use T-24h snapshots as if you could have quoted at those prices
2. **Spread dynamics study**: How does bid-ask spread vary by city, time-to-close, volume?
3. **Order book imbalance**: Study relationship between imbalance and subsequent price moves
4. **Spread capture backtest**: Buy bid, sell ask, hold to settlement — what's the return?

## Data Sources (available now)
- `data/raw/kalshi_1min/` — merged 1-min Kalshi data for KXHIGH cities
- `data/raw/KXLOWT*_prices.csv` — LOWT data (multi-snapshot per event)

## To Proceed
Ask the user for:
1. Higher-frequency Kalshi data (tick-level or minutely snapshots)
2. API credentials for live order book monitoring
3. Any existing market making notes

## References
- RESEARCH_DIRECTIONS.md section 2
- spread_capture strategy analysis
