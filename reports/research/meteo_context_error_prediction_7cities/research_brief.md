# Research Brief: Meteorological-Context Prediction of Ensemble Error & Delta_mu — Extension to 7 Core Cities

## Mode

Prior Strategy Refinement — extending v112's meteorological-context error prediction from 6 cities to all 13 core KXHIGH cities.

## New Evidence Trigger

v112 (Meteorological-Context-Aware Error Prediction) confirmed:
- **H3 (Bias Direction) CONFIRMED**: 20 feature×city pairs >60% directional accuracy for predicting ensemble bias direction (KSEA morning_rh = 64.1%, KDEN wind_dir = 62.2%, KPHL rh_mean = 61.4%)
- **KSFO delta_mu breakout**: meteo features + ensemble error achieve R²=+0.344 (RidgeCV), ΔR²=+0.1299 over error alone, directional accuracy = 74.0%
- **afternoon_rh** identified as the single most important meteo variable across desert cities
- **coastal/marine cities** (KSFO, KSEA) show the largest regime-dependent signals

The remaining 7 core cities (KLAX, KHOU, KATL, KMIA, KNYC, KBOS, KDCA) span distinct meteorological regimes — coastal marine layer (KLAX), humid Gulf (KHOU), subtropical (KMIA), mid-Atlantic coastal (KNYC, KBOS, KDCA), SE humid (KATL) — each with different NWP model error characteristics that may be predicted by exogenous meteo features.

## Hypothesis

**Primary (H3 replication)**: Exogenous meteorological features (humidity, cloud cover, wind, pressure, radiation, marine suppression) predict the direction of ensemble bias at >55% accuracy for at least 10 feature×city pairs across the 7 new core cities.

**Secondary (H1 replication)**: Meteo features explain non-trivial ensemble error variance (R² > 0.05) for at least 2 of the 7 new core cities.

**Tertiary (H2 replication)**: Meteo features + ensemble error predict delta_mu with positive ΔR² over error alone for at least 1 of the 7 new core cities.

## Mechanism

1. **Coastal marine layer (KLAX, KBOS)**: Similar to KSFO/KSEA, coastal cities experience marine-layer regimes where cloud cover, humidity, and onshore flow modulate the diurnal maximum temperature. GFS/ICON under-predict on marine-layer breakout days and over-predict on marine-layer intrusion days.

2. **Gulf/humid regime (KHOU, KATL, KMIA)**: High absolute humidity creates cloud-radiation feedbacks that the models handle poorly. GFS has a known cold bias in SE US during cloudy mornings (from NOAA GFS Known Biases). Meteo features like morning_cloud_pct and cloud_humidity_prod should capture these error regimes.

3. **Mid-Atlantic coastal (KNYC, KDCA)**: A hybrid regime — partly coastal, partly continental. The diurnal range signal from hourly aggregation (v106 found KPHL +9.5% improvement) suggests meteo features can separate error-prone from error-free days.

## Prior Repo Artifacts Consulted

1. `reports/research/meteo_context_error_prediction/analysis_report.md` — v112 full analysis on 6 cities
2. `reports/research/meteo_context_error_prediction/source_register.md` — v112 source register (20 sources)
3. `scripts/research/meteo_context_error_prediction.py` — v112 analysis script (reusable engine)
4. `scripts/research/fetch_openmeteo_hourly_features.py` — script to fetch hourly meteo features from Open-Meteo
5. `data/openmeteo/<city>_hourly_features.csv` — existing hourly features (6 cities)
6. `data/external/ensemble_hourly/ensemble_<city>_hourly.csv` — hourly ensemble temps (all 21 cities)
7. `reports/research/rolling_ensemble_retraining/analysis_report.md` — v108 rolling Ridge results
8. `reports/research/multi_signal_delta_mu_fusion/analysis_report.md` — v111 fusion results (delta_mu baseline)
9. `reports/research/hourly_to_daily_ensemble_improvement/analysis_report.md` — v106 hourly aggregation results

## Source Register

See `source_register.md` in this folder.

## Falsification Criteria

| Criterion | Description | Pass/Fail |
|-----------|-------------|-----------|
| F1 | Meteo features predict ensemble error with R² > 0.05 for ≥2 of 7 new cities | |
| F2 | Meteo features + error improve delta_mu prediction (ΔR² > +0.02 over error alone) for ≥1 new city | |
| F3 | Meteo features predict bias direction at >55% accuracy for ≥10 feature×city pairs across the 7 new cities | |
| F4 | At least one new city passes H2 (delta_mu) with statistically significant ΔR² (p < 0.10) | |

Pass: ≥3 of 4 criteria met. Partial: 2 of 4. Fail: 0-1 of 4.

## Data Plan

**Hourly features**: Fetch Open-Meteo hourly features for the 7 new cities (KLAX, KHOU, KATL, KMIA, KNYC, KBOS, KDCA) using the existing `fetch_openmeteo_hourly_features.py` framework extended to cover these cities.

**Ensemble temps**: Use existing `ensemble_<city>_hourly.csv` files for daily max temp from GFS/ICON, plus existing ECMWF archive, ACIS observations, and HRRR data.

**Market data**: `data/processed/kalshi_allcities_t24h_2026_with_ground_truth.csv` — existing market prices.

**Training**: 2024-01 through 2025-12 (2 years). **Test**: 2026-01 through 2026-06.

## Leakage Risks

- Meteo features are from Open-Meteo reanalysis, which assimilates observations — these observations include some of the same stations as ACIS. However, features are at T-24h (forecast valid time), and we're predicting ensemble error at the SAME time (not the future), so no temporal leakage.
- Market mu_k estimation uses T-24h prices — if the market is reacting to forecast model runs that include the same observations, there's weak leakage. Mitigation: meteo features are exogenous (humidity, cloud, wind) — the market doesn't price these directly.

## Validation Split

**Temporal walk-forward**: Train on 2024-01 to 2025-12, rolling evaluate on 2026-01 through 2026-06. This matches v112's design exactly for apples-to-apples comparison.

**City split**: Test each of the 7 cities independently. Report per-city results, not pooled.

## Execution Constraints

Not applicable — this is a research analysis only. No trading strategy is being implemented in this cycle.
