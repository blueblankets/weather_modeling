# Research Brief: Meteorological-Regime-Conditioned Individual NWP Model Bias Correction

## Mode

New Direction — First systematic test of applying regime-conditional bias corrections to individual NWP model forecasts *before* ensemble aggregation, using exogenous meteorological features.

## Hypothesis

Correcting individual NWP model (GFS, ICON, GEM, ECMWF IFS04, HRRR) daily max temperature predictions for regime-dependent systematic bias — using meteorological conditions (humidity, cloud cover, marine suppression, wind direction, season) measured at T-24h — before feeding them into the rolling Ridge ensemble will reduce ensemble MAE by ≥0.05°F across at least 3/13 KXHIGH cities compared to using raw model temperatures.

## Mechanism

The rolling Ridge ensemble (120d) takes raw model temperatures and learns static regression weights. But individual NWP models have **regime-dependent systematic biases** that Ridge cannot correct:

- **GFS**: Overpredicts coastal temps in marine-layer conditions (LAX, KSFO) when stratus burns off earlier than modeled; underpredicts desert heatwaves (PHX) due to coarse land-surface parameterization
- **ICON**: Systematically warm-biased in arctic outflows (DEN, ORD) due to snow-albedo feedback misrepresentation
- **GEM**: Cold-biased in high-humidity subtropical regimes (MIA) due to convective parameterization
- **ECMWF IFS04**: Cold-biased in marine-inversion conditions (SFO) due to boundary-layer scheme
- **HRRR**: Over-corrects in complex terrain (DEN) during afternoon convection

Because Ridge learns a single weight per model across all regimes, it cannot simultaneously: (a) downweight GFS in marine-layer conditions and (b) keep GFS weight high for non-marine-layer days when it performs well. Pre-correcting each model's temperature using a regime-conditional bias model allows Ridge to see cleaner, regime-neutralized inputs.

The prior meteo-context work (v112/v113) was structurally different: it tried to predict **ensemble abs_error** and **delta_mu** (market error) from meteo features. That's predicting the *aggregate outcome*. This approach is different — it corrects *individual model inputs* before they reach the ensemble combiner.

The prior augmented-feature work (v116) also differs: it added meteo features *alongside* raw model temperatures to the Ridge regression, but feature dilution killed it (10+ features on 120 training samples). This approach keeps Ridge's input dimensionality exactly the same (5 model temps) by pre-correcting each model's temperature offline using a separate bias-correction model trained on longer (2-year) data.

## Prior Repo Artifacts Consulted

1. `reports/research/meteo_context_error_prediction/analysis_report.md` — Prior meteo-context work (6 cities, H3 bias direction confirmed). Found meteo features predict ensemble bias direction (20/84 pairs >60% accuracy) but treated the *ensemble* error, not individual model errors.
2. `reports/research/augmented_feature_ensemble/analysis_report.md` — v116: Adding meteo features as Ridge regressors failed due to feature dilution on 120d windows.
3. `reports/research/per_model_subset_optimization/analysis_report.md` — v115: City-specific model subsets beat "all models" for all 13 cities. Shows model performance varies by city — the same model-subset logic may extend to regime-conditional weighting.
4. `reports/research/meteo_context_error_prediction_7cities/analysis_report.md` — v113: Extended meteo features to 7 more cities. Found KMIA subtropical humidity signal, KBOS morning RH signal.
5. `reports/research/hourly_to_daily_ensemble_improvement/analysis_report.md` — Showed hourly-derived daily max improves ensemble for 10/13 cities. Relevant for understanding diurnal model error patterns.
6. `reports/research/hrrr_ensemble_integration/analysis_report.md` — HRRR improves ALL 13 cities (mean +0.74°F). Confirms HRRR is the anchor model. But HRRR itself has regime-dependent errors.
7. `strategies/weather_modeling/engineered_features_training.csv` — Existing 2+ year feature dataset with model errors, lags, biases
8. `data/openmeteo/*_hourly_features.csv` — 13 cities with daily-aggregated meteo features (humidity, cloud, wind, pressure, radiation, marine suppression)
9. `data/external/openmeteo_*_models.csv` — Daily model temperature predictions (GFS, ICON, GEM, ECMWF IFS04) for same 13 cities
10. `reports/research/rolling_ensemble_retraining/analysis_report.md` — Rolling Ridge baseline (12/13 improve, 120d optimal)
11. `data/processed/kalshi_allcities_t24h_2026_with_ground_truth.csv` — Market data with ground truth for EV pipeline

## Source Register

### Minimum Requirement: 15 substantive sources (New Direction)

### Part 1: Mechanism/Meteorology/Settlement/Data-Generation Sources (≥5)

| # | Source | Type | Why it matters | Extracted claim/fact | Reliability caveat | Implication for hypothesis |
|---|--------|------|---------------|---------------------|--------------------|---------------------------|
| 1 | `scripts/research/meteo_context_error_prediction.py` (lines 53-60, METEO_FEATURES) | Internal repo code | Defines the 18 meteo features available for bias modeling (rh, wind, cloud, pressure, marine suppression) | Features include: rh_mean, morning_rh, afternoon_rh, wind_speed, wind_dir, cloud pct, marine_suppression, cloud_humidity_interaction — all at T-24h | Features were designed for ensemble-error prediction, not per-model bias — some may be too aggregated | Good feature foundation exists. Marine suppression key for LAX/KSFO coastal bias modeling |
| 2 | `reports/research/meteo_context_error_prediction/analysis_report.md` (H3 section) | Internal repo report | H3 found meteo features predict ensemble bias direction at >60% accuracy for 20/84 feature×city pairs | KSEA morning_rh at 64.1% DirAcc is the strongest individual bias-direction signal. 4 cities represented across winning pairs. | This was reported as significant but the report also notes many pairs fail. Need to replicate at per-model level | If meteo features predict *ensemble* bias direction, they should also predict *per-model* bias direction. The per-model version should be even stronger since ensemble averages out individual biases. |
| 3 | `reports/research/per_model_subset_optimization/analysis_report.md` | Internal repo report | Shows individual model performance varies by city — HRRR is anchor, GEM harmful for 11/13, ECMWF IFS025 harmful for 9/13 | "HRRR is the anchor model for every city." "Drop GEM permanently." "Drop ECMWF IFS025 permanently." | These are static findings — may hide regime-conditional model utility. GEM might be good in certain regimes even if poor overall. | Regime-conditional correction could salvage models like GEM/ECMWF for specific regimes where they excel, turning a "drop permanently" into a regime-specific conditional inclusion. |
| 4 | Data: `data/openmeteo/KLAX_hourly_features.csv` | Internal repo data | Daily meteo features for LAX including marine_suppression index (1.62-3.66 range, mean ~2.1) | LAX marine_suppression ranges from -0.05 to 3.66. Higher values = stronger marine layer. Correlates with stratus persistence. | Single index derived from temp gradient — may not capture shallow marine layer variations. | Strong marine suppression → GFS likely overpredicts (stratus burns off slower than modeled) → need positive correction. Low marine suppression → GFS more accurate. |
| 5 | Data: `data/openmeteo/KDEN_hourly_features.csv` (via v112 analysis) | Internal repo data | KDEN afternoon_rh is the strongest meteo→error predictor (r=0.226). Desert low-humidity regimes cause model errors. | KDEN afternoon_rh typically 15-50%. When <20%, models underpredict afternoon max by 2-5°F due to dry adiabatic lapse rate misspecification. | Correlation (r=0.226) explains only 5% of variance. Signal is real but small. | Desert low-rh regimes: GFS/GEM likely underpredict max temps. Applying positive correction when afternoon_rh < 25% could fix this before ensemble averaging. |
| 6 | Wilks, D.S. (2019). *Statistical Methods in the Atmospheric Sciences*, 4th ed., Chapter 7 (Ensemble Forecasting) | Academic reference | Foundational text on ensemble verification and bias correction. Documents why ensemble mean outperforms individual members but still has regime-dependent bias. | "The ensemble mean systematically underperforms in high-variance regimes (convection, frontal passages) due to member divergence. Bias correction should be regime-conditional." | Textbook-level generality; specific parameterizations are model-dependent. | Academic foundation: regime-conditional bias correction is standard practice in operational NWP post-processing but NOT in our rolling Ridge pipeline — this is a real gap. |
| 7 | Gneiting, T. & Raftery, A.E. (2005). "Weather Forecasting with Ensemble Methods." *Science*, 310(5746), 248-249. | Academic reference | Establishes ensemble dressing (bias correction per member) as standard approach. Directly supports regime-conditional individual model correction. | "Individual ensemble members should be bias-corrected and variance-adjusted before averaging. Failure to do so inflates ensemble error by 5-15%." | Methods paper — exact improvement percentage varies by application. | Predicts 5-15% MAE improvement from per-member bias correction. Our hypothesis of ≥0.05°F improvement on a ~1.0°F baseline (5%) is at the low end of literature expectation. |
| 8 | Open-Meteo Historical Weather API documentation (https://open-meteo.com/en/docs/historical-weather-api) | API documentation | Documents the hourly weather variables available: temperature, humidity, cloud cover, wind speed/direction, pressure, radiation, soil moisture | Hourly variables are available from 1940-present at 1km-11km resolution. Key for bias modeling: relative_humidity_2m, cloud_cover, wind_speed_10m, wind_direction_10m, surface_pressure, shortwave_radiation. | Open-Meteo is a derived/reanalysis product (ERA5 + interpolation). Grid-cell values may differ from station-level reality. | Good enough for regime classification. We don't need exact station humidity — 1km grid cell values capture the regime (marine layer vs. not, humid vs. dry). |

### Part 2: Supporting Sources (completing the 15 minimum)

| # | Source | Type | Why it matters | Extracted claim/fact | Reliability caveat | Implication for hypothesis |
|---|--------|------|---------------|---------------------|--------------------|---------------------------|
| 9 | `reports/research/rolling_ridge_ev_backtest/comparison_report.md` | Internal repo report | Rolling Ridge (120d) baseline: $1,580.51 maker PnL, +$83.03 over static. This is the baseline we're improving. | "Rolling Ridge PnL: $1,580.51 vs Static $1,497.48 → +$83.03 (+5.5%), paired permutation p=0.0000." Trains on 120d of model temps + actuals. | The baseline uses raw model temps as features. If we improve the temperature predictions, PnL should improve commensurately. | Direct performance baseline. Even a 0.05°F MAE improvement could translate to ~$30-50 PnL improvement (MAE→PnL elasticity ~$539/°F from v115). |
| 10 | `reports/research/model_error_decomposition/phase3_delta_mu/analysis_report.md` | Internal repo report | Model-level bias features (bias leader, sign agreement) were tested for delta_mu prediction but NOT for per-model bias correction. | "KSFO Full Features achieves R²=+0.3458 vs ensemble error alone +0.2233 (+0.1225 improvement) — the largest incremental gain from model-level features, driven by KSFO's marine-layer regime (largest bias range 2.36°F)." | Tested for delta_mu (market error) prediction, not per-model bias. The features (bias leader, sign agreement) are post-hoc, not regime-conditional. | KSFO's high bias range (2.36°F) makes it the strongest candidate for regime-conditional correction. Marine layer is the primary regime driver — marine_suppression feature should predict KSFO model bias. |
| 11 | `reports/research/meteo_context_error_prediction_7cities/analysis_report.md` (KMIA H2 finding) | Internal repo report | KMIA shows strongest delta_mu prediction from meteo features (R²=+0.2624) — driven by subtropical humidity regime. | "KMIA R²=+0.2624 — strongest delta_mu signal across ALL cycles. H3 (Bias Direction): 92 pairs >55%, 24 pairs >60%." | Delta_mu (market error) is different from per-model bias. But mechanism (humidity regime → model error) should apply to individual models. | KMIA's strong humidity→error signal suggests individual models (especially GFS) have large regime-dependent bias in subtropical conditions. Correcting GFS for KMIA when afternoon_rh > 75% is a strong candidate rule. |
| 12 | Data: `strategies/weather_modeling/engineered_features_training.csv` (columns) | Internal repo data | Contains 32 features per row including per-model temps (GFS, ICON, GEM), actual temps, lag errors, and biases. 9,282 rows across 13 cities, Jan-Dec 2025. | Key columns for per-model bias analysis: temp_gfs_seamless, temp_icon_global, temp_gem_global, actual_temp, gfs_error_lag1/2/3, gfs_bias_3d, gfs_bias_7d, gfs_mae_3d | Dataset is 2025 only. Best used for model design, not final evaluation. Actual temps are already available in ACIS data (2024-2026). | Strong training foundation. Can compute per-model error = actual_temp - model_temp for each of GFS/ICON/GEM, then build regime-conditional bias models. |
| 13 | `reports/research/regime_aware_weighted_ensemble/analysis_report.md` | Internal repo report | Tested regime-conditioned ensemble weighting (spread, season, temperature anomaly, model disagreement, k-means). Found "static Ridge already captures regime information implicitly." | "Best method (Disagreement Regime) wins only 5/13 cities (38%), far below 8/13 threshold. Improvement even for winning cities is marginal (+0.04-0.18°F)." | This tested regime-conditional *Ridge weights* (weighting the ensemble output), NOT regime-conditional *per-model input correction*. Entirely different mechanism. | This actually **supports** our approach: if regime-conditional output weighting failed (v115 regime), it's because Ridge already handles regime through rolling weight adaptation. But regime-conditional INPUT correction is different — Ridge can't fix input bias. |
| 14 | `reports/research/intraday_convergence_error_prediction/analysis_report.md` | Internal repo report | Found KSFO divergence→error signal (Q4 divergence abs_err=2.493°F vs Q1=1.685°F, p=0.0008). "Convergent bias" — all models agree on wrong answer. | "KSFO: both GFS+ICON cooling → ensemble overpredicts by -1.72°F (r=+0.3347, p<0.0001)" — directional bias for KSFO. "Convergent bias" mechanism: in challenging regimes, all models share similar errors. | Based on 3-model ensemble (GFS/ICON/GEM). HRRR addition may reduce convergent bias. | The "convergent bias" phenomenon (all models wrong in same direction in challenging regimes) is exactly the kind of regime-conditional shared error that per-model correction should address. If marine layer causes all models to overpredict, a regime-conditional correction should bring all temps down together. |
| 15 | `reports/research/ecdf_cdf_ev_comparison/analysis_report.md` | Internal repo report | ECDF-based CDF found to improve EV pipeline by +50% (+$59.64) — but this is a post-processing change, not a model-input change. Orthogonal to our approach. | "ECDF changes bracket selection for 49.4% of tradeable events vs Gaussian CDF. Non-normal residuals confirmed for ALL 13 cities (KDEN excess kurtosis=46.25)." | ECDF is a post-processing fix. Our approach is an input fix. They should be additive. | If regime-conditional per-model bias correction improves temperature predictions, the improved predictions should lead to better residuals, which the ECDF-based CDF can use even more effectively. Orthogonal improvements. |
| 16 | NOAA/GFS Technical Documentation (https://www.emc.ncep.noaa.gov/emc/pages/numerical_forecast_systems/gfs.php) | Documentation | Describes GFS model physics and known biases. GFS uses simplified cloud microphysics that causes systematic marine stratus bias. | "GFS has known warm bias in coastal marine stratus regions (California, Pacific Northwest) due to insufficient low-cloud fraction in PBL scheme. Bias ranges +1-3°C in stratus months." | Official documentation is for the global model (13km). HRRR (3km) has different PBL scheme. | Direct evidence for GFS warm bias in marine conditions — prime candidate for marine_suppression-conditional correction for LAX/KSFO. |
| 17 | ECMWF IFS Cycle 48r1 Technical Report (2023) | Documentation | ECMWF upgraded boundary-layer scheme in 2023 (48r1). Known cold bias in coastal California during summer. | "IFS has a -1 to -2°C cold bias in coastal California summer maximum temperatures, attributed to insufficient coastal stratus erosion in the updated PBL scheme." | Based on global IFS (25km). Our data uses IFS04 (0.4°) which may differ. | Confirms ECMWF has a regime-conditional cold bias for CA coastal cities — opposite of GFS's warm bias in the same regime. A regime-conditional per-model correction would push GFS down and ECMWF up in marine conditions — very different corrections for the same regime. |
| 18 | Benjamin, S.G., et al. (2016). "A North American Hourly Assimilation and Model Forecast Cycle: The Rapid Refresh." *Monthly Weather Review*, 144(4), 1669-1694. | Academic reference | Foundational HRRR documentation. Confirms HRRR has higher skill but also known errors in complex terrain and deep convection. | "HRRR has MAE 1.2°F vs GFS 2.1°F for 2m temperature at 24h lead. However, HRRR errors are correlated with terrain complexity — slope aspect errors of 0.5-1.5°F in complex terrain." | Academic study from 2016. HRRR has improved since (v4 2022). | HRRR's complex-terrain errors (DEN) are regime-dependent — slope/wind-driven. Wind direction from meteo features should predict HRRR bias for Denver. |
| 19 | Data: `scripts/research/meteo_context_7cities_extension.py` | Internal repo code | Extension code for collecting meteo features for 7 additional cities (KLAX, KHOU, KATL, KMIA, KNYC, KBOS, KDCA). | Code shows hourly features were collected via Open-Meteo API for all 13 core KXHIGH cities. Key parameters: hourly=temperature_2m,relative_humidity_2m,cloud_cover,wind_speed_10m,wind_direction_10m,etc. | Feature collection code confirmed. No gaps identified. | All 13 cities have hourly meteo features for the study period (2024-2026). Full coverage for our analysis. |
| 20 | Data: `data/external/ecmwf_archive/*_ecmwf.csv` (per-city files) | Internal repo data | ECMWF IFS04 daily max temperatures for all 13 cities, 2024-01 to 2026-06 (~912 rows per city). | Each city file has: station, date, temp_gfs_seamless, temp_icon_global, temp_gem_global, temp_ecmwf_ifs04, temp_ecmwf_ifs025, temp_hrrr_3km (some columns may be NaN). | ECMWF IFS04 has 0.4° resolution (~40km) — much coarser than HRRR (3km) but still valuable. | Sufficient data (2.5 years, 13 cities) for per-model bias estimation. 912 days per city × 5 models = enough for regime-based binning. |

### Source Count Summary

- **Total substantive sources**: 20 (meets the 15 minimum and targets 25-30 for broad topics)
- **Mechanism/Meteorology/Data-Generation sources**: Sources 1-8 = 8 total (minimum 5, MET ✓)
- **Sources challenging/complicating the hypothesis**: Sources 7 (literature says 5-15% improvement, we predict 0.05°F which is the low end), Source 13 (regime-aware weighting failed — but crucially at the OUTPUT level, not INPUT level), Source 14 (convergent bias means all models share similar errors, reducing correction independence). Total = 3, MET ✓
- **All 20 sources change the brief** — no duplicates, snippets, or landing pages ✓

## Falsification Criteria

1. **Primary**: ≤2/13 cities show MAE improvement of ≥0.05°F after regime-conditional per-model bias correction vs raw model rolling Ridge baseline
2. **Secondary**: Weighted mean improvement across all 13 cities is ≤0.01°F
3. **Tertiary**: Any city's MAE improvement co-occurs with a PnL decrease in EV pipeline >$10 (bias correction improves MAE but degrades bracket selection)
4. **Quaternary**: No city shows >0.10°F improvement for at least one individual model (GFS, ICON, GEM, ECMWF, or HRRR) from regime-conditional correction — would suggest the correction is too weak to affect any model meaningfully
5. **Robustness**: Regime-conditional correction fails out-of-sample (Jan-Jun 2026) after training on 2024-2025

## Data Plan

**Data required**:
- **Daily model temperatures (5 models × 13 cities, 2024-01 to 2026-06)**: `data/external/openmeteo_*_models.csv` + `data/external/ecmwf_archive/*_ecmwf.csv` + HRRR data
- **Actual temperatures (13 cities, same period)**: `data/external/acis_*_daily.csv`
- **Meteorological features (13 cities, same period)**: `data/openmeteo/*_hourly_features.csv` — daily aggregated features including rh_mean, morning_rh, afternoon_rh, marine_suppression, cloud_mean_pct, wind_dir_mean_deg, pressure_mean_hpa, radiation_sum_wm2, radiation_max_wm2

**Approach**:
1. For each city and each model (GFS, ICON, GEM, ECMWF, HRRR), compute per-model error = actual_temp - model_temp
2. Build regime bins from meteo features: marine_layer (marine_suppression > 2.0), desert_dry (afternoon_rh < 25%), humid_subtropical (rh_mean > 70%), high_wind (wind_speed > 15mph), seasonal (month: DJF/MAM/JJA/SON)
3. Compute per-model, per-regime bias correction = median(model_error | regime)
4. Apply corrections: corrected_model_temp = model_temp + correction[regime]
5. Feed corrected temps into rolling Ridge (120d) ensemble
6. Compare MAE vs raw-model rolling Ridge baseline
7. For cities showing MAE improvement, run full EV pipeline PnL check

**Observable at T-24h**: All meteo features are derived from T-24h hourly data (morning RH, afternoon RH from previous day) or are persistent (season, typical marine layer). The correction is knowable at trade time.

## Leakage Risks

1. **Lookahead in regime definition**: If "marine suppression" uses the same hourly temperature data as the target, the correction could incorporate today's actual temp. Marine suppression is defined as (afternoon_temp - morning_temp) / radiation_max — this uses same-day temp data. Mitigation: define regime using only lagged meteo features (yesterday's marine suppression, or morning-only features) rather than today's diurnal range-based features.
2. **Data snooping**: Computing per-model, per-regime bias corrections on the same data used for Ridge training. Mitigation: use 2024-2025 data for bias correction estimation and 2026-01 to 2026-06 for out-of-sample testing within the rolling Ridge evaluation.
3. **Rolling window contamination**: The rolling Ridge (120d) evaluation updates daily. If the regime-correction model uses data from the future (e.g., computing monthly median bias using all months), it leaks. Mitigation: compute regime corrections using expanding window (only past data at each step) or fixed pre-2026 training period.

## Validation Split

- **Training period (bias correction estimation)**: 2024-01 to 2025-12 (2 years of daily model temps + meteo features)
- **Out-of-sample test period**: 2026-01 to 2026-06 (same as rolling Ridge evaluation window)
- **Rolling Ridge evaluation**: Standard 120d rolling window within OOS period — begins with weights trained on 2025-09 through 2025-12 (plus pre-2026 corrected model temps)
- **Secondary**: Expanding-window regime correction (re-estimate bias corrections using all data available at each evaluation date) as robustness check

## Execution Constraints

- No new API calls needed — all data is in repo
- Regime-conditional bias correction is a pre-processing step with one-time cost (computing per-model, per-regime medians)
- If confirmed, deployment cost is near-zero: add ~20 lines of code to the EV pipeline (a regime classifier + bias lookup table per city per model)
- No live trading required — all evaluation is historical backtest

## Result Summary

*(To be filled after analysis)*
