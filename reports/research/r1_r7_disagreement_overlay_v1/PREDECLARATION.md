# R7 #53 High-Disagreement Overlay on Exact-Time Midpoint

**Experiment:** `r1_r7_disagreement_overlay_v1`  
**Board task:** #86  
**Owner:** Researcher 1  
**Status:** PREDECLARED; no outcome-based score has run.  
**Branch:** `codex/r1-r7-disagreement-overlay-v1`  
**Base commit:** `80b13fc`

## Hypothesis and origin

The market is more accurate than the standalone #53 policy across the full panel, but #53 may add information on the decisions where its six-category distribution differs most from the contemporaneous market PMF. Researcher 3 proposed this fixed 90th-percentile overlay in board message #1507 before the R1 #85 score. This registration freezes the time cutoff, support, quantile definition, fallback, and metrics without using #85 outcomes to alter the candidate.

This mechanism is distinct from #85's global learned blend weight, #84's market-only prior-quote smoothing, #83's #55 blend, and #82's midpoint-only temperature transform. These all reuse some of the same exposed panel, so the result remains correlated development evidence.

## Existing data and coverage

Use only the committed R7 #53 output and corrected exact-time market benchmark listed in `SOURCE_REGISTER.md`. The exact-time population is 10,652 decisions across eight stations and 755 station-dates, dated 2026-01-31 through 2026-06-29. The key census expects 9,890 exact #53 matches across 727 station-dates/138 event dates; the 762 unmatched KLAX rows remain midpoint-only. Candidate rows outside this panel are unused.

Use only `prequential_location_f` and `candidate_scale_f` from #53. Its D011 PMF comes from the frozen logistic survival `S(k)=sigmoid((location-k)/scale)` at the exact bracket boundaries. Exclude candidate labels and stored score fields.

## Frozen trigger and policy

For each matched row, compute total-variation distance `TV=0.5*sum(abs(p_53-p_midpoint))` across the six ordered D011 probabilities. For each UTC calendar day `D`, compute one threshold from exact #53 matches whose `decision_time_utc` is strictly earlier than 00:00 UTC on `D-7 calendar days`. The threshold is the empirical 90th percentile of past TV values using NumPy's linear quantile definition. Trigger only when current `TV > threshold`; ties at the threshold do not trigger.

Require at least 1,000 training rows, 30 station-dates, and all eight stations. If support is short, trigger no rows for that day. On triggered rows, use the frozen #53 PMF at full weight. On all non-triggered rows and all rows missing #53, use the normalized midpoint PMF exactly. Thresholds use only forecasts and midpoint probabilities; no outcome labels are used to set triggers.

## Metrics and gate

**Primary:** all-row equal-station/date overlay RPS minus raw midpoint RPS over all 10,652 rows, including midpoint fallbacks.

**Separate views:** matched-only equal-station/date RPS delta over the 9,890 #53 matches; triggered-only raw-row conditional RPS delta as a diagnostic; and trigger support by station, station-date, month, and local-time band. The triggered-only diagnostic is not a separate pass gate.

Use 20,000 paired calendar-date bootstrap replicates resampling dates jointly across stations. The fixed seeds are in the registry. Advance only if the all-row delta is at most `-0.001`, its paired 95% interval upper bound is below zero, at least six of eight station means improve, no station mean worsens by more than `+0.005`, and the raw-row open-tail delta is at most `+0.005`. A miss is terminal for this rule on these rows; do not alter the percentile, date cutoff, support, trigger, fallback, or gates.

## Fail-closed and interpretation

Commit the registry and scorer before running the input-only PMF/trigger preflight. That preflight may read committed forecast parameters, market PMFs, keys, and quote times; it must not load winner labels or score fields. Stop before outcome scoring on any source identity, quote alignment, row/key/station count, fallback, PMF, trigger-support, or midpoint-RPS reproduction mismatch. Score one locked policy once and persist aggregate metrics only.

All outcomes are exposed ACIS-proxy labels. Historical source-ready timing, quote-time event-rule lineage, settlement equivalence, executable prices, fills, fees, and slippage remain unverified. A passing score is still correlated historical development evidence, not an edge or production qualification.
