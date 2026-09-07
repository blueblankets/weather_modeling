# Weather model next-experiment audit v1

Date: 2026-09-06
Status: worker audit complete; lead audit found corrections and incomplete source-feasibility work
Branch: codex/luna-max-weather-research-audit-v1

## Bottom line

The current evidence supports a narrow next step: audit and, with approval, test current-run model/observation residuals in a fresh exact-05:00 V5 experiment. It does not support treating the existing geographic-v2 source ablation or the legacy ridge comparison as causal confirmation.

The legacy center advantage is broad in the six-station proxy-label sample, but the no-retraining time-history diagnostic does not show a simple recency signature: the legacy model has 120 usable dates in every matched row, and the legacy-minus-V5 absolute-error gap is negative in every complete month from February through June 2026. Geographic-v2 materially changes GFS more than HRRR and improves raw GFS skill in the shared sample, but it is still only qualified for offline characterization.

## Verified repository facts

### 647 matched V5/legacy decisions

The row-level table is preserved at reports/research/requested_weather_diagnostics_v1/v5_legacy_647_matched_0500.csv. It has one row per station-date with final ACIS label, V5 base, V5 corrected center, legacy ridge center, observed max by 05:00, V5 component maxima, legacy component maxima, and absolute errors. The per-station MAE table is v5_legacy_per_station_mae.csv in the same directory.

| station | n | V5 base MAE | V5 center MAE | legacy center MAE |
|---|---:|---:|---:|---:|
| KATL | 88 | 2.648 | 1.959 | 1.010 |
| KBOS | 109 | 2.692 | 2.148 | 1.233 |
| KDEN | 119 | 2.168 | 1.654 | 1.384 |
| KLAX | 148 | 2.293 | 1.369 | 0.870 |
| KPHX | 79 | 2.938 | 0.984 | 0.709 |
| KSEA | 104 | 1.847 | 1.628 | 1.101 |
| **pooled** | **647** | **2.393** | **1.628** | **1.062** |

V5 correction helps substantially versus its base (1.628 vs 2.393°F MAE), but legacy remains 0.565°F better than V5 center on the pooled proxy sample. This is not a settlement-authoritative result.

### Geographic-v2 versus V6 raw source skill

The direct label comparison is preserved in reports/research/followup_weather_diagnostics_v1/v6_geographic_v2_label_skill_summary.csv.

| family/split | n | V6 MAE | geo-v2 MAE | geo-v2 minus V6 paired | geo more accurate |
|---|---:|---:|---:|---:|---:|
| HRRR all, pooled | 1,949 | 2.301 | 2.331 | +0.031 | 47.5% |
| HRRR horizon-complete, pooled | 227 | 1.932 | 2.025 | +0.093 | 41.9% |
| HRRR horizon-truncated, pooled | 1,722 | 2.349 | 2.372 | +0.023 | 48.3% |
| GFS all, pooled | 1,945 | 3.044 | 2.825 | -0.218 | 64.0% |
| GFS same initialization, pooled | 1,144 | 3.014 | 2.792 | -0.222 | 67.7% |
| GFS different initialization, pooled | 801 | 3.085 | 2.872 | -0.213 | 58.7% |

The source-difference table reports mean absolute daily-max differences of 1.217°F for HRRR and 0.633°F for GFS. HRRR has no same-initialization rows in the retained comparison; all 1,949 are different initialization. GFS has 0.457°F mean absolute difference when initialization matches and 0.884°F when it differs. These are useful diagnostics, not evidence that geographic-v2 is causal or universally better.

### Legacy Open-Meteo construction audit

The retained legacy collection code is scripts/data/collect_open_meteo_models.py. It requests:

- endpoint: https://historical-forecast-api.open-meteo.com/v1/forecast;
- latitude/longitude for each station;
- start_date/end_date over the requested date range;
- daily=temperature_2m_max;
- models gfs_seamless,ecmwf_ifs04,icon_global,gem_global.

It reads daily.time and each temperature_2m_max_<model> array, then stores those daily values in Fahrenheit-derived CSVs. The rolling-ridge producer (scripts/research/ensemble_to_market_error_transfer.py) converts the ECMWF archive values from Celsius to Fahrenheit, combines GFS/ICON/GEM/ECMWF with an HRRR daily-max input, standardizes within a trailing 120-calendar-day window, selects alpha from a small holdout slice, and refits on the full window. The stored legacy ridge output is therefore a direct daily-target model on five daily-max inputs, not the V5 residual model.

The follow-up `legacy_openmeteo_validity_v2` audit resolves this question. All
2,588 global component values in the 647-row comparison reproduce exactly from
Open-Meteo's stitched short-lead series, and all 647 HRRR values reproduce
within 0.1 F. The selected daily maximum occurs after the 05:00 decision on
73.0%-94.0% of rows by component. A fixed-24-hour replay of the same rolling
ridge scores 2.164 F MAE versus 1.625 F for V5 on their 620-row common set.
The legacy benchmark is therefore a **hard drop**, not an unresolved causal
comparison. See `reports/research/legacy_openmeteo_validity_v2/REPORT.md`.

### V5 training-row construction

The exact functions are in scripts/research/build_intraday_probability_training_view_v2.py and scripts/research/train_intraday_probability_model_v5_operator_residual.py:

- the panel creates multiple decisions per event date, then the training view collapses the threshold surface to one row per station/date/decision;
- date_weights() assigns each retained training row weight 1 / count(date), so every event date has total weight one;
- features and train-only median/mean/scale preprocessing are computed from the rows inside the training dates;
- folds use 120 initial train dates, 30 calibration dates, two embargo dates, and 30 test dates;
- label_available_at_utc > decision_time_utc is enforced on input rows, and fold construction leaves the two-date embargo between calibration and test.

For representative KATL fold 1: 120 training dates produce 6,698 training rows, 30 calibration dates produce 1,685 rows, two embargo dates produce 110 rows, and 30 test dates produce 1,600 rows. Independent lead reconstruction finds **29 unique exact-05:00 decisions on 29 dates**, with no duplicate station/date/time key; 2026-02-23 has no exact-05:00 row. The earlier count of 116 was a threshold-expanded count, not a count of decisions. This confirms that the current V5 fit is mixed-intraday and date-weighted; it is not a 05:00-only training fit.

### Geographic-v2 provenance and trajectory capability

The geographic-v2 timestamp-readiness audit independently reconstructed 4,848 selected trajectories and matched 42 input hashes, but the mirrored dataset was incomplete (48,475 / 48,480 jobs, with five unresolved after recovery). Its Last-Modified cutoff margin is source-object metadata, not contemporaneous receipt proof. The separate causal source-readiness report retained 1,949 exact-05:00 decisions but marked all 11,925,376 forecast rows availability_certified=false.

The rich-native evaluator already has selected-run age, availability age, previous-run, revision-max, revision-mean, and trajectory-shape features. Those features are outside V5 and the existing rich-native result is exploratory. The next V5 experiment therefore does not silently import them.

## Phase 1 capability findings

- NOAA-native GFS and HRRR retention is hourly temperature_2m/TMP. No retained native daily TMAX field or TMAX index-selection contract exists in the current GFS/GEFS paths.
- GEFS memberwise local-day maxima are reconstructible from retained temperature_2m_f_by_member trajectories. The current diagnostic computes per-member maxima, then mean, population spread, and member count.
- Panel v2 computes current-run residuals for HRRR and GFS. On the 1,949 exact-05:00 panel decisions, HRRR residual is present on 1,909 rows and GFS residual on 1,903 rows. The V5 training view excludes both fields.
- The existing source-ablation script recomputes source-dependent maxima, consensus, disagreement, missingness, and V5 source-minus-base features. It leaves current-run residual fields fixed because V5 does not consume them; this is recorded in FEATURE_COVERAGE.json.

## Phase 2 NBM and external-source findings

The deterministic NBM v4.1 payload is substantially collected and source rechecked, but the latest evaluator did not reach scoring. It failed on an identity-binding mismatch between the source-recheck manifest's VM-state paths/hashes and the evaluation forecast inputs. This can be repaired without recollection only if both identities are proved to represent the same immutable bytes; a genuine mismatch must still fail closed.

The repository does not contain retained NBM probabilistic MaxT/PMaxT, GFS MOS, LAMP, or NDFD observations. A lead external-source audit nevertheless establishes that public product/archive paths exist for all four. That is a **feasibility finding, not a recovered-data or causal-availability pass**. See `EXTERNAL_SOURCE_FEASIBILITY.md` for product semantics, archive limits, version boundaries, and the recommended acquisition order.

## Decision table

| candidate | evidence state | decision |
|---|---|---|
| legacy rolling ridge | strong proxy-label numerical result; temporal availability unresolved | keep as noncausal diagnostic only |
| geographic-v2 source substitution | GFS raw skill improvement, HRRR neutral/slightly worse; source readiness incomplete | do not qualify for confirmatory V5 fit |
| current-run HRRR/GFS residuals | existing panel fields with 1,909/1,903 coverage; not in V5 view | predeclare a fresh exact-05:00 experiment |
| trajectory/run-revision features | implemented in separate exploratory pipeline | defer until source/label contract is frozen |
| NBM deterministic feature | payload complete but evaluator blocked before score | repair existing evaluator only |
| NBM probabilistic MaxT, MOS, LAMP, NDFD | no retained source capability evidence | no-go for this branch |

## Deliverables and limits

- SOURCE_CAPABILITY_MATRIX.csv records capability status and evidence.
- EXPLORATORY_ARTIFACT_AUDIT.json records producer hashes and isolated reproduction results.
- FEATURE_COVERAGE.json records residual coverage and source-ablation dependency handling.
- NBM_EXISTING_WORK_AUDIT.md records the no-recollection repair path.
- EXTERNAL_SOURCE_FEASIBILITY.md records the missing official-source feasibility audit.
- LEAD_AUDIT.md records independent verification, corrections, and remaining no-go gates.
- NEXT_EXPERIMENT_PREDECLARATION.md is the one frozen next experiment.
- The final experiment was not fitted or scored during this task.
