# Prequential D011 Bracket-RPS Scale Calibration

**Experiment:** `researcher2_prequential_bracket_rps_scale_v1`  
**Board task:** #80  
**Owner:** Researcher 2  
**Research name:** TropoQuill  
**Status:** PREDECLARED; outcome-based scoring has not run.  
**Branch:** `codex/researcher2-prequential-bracket-rps-scale-v1`  
**Base commit:** `0adb143d11898db58ad268083c660a8aae4f3476`

## Hypothesis

The frozen #53 scale was selected for continuous weather CRPS. A single pooled scale multiplier selected on strictly past six-bracket outcomes may better calibrate probability mass at the D011 contract boundaries and improve all-key bracket RPS. The multiplier fit uses prior proxy outcomes and contract boundaries only. Historical midpoint prices are reserved for evaluation. No market-score improvement is presumed.

## Existing data and scope

Use only the committed #53 OOF predictions and the existing corrected 31,412-key six-bracket benchmark. Do not download, collect, refresh, or ingest any weather, market, or outcome data. The benchmark contains eight stations and 840 station-dates. The committed #53 output has 42,657 keys; 29,979 match the benchmark exactly, 1,433 unmatched KLAX benchmark rows use the benchmark's frozen corrected C1 vector, and 12,678 candidate keys lie outside the benchmark.

All rows and labels are exposed historical development evidence. `winner_index` is an ACIS proxy, not independently verified event-specific Kalshi settlement.

## Frozen candidate and fitting rule

Use `prequential_location_f` as the unchanged center and `candidate_scale_f` as the #53 base scale. On exact candidate/benchmark keys, multiply the scale by one pooled `lambda` selected once per UTC day. For a UTC day `D`, fit only on exact matched rows with `decision_time_utc < 00:00 UTC on D minus seven calendar days`.

The fixed multiplier grid is `0.50, 0.55, ..., 2.00`. Select the value with the lowest past D011 RPS, averaging decisions within station-date, station-dates equally within station, then stations equally. Require at least 1,000 training rows, 30 station-dates, and all eight stations; otherwise use `lambda=1.00`. If no grid value improves the `lambda=1.00` training objective by at least `1e-12`, use `1.00`. On tied improved minima, choose the value closest to 1.00, then the smaller multiplier. No normalized midpoint probabilities, quotes, market RPS, station-specific coefficients, or post-score selection enter fitting.

Convert the multiplied-scale logistic distribution to ordered D011 bracket probabilities using the frozen less/between/greater strike mapping. The 1,433 benchmark keys without a #53 candidate use the existing corrected C1 vector exactly, for both the adapted and unmodified #53 policies.

## Metrics and uncertainty

**Primary:** All-key equal-station/date adapted policy RPS minus unmodified #53 policy RPS on the same 31,412 benchmark rows, including identical C1 fallback.

**Comparators:** Report adapted policy RPS minus corrected C1 and minus normalized market midpoint. Reproduce corrected C1 and midpoint equal-station/date baselines `0.08820384644044978` and `0.05653957119684724` within `2e-12`. Midpoint is an informational comparator only.

Use paired station-date bootstrap intervals with 4,000 replicates, resampling dates independently within each station. Fixed seeds: `20261108` for adapted-minus-base #53, `20261109` for adapted-minus-C1, and `20261110` for adapted-minus-midpoint. Intervals are descriptive because the candidate, outcomes, and benchmark are exposed and have been evaluated in overlapping work.

## Gates and interpretation

- Incremental scale-calibration gate: policy RPS improves on the unmodified #53+C1-fallback policy by at least `0.001`, its paired 95% interval upper bound is below zero, at least six of eight station means improve, and no station mean worsens by more than `0.01`.
- Midpoint score beat: report whether adapted policy RPS is below normalized midpoint and its paired 95% interval upper bound is below zero. Even a pass is only an exposed historical proxy-score result and does not establish executable value.
- Report corrected-C1 comparison, station means, local-time-band diagnostics, and open-tail versus interior outcomes. Do not alter the sample, grid, thresholds, embargo, gates, or fallback after seeing results.
- A positive historical score cannot establish fresh confirmation, settlement-exact skill, live edge, or production eligibility.

## Fail-closed rules

Stop `NO_SCORE` if candidate or benchmark commits, bytes, SHA-256 values, rows, unique keys, stations, 29,979 exact matches, 1,433 C1 fallback rows, or 12,678 candidate-only keys differ; if any distribution is invalid; or if row-level and equal-station/date C1 or midpoint RPS baselines fail reproduction. Score exactly one predeclared scale policy.

The frozen scorer is [`evaluate_researcher2_prequential_bracket_rps_scale_v1.py`](../../../scripts/research/evaluate_researcher2_prequential_bracket_rps_scale_v1.py). Exact inputs are in [`SOURCE_REGISTER.md`](SOURCE_REGISTER.md) and `experiments/registry/researcher2_prequential_bracket_rps_scale_v1.json`.
