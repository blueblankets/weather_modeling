# Prequential R7 #53 Weather Contribution to Exact-time Market PMFs (r1_r7_prequential_market_weather_pool_v1)

**Verdict:** `INCONCLUSIVE_ON_EXPOSED_DEVELOPMENT_DATA`. Exposed proxy development only; no trading or settlement claim.

## Frozen method

On each exact-time benchmark row with a frozen #53 forecast, the candidate is an arithmetic pool `p=(1-w)*midpoint+w*#53`. The #53 six-bin PMF uses the already saved prequential center and scale with the frozen logistic survival mapping at each D011 bracket boundary. The score fits one pooled weather weight per UTC day from exact-key historical rows strictly earlier than the seven-day embargo cutoff. The fixed grid is 0.00–1.00 in 0.05 steps; fitting uses equal station-date and station weighting, with `w=0` for insufficient support or no training improvement. Rows without exact #53 forecasts remain market-only. Market probabilities are a contemporaneous input and are used in fitting; no new data were collected.

## Results

Exact-time population: 10,652 decisions across 755 station-dates and eight stations; 9,890 #53 matches and 762 market-only rows.
Adapted policy RPS: 0.05708615; midpoint RPS: 0.05718719; delta: -0.00010104.
Paired calendar-date 95% interval for adapted-minus-midpoint: [-0.00024426, +0.00003831].
#53-only policy with market fallback RPS: 0.07969050; delta versus midpoint: +0.02250331.
Adapted pool versus #53-only policy with midpoint fallback: -0.02260436 (95% interval [-0.02624914, -0.01905891]).
Matched-only #53 pool delta versus midpoint: -0.00009957; paired date-cluster 95% interval: [-0.00024808, +0.00004397].
Positive weather weight assigned to 42.4% of matched rows; mean weight: 0.0244.

The original scorer mislabeled the pool-minus-#53-only diagnostic as a #53-only-versus-midpoint delta. The corrected definitions are recorded in [`AMENDMENT_001_METRIC_LABEL_CORRECTION.md`](AMENDMENT_001_METRIC_LABEL_CORRECTION.md); the primary result and verdict are unchanged.

## Limits

- The winner_index remains an ACIS proxy; exact-time quotes do not bind historical event rule versions or independently verified settlement lineage.
- All candidate, outcome, and midpoint rows are exposed historical development evidence; intervals are descriptive only.
- Normalized midpoint probabilities are not executable bids or asks; fees, spread, slippage, latency, queue position, fills, liquidity, capital, and risk are not evaluated.
- Source-ready timing for the historical #53 forecasts is not independently certified.
- This exact-time panel overlaps R1 #82, R2 #83, and R2 #84 development; comparisons are correlated and are not independent confirmation.
- No historical score establishes market inefficiency, trading edge, fresh confirmation, or production eligibility.

Aggregate metrics: `reports/research/r1_r7_prequential_market_weather_pool_v1/metrics.json`.
