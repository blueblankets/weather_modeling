# Prequential D011 Scale Calibration of Frozen R6 #55

**Experiment:** `researcher2_prequential_asymmetric_bracket_scale_v1`  
**Board task:** #81  
**Owner:** Researcher 2  
**Research name:** ThermoSkein  
**Status:** PREDECLARED; outcome-based scoring has not run.  
**Branch:** `codex/researcher2-prequential-asymmetric-bracket-scale-v1`  
**Base commit:** `7b9bfb4915466e1740d357ccf4d3a0b8e8d44329`

## Hypothesis

R6 #55 selected a fixed asymmetric logistic distribution. A single pooled scale multiplier selected from strictly past D011 bracket outcomes may improve six-bracket ranked probability score while preserving the frozen B location and selected skew. Fitting uses exact matched outcomes and contract boundaries only. Normalized market midpoint probabilities are reserved for evaluation; no market-score improvement is presumed.

## Existing data and scope

Use only the committed #55 predictions and existing corrected 31,412-key benchmark. Do not download, collect, refresh, or ingest any weather, market, or outcome data. The candidate has 42,657 keys, 29,979 exact matches, 1,433 unmatched KLAX benchmark rows using the benchmark's frozen corrected C1 fallback, and 12,678 candidate-only keys. The benchmark has eight stations and 840 station-dates.

All outcomes and candidate rows are exposed historical development evidence. `winner_index` is an ACIS proxy, not independently verified event-specific Kalshi settlement.

## Frozen candidate and fitting rule

Use saved `b_location_f`, `b_scale_f`, and `selected_skew` from #55. Verify that `candidate_location_f` equals `b_location_f` and that skew is on the frozen seven-value grid. For each UTC calendar day `D`, multiply `b_scale_f` by one pooled `lambda` selected from exact matched rows whose `decision_time_utc` is strictly earlier than 00:00 UTC on `D - 7 calendar days`.

The fixed multiplier grid is `0.50, 0.55, ..., 2.00`. Select the value with the lowest past D011 RPS, averaging decisions within station-date, station-dates equally within station, then stations equally. Require at least 1,000 training rows, 30 station-dates, and all eight stations; otherwise use `lambda=1.00`. If no value improves the `lambda=1.00` training objective by at least `1e-12`, keep `1.00`. On tied improved minima, choose the value nearest 1.00, then the smaller value. Keep the saved asymmetric skew unchanged, using the source distribution's wider/narrower tail formula. Do not use midpoint probabilities, market RPS, or quotes in fitting.

On the 1,433 benchmark keys without a #55 row, use the existing corrected C1 vector exactly for both the adapted and unmodified #55 policy. Do not interpolate, forward-fill, substitute nearby decisions, or change the benchmark population.

## Metrics and uncertainty

**Primary:** All-key equal-station/date adapted-policy RPS minus the unmodified #55+C1-fallback policy RPS on the same benchmark rows.

**Comparators:** Adapted policy minus corrected C1 and minus normalized midpoint. Reproduce equal-station/date C1 and midpoint baselines `0.08820384644044978` and `0.05653957119684724` within `2e-12`.

Use paired station-date bootstrap intervals with 4,000 replicates, resampling dates independently within each station. Fixed seeds: `20261114` for adapted-minus-#55, `20261115` for adapted-minus-C1, and `20261116` for adapted-minus-midpoint. Intervals are descriptive because the model, outcomes, and benchmark are exposed and overlap previous evaluations.

## Gates and interpretation

- Incremental scale-calibration gate: adapted RPS improves on the matched #55+C1 policy by at least `0.001`, the paired 95% interval upper bound is below zero, at least six of eight station means improve, and no station mean worsens by more than `0.01`.
- Report whether the adapted policy beats normalized midpoint and its paired interval. A pass is informational only and does not establish executable value.
- Report station means, local-time-band results, and open-tail versus interior results. Score one locked candidate only; do not alter the sample, grid, thresholds, embargo, gate, or fallback after scoring.
- No historical result establishes fresh confirmation, settlement-exact skill, live edge, or production eligibility.

## Fail-closed rules

Stop `NO_SCORE` if candidate or benchmark commit, bytes, SHA-256, rows, unique keys, stations, match/fallback/candidate-only counts differ; if any probability vector is invalid; or if C1 and midpoint RPS baselines fail reproduction. Do not load candidate label, saved metric, or realized-error columns during candidate construction. Persist aggregate metrics only.

The frozen scorer is [`evaluate_researcher2_prequential_asymmetric_bracket_scale_v1.py`](../../../scripts/research/evaluate_researcher2_prequential_asymmetric_bracket_scale_v1.py). Exact inputs are in [`SOURCE_REGISTER.md`](SOURCE_REGISTER.md) and `experiments/registry/researcher2_prequential_asymmetric_bracket_scale_v1.json`.
