# Predeclaration — Station Residual Partial Pooling v1

**Research identity:** Celdren Varr  
**Experiment ID:** `station_residual_partial_pooling_v1`  
**Predeclared before candidate implementation and evaluation:** 2026-10-28  
**Branch:** `codex/station-residual-partial-pooling-v1`  
**Base commit:** `392209f8e69b4a2e01093180af1d79dc76b13c3c`  
**Status:** frozen protocol; no candidate model code or candidate scores exist yet

## 1. Question and hypothesis

Test whether a shared linear response to C1 residual features, combined with penalized station-specific departures, improves probabilistic daily-maximum forecasts over the accepted C1 station-specific ridge model. The hypothesized gain is reduced estimation variance while retaining local station corrections. No result is assumed.

## 2. Data and immutable identities

- Eight stations: KATL, KAUS, KBOS, KDEN, KLAX, KMSY, KPHX, KSEA.
- Accepted +30-minute LAV features SHA-256: `64e516bd3c8b794c063755e60c59f64012e6957397cb92af171fde49d6f4d9ad`; 111,577 total accepted keys, 56,929 in the five-block test period.
- Accepted source fold file SHA-256: `481c90fac908dec40313777d9b0b47c207bb1c968b268179637ef9aed9e9ddb3`.
- Stage-1 panel manifest SHA-256: `3c9f3d456b4a90efaae1867c2446cd7310f7b8d53c162cdf5c799095885b3325`.
- Reference C1 config: `reports/research/full_history_c1_baseline_v1/config.json`, SHA-256 recorded in `ELIGIBILITY_PREFLIGHT.json`.
- Eligibility: exact accepted C1 finite-target, label-after-decision, station, and Stage-1 overlap rules. Before 2025-09-01, eligible Stage-1 history is allowed; on/after that date, only the accepted +30m / Stage-1 eligible intersection is allowed. The test universe is the exact eligible-key intersection shared by both forecast arms.
- The preflight found 55,219 eligible test decisions across folds (10,354; 11,870; 8,751; 12,190; 12,054); 1,710 of 56,929 accepted test keys fail the frozen C1 eligibility rule. Full station/fold counts and causal label-availability checks are in `ELIGIBILITY_PREFLIGHT.json`. No candidate fitting or scoring occurred during preflight.
- The outcome is the existing ACIS daily maximum proxy. It is not settlement-exact Kalshi truth. LAV availability is the accepted historical +30m design and is not receipt-time certification.

## 3. Causal date partitions

The fixed test range is the 150-day union of the accepted C1 test dates, January 31 through June 29, 2026. All stations share each test date. A fold's training rows are all eligible dates strictly before calibration start. Calibration covers the 60 calendar days ending three days before the test start; the two immediately preceding test dates are embargoed. Exact date ranges are fixed below.

| Fold | Training dates | Calibration dates (60) | Embargo (2) | Test (30) |
|---|---|---|---|---|
| 1 | `< 2025-11-30` | 2025-11-30–2026-01-28 | 2026-01-29–2026-01-30 | 2026-01-31–2026-03-01 |
| 2 | `< 2025-12-30` | 2025-12-30–2026-02-27 | 2026-02-28–2026-03-01 | 2026-03-02–2026-03-31 |
| 3 | `< 2026-01-29` | 2026-01-29–2026-03-29 | 2026-03-30–2026-03-31 | 2026-04-01–2026-04-30 |
| 4 | `< 2026-02-28` | 2026-02-28–2026-04-28 | 2026-04-29–2026-04-30 | 2026-05-01–2026-05-30 |
| 5 | `< 2026-03-30` | 2026-03-30–2026-05-28 | 2026-05-29–2026-05-30 | 2026-05-31–2026-06-29 |

The common-date holdout prevents the pooled model from learning another station's target for a test date. Each fold's latest eligible training/calibration label availability precedes its earliest eligible test decision timestamp; all five gates pass. Later folds may use earlier test-period labels only when those dates have become historical, consistent with walk-forward operation. The original offset per-station test folds are not used for the primary comparison.

A preliminary 30-day calibration-only coverage check had only 8 KATL and 7 KAUS eligible station-dates in fold 4. Before any model fit or candidate score, calibration was changed uniformly to 60 days. Final calibration support ranges from 33 to 60 eligible dates per station, per fold. This decision uses coverage only, not model outcomes.

## 4. Frozen feature and distribution specification

Use the existing 21 V5 features, in their declared order:

`hrrr_minus_operator_base_f`, `gfs_minus_operator_base_f`, `gefs_mean_minus_operator_base_f`, `gefs_std_max_f`, `current_minus_max_f`, `mins_since_max_temp`, `near_max_count_1f`, `near_max_duration_mins`, `temp_slope_30m`, `temp_slope_60m`, `current_minus_dewpoint_f`, `hrrr_supp_wind_speed_ms`, `hrrr_supp_cloud_pct`, `model_disagreement_std_f`, `solar_elevation_deg`, `local_hour_sin`, `local_hour_cos`, `is_missing_hrrr`, `is_missing_hrrr_supp`, `is_missing_gfs`, `is_missing_gefs`.

Append the existing four LAV fields in the accepted C1 order:

`lav_remaining_max_minus_operator_base_f`, `lav_first_remaining_minus_current_temp_f`, `lav_forecast_age_minutes`, `is_missing_lav`.

For every row, `operator_base = max(consensus_remaining_max_f, max_temp_so_far_f)` and training target is `label_max_temp_f - operator_base`. Transform features with each fold's training data only: unweighted training median imputation, then equal-station-date-weighted mean and population standard deviation; scales below `1e-12` become 1. No feature selection, market field, source addition, or post-hoc clipping change is allowed.

Use the accepted 40°F–110°F integer survival grid with 1°F steps. Convert location and scale to survival probabilities with the existing logistic function. Candidate and comparator locations both use the exact C1 absorbing floor:

`max(max_temp_so_far_f, operator_base + clip(predicted_residual, -8°F, +8°F))`.

The per-fold local C1 comparator jointly selects per-station ridge alpha from `[0.1, 1, 10, 100, 1000]` and logistic scale from `0.75°F` through `12.0°F` by `0.25°F` on the 60-day calibration period, using the unchanged C1 calibration objective. The selected station scale is shared by comparator and candidate for that fold. This isolates center pooling; no candidate width or distribution-shape retuning is permitted.

## 5. Candidate fit and selection

For station `s` and standardized feature vector `x`, candidate residual prediction is:

`r_hat = μ + x·β + δ_s + x·γ_s`.

`μ` is a common unpenalized intercept; `β` is the shared 25-feature slope vector. Each station has an intercept deviation `δ_s` and 25 slope deviations `γ_s`. Fit by weighted ridge minimizing:

`Σ_i w_i (r_i − μ − x_i·β − δ_{s(i)} − x_i·γ_{s(i)})² + α||β||² + αλΣ_s(δ_s² + ||γ_s||²)`.

For each fold, let `D_s` be the number of eligible training dates for station `s`, `n_{s,d}` the number of eligible decisions on date `d`, and `D_bar` the mean `D_s` across the eight stations. Use row weight `w_i = D_bar / (D_s n_{s,d})`. Thus each station has the same total training weight, every station-date has equal weight within its station, and decisions within that date divide its weight equally. All preprocessing is fit with these training weights except the median, matching V5 preprocessing.

Candidate tuning grid is fixed at common alpha `[0.1, 1, 10, 100, 1000]` crossed with deviation penalty ratio `λ = [0.01, 0.1, 1, 10, 100]`. For each pair, fit on the training partition and predict calibration locations. Select the pair minimizing mean calibration CRPS after averaging decisions within station-date and dates within each station, then giving each of the eight stations equal weight. Calibration uses the C1 per-station scale fixed above. Ties break by largest alpha, then smallest lambda. No test outcomes or market quotes enter fit, preprocessing, selection, or scale choice.

## 6. Scores and precommitted gates

**Primary weather metric:** per-row C1-grid CRPS (sum of squared differences between 71 logistic survival probabilities and `1[label >= threshold]`), averaged first within station-date, then across dates within each station, then equally across the eight stations. Primary contrast is pooled candidate minus synchronized local C1 in °F.

**Uncertainty:** 10,000 paired bootstrap replicates, seed `20261028`. Sample 30 calendar dates with replacement independently within each of the five fixed test folds, using the same date draws across all stations and both arms. Recompute the equal-station/date contrast. Report the percentile 95% interval. No unpaired row bootstrap.

**Weather pass:** candidate-minus-C1 point estimate must be at most −0.01°F and its 95% upper confidence bound must be below 0.00°F.

**Station guardrails:** for every station, report equal-date candidate-minus-C1 CRPS. No station may exceed +0.02°F worsening; KMSY may not exceed +0.01°F.

**Tail guardrails:** after forecasts are locked, map both distributions to observed Kalshi contract brackets using the corrected survival mapping in `weather_vs_kalshi_authoritative_benchmark_v1/INTEGRATION.md`. On quote-available paired keys, separately score Brier loss for the contract's lower-open and upper-open tail events. Candidate minus C1 must be no greater than +0.005 for either tail. Report survival bias and calibration diagnostics regardless.

**Market score and claim:** after the forecast artifact is written, hashed, and committed, join historical normalized midpoint prices on exact eligible keys with an available market quote. Evaluate ordinal bracket RPS using the accepted inclusive bracket rules and paired event-date bootstrap. Report candidate-minus-C1 and candidate-minus-market RPS on the same quote-available keys. A claim that this experiment beat the historical Kalshi midpoint panel requires candidate-minus-market point estimate below 0 and its 95% upper confidence bound below 0. A proxy-weather pass without this market gate is not a market-beating result. Missing quote coverage is reported and cannot be imputed as a win.

No threshold may be changed after test forecasts are locked. No market data may be joined before that lock. No live trades are part of this experiment. Passing these gates does not authorize model promotion or establish fills, fees, settlement-source parity, or executable edge.

## 7. Blinding, artifacts, and stop rules

1. Commit this predeclaration, source register, brief, and preflight before writing model/evaluator code.
2. Commit the implementation before running candidate forecasts.
3. Generate all out-of-fold candidate and comparator forecasts without test-score output. Save deterministic row keys, probabilities, fold IDs, source hashes, and forecasts; hash and commit this forecast artifact.
4. In a separate run, join test labels, compute the frozen weather scores, and save the scored weather report.
5. Only after step 4 is locked, load market quote data, perform the frozen bracket mapping and RPS, and save a separate market report.
6. Fail closed if source hashes, unique decision keys, station universe, fold chronology, label-availability checks, probability monotonicity, or shared candidate/comparator test keys do not match this registration. No fallback data, dropped-station redesign, hyperparameter expansion, or refold after looking at scores.

The experiment addresses an ACIS-proxy model error question over this eight-station, 150-day evaluation. Generalization and settlement-exact market value remain unproven.
