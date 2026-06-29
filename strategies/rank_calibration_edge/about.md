# Rank Calibration Edge

## Hypothesis

Kalshi daily high temperature markets systematically misprice brackets by their rank within the event's distribution. The most likely bracket (rank 1 by price) is slightly underpriced, while lower-likelihood brackets (ranks 3, 4) are overpriced. This creates a statistically exploitable edge that is strongest on low-uncertainty days (sigma_k < ~2.35F).

The edge is structural/microstructural, not meteorological. It likely arises from market maker pricing behavior combined with retail trader anchoring on point forecasts.

## Market

- **Target**: Kalshi daily high temperature markets (primarily KLAX initially, pending cross-city testing)
- **Contract type**: Between brackets (interior 2F buckets)
- **Time horizon**: T-24h snapshots, holding to settlement

## Why It Might Work

1. **Rank-based systematic mispricing**: Verified across 423 event dates (Feb 2025 - Apr 2026). Rank 1 brackets show actual hit rate ~2.5 cents ABOVE market price (underpriced). Rank 3 brackets show actual hit rate ~3.3 cents BELOW market price (overpriced).

2. **Conditional on low uncertainty**: When market-implied sigma_k < 2.35F, the edge strengthens significantly:
   - Rank 1 buy YES: Sharpe 1.41
   - Rank 3 buy NO: Sharpe 2.05

3. **Survives fees**: Both Rank 1 buy YES and Rank 3 buy NO remain positive after $0.01/contract fees. Rank 4 does not survive fees.

4. **Plausible mechanism**: Market makers set prices with a spread. They may shade the modal bracket slightly in favor of liquidity (better price to attract flow) while widening on the less-likely brackets. Retail participants overweight the point forecast but don't fully correct for the shading on lower-ranked brackets.

## Relevant Resources

- `resources/strategy_research/market_calibration_mispricing/full_text.md`
- `resources/strategy_research/market_calibration_mispricing/abridged.md`
- `resources/kalshi_weather_markets/full_text.md`
- `resources/market_mechanics/rounding_and_settlement.md`

## Data Required

- Kalshi T-24h bracket prices with bid/ask and Kalshi result column (already collected for KLAX)
- Ground truth actual temperatures (ACIS/NWS, already in existing dataset)
- sigma_k (market-implied standard deviation) computed from bracket prices (exists in ml_dataset.csv)

## Falsification Criteria

Reject or downgrade if:
1. The rank-based edge does not replicate on a different city's data
2. The edge disappears with a tighter train/test split (e.g., rolling 6-month windows)
3. The edge does not survive a more conservative fee estimate ($0.02/contract)
4. The edge is driven entirely by a small number of outlier events
5. The conditional edge by sigma_k does not persist out-of-sample (2026 holdout period)
