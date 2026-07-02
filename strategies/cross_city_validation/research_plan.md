# Research Plan

## Phase 1: Run Volatility Trade Across All Cities

1. Load multi-city dataset
2. For each city:
   - Rank brackets by midpoint (highest YES price = Rank 1 = most likely)
   - Buy Rank 1 (YES), Sell Ranks 3+ (YES)
   - Maker execution: buy at ask, sell at bid
   - Apply Kalshi maker fees: 0.25 * 0.07 * price * (1 - price)
   - Track: N legs, gross PnL, fees, net PnL, Sharpe, win rate
   - Also test taker execution (worst case)
3. Aggregate results across cities
4. Identify outliers (cities where strategy works best/worst)

## Phase 2: Investigate Cross-City Differences

1. What explains variance across cities?
   - City climate type (marine, desert, continental)
   - Event frequency (some cities have more events)
   - Average spread/bid-ask width
   - Average sigma_k (implied volatility)
2. Merge ACIS weather data where available
3. Check if NWS station quirks matter

## Phase 3: Refine and Document

1. Document findings per city
2. Update LOOP_STATE.md
3. Decide next direction
