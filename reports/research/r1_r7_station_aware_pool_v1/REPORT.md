# Prequential R7 #53 Weather Contribution to Exact-time Market PMFs (r1_r7_station_aware_pool_v1)

**Verdict:** `INCONCLUSIVE_ON_EXPOSED_DEVELOPMENT_DATA`. Exposed proxy development only; no trading or settlement claim.

## Frozen method

On each exact-time row with a frozen #53 forecast, the candidate is `p=(1-w_s)*midpoint+w_s*#53`. For each UTC day, fit one continuous global weight and one continuous weight per station from exact matches strictly earlier than the day minus seven calendar days. Each weight minimizes historical six-bin RPS with equal station-date and station weighting, clipped to [0, 1]. A station estimate requires 20 past station-dates and is shrunk toward the global estimate with fixed prior strength 30 station-dates; otherwise that station uses the global estimate. Global fitting requires 1,000 rows, 30 station-dates, and all eight stations; unsupported days use midpoint. Unmatched rows use midpoint exactly. No grid, thresholds, or hyperparameters are selected from test outcomes.

## Results

Exact-time population: 10,652 decisions across 755 station-dates and eight stations; 9,890 #53 matches and 762 market-only rows.
Adapted policy RPS: 0.05715775; midpoint RPS: 0.05718719; delta: -0.00002943.
Paired calendar-date 95% interval for adapted-minus-midpoint: [-0.00016711, +0.00010553].
#53-only policy with market fallback RPS: 0.07969050; it is +0.02250331 RPS worse than midpoint. The adapted station pool is -0.02253275 RPS versus that #53-only policy.
Matched-only #53 pool delta versus midpoint: -0.00002162; paired date-cluster 95% interval: [-0.00016691, +0.00011777].
Positive weather weight assigned to 44.8% of matched rows; mean weight: 0.0333.

## Limits

- The winner_index remains an ACIS proxy; exact-time quotes do not bind historical event rule versions or independently verified settlement lineage.
- All candidate, outcome, and midpoint rows are exposed historical development evidence; intervals are descriptive only.
- Normalized midpoint probabilities are not executable bids or asks; fees, spread, slippage, latency, queue position, fills, liquidity, capital, and risk are not evaluated.
- Source-ready timing for the historical #53 forecasts is not independently certified.
- This panel overlaps #66 and R1 #82, #83, #84, #85, and #86 development; comparisons are correlated and are not independent confirmation.
- No historical score establishes market inefficiency, trading edge, fresh confirmation, or production eligibility.

Aggregate metrics: `reports/research/r1_r7_station_aware_pool_v1/metrics.json`.

Metric-label correction: see `AMENDMENT_001_METRIC_LABEL_CORRECTION.md`.
