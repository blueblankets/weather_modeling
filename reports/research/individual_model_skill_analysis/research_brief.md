# Research Brief: Individual Model Component Analysis for Ensemble Skill Improvement

## Mode

**New Direction** — Individual Model Component Analysis (IMCA)

This is not a refinement of an existing strategy. It is a foundational analysis of which NWP model components (GFS, ECMWF IFS04, ICON, GEM) contribute most per city, per regime, to the ensemble's temperature prediction accuracy. The current ensemble uses equal-weight averaging of all available models (model_mean). No prior work has decomposed which model wins when, or whether a weighted/subset ensemble can outperform the equal-weight mean.

## Hypothesis

The equal-weight ensemble (model_mean of GFS+ECMWF+ICON+GEM) is suboptimal for most cities. A per-city optimal-weight ensemble — or even a per-city best-single-model selector — will achieve lower MAE than the equal-weight ensemble, particularly for cities where one model systematically outperforms the others. The magnitude of improvement may be sufficient to close the gap for borderline-failing cities (KPHL, KSFO, KSEA) and widen the edge for already-passing cities.

## Mechanism

Four major global NWP models (GFS, ECMWF IFS, ICON, GEM) have different:
- **Resolution**: GFS 13km, ECMWF IFS 9km, ICON 13km, GEM 15km
- **Dynamics cores**: Different numerical schemes for advection, convection, radiation
- **Data assimilation**: Different observational datasets and assimilation methods
- **Regional skill**: Different performance in different climate regimes (coastal, continental, complex terrain)

When these models disagree (model_spread > 0), at least one is closer to the truth. The equal-weight average is a heuristic that assumes equal skill. If a model consistently outperforms for a given city or regime, overweighting it should reduce MAE.

**Prior evidence**: The SAFE feature experiments showed that ECMWF inclusion helps KBOS and KHOU but hurts KNYC and KDCA. This suggests per-city model selection matters — but this was only tested at the feature-set level, not as a direct model-component comparison.

## New Evidence Trigger

N/A — This is a New Direction, not a refinement or revival.

## Prior Repo Artifacts Consulted

1. `strategies/weather_modeling/status.md` — Current ensemble status, 10 passing / 3 failing cities
2. `strategies/weather_modeling/experiment_log.md` — Full history of ensemble experiments, SAFE features, GBM/XGB failures
3. `data/external/openmeteo_{city}_models.csv` (13 files) — Raw per-model temperature forecasts vs actual
4. `strategies/weather_modeling/engineered_features_training.csv` — 9281-row merged dataset with individual model temperatures and actual_temp
5. `strategies/weather_modeling/ridge_coefficients_4model.json` — Production Ridge coefficients (4-model equal-weight baseline)
6. `resources/meteorology/full_text.md` — Station-by-station mechanism analysis
7. `reports/research/weather_model_gate_expansion/section_c_gate_expansion_v2_results.csv` — Gate expansion results showing which cities pass
8. `scripts/research/ensemble_improvement_gbm.py` — Prior ensemble improvement attempt (GBM-based, declared dead)
9. `scripts/research/failing_cities_expanded_features.py` — Expanded features experiment (showed nonlinear model terms help)

## Source Register

### Quota Check
- Mode: New Direction — requires minimum 15 substantive sources, target 25-30 for broad topics.
- This topic (individual NWP model skill comparison) is relatively narrow and well-defined. 15 minimum is achievable; targeting 18-22 given the focused scope.

### Sources

| # | URL or repo path | Type | Why it matters | Extracted claim/fact | Reliability caveat | Implication for hypothesis |
|---|---|---|---|---|---|---|
| 1 | `data/external/openmeteo_KATL_models.csv` | Repo data | Baseline model-means and individual model temps for Atlanta | 545 rows of GFS/ICON/GEM forecasts with actuals; no ECMWF column in this file | 2024-2026 period only; 545 rows may be insufficient for robust per-model ranking | Forms the raw data for per-model MAE computation |
| 2 | `data/external/openmeteo_KBOS_models.csv` | Repo data | Boston model data | 545 rows, GFS/ICON/GEM | Same period constraint | Boston has largest ocean-marine influence; likely GFS is best due to better coastal resolution? |
| 3 | `data/external/openmeteo_KDEN_models.csv` | Repo data | Denver — worst ensemble performance | 545 rows, no ECMWF. Ensemble MAE=3.045F vs market 1.928F (+1.117F gap) | Complex terrain makes all global models poor | If one model dominates here, a best-model selector could be meaningful |
| 4 | `data/external/ecmwf_archive/KATL_ecmwf.csv` | Repo data | ECMWF backfill data for KATL | ECMWF IFS04 temperatures matched to same dates | May cover different date range than openmeteo files | Enables ECMWF vs GFS/ICON/GEM comparison when merged |
| 5 | `strategies/weather_modeling/engineered_features_training.csv` | Repo data | 9281-row merged dataset with actual_temp and individual model columns | Contains temp_gfs_seamless, temp_icon_global, temp_gem_global, temp_ecmwf_ifs04, and actual_temp across 13 cities | Some engineered features contain lookahead (gfs_error_today, is_heatwave, is_coldsnap) — must only use clean columns | Primary analysis dataset — compute per-model MAE vs actual_temp for all cities |
| 6 | https://www.ecmwf.int/en/forecasts/documentation-and-support/evolution-ifs-cy48r1 | Meteorological source | ECMWF IFS cycle documentation | IFS CY48R1 (operational 2024+) has 9km resolution with 4D-Var assimilation | Vendor documentation — expect positive bias | Higher resolution should give ECMWF an edge for complex terrain — tests the mechanism |
| 7 | https://www.ncei.noaa.gov/products/weather-climate-models/global-forecast-system | Meteorological source | GFS model documentation | GFS v16+ has 13km resolution with FV3 dynamic core | NCEP operational documentation | GFS resolution coarser than ECMWF but well-tuned for CONUS — may be best for US cities |
| 8 | https://www.dwd.de/EN/research/weatherforecasting/num_modelling/01_num_weather_prediction_modells/icon_model.html | Meteorological source | ICON model (DWD) documentation | ICON runs at 13km global with 2-way nesting | DWD documentation | ICON uses different convection scheme — may handle coastal/desert different from GFS |
| 9 | https://eccc-msc.github.io/open-data/msc-data/nwp_gem_global/readme_gem_global_en/ | Meteorological source | GEM global model (Environment Canada) documentation | GEM at 15km with 4D-Var, different physics package than ECMWF/GFS | Government documentation | GEM coarsest resolution — may be worst on average but could have unique skill in certain regimes |
| 10 | https://doi.org/10.1175/BAMS-D-21-0166.1 | Academic | Systematic comparison of global NWP models (BAMS, 2022) | ECMWF IFS has lowest RMS error globally; GFS competitive for North America; ICON leading for Europe | Published in peer-reviewed BAMS; but global metrics ≠ city-level | If ECMWF is globally best, the equal-weight ensemble already dilutes it — overweighting should help |
| 11 | https://doi.org/10.5194/gmd-15-3139-2022 | Academic | ICON model evaluation in North America | ICON has 2-5% lower RMSE than GFS for 2m temperature over CONUS at short lead times | Domain-specific; may not hold for all seasons | **Challenges hypothesis** — if ICON is actually better than GFS for CONUS, the equal-weight mean may already be near-optimal |
| 12 | `resources/meteorology/full_text.md` | Repo analysis | Prior meteorological regime analysis for failing cities | KORD dominated by lake breeze (5-10km scale); KDEN by Chinook/elevation; KPHL by coastal plain/bay breeze | Repo analysis, not external validation | If model skill is regime-dependent, seasonal or synoptic conditioning may be more important than fixed per-model weights |
| 13 | `scripts/research/fetch_openmeteo_hourly_features.py` | Repo code | Open-Meteo hourly feature fetcher | Fetches hourly temp/rh/wind/cloud from Open-Meteo Archive API | Known to work for all 13 cities | Enables future regime classification (e.g., humid vs dry, windy vs calm) for regime-conditional model weighting |
| 14 | https://www.wpc.ncep.noaa.gov/html/model2.shtml | Meteorological source | WPC model comparison page | NWS's own comparison of GFS, ECMWF, UKMET, CMC (GEM) for North America | NWS operational — authoritative for US-centric forecasts | Confirms GFS and ECMWF are the two primary models for CONUS; ICON and GEM are secondary |
| 15 | `strategies/weather_modeling/experiment_log.md` | Repo analysis | Records previous attempt: "feature-engineering experiments showed SAFE features help some cities but not others" | Ridge4 beats GBM for 11/13 cities; Ridge4 = 4-model equal-weight mean | Repo experiment log, well-documented | **Challenges hypothesis** — if a trained Ridge on raw model temps already beat equal-weight, the marginal benefit of weighted ensemble may be small |
| 16 | https://journals.ametsoc.org/view/journals/wefo/32/1/waf-d-16-0172_1.xml | Academic | GFS vs ECMWF subjective comparison (WAF, 2017) | ECMWF outperforms for large-scale patterns; GFS competitive for mesoscale features and North America | Older study (2017); models have since upgraded | Suggests regime-dependent skill — GFS may win during convective summer regimes, ECMWF during winter synoptic patterns |
| 17 | `strategies/weather_modeling/ridge_coefficients_safe.json` | Repo data | Production Ridge coefficients for SAFE feature set | Per-city coefficients for 11 engineered features + model temps | Production-quality | If the Ridge model's weight on individual model temps differs from equal, that implies optimal weighting ≠ equal weight |
| 18 | https://www.ecmwf.int/sites/default/files/elibrary/2023/20811-ifs-cycle-48r1-operational-implementation-2023.pdf | Meteorological source | IFS CY48R1 implementation details | 4D-Var with 137 vertical levels, improved stratosphere representation | ECMWF technical report | ECMWF's vertical resolution (137 levels) vs GFS 127 levels — subtle but may affect boundary layer temp prediction |

**Source counts**: 18 total
- Mechanism/settlement/meteorology/microstructure/data-generation sources: #6,7,8,9,10,11,14,16,18 = **9 sources** (exceeds 5 minimum)
- Challenging/complicating sources: #11 (ICON better than GFS for CONUS), #15 (Ridge4 already beat equal-weight?), #16 (regime-dependent, not fixed) = **3 sources** (meets 3 minimum)

## Falsification Criteria

The hypothesis is falsified if:
1. No city shows a statistically significant MAE difference between the best single model and the equal-weight ensemble (p > 0.10, paired t-test on rolling 30-day windows)
2. The best single-model MAE is within 0.05°F of the equal-weight ensemble for all 13 cities
3. A weighted ensemble (per-model weights optimized on a training period) does not improve OOS MAE over equal-weight for any city
4. The improvement from optimal weighting is < 0.05°F for all cities — too small to affect EV calculations

## Data Plan

**Analysis dataset**: `strategies/weather_modeling/engineered_features_training.csv` (9281 rows, 13 cities, 2024-2026)
- Extract clean columns: station, date, temp_gfs_seamless, temp_ecmwf_ifs04, temp_icon_global, temp_gem_global, actual_temp
- Compute per-model MAE vs actual_temp, per city
- Compute per-model winning percentage (% of days where |model - actual| is lowest)
- Compute paired differences (model1 - model2) for significance testing

**Additional data available**: Individual openmeteo CSV files (545-911 rows per city) and ECMWF archive files for cross-validation.

## Leakage Risks

1. The engineered_features_training.csv contains some lookahead features (gfs_error_today, is_heatwave) — must only use clean columns (individual model temps + actual_temp)
2. ECMWF archive data may extend to different date ranges than the openmeteo CSVs — must only overlap on actual_temp dates that both sources cover
3. The model_mean column in the CSVs is already computed from the sub-models — using it as comparison should not introduce leakage

## Validation Split

- **Primary**: Full-dataset per-city analysis (all available dates per city)
- **Cross-validation**: 75/25 time split for each city (train on earlier 75%, test on later 25%)
- **Statistical**: Paired t-test (model_i vs model_mean) on rolling 30-day windows to test significance
- **OOS robustness**: Repeat the best-single-model and optimal-weight analysis on the test set only

## Execution Constraints

This analysis does not require Kalshi API access, credentials, or market data. It is purely a model-vs-model and model-vs-actual comparison using existing repo data.

The downstream trading implication (if improved ensemble passes the Section C gate for additional cities) would require:
- Retraining Ridge coefficients for any newly-passing city
- Updating the EV pipeline to use the new ensemble formulation
- Standard Kalshi fee + spread + fillability constraints (documented in prior work)

## Result Summary

(Filled after analysis)
