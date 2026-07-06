# Research Plan

## Research Questions

### Primary
1. **R4+ dominance confirmation**: Do R4+ brackets contribute ≥90% of tail-selling PnL consistently across all 19 cities?
2. **Bracket depth**: Is R5 more overpriced than R4? Does overpricing increase monotonically with rank?
3. **Greater vs Less**: Are "greater than" or "less than" deep tails more overpriced?

### Secondary
4. **City robustness**: Which cities show the strongest R4+ edge? Are there cities where R4+ fails?
5. **Time-to-expiry**: How does the R4+ edge vary by remaining time before settlement? Strengthens or decays?
6. **Bracket distance**: As brackets get further from the implied center, does the edge increase, plateau, or reverse?

### Implementation
7. **Entry specification**: Concrete rules for entry that a paper trading system can execute.

## Methods
- Rank brackets per event by midpoint price (same as prior analyses)
- Separate R4 and R5 (and R6-7+ if enough data)
- Compute per-bracket PnL using sell-at-bid (maker) model with correct Kalshi maker fee
- Per-city decomposition to find outliers
- Time-to-expiry computed from settlement hour (20 UTC) and event's datetime
- Bracket distance measured as absolute difference from midpoint of the highest-price bracket
