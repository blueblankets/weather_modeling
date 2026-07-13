# H6: Marginal EV Persistence — PnL Impact Estimates

**Date**: 2026-07-13 00:17 UTC

## 1. Incremental PnL from Adding at Each Checkpoint

If we entered a SECOND unit at each checkpoint (as taker) and held to settlement:

| Checkpoint | N | Original PnL (T-24h) | Add PnL | Combined PnL | Add Mean | Add Median | Add Win % |
|:---------:|:-:|:------------------:|:-------:|:----------:|:-------:|:---------:|:--------:|
| T-12h | 646 | $142.14 | $107.56 | $249.69 | $0.1665 | $-0.0355 | 39.9% |
| T-18h | 308 | $57.15 | $47.69 | $104.84 | $0.1548 | $-0.0555 | 34.1% |
| T-6h | 636 | $142.48 | $75.25 | $217.73 | $0.1183 | $-0.0155 | 40.3% |
| T-9h | 636 | $143.29 | $102.61 | $245.90 | $0.1613 | $-0.0305 | 40.7% |

## 2. Best-Checkpoint-Only Entry

If we skipped T-24h and ONLY entered at each checkpoint:

| Checkpoint | N | Total PnL | Mean PnL | Median PnL | Win % |
|:---------:|:-:|:--------:|:-------:|:---------:|:----:|
| T-12h | 646 | $107.56 | $0.1665 | $-0.0355 | 39.9% |
| T-18h | 308 | $47.69 | $0.1548 | $-0.0555 | 34.1% |
| T-6h | 636 | $75.25 | $0.1183 | $-0.0155 | 40.3% |
| T-9h | 636 | $102.61 | $0.1613 | $-0.0305 | 40.7% |

## 3. Optimal Per-Trade Checkpoint Entry

- **Trades with data**: 664
- **Original T-24h PnL**: $143.46
- **Added PnL (best checkpoint each)**: $146.40
- **Combined total**: $289.86
- **Relative improvement**: +102.0%

## 4. Key Economic Questions

### Is entering at a checkpoint better than not entering at all?
- **T-12h**: +$0.1665 mean PnL per contract (positive)
- **T-18h**: +$0.1548 mean PnL per contract (positive)
- **T-6h**: +$0.1183 mean PnL per contract (positive)
- **T-9h**: +$0.1613 mean PnL per contract (positive)

### Is entering at a checkpoint better or worse than entering at T-24h?
- **T-12h**: Checkpoint PnL is 76% of T-24h PnL ($0.1665 vs $0.2200)
- **T-18h**: Checkpoint PnL is 83% of T-24h PnL ($0.1548 vs $0.1856)
- **T-6h**: Checkpoint PnL is 53% of T-24h PnL ($0.1183 vs $0.2240)
- **T-9h**: Checkpoint PnL is 72% of T-24h PnL ($0.1613 vs $0.2253)

### Can checkpoint entry replace T-24h entry entirely?
- Best replacement: T-12h with $107.56 total (646 trades)
- T-24h original total on those trades: $107.56
- Conclusion: Checkpoint-only entry is viable as a T-24h replacement

## Operational Policy Recommendation

Based on the H6 findings, the following policy framework is supported:

1. **At T-24h**: Enter full pipeline position (as currently done)
2. **At T-18h**: Evaluate adding a second unit if the same bracket still shows positive EV
3. **At T-12h**: Consider adding if T-18h was not taken; consider partial exit if EV has deteriorated
4. **At T-9h**: Final evaluation window; the momentum signal from v146 may supplement
5. **At T-6h**: Only exit if EV is negative; do not add as edge is minimal

Each incremental unit is approximately 50-70% as valuable as the T-24h unit, so a 2-unit position would have ~150-170% of the original PnL.
