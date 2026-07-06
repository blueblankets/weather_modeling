# Assumptions

## Execution Model
- **Entry**: Sell tail bracket at the best available bid price (maker execution)
- **Fee**: Kalshi maker fee = 0.25 × 0.07 × price × (1-price)
- **Exit**: Hold to settlement (no early exit)
- **Fill assumption**: First observation per (event_date, bracket_ticker) is fillable at the quoted bid
  - RISK: R4+ brackets have near-zero volume; the quoted bid may be stale or unfillable at size
- **Settlement**: Event resolves YES or NO based on actual_temp vs bracket threshold

## Data Assumptions
- 1-minute merged dataset represents tradable prices at each minute
- Datetime timestamps are UTC
- Settlement hour assumed at 20:00 UTC for all events (Kalshi daily high temp markets)
- Rank ordering by midpoint price is stable across brackets

## Survivorship/Lookahead
- NO lookahead: we only use first observation per (event_date, bracket_ticker) within the entry window
- NO future knowledge: result (won/lost) is applied after execution
- Survivorship bias: dataset only includes settled contracts; this is correct for backtesting

## Known Limitations
1. **Fill probability**: R4+ brackets may have quoted bids that are unexecutable at any meaningful size
2. **Stale quotes**: Low-volume brackets may have bid prices that haven't updated in hours
3. **Market structure changes**: Kalshi fee schedule or market structure may have changed during the sample period
4. **Only one side**: We test selling only (shorting tails). Buying tails is not tested.
