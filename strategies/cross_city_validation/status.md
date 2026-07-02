# Strategy Status

Status: validated (low-volume tail selling)

## Final Results

This research branch is complete. The cross-city analysis has:

1. **Confirmed the volatility overpricing signal** generalizes across all 20 cities (p=0.024)
2. **Identified the source of the edge**: low-volume brackets, where the market doesn't adjust probability estimates for liquidity. Ranks 2-4 are overpriced by 5-8pp.
3. **Refined the optimal trade**: Sell rank-3 brackets at bid (maker) on brackets with below-median volume. Sharpe 4.97, 92% win rate.
4. **OOS validated**: Full temporal holdout shows Sharpe 5.11 (same as train).
5. **Tested NWS>METAR conditional**: Cannot test without per-city hourly METAR data. ACIS = Kalshi actual_temp.

### Best Strategy (Validated Across 20 Cities)

**Sell R3 on low-volume brackets, maker execution at bid.**

| Metric | Value |
|--------|-------|
| Total PnL (1,356 trades) | +$88.93 |
| Per-trade PnL | ~$0.066 |
| Sharpe (daily) | 4.97 |
| Win rate | 92.3% |
| p-value | <0.001 |
| OOS holdout Sharpe | 5.11 |

### City Performance Summary

| Climate Group | PnL | Sharpe |
|--------------|-----|--------|
| Desert/SW (Phoenix, Vegas, Denver) | +$42.23 | 7.53 |
| Coastal (LA, Miami, Hou, SF, Sea, Bos, NYC) | +$67.28 | 5.36 |
| Inland (Chi, Dal, Min, Atl, Aus, Phil) | +$72.02 | 5.23 |

All climate groups work. The signal is universal.

### Best Execution Strategy

1. For each city-event, compute bracket ranks by midpoint price
2. Filter to brackets with below-median volume (by city or overall)
3. Sell rank-3 bracket at the bid price (maker limit order)
4. Expect ~92% win rate with ~$0.066 expected value per contract

### What Was Not Tested

- LIVE market conditions (stale quotes, order book dynamics)
- Fee schedule changes
- Market structure changes as Kalshi grows
- LOWT (daily low temperature) contracts
- NWS>METAR weather conditional
- Open-Meteo model spread conditional
- Dynamic position sizing (Kelly criterion)

## Deployment

Not deployed. The strategy is well-characterized and paper-trading ready but requires:
1. User authorization for live API access
2. A real-time scanning and execution script
3. Testing whether low-volume bracket bids are executable
