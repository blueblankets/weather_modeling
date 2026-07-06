# Market Making Strategy

## Hypothesis

The Kalshi weather markets have consistently wide bid-ask spreads (median 100 bps across all cities) that can be captured by a disciplined market making approach. By posting limit orders inside the spread and collecting maker rebates, it may be possible to generate consistent, low-risk returns independent of directional weather predictions.

## Intended Market or Contract Type

All KXHIGH (daily high temperature) and KXLOWT (daily low temperature) event contracts. Initially targeting the 6 most liquid cities (Phoenix, LA, Houston, Miami, Minneapolis, Las Vegas), with potential expansion to all 18 cities.

Market making operates on individual bracket markets within each event. Each event has 12 brackets (strike price buckets) spanning the temperature range.

## Time Horizon

- **Entry**: Limit orders posted 24-48 hours before settlement (when spreads are widest and market makers provide liquidity)
- **Hold**: Orders may be held minutes to hours, depending on fill rate
- **Exit**: Either flipped (capture spread and maker rebate) or carried to settlement (capture full premium minus settlement variance)
- **Strategy can be both intraday and multi-day**

## Why the Edge May Exist

1. **Structural spread width**: The median spread of 100 bps across all cities is wide by any market making standard. Even with maker fees of ~0.1-0.3c per contract, a 1c spread offers 0.7-0.9c net per round-trip.

2. **Maker rebate asymmetry**: Kalshi's fee structure gives makers a rebate (0.25 bps × 0.07 × p × (1-p)) while takers pay higher fees (0.70 bps). This creates a natural advantage for liquidity providers.

3. **Time-decay of spreads**: Spreads widen further from settlement and tighten as settlement approaches. Market makers who can tolerate short-term adverse selection can capture this time decay.

4. **Limited competition**: Weather event contracts are niche markets. The number of professional market makers appears small (based on order book depth patterns), leaving room for a systematic maker strategy.

5. **Full order book data available**: The Kalshi public API exposes full order book depth (all levels, no auth), enabling precise fill modeling — a rarity in prediction market research.

## Relevant Resources

- `reports/research/market_making/` — Full analysis reports
- `strategies/market_making/research_notes.md` — Summary notes
- `scripts/research/market_making_orderbook.py` — Order book scanner
- `scripts/research/market_making_depth_analysis.py` — Depth analysis tools
- `scripts/research/spread_capture_simulation.py` — Historical spread capture simulation
- `resources/kalshi_weather_markets/data_schema.md` — Data schema with API endpoints

## Data Required

- **Live order book**: Available via Kalshi public API (no auth) — `markets/{ticker}/orderbook` returns full depth
- **1-min OHLC**: Available historically in `data/raw/kalshi_1min/` for all 18 cities
- **Fee schedule**: Kalshi documentation: maker rebate = 0.25 × 0.07 × p × (1-p); taker fee = 0.70 × 0.07 × p × (1-p)
- **Minimal additional data** needed beyond what is already available

## What Would Disprove the Strategy

1. **Spread too narrow after fees**: If net maker profit (spread + rebate - exit fee) is consistently ≤ 0, the strategy fails
2. **Adverse selection eliminates edge**: If market makers systematically get picked off by informed traders, the fill rate at favorable prices may be nearly zero
3. **Insufficient capacity**: If max position at best bid is < 1 contract, the strategy cannot scale
4. **Competition erodes spreads**: If other MMs tighten spreads to near-zero, there is no room
5. **Settlement risk overwhelms spread capture**: If carried-to-settlement positions lose more than spread capture gains
