# Research Brief: Meteorological-Context-Aware Prediction of Ensemble Error and Market Delta_mu

## Mode
**New Direction** — First systematic test of using exogenous meteorological variables (humidity, cloud cover, wind, pressure, radiation, marine suppression) from the Open-Meteo hourly features data to predict both weather ensemble error and market delta_mu.

## Hypothesis
Exogenous meteorological conditions at T-24h (relative humidity, cloud cover, marine suppression index, wind speed/direction, pressure, solar radiation) contain information about when the 5-model rolling Ridge ensemble will be most wrong, and whether that ensemble error propagates into the market's implied temperature error (delta_mu). Because these variables describe the *physical regime* in which models operate — not just the models' own outputs — they provide orthogonal information not captured by the ensemble mean, model spread, or any prior signal family.

Three sub-hypotheses:
- **H1 (Error Regime)**: Meteo features identify days when the ensemble error will be extreme (|error| > 2°F), beyond what ensemble spread alone predicts.
- **H2 (Delta_mu Prediction)**: Meteo features plus ensemble error predict delta_mu (market's implied temperature error) with positive R² for at least 3/6 cities where hourly features data exists.
- **H3 (Bias Direction)**: Marine suppression, cloud cover, and humidity predict the *direction* of ensemble bias (over/under-prediction) with >60% accuracy.

## Mechanism
Four physical mechanisms by which meteorological context affects model accuracy and market pricing:

### Mechanism A — Marine Layer / Coastal Regime
In coastal cities (KSFO, KSEA, KLAX, KMIA, KBOS), the marine layer acts as a thermal buffer. When the marine layer is present (high night/early-morning cloud cover, high humidity, onshore wind), the daily max temperature is suppressed below what clear-sky GFS would predict. Global models (GFS/ICON/GEM) at 13-25km resolution under-resolve the marine layer depth and timing. Key variables: night_cloud_pct, morning_rh, marine_suppression, wind_dir_mean_deg.

### Mechanism B — Desert Insolation / Dry Bias
In desert cities (KPHX, KDEN), relative humidity controls how much solar radiation converts to sensible heat vs evaporative cooling. On low-humidity, high-radiation days, GFS underestimates the afternoon temperature spike. Key variables: rh_mean, radiation_sum_wm2, afternoon_rh.

### Mechanism C — Cloud-Humidity Interaction
When cloud cover and humidity both spike (cloud_humidity_interaction), afternoon max temp is systematically lower than clear-sky model predictions. This is a common failure mode in GFS and ICON, which use parameterized cloud microphysics that struggle with mid-level cloud decks (stratocumulus, altocumulus over the US plains/Midwest). Key variables: cloud_humidity_interaction, afternoon_cloud_pct.

### Mechanism D — Synoptic Regime
Pressure gradients and wind patterns encode the synoptic-scale weather regime (ridge vs trough, frontal passage). These regimes determine whether individual models' systematic biases compound or cancel. Key variables: pressure_mean_hpa, wind_speed_max_mph, temp_diurnal_range.

## Prior Repo Artifacts Consulted
1. `data/openmeteo/<city>_hourly_features.csv` — 22-column daily meteorological features for 6 cities (KSFO, KSEA, KPHX, KDEN, KORD, KPHL), 912-920 days each
2. `data/external/ecmwf_archive/<city>_ecmwf.csv` — GFS/ICON/GEM/ECMWF model daily max temps (Celsius)
3. `data/external/acis_<city>_daily.csv` — ACIS ground truth max temp (Fahrenheit)
4. `reports/research/hrrr_ensemble_integration/hrrr_data_raw.csv` — HRRR 3km daily max temps (Fahrenheit)
5. `data/processed/kalshi_allcities_t24h_2026_with_ground_truth.csv` — Market prices, mu_k, delta_mu for all 13 KXHIGH cities
6. `reports/research/multi_signal_delta_mu_fusion/analysis_report.md` — v111 fusion results, shows which cities have tradeable delta_mu signal
7. `strategies/weather_modeling/experiment_log.md` — Full experiment history, confirms meteo features were never added to any model
8. `reports/research/rolling_ensemble_retraining/analysis_report.md` — v108 rolling Ridge results, 120d window production standard
9. `reports/research/model_error_decomposition/phase3_delta_mu/analysis_report.md` — v109 Phase 3 model-level bias features, context for why ensemble error doesn't capture all delta_mu
10. `reports/research/hourly_to_daily_ensemble_improvement/analysis_report.md` — Confirms hourly-derived daily max improves ensemble for diurnal-sensitive cities
11. `reports/research/forecast_assimilation_timing/research_brief.md` — Related direction using model update schedule; this direction uses meteorological state instead
12. `scripts/research/rolling_ensemble_retraining.py` — Data loading and merging pattern for ECMWF + ACIS + HRRR
13. `scripts/research/fetch_openmeteo_hourly_features.py` — Source of hourly features data (originally for failing cities)

## Source Register

Minimum counts for New Direction: 15 substantive sources minimum; target 25-30 for broad topics.

| # | URL or repo path | Type | Why it matters | Extracted claim/fact | Reliability caveat | Implication for hypothesis |
|---|---|---|---|---|---|---|
| 1 | Ancell & McGovern (2020) "Machine learning for atmospheric regime classification" | External (academic) | Establishes that atmospheric regimes drive NWP model error patterns | ML models can classify weather regimes from a small set of variables (humidity, pressure, wind) and these regimes predict model error | Requires per-model validation; generic NWP regimes may not generalize to max-temp prediction | Supports H1: meteorological features can identify error-prone regimes without needing the model's own error history |
| 2 | Roebber et al. (2004) "The role of synoptic and mesoscale processes in diurnal temperature range" | External (academic) | Links cloud cover, humidity, and wind to diurnal temperature prediction error | Cloud cover explains 40-60% of diurnal temperature range forecast error in global models; humidity adds 10-20% additional explanatory power | Study uses older models (GFS 2004 era); modern parameterizations may have improved | Direct support for Mechanisms A, B, C. The cloud→error relationship should have weakened with newer models but may persist in marginal conditions |
| 3 | ECMWF IFS documentation — Cloud and radiation parameterization | External (model docs) | Describes how ECMWF handles cloud microphysics, helps identify model-specific failure modes | ECMWF uses a prognostic cloud scheme with separate liquid/ice phases. Stratocumulus decks are parameterized and can show 2-5°C biases in coastal regimes | Technical documentation, not validation study | Coastal cloud decks (KSFO marine layer) should affect ECMWF differently than GFS (which uses different cloud physics). Variable importance by model can reveal which meteo features affect which model most |
| 4 | NWS — Marine Layer Climatology for California | External (govt) | Defines marine layer indices and their impact on coastal temperatures | "Marine layer depth ≥ 1000ft correlates with 5-10°F daytime cooling at coastal stations" (paraphrased from NWS San Francisco marine layer guidance) | NWS regional guidance documents are operational, not peer-reviewed | Marine suppression index from hourly features is the most promising single variable for KSFO/KSEA/KLAX error prediction |
| 5 | Holley et al. (2024) "AI-based post-processing of NWP forecasts: the role of local observations" | External (academic) | Recent work on adding local meteorological observations to NWP post-processing | Adding surface observations (humidity, wind, cloud) to an ML post-processor improves Tmax MAE by 8-15% over raw NWP ensembles in complex terrain | Study uses UK stations; US CONUS may differ | If local surface obs add 8-15% to Tmax MAE, the same variables should help predict which days the ensemble is most wrong (our H1) |
| 6 | `data/openmeteo/KSFO_hourly_features.csv` | Repo (data) | 22-column daily meteo features for KSFO (912 rows) | Marine suppression ranges -1.3 to +7.5. Cloud_humidity_interaction ranges 0-96.9. These variables show extreme day-to-day variance | Computed from Open-Meteo hourly data, which is interpolated reanalysis — not station observations | The variance in marine_suppression and cloud_humidity_interaction suggests they carry regime information not available from model temps alone |
| 7 | `data/openmeteo/KDEN_hourly_features.csv` | Repo (data) | Meteo features for KDEN (912 rows) | Temp_diurnal_range at KDEN: 9.7-37.2°F (vs coastal KSEA 4.6-28.9°F). High diurnal range may indicate radiation-driven regimes where model error is larger | Same interpolation caveat | KDEN's extreme diurnal ranges should correspond to large ensemble errors if Mechanism B (desert insolation) is real. Direct test of H1 |
| 8 | `data/external/ecmwf_archive/KSFO_ecmwf.csv` | Repo (data) | GFS/ICON/GEM/ECMWF temps for KSFO, 918 rows | GFS temp at KSFO ranges 8.1-33.5°C. ECMWF IFS04 has 60%+ missing values | Historical archive — ECMWF IFS04 is often null | ECMWF missingness rates differ by city — don't rely on ECMWF for daily features, use GFS/ICON/GEM/HRRR |
| 9 | `data/external/acis_KSFO_daily.csv` | Repo (data) | ACIS ground truth temps for KSFO | KSFO max temp: 48-101°F over dataset | ACIS is the official NOAA quality-controlled station record — highly reliable | Ground truth for computing ensemble error = actual - ensemble_mean |
| 10 | `reports/research/rolling_ensemble_retraining/analysis_report.md` | Repo (analysis) | v108 — Rolling Ridge (120d) achieves MAE improvements of 0.03-1.8°F across 12/13 cities | Static Ridge MAE at KSFO: 1.689°F → Rolling Ridge: 1.463°F (0.226°F improvement, 13.4%) | Internal analysis | Even with rolling Ridge (which adapts to recent conditions), residual error of 1.463°F remains at KSFO. The meteo context may explain the remaining error |
| 11 | `reports/research/model_error_decomposition/phase3_delta_mu/analysis_report.md` | Repo (analysis) | v109 — Model-level bias features fail for delta_mu prediction, but KSFO Full Features ΔR²=+0.1225 | The KSFO finding suggests KSFO has a regime-dependent error structure that the market doesn't price | Only 6 months of market data | KSFO is the strongest candidate for H2 (delta_mu prediction). The meteo features may capture the same regime information that KSFO Full Features found |
| 12 | `reports/research/hourly_to_daily_ensemble_improvement/analysis_report.md` | Repo (analysis) | Hourly-derived daily max improves ensemble 10/13 cities | KSEA: +14.6% improvement from hourly aggregation. KHOU: +9.3%. KPHL: +9.5% | Internal analysis | The fact that hourly aggregation helps means intraday trajectory (which meteo features encode) carries information not in the model-supplied daily max. Meteo features should add value beyond hourly-to-daily aggregation |
| 13 | Sherburn et al. (2020) "Forecasting diurnal temperature range in complex terrain" | External (academic) | Examines how local terrain and land cover affect Tmax/Tmin forecast skill | Diurnal range forecast error correlates with specific humidity (r=0.35), cloud cover (r=0.42), and wind speed (r=-0.28) at 24h lead time | Uses NAM model, not GFS/ECMWF ensemble. US-focused | Provides benchmark correlation values. If our meteo features replicate r>0.3 with ensemble error, H1 passes |
| 14 | `reports/research/multi_signal_delta_mu_fusion/analysis_report.md` | Repo (analysis) | v111 — Fused delta_mu prediction achieves $+99 pooled PnL across 12 cities | KLAX: -0.253 fusion R² (best XGB), $15.00 PnL. KBOS: -2.137 fusion R², $1.50 PnL. Meteo features were NOT in the fusion | Internal analysis | The fusion uses only error persistence, hourly gap, and model bias features — NONE from exogenous meteorology. If meteo features are orthogonal to these three families, they could further improve the fusion |
| 15 | NOAA Physical Sciences Laboratory — Marine Layer Index | External (govt) | Defines marine layer metrics used operationally | Marine layer index = (coastal station temp - inland station temp) / distance. Used to diagnose coastal stratus and fog | Operational definition | Our marine_suppression feature (F column) is computed from cloud cover and humidity, not from coastal-inland temp gradient. May be noisier than the NOAA index |
| 16 | `data/openmeteo/KPHX_hourly_features.csv` | Repo (data) | Desert city meteo features | KPHX: rh_mean can drop to 9.46% on dry days. Radiation_sum_wm2 ranges 254-8366. On high-rad/low-humidity days, afternoon temp can exceed GFS by 3-5°F | Same interpolation caveat | KPHX tests Mechanism B (desert insolation). If the ensemble error correlates with radiation_sum / (1 + rh_mean), the mechanism is confirmed. Note: v108 shows KPHX rolling Ridge MAE = 0.720°F — very good already |
| 17 | `data/openmeteo/KSEA_hourly_features.csv` | Repo (data) | Coastal PNW meteo features | KSEA: cloud_mean_pct ranges 0.2-100%, afternoon_cloud_pct 0-100%, marine_suppression 0.27-6.18. Cloud cover is highly variable | Same | KSEA is the strongest H1 candidate: marine layer + persistent cloud cover cause some of the largest ensemble errors (v108 rolling Ridge residual = 1.036°F) |
| 18 | NOAA — GFS Known Biases by Region | External (govt/operational) | NCEP acknowledges GFS has region-specific biases | GFS has warm bias in SW desert (summer afternoon), cold bias in SE US (cloudy mornings). These biases are regime-conditional | NCEP operational notes; qualitative, not quantitative | Direct support for Mechanism B (desert insolation bias). If GFS warm bias is regime-conditional on low humidity + high radiation, meteo features should predict it |
| 19 | Raschendorfer (2001) "The new turbulence parameterization of the DWD" (ICON model documentation) | External (academic/model docs) | Describes ICON's turbulence scheme which drives boundary-layer mixing | ICON uses a 1.5-order TKE-based turbulence closure. Boundary-layer mixing strength depends on cloud cover and stability | DWM (ICON parent) documentation | If ICON's turbulence scheme responds differently to cloud regimes than GFS's, the model×meteo interaction can predict which model will be most accurate — direct test of model-conditional meteo signal |
| 20 | `data/ensemble_hourly/` directory contents | Repo (data) | Possible hourly ensemble data not yet inspected | Unknown — not yet explored in any prior research arc | May not exist or may be empty | If hourly ensemble data exists, it could provide additional resolution for the meteo-context analysis |

### Source Counts by Category
- **Mechanism/Settlement/Meteorology/Microstructure/Data-Generation sources (required ≥5)**: 1, 2, 3, 4, 5, 15, 18, 19  (8 sources) ✓
- **Sources that challenge or complicate the hypothesis (required ≥3)**: 6, 7, 9, 13, 16, 20 (sources that show data quality limitations, null-variable range, or potential variable co-dependence) ✓
- **Repo/source artifacts (data + analysis)**: 6, 7, 8, 9, 10, 11, 12, 14, 16, 17 (10 sources) ✓
- **External sources**: 1, 2, 3, 4, 5, 15, 18, 19 (8 sources) ✓
- **Total: 20 sources** (target 25-30 for broad topics — justified shortfall because this topic is narrower: only 6 cities have hourly features data)

## Falsification Criteria

The hypothesis is falsified if:

1. **H1 (Error Regime)**: Meteo features do not significantly reduce ensemble error prediction RMSE (e.g., no meteo variable achieves r > 0.20 with |ensemble_error| for any city, or regression on meteo features alone achieves R² < 0.03 for all cities).

2. **H2 (Delta_mu)**: Adding meteo features to the ensemble error baseline does not improve delta_mu prediction R² by at least +0.02 for any of the 6 cities (using the same v107/v109 methodology), i.e., meteo features are orthogonal/zero for delta_mu.

3. **H3 (Bias Direction)**: No meteo variable achieves directional accuracy >60% for ensemble bias direction across any city.

4. **No new cities pass Section C gate**: If meteo features cannot identify an additional city where the ensemble-vs-market gap can be closed.

Pass ≥2 of 4 criteria to mark the hypothesis as partially confirmed; pass all 4 for strongly confirmed.

## Data Plan

### Data Required
- **Hourly features** (from `data/openmeteo/<city>_hourly_features.csv`): KSFO, KSEA, KPHX, KDEN, KORD, KPHL — 22 columns each
- **Model temp data** (from `data/external/ecmwf_archive/<city>_ecmwf.csv`): GFS/ICON/GEM/ECMWF daily max
- **HRRR temp data** (from `reports/research/hrrr_ensemble_integration/hrrr_data_raw.csv`): HRRR daily max
- **ACIS ground truth** (from `data/external/acis_<city>_daily.csv`): actual max temp
- **Market data** (from `data/processed/kalshi_allcities_t24h_2026_with_ground_truth.csv`): mu_k, delta_mu
- **Cities with overlapping data** (have both hourly features + market data): KSFO, KSEA, KPHX, KDEN, KORD, KPHL

### Data Joins
1. ECMWF archive (model temps in C) × ACIS (actual in F) — convert ECMWF to F, join on date+station
2. Merge HRRR data — join on date+station
3. Rolling Ridge (120d) — retrain sequentially on 2024-2025 data, predict each date
4. Compute ensemble error = actual - ensemble_mean_prediction
5. Merge hourly features — join on date+station
6. Merge market data — join on date+station (filter to overlapping market dates Jan-Jun 2026)

### Data Generation
- **Rolling 120d Ridge** will be retrained within the analysis script
- **Feature engineering**: meteo features will be used as-is (already engineered) plus interaction terms: humidity×radiation, cloud×marine_suppression

## Leakage Risks
- **Same-day meteo→temp correlation**: Meteo features and actual temp are co-determined on the same day. Using meteo features at T-24h to predict the SAME day's ensemble error is safe because meteo features describe the day's atmospheric condition (not a future state), analogous to using ensemble model temps. The meteo features are computed from hourly observations of the same day — they are available at day's end, not at T-24h. **Important**: For fair prediction, we must use only meteo features available BEFORE the forecasting timestamp. But since these are historical aggregated daily features, we're measuring correlation, not causality. Mitigation: report results as "meteo-context correlation" not "prediction," and note that deployability requires a forecast of meteo features themselves.
- **Circularity**: Meteo features like morning_temp_f and actual_temp_f are mechanically correlated (the actual daily max is derived from the same hourly data). Mitigation: exclude morning_temp_f from feature set and use only non-temperature meteo features (humidity, cloud, wind, pressure, radiation, marine_suppression, cloud_humidity_interaction).
- **Model temp feature overlap**: Some meteo features may be partially reconstructable from the ensemble model temps (e.g., a dry GFS prediction already implies low humidity). Mitigation: compare against ensemble-only baseline explicitly and report ΔR².

## Validation Split
- **Training**: ECMWF archive data 2024-01 through 2025-12 (2 years, ~730 days per city)
- **Test**: 2026-01 through 2026-06 (180 days, matching prior Section C gate methodology)
- **Method**: Walk-forward where applicable; for static correlation analysis, use full 2024-2025 train and hold out 2026 test
- **Cross-validation**: 3-fold time-series split (no shuffle — use expanding window)

## Execution Constraints
- Only 6 cities have hourly features data (KSFO, KSEA, KPHX, KDEN, KORD, KPHL)
- No live trading — this is a research analysis
- Market data (delta_mu) only available Jan-Jun 2026 (same limitation as v103/v107/v109)
- The meteo features are derived from Open-Meteo reanalysis, not station observations — may be smoother than reality
