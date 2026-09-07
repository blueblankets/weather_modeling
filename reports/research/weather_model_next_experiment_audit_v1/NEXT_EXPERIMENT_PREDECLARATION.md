# Next experiment predeclaration: exact-05:00 current-run residual augmentation

Status: FROZEN DESIGN ONLY — do not execute during this audit.

## Question

Does adding current-run model-minus-observation residual information to the
existing V5 operator-residual location model improve exact-05:00 daily-maximum
forecasts, after preserving the current source, label, and training-isolation
contracts?

## Population and decision

- Stations: KATL, KAUS, KBOS, KDEN, KLAX, KMSY, KPHX, KSEA.
- Dates: the existing training-view date range, 2025-09-01 through
  2026-06-29, restricted to retained station-dates with an exact 05:00 local
  decision row and a non-authoritative ACIS proxy label.
- Decision timestamp: convert `decision_time_utc` to the station's configured
  IANA timezone and require local hour/minute exactly `05:00`.
- Label: `label_max_temp_f`, with `label_available_at_utc > decision_time_utc`.
- No market data, settlement claim, later forecast run, or geographic-v2 source
  substitution is allowed.

## Frozen comparator and candidate

Comparator is the existing V5 operator-residual implementation and its exact
config hash. The candidate adds only the two panel fields already defined by
`build_intraday_probability_panel_v2.py`:

- `hrrr_obs_error_f = current_temp_f - hrrr_current_f`;
- `gfs_obs_error_f = current_temp_f - gfs_current_f`.

The candidate must recompute every dependent feature from the selected source
row. The current V5 feature list already recomputes the source-minus-base
terms, consensus, model disagreement, and missingness; residual fields are
currently excluded from the training view. No GEFS member reweighting,
trajectory feature, weather-source offset, interaction, or extra feature may
be added in this experiment.

## Walk-forward and weighting

Freeze the existing per-station walk-forward schedule and thresholds. For each
fold, use only dates strictly before the fold's calibration/embargo/test
boundary. Preserve the existing two-date label embargo and train-only median,
mean, and scale preprocessing. Each event date has total training weight one:
if a date contributes `k` intraday rows, each row receives weight `1/k`.
Evaluate only the exact-05:00 row from each test event date.

A representative KATL fold under the current V5 view is 120 initial training
dates, 30 calibration dates, 2 embargo dates, and 30 test dates. It contains
6,698 training rows, 1,685 calibration rows, 110 embargo rows, and 1,600 test
rows; the corresponding exact-05:00 test subset is 116 rows.

## Primary metrics and gates

Report pooled and equal-station MAE, RMSE, signed bias, and paired absolute-error
delta (candidate minus comparator). Report one row per station and fold, exact
coverage and exclusion reasons, and feature availability counts. Bootstrap only
at the event-date level after the walk-forward predictions exist.

This experiment is exploratory unless the source/label availability audit and
predeclared gate are approved. It cannot be called a pass on the basis of one
fold, one station, or a post-hoc geographic-v2 source offset.

## Approval gate

Lead approval is required before any fit or score. This file is the only
next-experiment design delivered by this audit; no final experiment was run.
