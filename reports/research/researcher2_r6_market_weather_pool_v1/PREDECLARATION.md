# Prequential R6 #55 Contribution to Exact-time Midpoint PMFs

**Experiment:** `researcher2_r6_market_weather_pool_v1`  
**Board task:** #83  
**Owner:** Researcher 2  
**Research name:** ThermoSkein  
**Status:** PREDECLARED; outcome-based scoring has not run.  
**Branch:** `codex/researcher2-r6-market-weather-pool-v1`  
**Base commit:** `35f09bac66e10def9bd3e384042d266418d71b6c`

## Why this is a separate test

Task #24 asks whether frozen C1 adds to the midpoint, but has no candidate score because historical quote-time rule lineage remains `NO_SCORE`. Task #82 temperature-calibrates the market PMF alone, without weather input. Task #67 evaluates R6 #55 as a standalone forecast, and task #81 calibrates its scale without using market PMFs in fitting. None answers whether the frozen #55 distribution contributes information after exact-time midpoint probabilities are already included. This test changes one pooled contribution weight and uses no new inputs.

## Existing data and scope

Use the existing corrected benchmark artifact and frozen R6 #55 output only. The exact-time filter is `match_type=exact_minute`, six selected contract quote epochs equal to `decision_epoch`, and `market_completion_epoch=decision_epoch`. The resulting frozen population is 10,652 decisions, 755 station-dates, all eight stations, and dates 2026-01-31 through 2026-06-29. The input-only preflight found 9,890 exact #55 matches; 762 unmatched KLAX rows remain midpoint-only. No weather, market, or outcome data are downloaded, collected, refreshed, or ingested.

The input-only coverage preflight used keys, timestamps, local-time bands, and saved #55 skew only. It did not read midpoint probability values or outcome labels. It found rows in all eight stations, all five local-time bands, each month January through June, and all seven saved skew values in aggregate. Coverage is highly imbalanced by month and skew; no station-specific or month-specific weights are fitted.

All outcomes and forecasts are exposed historical development evidence. The target is `winner_index` from the ACIS-proxy benchmark, not independently verified event-specific Kalshi settlement. The separate #24 source audit identified missing historical quote-time rule-version binding; this experiment will not make a contract-market claim.

## Frozen candidate and fitting rule

Convert frozen #55 `b_location_f`, `b_scale_f`, and `selected_skew` to D011 bracket probabilities. Do not change its location, scale, or skew. For each matched exact-time row, form `p=(1-w)*p_midpoint + w*p_#55`, with weather weight `w` on the fixed `0.00, 0.05, ..., 1.00` grid.

For each UTC day `D`, fit one pooled weight using only exact candidate matches whose `decision_time_utc` is strictly earlier than 00:00 UTC on `D - 7 calendar days`. Minimize past D011 RPS, averaging decisions within station-date, station-dates equally within station, then stations equally. Require at least 1,000 rows, 30 station-dates, and all eight stations; otherwise use `w=0`. If no grid candidate improves `w=0` by at least `1e-12`, use `w=0`; tied improved minima choose the smallest weather weight. The midpoint is a current model input and past midpoint/outcome pairs are used in fitting. No future quote enters the exact-time population.

For the 762 rows without an exact #55 forecast, set `w=0` and use the stored midpoint PMF exactly. Do not interpolate, forward-fill, substitute a nearby decision, use C1 fallback, or change the sample.

## Metrics and uncertainty

**Primary:** All-key equal-station/date adapted-policy RPS minus raw midpoint RPS over the same 10,652 exact-time rows.

**Secondary:** Adapted-policy RPS minus the #55-only policy with identical midpoint fallback, plus the selected weather-weight distribution. Reproduce row-level market RPS directly from the exact-time midpoint PMF and frozen `winner_index` within `2e-12`.

Use paired 20,000-replicate calendar-date cluster bootstrap intervals, resampling dates jointly across stations. Fixed seeds: `20261117` for adapted-minus-market and `20261118` for adapted-minus-#55-policy. Intervals are descriptive because all historical inputs have been exposed and reused.

## Gate and interpretation

The incremental market-score gate requires all of: adapted-minus-market RPS `<= -0.001`; paired 95% interval upper bound below zero; at least six of eight station means improve; no station mean worsens by more than `+0.005`; and open-tail delta no greater than `+0.005`. Report how often the fitted weather weight is positive as a diagnostic, not a pass gate. A pass is still only an exposed ACIS-proxy probability-score result, not trading edge or production eligibility.

Report station means, local-time bands, open-tail versus interior results, selected weights, and fallback counts. Score exactly one locked candidate. Do not alter sample, weight grid, embargo, support minimums, gate, or fallback after scoring.

## Fail-closed rules

Stop `NO_SCORE` if input identities or expected row/key/station counts differ; any quote or completion epoch does not equal the decision epoch; any candidate or pooled PMF is invalid; or exact-time midpoint RPS fails row-level reproduction. The scorer persists aggregate metrics only and never persists the joined row-level data.

The frozen scorer is [`evaluate_researcher2_r6_market_weather_pool_v1.py`](../../../scripts/research/evaluate_researcher2_r6_market_weather_pool_v1.py). The exact inputs are in [`SOURCE_REGISTER.md`](SOURCE_REGISTER.md), and the input-only coverage check is recorded in [`COVERAGE_PREFLIGHT.md`](COVERAGE_PREFLIGHT.md).
