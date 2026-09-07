# Next experiment predeclaration: current-run residual augmentation

Status: **CORRECTED FROZEN DESIGN ONLY — DO NOT EXECUTE BEFORE SEPARATE LEAD APPROVAL**

## Question and claim boundary

Does adding the already-defined current-run observation-minus-model residual
feature family to the mixed-intraday V5 training procedure improve its
predictions evaluated at exactly 05:00 local?

This is a predeclared retrospective weather-engineering comparison. The dates
and proxy outcomes have been inspected in earlier work. It cannot establish an
untouched confirmation, an exact Kalshi settlement result, or trading edge.

## Frozen parent identities

- Parent config:
  `configs/intraday_probability_model_v5_operator_residual.json`
- Parent config SHA-256:
  `ea9bee894cb4e7a64933b82833e95918fc51e38b8d6fcc73128577896cd42c44`
- Parent trainer:
  `scripts/research/train_intraday_probability_model_v5_operator_residual.py`
- Parent trainer SHA-256:
  `d1cf8bfef163417e818f5c4f6641cdb8dea26e499f1abba4253c7e89a623a184`

A new experiment ID, config, training-view schema, output directory, and
manifest are mandatory. Existing V5 artifacts must not be overwritten.

## Population and exact evaluation decision

- Stations: KATL, KAUS, KBOS, KDEN, KLAX, KMSY, KPHX, KSEA.
- Candidate dates: the existing training-view range, 2025-09-01 through
  2026-06-29, subject to the unchanged per-station fold builder.
- Training and calibration remain mixed-intraday and date-weighted exactly as
  in V5. This experiment does **not** claim to be a 05:00-only fit.
- Evaluation includes at most one row per station/date whose UTC timestamp,
  converted with the configured IANA timezone, is exactly 05:00:00 local.
- Never substitute a later row when exact 05:00:00 is absent.
- The KATL fold-1 reference has 29 exact decisions on 29 of 30 test dates, not
  116 decisions. All stations/folds must emit their actual inclusion ledger.
- Label: non-authoritative ACIS `label_max_temp_f`. It must satisfy
  `label_available_at_utc > decision_time_utc` and the existing embargo rules.
- No market price, settlement label, geographic-v2 substitution, later model
  run, or newly acquired weather source is permitted.

## Paired comparator and candidate

Rebuild both arms from one newly validated training-view package and identical
station/date/fold rows:

- C0 comparator: exact V5 21-feature transformation and model procedure.
- C1 candidate: C0 plus this four-column residual family only:
  - `hrrr_obs_error_f = current_temp_f - hrrr_current_f`;
  - `gfs_obs_error_f = current_temp_f - gfs_current_f`;
  - `is_missing_hrrr_obs_error`;
  - `is_missing_gfs_obs_error`.

The sign is observation minus model. Reports must not call these values
model-minus-observation residuals.

Residual values may use only the selected forecast run's value valid at or
before the decision and the latest qualifying observation at that decision.
Each residual column is imputed with its C1 training-fold median only. Its
missingness flag is one before imputation. C0 must ignore all four new columns.

Every other feature, base location, correction cap, threshold grid, alpha
grid, scale grid, preprocessing rule, tie-break, and random seed remains
identical between C0 and C1 and to the frozen parent. Both arms independently
select their alpha/width pair on the same calibration rows under the existing
V5 rule.

## Walk-forward isolation

- Preserve the parent per-station fold counts and 120 initial training dates,
  30 calibration dates, two label-embargo dates, and 30 test dates per fold.
- Training dates precede calibration; calibration precedes embargo; embargo
  precedes test.
- Verify actual label timestamps, not merely calendar positions, before each
  fold is fit.
- Each event date has total training weight one; a date with `k` intraday rows
  assigns weight `1/k` to each row.
- Medians, means, scales, coefficients, alpha choice, and width choice use no
  test row or test label.

## Primary metric and frozen decision rule

Primary contrast:

`C1 minus C0 equal-station mean exact-05:00 bounded survival-grid CRPS`

Use the parent's one-degree 40-110 F survival grid so the comparison is paired
with V5. Describe it honestly as bounded grid CRPS, not full-support CRPS.

Use a station-stratified event-date bootstrap with the parent's frozen seed.
C1 advances as an engineering candidate only if all three hold:

1. The upper endpoint of the 95% interval for the primary contrast is below 0.
2. At least six of eight station point estimates have C1 CRPS below C0.
3. No station's entire 95% interval is above 0.

Reject C1 if the lower endpoint of the primary interval is above or equal to
0, or if three or more stations are worse at the point-estimate level.
Otherwise classify the result as inconclusive. Do not revise these rules after
seeing scores.

## Secondary diagnostics

Report paired exact-05:00 location MAE, RMSE, signed bias, feature coverage,
exclusion reasons, selected alphas/widths, and one row per station/fold. These
are explanatory only and cannot override the primary decision rule.

## Required implementation checks before scoring

- New training-view builder preserves one row per station/date/decision and
  binds its parent panel, source, observation, and label identities.
- Exact-05 selection rejects nonzero seconds and duplicate keys.
- Mutating a selected forecast value, observation value, residual value,
  residual missingness flag, source identity, or label timestamp fails closed.
- C0 predictions reproduce the parent V5 implementation on the same paired
  rows to numerical tolerance before C1 is interpreted.
- Tests, config, predeclaration, and validation program are committed before
  any model score is calculated. Results are a separate commit.
