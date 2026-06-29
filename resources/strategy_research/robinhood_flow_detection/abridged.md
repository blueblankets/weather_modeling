# Robinhood Flow Detection

Robinhood routes all orders to Kalshi as taker-only (no limit orders, no API). ~25-35% of Kalshi volume.

## Problem
- No order book access without API key
- Execution is instantaneous — no delay to exploit
- Orders not tagged by origin

## What Might Work (with API access)
- Order book imbalance when YES longshots get eaten
- Round-number trade size clustering (10, 25, 50, 100)
- Time-of-day patterns

## Bottom Line
The volume-filtered maker strategy already captures this flow passively. Front-running is not feasible without API access.

## Sources
tech-insider.org, marketmath.io, predictionmarkets.us, predictionmarketsworld.com, docs.kalshi.com
