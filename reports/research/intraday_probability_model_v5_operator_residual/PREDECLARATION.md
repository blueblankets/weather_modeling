# V5 Operator-Residual Model Predeclaration

Status: **FROZEN BEFORE THE V5 TRAINER OR RESULTS EXIST**

## Purpose

V4 failed because it discarded information already used by the stronger
benchmark: the maximum temperature observed so far. V5 does not ask a new
model to relearn that obvious physical constraint. Its starting location is:

`max(max_temp_so_far_f, consensus_remaining_max_f)`

The model may only learn a residual correction around that base from causal
weather features. Its final location can never fall below the maximum already
observed.

## Frozen experiment

Use the corrected, independently validated training views for all eight
stations. Fit a separate ridge residual model per station and walk-forward
fold. Each event date has total training weight one so that a date with more
available decision rows cannot dominate the fit. Medians, scaling, and model
coefficients are fit using training dates only.

The feature set, transformations, alpha candidates, ±8°F correction cap,
one-degree 40-110°F threshold grid, folds, embargo, scale grid, tie-breaks,
bootstrap seed, and gate are fixed in the JSON config. Missing forecast values
use training-fold medians together with the already present source-missingness
indicators. No market price, payout, or result is available to fitting or
tuning.

For each alpha, choose a logistic width on the calibration dates and select the
alpha/width pair with the lowest calibration CRPS. Compare its test-date CRPS
against the operator-aware base with its own calibration-selected width.

## Advance gate

V5 advances only if all three conditions hold:

1. The upper endpoint of the station-stratified date-bootstrap 95% interval for
   `V5 - operator baseline` is below zero.
2. At least six of eight station point estimates improve.
3. No station's entire 95% interval is above zero.

A pass is only a retrospective engineering result because these station-dates
have already been inspected during earlier model work. It requires a later-date
or locked full-history confirmation before promotion. A failure rejects this
candidate; it cannot be repaired after seeing the result.

## Deferred width experiment

V5 deliberately keeps one fitted width per station/fold. A conditional-width
model adds another degree of freedom and is tested only if the residual
location model first beats the strong comparator. This isolates whether the
new weather features improve the predicted center before asking whether they
also explain uncertainty.

## Label separation

The ACIS column remains a non-authoritative weather-development proxy. The
hash-bound dual-target layer is sealed during model construction. After
predictions are frozen, it may be opened for a label-sensitivity diagnostic on
the 1,132 exact captured Kalshi payouts. That diagnostic is not a market-price,
trading, or profitability test.
