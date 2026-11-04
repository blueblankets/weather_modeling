# Exact-time Market Path Smoothing (researcher2_market_path_smoothing_v1)

**Verdict:** INCONCLUSIVE_ON_EXPOSED_DEVELOPMENT_DATA. Exposed ACIS-proxy informational development only.

## Frozen method

The candidate pools the current exact-time market midpoint with the immediately preceding exact-time midpoint from the same station/event date, only when the quote is 15-30 minutes old and all six bracket definitions match. One alpha is fit per UTC day on rows strictly earlier than the seven-day embargo cutoff, using the fixed 0.00-0.30 grid and equal station-date then station scoring. Rows without an eligible prior PMF use current midpoint exactly.

## Primary all-row result

Exact-time population: 10,652 rows, 755 station-dates, 149 dates, all eight stations.
Adapted RPS: 0.05718250; current midpoint RPS: 0.05718719; delta: -0.00000468.
Paired date-cluster 95% interval: [-0.00001938, +0.00000842] (20,000 replicates; seed 20261119).
Eligible prior-PMF rows: 8,089 across 562 station-dates; 2,563 rows fall back to current midpoint.
Mean alpha on eligible rows: 0.0129; positive alpha on 22.9% of eligible rows.

## Eligible-pair-only diagnostic

Adapted RPS: 0.05738372; current midpoint RPS: 0.05739356; delta: -0.00000985 on 8,089 rows and 562 station-dates.
Paired date-cluster 95% interval: [-0.00005754, +0.00003406].

## Station results

| Station | Rows | Eligible prior rows | Adapted minus midpoint RPS |
|---|---:|---:|---:|
| KATL | 1,126 | 834 | +0.00001796 |
| KAUS | 642 | 488 | -0.00003957 |
| KBOS | 1,057 | 666 | -0.00003770 |
| KDEN | 1,640 | 1,227 | +0.00000507 |
| KLAX | 3,660 | 3,131 | +0.00000683 |
| KMSY | 600 | 461 | +0.00000518 |
| KPHX | 514 | 304 | +0.00002279 |
| KSEA | 1,413 | 978 | -0.00001803 |

## Limits

- The winner_index is an exposed ACIS proxy rather than independently verified event-specific settlement.
- Exact stored quote epochs establish timestamp alignment in this artifact, not exchange-feed availability latency or executable fills.
- Normalized midpoint probabilities are informational; spreads, fees, slippage, latency, liquidity, queue position, capital, and risk are not evaluated.
- All dates and outcomes in this experiment have been exposed in prior development work; confidence intervals are descriptive, not fresh confirmation.
- This experiment uses no weather forecast and cannot establish a weather-model improvement.

Aggregate metrics: reports/research/researcher2_market_path_smoothing_v1/metrics.json.
