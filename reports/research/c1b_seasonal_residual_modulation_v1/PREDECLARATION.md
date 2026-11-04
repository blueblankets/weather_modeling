# C1+B annual-cycle residual modulation — predeclaration

Status: **FROZEN BEFORE CANDIDATE SCORING** after the scorer and input
identities are committed. No candidate model fit or score has been produced.

## Question

Does a smooth annual cycle change how the existing HRRR observation-minus-
forecast residual corrects the 29-feature C1+B ridge center? The only candidate
adds four fixed features: annual sine, annual cosine, and the HRRR residual
multiplied by each harmonic. No other feature family or hyperparameter search
will be run.

## Existing inputs

The model reads the already-materialized Stage-1 panel (2018-07 through
2026-06) and the hash-verified tracked B sidecar. Model training and testing
read rows only through 2025-08. The 32 test blocks are monthly from 2023-01
through 2025-08, covering the full 05:00–19:00 local grid. Earlier dates supply
training rows. Stage-1 partition hashes and row counts are checked against its
PASS manifest; the B sidecar and all model/config code inputs are SHA-bound.

The sidecar manifest contains an absolute data path into an unhanded worktree.
The scorer must not open that path. It reads only the byte-identical, tracked
sidecar at `reports/research/full_history_feature_mechanisms_v1/sidecars/B.csv.gz`
after verifying the expected size and SHA-256.

## Model and time boundaries

For each station and test month, fit the baseline C1+B ridge and the single
33-feature candidate on identical rows and the unchanged V5 training procedure:
date-weighted ridge, training-only imputation/standardization, the frozen alpha
grid, calibration-selected logistic scale, one-degree survival grid, eight-
degree residual clip, and the operator maximum floor.

Let `D` be the first date of the test month in the station's local calendar.
Training rows have event date `< D-44 days` and labels available by local
midnight at `D-37`. Calibration uses dates `[D-37, D-7)` and labels available
by local midnight at `D`. The seven-day gaps on both sides of calibration are
calendar-date embargoes. Test rows cover the month and must have a finite
weather-proxy outcome whose declared availability is after that row's decision
time. Any fold below 365 training dates, 15 calibration dates, or 15 test dates
for a station fails the frozen coverage gate; it will not silently shrink the
sample.

Annual phase is calculated from each station-local event date in the Gregorian
calendar. `days_in_year` is 366 in leap years and 365 otherwise, and phase is
`2*pi*(day_of_year-1)/days_in_year`. February 29 therefore uses day-of-year 60
in the 366-day cycle; there is no interpolation or special correction. The
HRRR-residual interactions remain missing when the underlying residual is
missing and follow the same training-only imputation rules as other features.
Baseline and candidate use the same eligible rows.

The label-availability cutoff governs target labels only. It does not certify
that historical HRRR observation residuals or other input features had been
received by each decision time. This is an explicit limitation, not an
availability claim. The score report will include physical versus core-
eligible Stage-1 counts, ineligibility reasons, and per-station test-period
missing counts/rates for the four B inputs and four added terms.

## Evaluation

The primary contrast is candidate minus baseline CRPS, averaged within each
station-event-date and then equally across stations. Uncertainty uses 10,000
synchronous circular seven-calendar-day date-block resamples with seed
`20261103`. The predeclared advance screen requires a pooled improvement of at
least `0.01°F`, a 95% interval wholly below zero, at least six station point
improvements, and no station interval wholly adverse. Secondary reports include
station MAE, local-time and season splits, 90% interval coverage/width, and
fold-level support and selected hyperparameters.

## Claim limits

This is retrospective weather-proxy development using existing data. The
2018–2025 archive was already used in related model fitting, historical feature
availability relies on assumptions, and the 2026 C1+B scored dates are excluded.
There are no Kalshi quotes, payouts, or exact settlement labels in this
experiment. Even a passing result is not fresh confirmation or a market-edge
claim; it only identifies a candidate for later confirmation.
