# Loop State

Date: 2026-07-01

## Completed This Cycle

### Weather Modeling (RESEARCH_DIRECTIONS priority #1)

**Phase 1 — Model evaluation: DONE**
- Evaluated GFS, ICON, GEM across 13 cities against ACIS ground truth
- GFS is best overall (MAE 2.20F), ICON wins in specific cities (Houston, Miami)
- Simple ensemble mean is worse than GFS alone

**Phase 2 — Ridge regression ensemble: DONE**
- Per-city Ridge: MAE 1.90F across 13 cities, 15.2% improvement over GFS
- Best in KLAX (MAE 1.01F), worst in Denver (3.47F)
- 2024-2025 train, 2026 test

**Phase 3 — Market comparison + trading signal: DONE** ★
- Market mu_k MAE = 1.61F (market is a good forecaster!)
- Ridge ensemble beats market in KLAX (ridge 1.01F vs market 1.53F, p=0.0007)
- **Breakthrough**: When ensemble vs market discrepancy > 1F, tail selling Sharpe jumps to 4.6-9.5
- Side-specific: when market is too warm, sell warm-side tails (Sharpe 8.02)
- Mechanism: market center error compounds tail mispricing

## Next Actions

1. **OOS validate** the discrepancy trading signal (temp holdout)
2. **Add ECMWF data** if available (would significantly improve ensemble)
3. **Test on LOWT** if data becomes available
4. **Ask user about market making** when weather modeling stalls

## Key Repository Finding

The combined strategy (weather ensemble discrepancy + low-volume tail selling) produces Sharpe 8-9.5 in the best conditions — stronger than any single signal in the repo. The market's temperature estimate (mu_k) is good but not perfect, and the errors predict which tail brackets are most overpriced.

## User Input Required

No. Continuing research loop.
