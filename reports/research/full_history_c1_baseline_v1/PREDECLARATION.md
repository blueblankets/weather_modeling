# Full-history C1 baseline v1 — predeclaration

Status: **FROZEN BEFORE SCORING**.  This directory contains the evaluator
contract only.  No real model evaluation has been run for this experiment.

The original frozen execution attempt on 2026-09-19 stopped during input
validation, before any model fit or score, because 3,632 accepted KLAX keys are
physically present in canonical Stage-1 but lack `max_temp_so_far_f` under the
strict preserved-NCEI observation policy.  `AMENDMENT_001_COMMON_ELIGIBILITY.md`
records the source-defined amendment made before any outcome score was exposed.

## Question

Does adding pre-September-2025 weather history improve the already accepted C1
weather architecture when every post-September training, calibration, embargo,
and test decision is held fixed?

The comparison is deliberately paired.  The short and full arms use Stage-1
canonical values on the same accepted +30-minute C1 overlap keys.  The short
arm trains on the accepted fold `train_dates`.  The full arm trains on every
model-eligible Stage-1 date strictly before that fold's calibration start,
while dates on or after 2025-09-01 remain restricted to the intersection of
accepted +30-minute keys and V5-core-eligible canonical Stage-1 rows.  The same
common-eligible calibration/test decisions are used by both arms.  Therefore
the only intended treatment difference is added earlier history.

## Frozen model and eligibility

The model is the accepted C1 architecture: the V5 21-feature station-specific,
date-weighted ridge residual model plus exactly four LAV fields:
`lav_remaining_max_minus_operator_base_f`,
`lav_first_remaining_minus_current_temp_f`, `lav_forecast_age_minutes`, and
`is_missing_lav`.  Ridge alphas are 0.1, 1, 10, 100, 1000; residual correction
is clipped to +/-8 F; calibration jointly selects ridge alpha and logistic
scale from 0.75 through 12 F in 0.25 F steps; the survival grid is 40 through
110 F inclusive in 1 F steps.  The absorbing observed-maximum floor is
unchanged.

Model eligibility intentionally matches V5 core requirements rather than
`row_status == complete`: finite weather-proxy label, finite consensus, finite
observed maximum, and label availability strictly after decision time.  Other
feature missingness remains handled by the accepted training-fold median
imputation and explicit source missingness indicators.

## Frozen identities and evaluation

`config.json` hard-binds the accepted C1 `features.csv.gz` (the +30-minute key
universe), accepted `folds.json`, Stage-1 `PANEL_MANIFEST.json`, and the exact V5
trainer implementation hash.  Any hash, byte count, key count, fold count,
station substitution, duplicate, missing accepted key, or calibration/test key
mismatch fails closed.

The primary result is full-minus-short CRPS, first averaged within station-date
and then equally across stations.  Uncertainty is a 10,000-resample
station-stratified event-date bootstrap with seed 20260919.  Secondary frozen
diagnostics are location MAE, survival bias, per-station effects, local-time
effects, and per-fold training date/row counts.  Both arms score identical test
decisions.  No market prices, payouts, or market outcomes are inputs.

## Execution boundary

Implementation and unit tests may run before the freeze.  The real command
below must **not** be run until this pre-score protocol (code, config, tests,
and this predeclaration) is committed, so the model/evaluation contract cannot
be changed in response to the result:

```text
python scripts/research/evaluate_full_history_c1_baseline_v1.py --config reports/research/full_history_c1_baseline_v1/config.json
```
