|# Strategy Status
|
|Status: **rejected** — Multi-city extension with EV pipeline integration tested and HYPOTHESIS FALSIFIED (1/4 falsification criteria pass).

## Latest Result

Initial analysis of NWS CLI vs hourly METAR discrepancy at KLAX (432 matching days):

| Metric | Value |
|---|---|
| Days NWS > METAR | 62.0% |
| Days NWS = METAR | 34.3% |
| Days NWS < METAR | 3.5% |
| Mean discrepancy | +0.77F |
| Std of discrepancy | 1.28F |
| Days |discrepancy| >= 2F | 16.9% |
| Q4 high-spread mean discrepancy | +1.00F |
| Q1 low-spread mean discrepancy | +0.48F |

## Backtest Summary

No backtest yet. Need to build a trading strategy that exploits this.

## Known Risks

1. The effect is small on average (+0.77F) — may not be enough to consistently flip bucket outcomes
2. Only tested on KLAX — needs multi-city confirmation
3. The market may already price in the NWS vs METAR difference
4. The discrepancy is predictable by model spread, but that feature had no predictive power in earlier delta_mu analysis

## Next Actions

1. Build a strategy that buys warm-side YES contracts on Kalshi, particularly on high model-spread days
2. Alternatively: a relative-value trade (buy Kalshi warm-side, sell Polymarket warm-side) — but this requires Polymarket data access
3. Test whether the discrepancy creates a profitable directional strategy
