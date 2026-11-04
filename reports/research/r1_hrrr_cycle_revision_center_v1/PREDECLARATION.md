# HRRR run-to-run remaining-maximum revision correction

Status: **FROZEN BEFORE SCORING**. This is an existing-data-only weather
forecast screen. The feature was materialized without labels, outcomes, prices,
or payouts. No collection, refresh, or backfill is part of this study.

## Hypothesis and feature

Given the latest selected HRRR cycle already used by the frozen family B model,
the exact immediately previous hourly cycle's remaining fixed-LST-day maximum
may contain incremental information about family B's location error. The
feature is current-cycle remaining-window maximum minus previous-cycle
remaining-window maximum over the identical set of valid hours strictly after
the decision and before the fixed-LST day boundary. Both issue cycles must be
available under the V6 configured 45-minute delay, must share the same source
grid identity, and must have at least two identical valid hours. Otherwise the
row receives exact family B fallback.

The feature artifact has 62,472 physical keys and 53,526 eligible values.
Historical availability is an assumption, not certified receipt time.

## Frozen correction and data split

The parent is the frozen family B prediction artifact, exactly 42,657 test
rows over the existing 28 station/time folds. Evaluation uses the same test
keys and folds; candidate outcomes do not select rows. Family B predictions
are used as the location and scale baseline.

Stage-1 accepted-key eligibility uses the exact LAV feature and fold blobs from
commit `b9ccf78fa2fded18f93a5b52b5745b8fbee17ed8`, byte-bound in the JSON
predeclaration. They are read from the local Git object store, so this screen
does not depend on or modify another worktree.

Stage-1 rows and proxy labels are read from the existing archived panel at
`data/processed/full_history_causal_training_panel_v1`, bound by its frozen
manifest hash in the JSON predeclaration. The source is read-only.

For each station and fold, estimate a no-intercept ridge slope from rows in the
fold's calibration dates that already have a frozen out-of-sample family B
prediction from an earlier test fold and a finite feature. The response is
observed ACIS proxy maximum minus that earlier out-of-sample family B location.
Each calibration event date has total weight one. Ridge penalty is fixed at
25 date units. Fit only with at least 15 distinct eligible calibration dates;
otherwise use exact baseline fallback for that entire fold. There is no
hyperparameter search.

For a finite test feature, correction is `0.5 * clip(slope * clip(revision,
-2, 2), -2, 2)` °F. The candidate location is `max(existing observed-maximum
floor, family-B location + correction)`. Missing test features and unavailable
fold fits use exact family B location. Family B scale is unchanged.

## Primary evaluation and gate

Primary score is candidate-minus-family-B CRPS, averaged first within
station-date and then equally across the eight stations. The 95% interval is a
10,000-resample station-stratified event-date bootstrap with seed `20260919`.
The single-screen advance gate requires all of:

- CRPS improvement of at least 0.010°F;
- pooled 95% interval upper endpoint below zero;
- point improvement at six or more of eight stations;
- no station 95% interval entirely above zero.

Only a pass advances to a separate market probability screen using existing
frozen market data. A weather-score pass alone is not a claim of market edge,
settlement validity, or live readiness. The ACIS proxy labels and uncertified
historical HRRR availability remain material limits.

The authoritative hashes and exact gate parameters are recorded in
`PREDECLARATION.json`; the scorer refuses to run if any bound input or its own
source hash changes.
