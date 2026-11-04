# Prequential R6 #55 Update to Exact-time Market PMFs (researcher2_r6_market_weather_pool_v1)

**Verdict:** `INCONCLUSIVE_ON_EXPOSED_DEVELOPMENT_DATA`. Exposed proxy development only; no trading or settlement claim.

## Frozen method

On each exact-time benchmark row, the candidate is an arithmetic pool `p=(1-w)*midpoint+w*#55`. The score fits one pooled weather weight per UTC day from exact-key historical rows strictly earlier than the seven-day embargo cutoff. The fixed grid is 0.00–1.00 in 0.05 steps; fitting uses equal station-date and station weighting, with `w=0` for insufficient support or no training improvement. Rows without exact #55 forecasts remain market-only. Market probabilities are a contemporaneous input and are used in fitting; no new data were collected.

## Results

Exact-time population: 10,652 decisions across 755 station-dates and eight stations; 9,890 #55 matches and 762 market-only rows.
Adapted policy RPS: 0.05709338; midpoint RPS: 0.05718719; delta: -0.00009381.
Paired calendar-date 95% interval for adapted-minus-midpoint: [-0.00023679, +0.00005044].
#55-only policy with market fallback RPS: 0.07915239; midpoint delta: +0.02196520. Adapted-minus-#55-only delta: -0.02205901 (95% interval [-0.02556707, -0.01864664]).
Positive weather weight assigned to 44.8% of matched rows; mean weight: 0.0263.

## Limits

- The winner_index remains an ACIS proxy; exact-time quotes do not bind historical event rule versions or independently verified settlement lineage.
- All candidate, outcome, and midpoint rows are exposed historical development evidence; intervals are descriptive only.
- Normalized midpoint probabilities are not executable bids or asks; fees, spread, slippage, latency, queue position, fills, liquidity, capital, and risk are not evaluated.
- Source-ready timing for the historical #55 forecasts is not independently certified.
- No historical score establishes market inefficiency, trading edge, fresh confirmation, or production eligibility.

Aggregate metrics: `reports/research/researcher2_r6_market_weather_pool_v1/metrics.json`.
