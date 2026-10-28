# GOES-18 LST skin-air gradient — frozen predeclaration

**Experiment:** goes_lst_skin_air_gradient_v1
**Owner:** Cumulus
**Branch/base:** codex/goes-lst-skin-air-v1 / 392209f8e69b4a2e01093180af1d79dc76b13c3c
**Candidate scoring is prohibited until this declaration and all candidate-building code are committed.**

## Hypothesis and scope

One global, shrinkage-controlled correction based on GOES-18 ABI LST minus nearby accepted ASOS 2-m air temperature will improve the frozen C1+B distribution for the same-day maximum-temperature brackets. The possible mechanism is a local surface-energy signal that changes airport-scale daytime heating; likely failure modes are cloud-selective retrieval gaps, spatial mismatch, product error, model-input overlap, and weak relationship to the daily maximum.

This is a one-spring retrospective development experiment using only the frozen eight-station C1+B OOF rows dated 2026-02-03 through 2026-06-29. It cannot establish seasonal or future-year transfer. Weather-proxy labels train the correction. Market information is excluded from model fitting.

## Frozen input identities

All SHA-256 values refer to exact file bytes. The C1+B source commit a18556cc2bab79acc030aa40151d443157a21577 is an ancestor of the experiment base commit.

| Input | Path / identity |
|---|---|
| Experiment base | Commit 392209f8e69b4a2e01093180af1d79dc76b13c3c |
| C1+B feature config | reports/research/full_history_feature_mechanisms_v1/config.json, SHA-256 79c0f8c688db8086d97d4a8018b10ba368c5058bd91363f84c5d489a00515e3f |
| C1+B prediction artifact | reports/research/full_history_feature_mechanisms_v1/scored/B/predictions.csv.gz, 42,657 rows, SHA-256 1f1cb3b930ff6312bb1ac38926b5b65fd0b7c9def9a52e6d0e9b3c1c7cc7660c |
| C1+B B manifest | reports/research/full_history_feature_mechanisms_v1/scored/B/manifest.json, SHA-256 b651294a6e1419d5ab540318df4844b778a8b08d30d9e3d0c32178ddcf9fd292 |
| B folds | reports/research/full_history_feature_mechanisms_v1/scored/B/folds.json, SHA-256 d94869495c355d1e736d022aead51bb009be9d7df72e0e030e06c87779a69211 |
| B metrics artifact identity only | reports/research/full_history_feature_mechanisms_v1/scored/B/metrics.json, SHA-256 82d634967eb7b29d74bd0d5fdf59cb6677ee2c7f37939fbc7aa58121fa1dd812 |
| Stage-1 panel manifest | data/processed/full_history_causal_training_panel_v1/PANEL_MANIFEST.json, SHA-256 3c9f3d456b4a90efaae1867c2446cd7310f7b8d53c162cdf5c799095885b3325 |
| Station coordinate catalog | configs/geographic_rich_native_transfer_v1.json, SHA-256 3eb7638563f288fc6f593ba727b7400cb0e70abc8916ee0c58fe96154758073c |
| Market comparison rows, evaluation-only | .weather-vs-kalshi-root-cause-audit-v1/reports/research/weather_vs_kalshi_root_cause_audit_v1/decomposition_rows.csv.gz, SHA-256 0f6cf97fc4f069cf2d598253f0abe1a6fab0c1ae8e67950d9a828e8de1331f77 |

## Fixed population and split

Reference OOF rows contain 42,657 unique (station, event_local_date, decision_time_utc) keys across eight stations and 141 dates. Keep every frozen row in the model population. Dates before 2026-05-01 are the only coefficient-fitting rows (24,084 decisions, 82 dates); dates from 2026-05-01 through 2026-06-29 are the held-out set (18,573 decisions, 59 dates). Do not change the boundary or drop rows based on GOES availability.

The evaluation-only market artifact has 12,540 rows on the exact 59 held-out event dates; 12,276 match C1+B keys (97.89%). The 264 unmatched rows are all KLAX. Market RPS is evaluated only on the exact 12,276-key intersection. If this key coverage falls below 80% of market rows on the fixed held-out event dates, stop market evaluation and report the coverage failure.

## Feature and availability contract

Source: NOAA public GOES-18 ABI-L2-LSTC M6 CONUS NetCDF objects. For each decision, use the eligible file with the latest scan-end timestamp subject to all of the following:

1. Scan end is no later than decision time.
2. The current S3 LastModified timestamp is no later than decision time.
3. Scan-end age is from 0 through 90 minutes.
4. The nearest pixel to the airport coordinates from the frozen station catalog is within the CONUS image grid; compute the station's GOES viewing zenith geometrically and require at most 70°.
5. LST is not fill and falls in product valid raw range 9200–61200; DQF equals 0. Decode the packed LST using the file scale and offset.
6. Pair with the nearest accepted Stage-1 temperature_2m observation within ±10 minutes of scan end, with both observation time and assumed availability time no later than decision. Ties choose the earlier observation timestamp.

Convert LST K to °F, keep the ASOS source in °F, and set gradient_degF = LST_degF − air_temp_degF. The Stage-1 ASOS archive declares historical_archive_assumed_delay (+15 minutes) with certification false. That assumption is retained and reported; it is not upgraded to source-verified receipt time. The S3 LastModified value is the currently observed object time, not a preserved historical version ledger. Any resulting finding is a retrospective proxy screen only.

For a decision without a valid pair, set the feature missing and leave the C1+B distribution unchanged. Do not add a missingness indicator, use future scans/observations, or select the evaluation population by feature completeness. Report valid-feature row and station-date coverage separately. Require at least 25% valid feature rows in both train and test, and at least 20 valid station-dates in each of at least six stations in each split; otherwise stop without fitting/scoring.

## Candidate construction

The frozen reference for this experiment is C1+B's candidate_location_f and candidate_scale_f from the B prediction artifact. Do not confuse that with B's embedded C1 parent_* comparator.

On valid training feature rows only, compute a weighted gradient mean and SD using equal station weight, then equal station-date weight within station, then equal decision weight within station-date. Standardize g to z. Fit exactly one coefficient to the training residual label_max_temp_f − reference_candidate_location_f:

    beta = sum_i(w_i * z_i * r_i) / (sum_i(w_i * z_i^2) + 1.0)

The ridge penalty is fixed at 1.0 in standardized-feature units. There is no intercept, station effect, interaction, feature search, or retuning. For test rows with a valid feature, set candidate location to reference location plus clip(beta*z, -3°F, +3°F); otherwise set it to reference location. Candidate scale is always reference candidate_scale_f. Candidate output must include every fixed test key and contain no held-out labels, prices, or settlement outcome fields.

## Locked scoring protocol

1. Feature extraction and key/availability preflight may inspect only the frozen reference keys, GOES files, Stage-1 observation records, and market keys. Do not inspect market prices or outcomes during preflight.
2. Fit on pre-cutoff weather-proxy labels and produce all held-out candidate location/scale/probability predictions. Commit the candidate output and fit manifest before opening any held-out weather-proxy label, market probability, quote, or settlement-temperature column. The separate locked evaluator at scripts/research/evaluate_goes_lst_skin_air_gradient_v1.py must verify clean HEAD byte identity for the candidate, fit manifest, preflight, registration, protocol, source register, and both code files before scoring.
3. The **primary metric** is held-out candidate-minus-C1+B exact bracket RPS on the 12,276 matched market keys, averaging decision scores within station-date and then weighting stations equally. Use the authoritative D011 mapping S(k)=P(T≥k): lower 1-S(c), interior S(f)-S(c+1), upper S(f+1).
4. The candidate passes the model-improvement gate only if its primary paired difference is at or below −0.001 RPS, its 95% station-stratified event-date bootstrap upper endpoint is below zero, at least six of eight station point differences are below zero, and no station 95% interval lies entirely above zero.
5. The **market-beating gate** is separate: candidate-minus-normalized-market-midpoint RPS must have a 95% bootstrap upper endpoint below zero on the same exact keys. A pass means lower retrospective informational score than the matched midpoint benchmark; it does not establish executable edge or profitability.
6. Secondary diagnostic: candidate-minus-reference CRPS in °F on all 18,573 test keys, equally averaging station-date then station. Require a 95% bootstrap upper endpoint below zero to support weather-value improvement; report regardless of primary outcome.
7. Bootstrap: 10,000 fixed-seed (20261028) station-stratified event-date resamples; compute paired differences and percentile 95% intervals. Report all station point estimates and intervals.
8. Evaluation is a single registered candidate (search_limit=1, one sealed submission). No alternative cutoff, slope, feature definition, outlier rule, station subset, or source version may be tried against this test set. Any subsequent iteration requires fresh dates or a new experiment ID and protocol.

## Stop and interpretation rules

- Stop before fit if source archive retrieval, frozen input hashes, exact key parity, date split, feature algorithm checks, 80% market-key coverage, or feature coverage gates fail.
- Stop and record NO_ADVANCE if any locked score gate fails.
- Only if both the model-improvement gate and market-beating gate pass may this result be labelled DEVELOPMENT_ADVANCE_TO_FRESH_CONFIRMATION_ONLY.
- No change to the live model, no trade recommendation, no fill simulation, no transaction-cost conclusion, and no integration claim follows from this screen.
