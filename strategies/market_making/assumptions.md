# Assumptions: Market Making Strategy

## Kalshi Fee Schedule

- **Maker rebate**: 0.25 bps × 0.07 × p × (1-p) per contract
  - At p=0.50: ~0.44c per contract
  - At p=0.10: ~0.16c per contract
  - At p=0.90: ~0.16c per contract
- **Taker fee**: 0.70 bps × 0.07 × p × (1-p) per contract
  - At p=0.50: ~1.23c per contract
- **Exit fee (as taker)**: Same as taker fee on the exit trade
- **Exit fee (as maker)**: Same as maker rebate on the exit trade
- **Assumption**: These formulas from Kalshi documentation are correct until empirically verified

## Fill Probability

- **For Phase 3 simulator**: Fill probability approximated by re-querying order book after a delay and checking whether the virtual limit order price level would have been consumed
- **Conservative assumption**: Only count fills when the depth at the limit price level decreases by ≥ the virtual order size
- **Optimistic assumption**: Assume midpoint fills for first-pass capacity estimates

## Liquidity

- **Top-level depth**: Represents immediately available liquidity at best bid/ask
- **Deeper levels**: Available but may have wider spreads or be stale
- **Liquidity risk**: Depth may evaporate under fast market conditions (settlement convergence, NWS release)
- **Maturity effect**: Spreads tighten significantly in the final hours before settlement

## Adverse Selection

- **Primary risk**: Market makers get picked off when the NWS releases weather data before the market fully prices it
- **Mitigation**: Avoid quoting during NWS release windows (typically 00:00-01:00 UTC for daily high/low)
- **Secondary risk**: Informed traders with better weather models fade naive MM quotes
- **Mitigation**: Use the ensemble discrepancy signal as an information edge — widen quotes when ensemble disagrees with market

## Inventory Management

- **Initial assumption**: No inventory hedging — aim for delta-neutral within each event
- **Multi-bracket**: Pair YES/NO positions across brackets to remain market-neutral
- **Carry risk**: Positions carried to settlement have temperature outcome risk. Mitigate by only carrying small positions relative to estimated temperature distribution

## API Constraints

- **Rate limit**: ~3 requests/second (empirically determined, undocumented)
- **Data freshness**: Order book is point-in-time — no streaming updates
- **Historical depth**: Not preserved — only forward-looking analysis possible without user-provided tick data
- **No auth needed**: Public API works for read-only market making research

## City Selection

- **Primary**: KXHIGHTPHX, KXHIGHLAX, KXHIGHTHOU, KXHIGHMIA, KXHIGHTMIN, KXHIGHTLV (6 significant cities)
- **Secondary**: All 18 KXHIGH cities + 3 KXLOWT cities
- **Filter**: Only trade brackets with min top-level depth >= 1 contract and spread >= 0.01 (1c)

## Temperature-to-Contract Mapping

- KXHIGH: B prefix = "between" (center = midpoint of range), T prefix = "greater than" (center = val + 0.5)
- KXLOWT: T prefix = "less than" (center = val - 0.5)
- Bracket rank 1 = highest probability bracket = closest to mu_k
- Settlement: YES = actual temp falls within bracket range, NO = outside
