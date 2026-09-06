# Rolling daily-high adaptation V1 — deferred draft, never executed

This draft was paused before commit, delegation, or execution when the user
identified the geographic-v2 source certificates omitted from the V6-view
assessment. It is retained as design history, not an approved experiment.
Do not execute it. Complete `geographic_v2_timestamp_readiness_v1/TASK.md`
first, then the lead must freeze a new source choice and experiment contract.
References below to frozen inputs describe the proposed design only.

## Question and decision authority

Does a 120-calendar-day station-specific fit outperform an expanding fit when
both directly predict the ACIS daily maximum from exactly the same three
05:00-local forecast features? This isolates the effect of finite training
history, including its interaction with calibration-selected regularization.
The lead agent owns this design. The Luna Max worker implements and executes it
without changing the question, input surface, split, metrics, or gate.

This is an assumption-conditioned engineering experiment on an already
inspected window. It is not a strict historical availability certification,
untouched validation, V5 promotion, or market/payout evaluation. The completed
source-readiness audit establishes the limitation before results: forecast
availability uses configured delays and HRRR often ends before the final local
hour. Those exact partial-horizon remaining maxima are intentionally preserved
as predictors; they are not renamed complete daily-high forecasts. Training a
daily-high target from partial-horizon predictors is permitted with this limit.
No older or later run is substituted to fill a horizon.

## Frozen inputs and exclusions

`configs/rolling_daily_high_adaptation_v1.json` is the executable contract.
Its hashes bind the existing V5 station-view config and source-readiness
lineage. Verify every station view byte/size, manifest and validation hash from
that config; require PASS producer/validation verdicts. Verify the lineage
gzip hash and unique (station, event_local_date, decision_time_utc, model) keys.
Use all eight listed stations and 2025-09-01 through 2026-06-29 inclusive.
Select exactly 05:00:00 in the station timezone, requiring the local date to
equal event_local_date, and at most one row per station-date. Never use a later
intraday row when 05:00 is absent. Join the three temperature-family lineage
records exactly to each decision. Nonmissing selected cycles, artifact paths,
64-character artifact and grid hashes, and assumed availability <= decision
must be present. Preserve certified/assumed flags and source identities.

Retain only decisions with finite HRRR remaining maximum, GFS remaining
maximum, and GEFS mean remaining maximum, all three corresponding missing
indicators equal to zero, finite max-so-far/consensus and finite daily outcome,
and a non-authoritative label whose declared availability is after its own
decision. Expected common source-complete surface: 1,945 station-dates. Fail
closed on a contrary count or source identity; do not repair it by imputation.
Emit a coverage ledger over all 2,416 station-dates, distinguishing absent 05:00
views and source missingness. Unexpected malformed/duplicate/late source data
is an error rather than a silent exclusion.

Ridge's only features, in this exact order, are hrrr_remaining_max_f,
gfs_remaining_max_f, and gefs_mean_max_f. Its target is the existing bound
label_max_temp_f. Max-so-far and consensus are used only by the fixed operator
comparator. Labels/timestamps may govern chronology and scoring; no label-derived
feature is allowed. Prohibit legacy target-date archives, new ACIS replacements,
market prices/payouts, ICON/GEM/ECMWF proxies, other observation predictors,
forecast-member imputation, horizon extension, and test-outcome tuning.

## Complete-date daily refits and two embargoes

Test every calendar date D from 2026-02-15 through 2026-06-29 inclusive.
All interval boundaries below are station-local calendar dates, not counts of
surviving records. Refit independently for each station and test date:

- Test: the exact D 05:00 row, if source-complete.
- Calibration: dates [D-32, D-2); 30 calendar dates, excluding D-2 and D-1.
- Fit end (exclusive): D-34, leaving a further two calendar dates between fit
  and calibration. Expanding fit is [2025-09-01, D-34).
- Rolling fit: [D-154, D-34), exactly 120 calendar days, intersected with the
  source-complete surface. Do not reach farther back when dates are missing.
- Every training label must have declared availability <= 05:00 on D-32.
  Every calibration label must have declared availability <= 05:00 on D.
  Drop unavailable labels with an explicit eligibility reason, never move the
  cutoff. The historical availability fields themselves remain assumptions.
- Require at least 60 training rows for each ridge and 15 common calibration
  rows. If either fit fails, omit all three model predictions for that
  station-date and record the reason. Use exactly the same test and calibration
  samples for the two ridges and operator comparator.

The test loop must not use D's outcome until predictions and hyperparameters
for D have been determined. Earlier test dates may enter subsequent training
or calibration only when these frozen chronological boundaries permit it;
this is a declared prequential daily-refit evaluation, not a fixed holdout fit.
Emit every fit/calibration date key and maximum label-availability timestamp
in a fold ledger so this can be independently audited.

## Model form, tuning, and comparator

For each station/refit/window, standardize the three inputs using training-only
mean and population standard deviation; replace a zero standard deviation
with one. Fit an unpenalized intercept and ridge coefficients minimizing
sum of squared residuals + alpha * sum(beta squared). Each row has weight one.
The candidate center is the direct linear prediction, with no floor or
clipping. Coefficients and all scaling parameters must be emitted per fold.
Use alpha in [0.1, 1, 10, 100, 1000].

For each candidate center, use an untruncated logistic distribution with scale
in {0.25, 0.50, ..., 8.00} F. Jointly choose alpha and scale minimizing mean
analytic logistic CRPS on the calibration dates. Ties within 1e-12 select
largest alpha, then smallest scale. The operator comparator's location is
max(max_temp_so_far_f, consensus_remaining_max_f); select its scale independently
on the identical calibration dates, tie-breaking toward smallest scale.
Do not refit on calibration rows after tuning. No exponential-decay fit,
residual architecture, conditional width, or V5-prior feature in this experiment.

All three distributions are untruncated and have no absorbing atom/floor.
This common distribution rule isolates adaptation and permits a proper score
over the whole real line; it differs deliberately from V5's distribution.
For outcome y, location mu, scale s, z=(y-mu)/s:
CRPS = s * (abs(z) + 2*log1p(exp(-abs(z))) - 1).
Do not substitute V5's finite-grid score or compare their numerical scores
as though they were identical. Median/center MAE is abs(y-mu).

## Evaluation, uncertainty, and gate

Primary contrast: rolling_120 minus expanding analytic logistic CRPS.
Negative is better. Average station-date losses within each station, then
equally average the eight station means. There is one decision per date.
Secondary: center MAE; each ridge minus operator CRPS/MAE; per-station scores;
80% and 90% central interval coverage and widths; mean PIT F(y); fraction PIT
<= 0.1, ..., 0.9; selected alpha/scale frequencies and residual bias.
Use logistic central quantiles mu +/- s*log((1+p)/(1-p)) for level p.
Coverage counts endpoints inclusively. ACIS outcomes are rounded, so continuous
PIT calibration is descriptive and not a uniformity-test claim.

Bootstrap the entire 135-date inclusive test calendar synchronously across
stations. For each of 10,000 replicates (NumPy default_rng seed 20260906), draw
ceil(135/7) start indices independently uniformly from 0..134; concatenate
7-consecutive-date circular blocks, wrapping at 135, and truncate to 135
sampled indices. Carry observed paired losses and missingness with the selected
dates. Calculate each station's mean over sampled available rows, then average
the eight means equally. Never fill missing losses or independently shuffle
stations. Require all stations represented in every replicate; fail if not.
Use percentile 2.5/97.5 (NumPy linear quantile) intervals for pooled and station
CRPS/MAE contrasts and leave-one-station-out pooled primary contrasts. Emit
per-station and all eight leave-one-station-out influences.

Advance rolling adaptation only if: each station has >=30 scored test dates;
pooled primary 95% CI upper <0; >=6 stations have negative primary point
differences; and no station's primary CI lies entirely above zero. Otherwise
reject advancement for this specification. Missing station coverage is
INSUFFICIENT_COVERAGE rather than a pass. Favorable secondary results do not
override a failed primary gate. Advancement means a candidate for separate
timing-sensitive/full-history confirmation, never promotion.

As a prespecified timing-margin diagnostic, repeat point contrasts on the
shared subset where all three selected forecasts' assumed availability is at
least 60 minutes before decision, and separately 120 minutes. Report exact
station/date counts and equal-station contrasts only if all eight stations have
at least one row; otherwise report insufficient coverage, not a pooled result.
Do not reselect runs or refit/tune on these subsets. These diagnostics measure
selection margins, not proof of real publication latency or a full timing
sensitivity experiment. Report HRRR short-horizon counts for scored rows.

## Deliverables, execution order, and audit

Allowed implementation: new script
`scripts/research/evaluate_rolling_daily_high_adaptation_v1.py` and new focused
test file `tests/test_evaluate_rolling_daily_high_adaptation_v1.py`. Do not edit
shared model code, frozen configs, this declaration, source audit, or input data.
The worker may append only this milestone's WORKFLOW entries and write reports
under `reports/research/rolling_daily_high_adaptation_v1/`.

Commit and push this predeclaration first. Worker must then implement and run
synthetic behavior tests, commit/push the implementation before computing real
test results, execute the frozen experiment, and separately commit/push results.
Keep work on main in the existing checkout; no extra worktree or visible task.
The explicit project Git protocol authorizes these focused pushes to
https://github.com/blueblankets/kalshi_weather_agent_loops.git.

Required outputs: deterministic source_rows.csv.gz, coverage.csv.gz,
predictions.csv.gz (one row per station-date-model with center, scale, outcome,
CRPS, MAE, intervals/PIT and source keys), folds.json.gz (all fit/calibration
date keys, label cutoffs, scaling/coefficients/alpha/scale), metrics.json,
manifest.json (input/output and producer hashes, code commit and claim limits),
REPORT.md, and HANDOFF.md. Compress with fixed mtime and stable column/order.
Keep forecast lineage through the pinned source ledger plus exact decision
keys; include assumed-delay margin and HRRR horizon flag on source rows.

Tests must protect calendar boundaries with missing dates, both embargoes and
label-availability cutoffs, exact 05:00/DST, duplicate/source mismatch rejection,
train-only scaling and selection, monotone logistic probabilities, proper
CRPS against numerical integration, equal-station aggregation with unequal
counts, deterministic date-block resampling, and independence of D prediction
from D's outcome. Prefer compact synthetic cases covering several invariants.
Do not execute or inspect real test scores before implementation is pushed.

Worker returns branch, starting/ending/every commit, files, exact commands,
tests, input/output hashes, coverage, assumptions/deviations, limitations,
working-tree status and live remote synchronization. Lead waits for the worker,
audits source/split/model/score code and tests, reconstructs headline metrics
from row-level outputs, independently checks selected fits, fixes local errors,
and updates/commits/pushes the final audit before reporting to the user.
