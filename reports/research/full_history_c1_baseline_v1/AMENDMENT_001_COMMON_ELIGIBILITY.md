# Amendment 001 — canonical Stage-1 common eligibility

Status: **FROZEN BEFORE ANY MODEL FIT OR SCORE**

The first execution of the frozen evaluator stopped inside Stage-1 input
validation, before `fit_score` was reached.  No CRPS, MAE, calibration choice,
ridge fit, or other model outcome was produced or inspected.

The failed preflight exposed a source-contract mismatch that was already bounded
by the Stage-1 overlap audit.  Every one of the 111,577 accepted +30-minute C1
keys is physically present in canonical Stage-1.  Seven stations retain every
accepted key as V5-core-eligible.  KLAX has 3,632 accepted decisions across 79
dates (2025-09-06 through 2026-06-26) whose canonical Stage-1 row lacks only
`max_temp_so_far_f`.  The accepted historical KLAX surface used the separately
documented five-minute/LCD observation augmentation; canonical Stage-1
deliberately uses the strict preserved-NCEI policy.

The protocol is therefore amended to score the source-defined intersection:
accepted +30-minute C1 keys that are also V5-core-eligible in canonical Stage-1.
This leaves 107,945 accepted overlap decisions before fold selection.  The
restriction is identical for the short-history and full-history arms and is
applied before fitting.  Calibration and test decisions are paired exactly
between arms.  No accepted observation fallback is imported into canonical
Stage-1, and no Stage-1 artifact is modified.

The exact station counts and ineligibility reason are hard-coded in
`config.json`; drift fails closed.  A no-score `ELIGIBILITY_PREFLIGHT.json`
records the fold-level row counts before the amended protocol is committed and
before model scoring resumes.
