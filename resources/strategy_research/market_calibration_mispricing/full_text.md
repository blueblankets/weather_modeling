# Market Calibration Research: Full Notes

## Discovery Summary

Analysis of KLAX daily high temperature markets (Feb 2025 - Apr 2026, 423 event dates) reveals systematic bracket-level mispricing patterns that are NOT explained by weather regime features but ARE consistent with behavioral microstructure effects.

## Key Finding 1: Rank-Based Mispricing Pattern

Within each event, the brackets are sorted by price (highest = most likely). The mispricing is systematic by rank:

| Rank | Market Price | Actual Hit Rate | Edge | Direction |
|---|---|---|---|---|
| 1 (most likely) | ~42.3% | ~44.8% | -2.5 cents | Underpriced → buy YES |
| 2 | ~27.8% | ~27.6% | +0.2 cents | Fairly priced |
| 3 | ~13.2% | ~9.9% | +3.3 cents | Overpriced → buy NO |
| 4 | ~4.3% | ~2.8% | +1.6 cents | Overpriced → buy NO |

This is consistent with a behavioral story:
- **Anchoring on the point forecast**: Retail traders see the forecast high (e.g., 71F) and overpay for brackets near that value (rank 1-2? actually rank 1 is slightly underpriced)
- Actually the pattern is more nuanced: rank 1 (the modal bracket) is slightly **underpriced**, while lower-ranked brackets (3, 4) are **overpriced**
- This is consistent with market makers shading prices: they offer better prices on the modal bracket (rank 1) and worse prices on the tail brackets (rank 3+)

## Key Finding 2: Conditional Edge by Market Uncertainty

The rank-based mispricing is strongest when market uncertainty (sigma_k) is LOW:

**When sigma_k < 2.35F (low uncertainty, ~50% of days):**
- Buy YES rank 1: Sharpe 1.41 (PnL +$643)
- Buy NO rank 3: Sharpe 2.05 (PnL +$535)
- Both survive fees

**When sigma_k >= 2.35F (high uncertainty):**
- All edges weaken or disappear (Sharpe near 0)

Interpretation: On low-uncertainty days, the market is more confident and the rank structure is clearer. Market makers may be more willing to shade prices systematically. On high-uncertainty days, the spread is wider and there are fewer participants, making the signal noisier.

## Key Finding 3: Temperature Direction Asymmetry

Additional notebook analysis could test whether the edge is asymmetric:
- Does rank 1 overpricing differ on "warm" vs "cold" days?
- Does the range of brackets (5 vs 7 brackets) affect the rank pattern?
- Are certain months seasonally more profitable?

## Key Finding 4: Fee Sensitivity

At Kalshi's ~$0.01/contract fee:
- Rank 1 buy YES: Gross +$302 → Net +$140 (still positive)
- Rank 3 buy NO: Gross +$635 → Net +$309 (still positive)
- Rank 4 buy NO: Gross +$94 → Net -$258 (fee kills it)

Lower-probability brackets have lower absolute edge that gets eaten by fees. Only ranks 1 and 3 survive fees.

## Comparison with Weather Model Error Hypothesis

The original Tier C features (days_since_rain, sst_anomaly, eddy_flag, etc.) were hypothesized to predict delta_mu. They do not. Lasso regression drops all 6 features to zero. The Ridge regression shows 0.7% improvement over baseline.

The edge that DOES exist is structural/microstructural, not meteorological. It's about how markets price bracket rank, not about weather physics.

## Open Questions

1. **City generality**: Is the same rank-based pattern present in other cities (NYC, Chicago)? This would need their Kalshi data.
2. **Temperature type**: Does the same pattern hold for low temperature (KXLOW) markets?
3. **Time dependence**: Does the edge decay as markets mature (more participants, sharper pricing)?
4. **Execution**: What's the optimal cut between "buy YES rank 1" and "buy NO rank 3"? Can we pair them as a spread?
5. **Position sizing**: Can Kelly criterion optimize per-event allocation?
