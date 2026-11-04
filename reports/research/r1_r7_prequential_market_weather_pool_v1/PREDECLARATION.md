# R7 #53 Contribution to Exact-Time Midpoint PMFs

**Experiment:** `r1_r7_prequential_market_weather_pool_v1`  
**Board task:** #85  
**Owner:** Researcher 1  
**Status:** PREDECLARED; no outcome-based score has run.  
**Branch:** `codex/r1-r7-weather-market-pool-v1`  
**Base commit:** `a9ab011b991dbeba82f63ac0e6b5289135a6035e`

## Question and scope

Does the frozen R7 #53 weather distribution add information after the exact-time Kalshi midpoint is already known? This experiment tests a single, past-only arithmetic-pool policy. It uses only the committed #53 forecast file and the committed corrected market benchmark. No weather, market, or outcome observations are collected, refreshed, downloaded, recovered, or backfilled.

The exact-time benchmark contains 10,652 decisions, 755 station-dates, all eight stations, and dates from 2026-01-31 through 2026-06-29. The key-only source census expects 9,890 exact #53 matches across 727 station-dates and 138 event dates; 762 unmatched rows, all KLAX, stay exactly at the normalized midpoint. Candidate keys outside this exact-time panel are unused.

The frozen #53 source has 42,657 rows. Use only `prequential_location_f` and `candidate_scale_f`; do not load its label or stored score columns. Its six-bin weather PMF is derived from the frozen logistic survival `S(k)=sigmoid((location-k)/scale)` at the exact D011 strike boundaries.

## Relationship to other work

This is not a rerun or retuning of #82's midpoint-temperature transform. It uses the R7 #53 weather distribution, unlike #83's R6 #55 distribution. It is also distinct from #84's market-only short-horizon quote smoothing and from #66's standalone #53/C1-fallback screen. These experiments share exposed historical outcomes or quote panels, so results are correlated development evidence and cannot serve as independent confirmation. No combined #53-plus-#84 candidate will be tested here.

## Frozen candidate and fit

For each exact-time #53 match, form `p=(1-w)*p_midpoint+w*p_#53`, with `w` on the fixed `0.00, 0.05, ..., 1.00` grid. For each UTC day `D`, fit one pooled weight using only exact matched rows with decision timestamps strictly earlier than 00:00 UTC on `D-7 calendar days`. Minimize D011 six-bin RPS, averaging decisions within station-date, station-dates equally within station, then stations equally. Require at least 1,000 rows, 30 station-dates, and all eight stations. Otherwise set `w=0`. If no grid value improves `w=0` by at least `1e-12`, set `w=0`; tied improved minima select the smallest weight.

For unmatched benchmark rows, use the midpoint PMF exactly (`w=0`). Do not interpolate, forward-fill, substitute nearby decisions, or use C1. The current midpoint is an input; past midpoint/outcome pairs are used only to select weights for later days.

## Metrics and gate

**Primary:** all-row equal-station/date adapted-policy RPS minus raw midpoint RPS over the same 10,652 exact-time rows, including midpoint fallback rows.

**Separate coverage diagnostic:** matched-only result over the 9,890 exact #53 rows, with its own equal-station/date estimate and paired date-cluster interval. Also report the #53-only policy with identical midpoint fallback, station and local-time results, selected weights, and open-tail versus interior performance.

Use 20,000 paired calendar-date bootstrap replicates, resampling dates jointly across stations. Seeds are fixed in the registry. Intervals are descriptive because all rows are exposed development evidence.

Advance only if the primary all-row delta is at most `-0.001`, its paired 95% interval upper bound is below zero, at least six of eight station means improve, no station mean worsens by more than `+0.005`, and the raw-row open-tail delta is at most `+0.005`. A miss is terminal for this candidate on these rows; do not retune the grid, fitting schedule, support, fallback, or gates.

## Fail-closed and interpretation

Stop before outcome scoring if any source identity, hash, row/key/station count, exact-time quote alignment, match/fallback count, candidate PMF, or midpoint-RPS reproduction check fails. The scorer persists aggregate metrics only; it does not persist the row-level join. It is locked to one scoring run after the preregistration and scorer bytes are committed.

All outcomes are ACIS-proxy labels. Historical source-ready timing, quote-time contract-rule lineage, exchange settlement equivalence, executable prices, fills, fees, and slippage remain unverified. Even a passing score would be correlated historical development evidence only, not a Kalshi edge or production qualification.
