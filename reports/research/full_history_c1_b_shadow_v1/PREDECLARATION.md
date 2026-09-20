# Adopted full-history C1 + B prospective shadow v1

Status: **PREDECLARED BEFORE THE FINAL COEFFICIENT FREEZE AND BEFORE ANY
PROSPECTIVE SHADOW DATE.** The validated full-history C1 lineage was fast-forwarded
to `main` at commit `8faccc5b025b3ad94df58d868a730c896209c0d2` before this protocol was created.

## What is frozen

The prospective comparison contains two station-specific arms: the adopted
25-feature full-history C1 baseline and the validated 29-feature C1+B model.
B is exactly the four predeclared observation-minus-forecast residual/innovation
fields already audited in `full_history_feature_mechanisms_v1`; no feature is
added, removed, renamed, gated on coverage, or redefined.

Retrospective scoring produced fold-specific coefficient vectors, so one final
deployable vector is required. To avoid tuning on the successful held-out B
result, hyperparameters are fixed **before** the final refit by taking each
station's chronologically last fold's calibration-selected alpha and logistic
scale. The baseline uses that station's last full-history C1 fold alpha/scale;
B uses that station's last B fold alpha/scale. After those values are locked,
one final date-weighted ridge is fitted for each arm/station using all exposed
eligible historical weather-label rows through **2026-06-29**, the last date
present in the validated B evaluation universe. This is the last fit.

The frozen artifact records feature order, training date/row counts, alpha,
logistic scale, imputation medians, weighted means, feature scales, intercept,
coefficients, threshold grid, ±8°F correction clip, source artifact hashes, and
the prospective start boundary. Missing values in shadow mode are replaced only
by these frozen medians; the transform is never recomputed.

## Prospective boundary and operation

Only event-local dates on or after **2026-09-21** are eligible for the
confirmatory ledger. July through September 20 are intentionally not backfilled
into the prospective confirmation, even though they postdate the historical
training cutoff. Prediction inputs must not contain labels, outcomes,
settlements, market prices, payouts, or results. The shadow scorer contains no
fit/refit path and fails closed if a date precedes the prospective boundary.

Predictions are written as deterministic immutable per-input batches. Outcomes
are joined later by a separate evaluator; they never feed the scorer or alter
coefficients, preprocessing, scales, features, or source rules.

Every real shadow batch is registered in an append-only SHA-256 hash-chained
ledger whose genesis entry is created by the freeze. Each `SHADOW_RUN` entry
binds the preceding entry, frozen model, scorer, input, batch manifest and
prediction artifact and records `fit_performed=false` and
`model_modified=false`. Reprocessing the same input is idempotent rather than a
second observation.

## Confirmation population and gates

The primary confirmation sample is the **first 75** genuinely new calendar
dates for which all eight stations have settled shadow predictions. Reports
before 75 dates are informational only. If 75 complete dates cannot be obtained
within the first 90 elapsed prospective calendar dates, the result is
`INSUFFICIENT_COVERAGE`, not a resized or selectively extended test.

Confirmation requires all of the following, evaluated on the first 75 complete
dates only:

* candidate-minus-parent CRPS below zero and the station-stratified 95% bootstrap
  upper endpoint below zero;
* every station point estimate no worse than +0.02°F CRPS and no station 95%
  interval entirely above zero;
* candidate 95th-percentile absolute location error no more than 0.25°F above
  parent, candidate >=5°F absolute-error rate no more than 1 percentage point
  above parent, and candidate 99th-percentile per-decision CRPS no more than
  0.25°F above parent.

The bootstrap is 10,000 station-stratified event-date resamples with seed
`20260920`. No threshold is changed after prospective outcomes arrive.

Kalshi data is excluded from both model freezes and shadow scoring. Market data
may be used separately to benchmark the already-adopted C1 baseline; that
benchmark is not allowed to alter B or this confirmation protocol.
