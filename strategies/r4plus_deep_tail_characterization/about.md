# R4+ Deep Tail Characterization

## Hypothesis
The deepest tail brackets (ranks 4-5, R4+) dominate all tail-selling PnL across the entire dataset. This strategy systematically characterizes which R4+ brackets are most overpriced, under what conditions (city, time-to-expiry, bracket distance from center), and produces a concrete paper-trading-ready entry specification.

## Intended Market
Kalshi Daily High Temperature (KXHIGH*) event contracts — all cities with 1-minute merged data (19 cities).

## Time Horizon
Intraday to 24-hour holding. Entry at any hour with a valid bid price.

## Why the Edge Might Exist
1. **Liquidity concentration**: Savvy market makers and informed traders concentrate on center brackets (R1, R2) and near-center tails (R3). The deepest tails (R4+) receive almost no attention — prices are stale, volumes are near-zero, and the market microstructure cannot correct systematic mispricing.
2. **Favorite-longshot bias amplified**: The well-documented favorite-longshot bias in prediction markets (overpricing of longshots) is theoretically strongest at the extremes. R4+ brackets correspond to temperature outcomes with ~5-15% implied probability — these are the pure longshots.
3. **No competitive pressure**: A bracket with rank 4 or 5 has only 1-2 ticks of the order book visible. No professional market maker allocates capital to quoting these brackets because the volume doesn't justify it. The mispricing persists because it's not worth anyone's time to correct it.

## Data Required
- Merged 1-minute Kalshi + ensemble dataset (19 cities)
- Bids, asks, midpoints, volume, event_date, bracket_ticker, result
- Ensemble columns (for conditional analysis)

## What Would Disprove This
- If R4+ PnL per-trade is not significantly positive after maker fees
- If the edge disappears when accounting for fill probability (low-volume brackets might not fill)
- If the edge is concentrated in a single city or season
- If time-to-expiry analysis shows the edge only exists in final hours (too late for entry)

## Relationship to Existing Work
- Follows from: cross_city_validation (validated tail selling on low-vol R3)
- Follows from: intraday_execution_timing (found R4+ = 92-95% of PnL)
- Provides: concrete entry spec for paper trading
