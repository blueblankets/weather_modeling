# Intraday temperature trajectory state V1 — frozen predeclaration

Status: **FROZEN BEFORE FEATURE SCORE INSPECTION OR MODEL SCORING**

## Scientific question

Test whether a compact, causal representation of the recent observed temperature
curve adds predictive information to the corrected fixed-LST V5 weather model
beyond V5's current temperature, running maximum, near-maximum state and simple
30/60-minute slopes.  This is controlled retrospective evidence on already-used
2025-09-01 through 2026-06-29 dates, not pristine confirmation and not a market
or production claim.

The experiment uses all eight corrected V5 stations and all 57 civil-local
research decisions from 05:00 through 19:00 at 15-minute spacing.  The feature
materializer itself accepts an arbitrary timezone-aware decision timestamp; the
15-minute grid is an evaluation surface, not a live cadence.

LAV, market prices, payouts, trades and future observations are excluded.

## Frozen parents and identities

- Git parent: `412e4e8d4c0a1ffa318c352020c6af1b71c7495f`.
- Corrected panel index:
  `reports/research/intraday_settlement_window_alignment_v1/corrected_panels/INDEX.json`
  in the read-only `.settlement-window-alignment` worktree.
- Corrected panel-index SHA-256:
  `c4cf423c73a67d3cb27277984a06a185ab091545da7beb9ce1c5a0c6b5126182`.
- Corrected V5 location and width configurations are the committed
  `intraday_settlement_window_alignment_v1/model_configs/location.json` and
  `width.json` artifacts at the parent commit.
- Settlement membership remains fixed Local Standard Time while decision clocks
  remain civil local time.
- Observations and forecasts are the exact station-specific inputs already bound
  by each corrected panel configuration.  Their path, byte count, SHA-256,
  source manifest and availability policy are revalidated before use.

## Observation and rolling-state contract

For a decision `d`, an observation is eligible only if both
`observation_time_utc <= d` and `assumed_available_at_utc <= d`.  Apply the
existing causal isolated-spike QC separately as of `d`; a later observation may
confirm an earlier spike only when that confirming observation was itself
available by `d`.  Duplicate identical timestamps are collapsed only when their
temperature/source identity agrees; conflicting timestamps fail closed.

All rolling calculations use accepted observations from the fixed-LST event day
and preserve original observation and availability timestamps.  They never fill
or interpolate missing observation minutes.

For each accepted observation timestamp `s`, define the trailing rolling-five
minute value from observations in `(s-5 minutes, s]`.  It is valid only with at
least 4 distinct accepted observation timestamps and at least 3.0 minutes of
effective timestamp span.  Record contributing count and span.  Rolling values
are evaluated only at actual accepted observation timestamps.

For a decision, the state endpoint is the newest valid rolling-five-minute value
whose endpoint is available by the decision.  The rolling-five-minute value is
an ordinary predictive feature, not the ASOS settlement operator and not a hard
probability floor.

Window summaries use valid rolling-five-minute endpoints in `(s-W,s]`:

- 15-minute summaries require >= 5 endpoints and >= 10 minutes span.
- 30-minute trend summaries require >= 8 endpoints and >= 20 minutes span.
- 60-minute summaries require >= 12 endpoints and >= 45 minutes span.

Means are arithmetic means over actual endpoints only.  Robust trend is the
median of all pairwise slopes between distinct endpoints (Theil-Sen style), in
degrees F/hour.  Robust volatility is `1.4826 * MAD` of rolling-five-minute
levels.  No temporal resampling is performed.

## Frozen trajectory features

Observation family `T`:

1. `rolling5_temp_f`: latest valid trailing-five-minute mean.
2. `rolling5_minus_mean15_f`: latest rolling5 minus mean of valid rolling5
   endpoints over the preceding 15 minutes.
3. `mean15_minus_mean60_f`: 15-minute rolling5 mean minus 60-minute rolling5 mean.
4. `robust_trend_30m_f_per_hr`: median pairwise rolling5 slope over 30 minutes.
5. `trend_acceleration_f_per_hr`: 30-minute robust trend minus 60-minute robust trend.
6. `rolling5_range_60m_f`: max minus min rolling5 over 60 minutes.
7. `rolling5_robust_volatility_60m_f`: `1.4826 * MAD` over 60 minutes.
8. `drawdown_from_recent_peak_f`: latest rolling5 minus 60-minute rolling5 maximum.
9. `minutes_since_recent_peak`: elapsed minutes from the most recent exact
   occurrence of the 60-minute maximum to the endpoint.
10. `recent_peak_persistence_minutes`: count of actual valid rolling5 endpoints
    within 1.0 F of the 60-minute peak.  Each observed endpoint contributes one;
    missing minutes contribute zero and are not invented.
11. `trajectory_reversal_count_60m`: sign changes between consecutive meaningful
    rolling5 moves after discarding changes with absolute magnitude < 0.5 F.

Forecast-relative family `R` uses **HRRR only**, because HRRR is an accepted V5
source with hourly temperature resolution and selected-cycle identity in the
corrected panel.  The first frozen materialization exposed a source-lattice design
defect before any candidate score was opened: the newest corrected V5-selected
HRRR run generally begins at a future lead and therefore cannot span the prior
30--60 minutes.  That made features 13--14 structurally missing on 100% of rows.
This pre-score amendment changes only causal reference-run selection, not the
feature formulas, arms, folds, labels, model grids, score, or promotion gate.

For each R feature independently, choose the **latest HRRR cycle causally
available by the decision, no newer than the corrected V5-selected HRRR cycle,
within the corrected HRRR staleness limit, whose single-run valid-time series
brackets every observation timestamp required by that feature**.  Thus the
current residual requires coverage of the current rolling endpoint; the residual
trend requires one same run covering all valid 30-minute residual endpoints; and
the heating residual requires one same run covering the chosen ~60-minute start
and current endpoint.  Never mix cycles within one feature.  A newer-than-parent
run, a run unavailable by the decision, or a run outside the parent staleness
limit is forbidden.  Within the chosen run, evaluate temperature by linear
interpolation between bracketing hourly valid times.  Exact matches are direct.
A forecast value is missing unless both brackets exist and each is no more than
60 minutes from the requested observation timestamp.

12. `current_forecast_residual_f`: latest rolling5 minus reference-run HRRR at the
    same endpoint time.
13. `forecast_residual_trend_30m_f_per_hr`: robust 30-minute trend of rolling5
    observation-minus-HRRR residuals at matching timestamps from one reference run.
14. `observed_minus_forecast_heating_60m_f`: observed rolling5 change from the
    endpoint nearest `s-60m` within +/-5 minutes to `s`, minus one reference-run
    HRRR expected change between those same two actual timestamps.

Controls supplied with every candidate arm are newest-observation age, rolling5
contributing count/span, valid rolling5 endpoint counts/spans in 15/30/60-minute
windows, an observation-family missing indicator and a forecast-relative-family
missing indicator.  Candidate numeric missing values are training-fold median
imputed; the frozen missing indicators remain explicit.

## Arms and model protocol

- `C0`: corrected fixed-LST V5 baseline, byte/numerically frozen from the
  settlement-window repair artifacts.
- `T`: C0 plus an incremental correction learned from features 1-11 and
  trajectory controls.
- `R`: C0 plus an incremental correction learned from features 12-14 and
  trajectory controls.
- `TR`: C0 plus an incremental correction learned from features 1-14 and
  trajectory controls.

`TR` is the only decisive candidate.  T and R are decomposition diagnostics and
cannot replace TR after results are seen.

The candidate ridge is deliberately **incremental** so adding a trajectory family
cannot silently re-estimate C0's existing 21 coefficients.  Within each outer
fold, reconstruct the frozen C0 ridge model and C0 locations for train,
calibration and test rows.  Fit the candidate ridge on outer-train rows only with
target `label_max_temp_f - frozen_c0_location_f` and only that arm's extra
trajectory/control columns.  Candidate location is
`max(max_temp_so_far_f, frozen_c0_location_f + clip(incremental_delta,-8,8))`.
This preserves V5's station-specific date weighting, alpha grid
`[0.1,1,10,100,1000]`, fold-local median imputation and weighted standardization,
walk-forward train/calibration/embargo/test dates, +/-8 F incremental cap,
one-degree 40..110 F survival grid, and station/date weighting.  The trajectory
features do **not** add any new absorbing floor.  C0 must reproduce the corrected
V5 held-out locations, fixed-width scales/probabilities and conditional-width
scales/probabilities within validator tolerances before candidate scoring is accepted.

Rows are one decision state each; the three historical threshold-materialization
rows are never supplied as three training examples.

For the **primary probability comparison**, uncertainty is also frozen: use the
already-corrected C0 conditional-width scale for each decision for both C0 and
the candidate location.  Select the candidate incremental ridge alpha on the
existing outer calibration dates by equal-date CRPS using those frozen C0
conditional scales.  This makes the decisive test an isolated question about
new location information, not a simultaneous uncertainty retune.  All reported
test centers are genuinely outer-fold out-of-sample.

As a secondary fixed-width diagnostic, use the already-frozen C0 fixed V5 scale
for both C0 and each candidate location; do not recalibrate it for a candidate.

Candidate-specific conditional-width refitting is a separate secondary diagnostic.
To prevent a center from training its own width target, that diagnostic trains
width from leave-one-event-date-out candidate centers inside the outer training
partition, with the already-selected outer-arm ridge alpha.  Width ridge
family/features/bounds remain V5-compatible; width alpha and multiplier are
selected only on the outer calibration partition.  No held-out test label
participates in center, preprocessing, width fitting or selection.  This
candidate-specific width diagnostic cannot override the primary frozen-width
TR verdict.

## Frozen metrics and uncertainty

Primary metric: equal-station, equal-station-date CRPS for `TR - C0` on the
complete held-out decision surface using the **same frozen corrected C0
conditional-width scale per decision** for both locations.

Secondary metrics:

- center MAE and its paired difference;
- frozen-C0-conditional-width CRPS for T and R;
- fixed-width CRPS for T, R and TR using the frozen C0 fixed scale;
- candidate-specific OOF-trained conditional-width CRPS for T, R and TR;
- 50% and 90% central interval coverage and mean survival bias;
- station-level CRPS and MAE;
- early/mid/late time bands using the existing progress thirds;
- leave-one-station-out influence;
- trajectory and forecast-relative coverage/missingness by station/time;
- feature coefficients/influence summaries.

Uncertainty is a station-stratified block bootstrap over event dates, 10,000
draws, seed `20260909`.  Each draw resamples dates independently within each
station and averages station means equally.

## Decisive TR gate

TR advances this retrospective engineering gate only if all conditions hold:

1. `TR - C0` primary frozen-C0-conditional-width CRPS < 0.
2. Bootstrap 95% CI upper endpoint < 0.
3. Absolute equal-station CRPS improvement >= 0.01 F.
4. At least 5 of 8 station point estimates improve.
5. No station's equal-date point degradation exceeds +0.02 F CRPS.
6. Equal-station center MAE does not worsen by more than +0.01 F.
7. Absolute 50% and 90% coverage error versus nominal each worsens by no more
   than 0.01 probability units.
8. Overall observation-trajectory coverage is >= 0.80 and every lineage,
   causal-availability, identity, deterministic-build and key-coverage gate passes.

The forecast-relative family may be sparse; its coverage is reported but is not
a separate decisive threshold because missingness is itself predeclared and R is
diagnostic.  No gate changes are permitted after scoring.

## Required falsification and integration tests

Tests must prove: post-decision exclusion; availability-time exclusion; fixed-LST
membership; trailing (not centered) rolling5; no invented missing minutes;
conflicting timestamp failure; spike versus sustained plateau distinction; high
versus low plateau distinction; negative post-peak drawdown and correct peak age;
same-run/same-valid-time forecast residual alignment; KPHX fixed-LST invariance;
one decision weight despite threshold repetition; deterministic real-data bytes;
and materialization at a non-fifteen-minute decision timestamp.

## Frozen outputs

All versioned outputs are under
`reports/research/intraday_temperature_trajectory_state_v1/` and large feature
panels under `data/processed/intraday_temperature_trajectory_state_v1/` when
appropriate.  The final package must contain source/input manifests, coverage,
feature panels or their identity manifests, OOF predictions, fold manifests,
metrics, station/time breakdowns, bootstrap results, feature influence,
independent audit, report/handoff and a complete bytes/SHA-256 inventory.
