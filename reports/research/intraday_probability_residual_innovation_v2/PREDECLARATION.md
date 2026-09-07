# Current-run residual innovation V2 — fresh confirmation predeclaration

Status: **FROZEN BEFORE FRESH LABEL COLLECTION OR SCORING**

This experiment is a new follow-up to the rejected raw current-run residual
candidate.  The prior 2026-02..2026-06 exact-05 rows have been inspected and
are no longer confirmation data.  They may be used for second-stage training
only.  The sole promotion universe is the untouched local-date block
**2026-07-01 through 2026-08-31** at exactly **05:00:00 local** for the same
eight V5 stations: KATL, KAUS, KBOS, KDEN, KLAX, KMSY, KPHX, KSEA.  This is
496 station-dates.  Before any fresh outcome is opened, every station-date must
be placed in an immutable inclusion ledger.  A row is evaluable only when the
latest causal Page-2 observation and every source needed to reproduce fixed C0
are available under the frozen source rules.  Source-incomplete rows remain in
the ledger with their exclusion reason; they are never silently dropped,
replaced by another station/source, or restored after outcomes are known.  The
primary score uses the full pre-outcome source-evaluable subset.

## Fixed comparator

C0 is not refit by this experiment.  For each station, use the highest-fold
`c0_model` and `c0_scale_f` already committed in the immutable rejected
experiment's `model_outputs/folds.json`.  The source file and commit are hash
bound in the experiment config.  Fresh C0 features use the exact parent V5
21-feature transformation and operator base.  C0 location, scale, coefficients,
preprocessing statistics, cap, and floor may not change in response to any V2
feature or fresh result.

## Exact-05 second-stage training surface

The second stage is trained only on the 791 previously scored exact-05 rows in
the immutable paired-prediction file.  Its target is

`label_max_temp_f - c0_location_f`.

These rows are training data, not evidence for promotion.  No result on them
may be used to alter the rules below after this file is committed.

The aligned-error predictor itself is defined only on historical rows whose
frozen current-observation source product is Page-2, matching the fresh source
family.  Non-Page-2 OOF rows remain part of the 791 target ledger but have
missing innovations and therefore do not enter a coefficient fit requiring
that innovation.  They are never silently substituted with a different
historical observation source.

## Time-aligned model error

For each decision, take the latest qualifying observation available by the
decision.  For each model, select the latest model cycle satisfying the frozen
availability assumption (HRRR +45 minutes; GFS +210 minutes).  Evaluate that
single selected run at the **observation timestamp**, not merely at the latest
model valid time before 05:00.

* HRRR: use native NOAA HRRR hourly fields including f00.  Linearly interpolate
  2-m temperature between the two same-run hourly valid times bracketing the
  observation timestamp.  Exact valid-time matches are used directly.
* GFS: use native NOAA GFS 0.25-degree hourly output through 120 h.  Linearly
  interpolate between the two same-run hourly valid times bracketing the
  observation timestamp.  Exact matches are used directly.
* A residual is missing if a same-run bracket is unavailable or either bracket
  is more than 60 minutes from the observation.  No 1-2 hour stale value may be
  relabeled as a current residual.

Raw aligned error is always observation minus model.

## Causal expected bias and innovation

For model M, define

`innovation_M = aligned_obs_minus_M - expected_bias_M`.

Expected bias is station/model/solar-regime specific and is computed without
the row being predicted.  Solar regimes are frozen as:

* `deep_night`: solar elevation < -12 degrees
* `nautical`: -12 <= solar elevation < -6 degrees
* `civil`: -6 <= solar elevation < 0 degrees
* `sun_up`: solar elevation >= 0 degrees

For an old training row, expected bias is the arithmetic mean of qualifying
aligned errors from the same station/model/regime on strictly earlier local
dates in the preceding 120 calendar days.  At least 20 regime-matched values
are required; otherwise fall back to all same-station/model exact-05 aligned
errors in the preceding 120 days, still strictly earlier.  At least 30 fallback
values are required; otherwise the innovation is missing.

For every July-August confirmation row, expected bias is computed from one
constant trailing-120-day history window ending **2026-06-30**.  The window is
not allowed to shrink or roll forward through July-August.  July or August
observations, errors, labels, or scores may not update the bias climatology.

## Frozen second-stage models

All second-stage fits are pooled across stations, give each station equal total
weight among rows where the fitted predictor(s) are finite, and have **zero
intercept**.
No station coefficient, local-hour coefficient, refit of C0, calibration-width
selection, or post-result tuning is allowed.

Primary candidate H:

`delta_H = beta_H * innovation_HRRR`

where beta_H is the zero-intercept least-squares coefficient fit on finite old
training rows.  If the innovation is missing, delta_H = 0.  Clip delta_H to the
parent +/-8 F correction cap.  Candidate location is

`max(max_temp_so_far_f, c0_location_f + clipped_delta_H)`.

Use the fixed C0 logistic scale; do not recalibrate uncertainty.

Secondary diagnostics, never promotion-selectable in this experiment:

* G: identical construction using GFS innovation only.
* HG: zero-intercept two-predictor least squares using HRRR and GFS innovations
  on rows where both are finite; if either is missing at test, use the
  corresponding one-variable fitted diagnostic if available, otherwise zero.

The HRRR-only arm is primary because the previous failure analysis identified
the historical 3-hour GFS valid-time lattice as a material design defect.  The
new hourly GFS arm is evaluated to learn whether that repair helps, but it may
not replace H after seeing July-August outcomes.

## Fresh feature source and C0 identity

Fresh observations and forecasts must be collected from source-native NOAA/NCEI
archives with station/run/valid-time identity retained.  Fresh labels are the
same non-authoritative ACIS daily-maximum weather proxy family used by V5.
Market prices, Kalshi outcomes/payouts, later forecast runs, and alternative
weather labels are forbidden from fitting, tuning, or weather scoring.

Before opening fresh ACIS labels, implementation must prove on a deterministic,
source-complete pre-July audit sample that the fresh native source path
reproduces the historical V5 raw feature inputs and fixed-C0 predictions to
within declared source-encoding tolerances.  This audit must cover HRRR future
temperature, HRRR supplemental dewpoint/wind/cloud, parent-lattice GFS future
temperature, GEFS member-derived mean/std, Page-2 observation state, consensus,
disagreement, and the final 21-feature V5 transformation.  The audit sample is
chosen only by date/source completeness, never by model error or score.  The
implementation, tests, inclusion ledger, and source-validation evidence must be
committed/pushed before fresh labels are opened.

## Primary score and gate

Primary score is the same bounded one-degree survival-grid CRPS on thresholds
40..110 F used by V5.  Compare H minus C0 on identical fresh station/date rows.
Use 10,000 station-stratified event-date bootstrap resamples with seed 20260907.
If any row in the pre-outcome source-evaluable inclusion ledger lacks a valid
fresh ACIS proxy label, the confirmation is INCOMPLETE and no promotion verdict
is produced; outcome-missing rows may not be silently dropped after opening.

Advance H only if all three conditions hold:

1. pooled equal-station 95% CI upper bound < 0;
2. at least 6 of 8 station point estimates improve;
3. no station 95% CI is entirely above zero.

Reject H if either condition holds:

1. pooled 95% CI lower bound >= 0; or
2. at least 3 station point estimates degrade.

Otherwise verdict is INCONCLUSIVE.  G and HG cannot promote under this
predeclaration regardless of their fresh scores.

## Single-open rule

Fresh ACIS labels and July-August CRPS may be opened/scored exactly once after
all source/feature/C0 identity checks pass and the implementation commit is
pushed.  No rerun with changed rules, no retuning, and no replacement of the
fresh block after seeing results.
