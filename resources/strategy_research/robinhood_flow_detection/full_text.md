# Robinhood Flow Detection Research

## Summary

Robinhood routes event contracts through Kalshi as **taker-only orders** (no limit orders, no API, mobile-only). Estimating 25-35% of Kalshi volume at peak.

## Mechanism

Robinhood users face:
- $0.01/contract Robinhood commission + $0.01-0.02 Kalshi exchange fee
- No maker discount (orders are always taker)
- Hidden spread (no order book visibility)
- Mobile-first UX designed for simple "buy/sell" decisions, not market making

## Why Front-Running Is Impractical

1. **No order book access without API key** — the orderbook endpoint requires authentication
2. **Execution is instantaneous** — taker orders match against resting limit orders at Kalshi's matching engine. No delay to exploit.
3. **Orders are not tagged by origin** — Kalshi doesn't label which orders came from Robinhood
4. **Detection is after-the-fact** — you can see the trade print but the price has already moved

## What COULD Work (with API access)

1. **Order book imbalance monitoring**: Robinhood takers buy YES on longshots → NO side gets eaten → bid/ask imbalance visible in real-time
2. **Trade size clustering**: $0.01 flat fee encourages round contract sizes (10, 25, 50, 100). Clusters of equal-size taker orders = likely Robinhood flow
3. **Time-based patterns**: Heavier during US market hours (9:30 AM - 4:00 PM ET)

## Better Alternative

The volume-filtered microstructure strategy (buy R1, sell R3+, low-volume brackets, maker execution) already captures the Robinhood taker flow passively without needing to identify its source. It's a lower-tech, more robust approach.

## Sources

- https://tech-insider.org/prediction-markets/platforms/robinhood-event-contracts-review/
- https://marketmath.io/platforms/robinhood
- https://predictionmarkets.us/robinhood-prediction-markets
- https://predictionmarketsworld.com/en-us/robinhood-vs-kalshi/
- https://docs.kalshi.com/api-reference/market/get-market-orderbook
- Becker (2026): Microstructure of Wealth Transfer in Prediction Markets
