# KLAX Training View V2 Pilot

Date: 2026-09-02

Status: **PASS FOR TRAINING-VIEW MECHANICS; MODEL NOT YET FIT**

## Result

The accepted LCD-bound causal panel has been converted into a deterministic,
one-row-per-decision training table. The transform removes repeated threshold
rows while retaining three explicit survival targets.

- Input decision groups: 17,214
- Retained complete decision groups: 17,180
- Excluded groups: 34, all due to missing fresh KLAX observation state
- Dates retained: all 302, from 2025-09-01 through 2026-06-29
- Features: 23 weather/observation fields
- Targets: `y_ge_65`, `y_ge_70`, and `y_ge_75`
- Output: 17,180 rows, 34 columns, 540,148 deterministic gzip bytes
- SHA-256:
  `47bc793df2b22c30514e3bf328cd523bba20035145d8b8ceb0fecc6084eb55e3`

Two real builds reproduced the same compressed bytes.

## Complete-group and leakage policy

Each input decision must contain exactly one row for each configured threshold
65, 70, and 75 degrees F. A missing observation excludes the entire decision,
not one threshold row. Partial threshold surfaces, threshold-dependent values in
the shared feature columns, a same-day label already available at decision
time, interpolation, and station substitution all fail closed.

The output includes only the configured weather/observation feature allowlist,
decision keys, targets, and explicit label provenance. It does not include
market prices, contracts, PnL, or execution data. Targets are independently
recomputed from the daily maximum proxy.

## Feature missingness carried forward

Missing forecast values are retained for fold-local median imputation plus
missing indicators; they are not filled during view construction. Missingness
is small for GFS/GEFS (13 and 15 rows respectively), but material for the
30/60-minute temperature slopes (36.8%/35.5%) and HRRR supplemental
dewpoint/wind/cloud fields (24.6% each). These rates must be reported during
model evaluation and are a reason to keep the first baseline compact.

Daily maximum proxy labels range from 58 to 92 degrees F. Decision-row positive
rates are 88.39% at 65 F, 62.18% at 70 F, and 27.35% at 75 F. Rows within a date
share one outcome, so evaluation must split and score by complete event date;
17,180 intraday rows are not 17,180 independent samples.

## Independent verification

The independent validator does not import the builder. It rechecks the exact
panel, producer-manifest, and panel-validation identities; reconstructs the
complete threshold surface; applies the whole-group exclusion rule; recomputes
all targets; and compares every output field in deterministic key order.

Four focused tests pass. They cover deterministic collapse and whole-group
exclusion, changed panel bytes, threshold-dependent feature corruption, and a
semantic output mutation whose refreshed file hash still fails independent
reconstruction.

## Claim boundary and next gate

This artifact makes V2 model training technically possible. It does not itself
establish predictive skill. The next step is a date-grouped expanding
walk-forward baseline with preprocessing fit only inside each training fold,
calibration on later disjoint dates, and final testing on still-later dates.
The ACIS outcome remains a non-authoritative settlement proxy, and this pilot
covers only KLAX and ten months.

