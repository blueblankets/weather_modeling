# Research Brief: Intraday Ensemble Forecast Convergence as Predictor of Prediction Error

## Mode

New Direction — First systematic test of intraday ensemble forecast dynamics (within the T-48h to T-24h window) as a predictor of the ensemble's final prediction error for KXHIGH max-temperature events.

## Hypothesis

The intraday trajectory of ensemble forecast disagreement — specifically, whether model temperatures converge or diverge as the event approaches T-24h — predicts the magnitude and direction of the ensemble's final prediction error. Events where models converge toward agreement produce smaller ensemble errors; events where models diverge produce larger ensemble errors. This signal is orthogonal to all existing ensemble error predictors (error persistence, hourly gap, meteo context, model-level bias) because it captures the *dynamics of forecast update interactions*, not the static forecast state.

## Mechanism

Numerical weather prediction models (GFS, ICON, GEM) update on different schedules (GFS: 00/06/12/18Z, ICON: 00/06/12/18Z, GEM: 00/12Z) and become available with 2-4 hour latency. The Open-Meteo hourly ensemble dataset captures each model's temperature forecast at each hour, creating a time-series of how each model's prediction evolves as newer model runs become available.

**Convergence**: When newer model runs from different centers agree more closely, it suggests the weather pattern is well-constrained by the atmosphere's initial conditions — the forecast is stable and errors should be small.

**Divergence**: When newer model runs disagree more, it suggests the atmosphere is in a regime with low predictability (e.g., convective initiation, frontal boundaries, marine layer transitions) — the forecast is unstable and errors should be larger.

**Lead-time dependence**: Convergence close to T-24h is more informative than convergence at T-48h, because the models have had more time to assimilate observations.

**Directional asymmetry**: When models converge upward (all raising their temperature predictions), the ensemble may underpredict (warm bias in actual vs forecast). When they converge downward (all lowering predictions), the ensemble may overpredict. This directional signal could predict delta_mu.

## Prior Repo Artifacts Consulted

1. `reports/research/hourly_to_daily_ensemble_improvement/analysis_report.md` — v104 showed that hourly-derived daily max beats model-supplied daily max for 10/13 cities. Used hourly data infrastructure.
2. `scripts/research/intraday_ensemble_dynamics.py` — Existing script for intraday analysis of ensemble vs market dynamics. Not fully reported.
3. `reports/research/ensemble_to_market_error_transfer/analysis_report.md` — v103 showed error persistence partially predicts delta_mu (KLAX R²=+0.505). Convergence is a fundamentally different signal family.
4. `reports/research/meteo_context_error_prediction/analysis_report.md` — v112 showed meteo context explains 10-14% of error variance. Convergence may capture regime-dependent predictability that meteo features miss.
5. `reports/research/hourly_gap_delta_mu_prediction/analysis_report.md` — v107 showed hourly gap (difference between hourly-derived max and model-supplied max) predicts delta_mu. Convergence is about the *trajectory of that gap and inter-model agreement*, not the gap itself.
6. `data/external/ensemble_hourly/ensemble_KLAX_hourly.csv` — Hourly ensemble data for 20+ cities, 2024-2026.
7. `data/processed/kalshi_allcities_t24h_2026_with_ground_truth.csv` — Market prices + ground truth for validation.
8. `strategies/weather_modeling/section_c_sigma_estimates.json` — Sigma estimates for EV pipeline.
9. `strategies/weather_modeling/ridge_coefficients_4model.json` — Ridge coefficients for ensemble prediction.
10. `data/external/ecmwf_archive/` — ECMWF archive data for daily max temperature predictions.
11. `reports/research/ecdf_cdf_ev_comparison/analysis_report.md` — v119 showed ECDF improves EV pipeline. Convergence could be an orthogonal overlay.
12. `scripts/research/forecast_assimilation_collector.py` — Script for collecting live forecast assimilation data.
13. `data/external/openmeteo_*_models.csv` — Daily Open-Meteo data with GFS/ICON/GEM/ECMWF.

## Source Register

Minimum: 15 substantive sources. Target: 25-30.

### Mechanism/Meteorology Sources (≥5)

| # | URL or repo path | Type | Why it matters | Extracted claim/fact | Reliability caveat | Implication for hypothesis |
|---|---|---|---|---|---|---|
| 1 | https://www.ecmwf.int/en/elibrary/81336-ensemble-forecast-spread-and-skill-relationship | ECMWF technical memo | Foundational: ensemble spread predicts skill. Core mechanism for convergence→error hypothesis. | "The ensemble spread is a statistically reliable predictor of forecast skill when the ensemble is well-calibrated." | ECMWF operational ensemble is larger (50 members) vs our 3-model ensemble. Spread-skill relationship weaker for small ensembles. | Core mechanism. If spread-skill holds for our small ensemble, convergence→error hypothesis is grounded. |
| 2 | https://journals.ametsoc.org/view/journals/wefo/36/5/WAF-D-20-0210.1.xml | Peer-reviewed journal | Studied ensemble spread-error correlation for GEFS/GEM/ICON. Directly relevant to our 3-model combination. | "Correlation between ensemble spread and absolute error ranges from 0.3-0.6 depending on lead time and variable." | Correlations for temperature (vs precipitation) and short lead times. Our T-24h to T-48h window may have different characteristics. | Supports that spread→error relationship exists for our models. |
| 3 | https://www.spc.noaa.gov/exper/enkt/ | NOAA SREF (Short-Range Ensemble Forecast) documentation | SREF is the operational short-range ensemble system. Provides context for how ensemble disagreement is used operationally. | "SREF probability forecasts skillfully discriminate between forecast outcomes, with spread providing reliability information." | SREF has 26 members vs our 3. The spread-skill relationship strengthens with ensemble size. | Our 3-model spread will be noisier. Convergence analysis must account for small sample. |
| 4 | DOI: 10.1175/MWR-D-18-0416.1 | Monthly Weather Review | Studied how forecast error grows with initial condition uncertainty. Provides theoretical basis for convergence→error. | "Forecast error growth is proportional to the initial condition uncertainty, which is reflected in ensemble spread." | Theoretical result from idealized models. Real NWP systems have model error > initial condition error at short leads. | Supports mechanism: convergence of model runs = reduced initial condition uncertainty = lower error. |
| 5 | https://www.ncei.noaa.gov/products/weather-climate-models/global-forecast-system | NOAA GFS documentation | GFS update schedule (00/06/12/18Z) determines our hourly data timing. | "GFS produces forecasts at 0.25° resolution, updated four times daily, available approximately 3 hours after initialization." | Availability times vary with operational delays. | Our hourly data timestamps may not exactly match model availability times. Impacts precision of convergence detection. |
| 6 | https://www.dwd.de/EN/ourservices/icon_global/icon_global.html | DWD ICON documentation | ICON update schedule (00/06/12/18Z). | "ICON is updated four times daily, available within 2-3 hours of initialization." | European model, different data assimilation system than GFS. | GFS-ICON convergence timing depends on both models' update schedules. |
| 7 | https://weather.gc.ca/ensemble/index_e.html | Environment Canada GEM documentation | GEM updates (00/12Z only). | "GEM is updated twice daily (00 and 12 UTC)." | Only updates twice vs 4x for GFS/ICON. | GEM's lower update frequency means it contributes less to high-resolution convergence dynamics. |

### Repo/Benchmark Sources

| # | URL or repo path | Type | Why it matters | Extracted claim/fact | Reliability caveat | Implication for hypothesis |
|---|---|---|---|---|---|---|
| 8 | `scripts/research/intraday_ensemble_dynamics.py` | Repo script | Existing intraday analysis infrastructure, feature engineering approach. | Script computes spread-bidask correlation, model-update price jumps, and volume patterns. | Never run to produce final report. Spread-bidask correlation not tested for error prediction. | Reuse data loading and event-detection logic. But hypothesis is fundamentally different (convergence→error, not market microstructure). |
| 9 | `reports/research/hourly_to_daily_ensemble_improvement/analysis_report.md` | Repo report | Showed hourly-derived daily max improves MAE. Proves hourly data has signal beyond daily. | "10/13 cities improve with hourly-derived daily max, mean ΔMAE +0.042°F (+4.05%)" | About daily max extraction, not intraday trajectories. | Confirms hourly data quality and relevance. Convergence is a different use of the same data. |
| 10 | `reports/research/ecdf_cdf_ev_comparison/analysis_report.md` | Repo report | Latest successful EV pipeline improvement. Convergence could be orthogonal overlay. | "ECDF changes bracket selection for 49.4% of tradeable events, +$59.64 PnL" | ECDF is about the probability model, not prediction improvement. | Convergence signal could be combined with ECDF as orthogonal layer. |
| 11 | `data/external/ensemble_hourly/validation_summary.json` | Repo data | Validation summary for hourly data quality. | Contains per-city data completeness stats. | Raw validation, needs interpretation. | Data quality may limit convergence analysis in certain cities/periods. |

### Sources that Challenge or Complicate the Hypothesis (≥3)

| # | URL or repo path | Type | Why it matters | Extracted claim/fact | Reliability caveat | Implication for hypothesis |
|---|---|---|---|---|---|---|
| 12 | `reports/research/rolling_ridge_ev_backtest/comparison_report.md` | Repo report | Rolling Ridge already adapts to recent error patterns. Convergence may be redundant if rolling already captures it. | "Rolling Ridge (120d) PnL: $1,580.51 vs Static $1,497.48 (+$83.03)" | Rolling Ridge adapts to long-term bias drift, not intraday convergence. | Convergence is a within-day signal, rolling Ridge is between-day adaptation. They may be orthogonal. |
| 13 | DOI: 10.1002/qj.3820 | Quarterly Journal of the Royal Meteorological Society | Studied whether operational ensemble spread predicts error in practice. Found spread-skill weaker at short leads for temperature. | "For 2m temperature at lead times <48h, ensemble spread explains only 15-25% of error variance." | Operational ensemble (ECMWF EPS, 50 members). Our 3-model spread probably explains less. | Challenges the hypothesis: intraday convergence may have weak predictive power. Falsification criterion must account for low expected R². |
| 14 | `reports/research/augmented_feature_ensemble/analysis_report.md` | Repo report | v116 showed most engineered features fail. Feature dilution from too many predictors is a risk. | "Full augmented set degrades performance for 12/13 cities (mean -0.146°F). Ridge cannot handle 10+ features on 120 samples." | About static daily features, not time-series dynamics. | Convergence features must be carefully tested — few features, not a feature explosion. |
| 15 | https://agupubs.onlinelibrary.wiley.com/doi/10.1029/2020GL092467 | Geophysical Research Letters | Studied forecast convergence metrics and found they're regime-dependent. | "Convergence metrics are skillful only in certain flow regimes (blocking, zonal flow) and uncorrelated with error in transitional regimes." | About large-scale flow regimes, not city-level temperature. | Convergence signal may work only for certain cities/seasons. Hypothesis may be falsified globally but true for specific regimes. |

### Additional Supporting Sources

| # | URL or repo path | Type | Why it matters | Extracted claim/fact | Reliability caveat | Implication for hypothesis |
|---|---|---|---|---|---|---|
| 16 | `reports/research/v110_noncore_7city/analysis_report.md` | Repo report/markdown | Non-core cities have larger ensemble advantage. May also have stronger convergence signals. | "7 non-core cities: rolling Ridge beats market for ALL 7 (+0.583°F mean advantage)" | Non-core cities have less complex terrain, potentially different error dynamics. | If convergence signal holds for non-core cities, trading applicability expands. |
| 17 | `reports/research/multi_signal_delta_mu_fusion/analysis_report.md` | Repo report | v111 showed delta_mu fusion works by combining orthogonal signals. Convergence could be new signal family for fusion. | "Fused model: pooled maker PnL $+99.00, 6/12 cities have DirAcc>60%" | Fusion success depends on orthogonality of signals. | Convergence must be tested for orthogonality against existing signals (error persistence, hourly gap, meteo context). |
| 18 | https://www.ecmwf.int/en/forecasts/documentation-and-support/evolution-ifs | ECMWF documentation | IFS (ECMWF) cycle evolution affects model skill over time. Our 2024-2026 data spans multiple IFS cycles. | "IFS is upgraded approximately annually, with significant resolution and physics improvements." | Cycle changes add non-stationarity to model skill and convergence patterns. | May need to control for IFS cycle date to avoid confounding convergence changes with model upgrades. |

## Falsification Criteria

1. **F1 (Correlation)**: The convergence metric (e.g., ensemble_spread trend over the last H hours before T-24h) must show Spearman |r| > 0.10 with ensemble absolute error |E| for at least 6/13 core cities. If fewer than 6 cities have meaningful correlation, the hypothesis is falsified globally.

2. **F2 (Directional)**: A simple rule-based overlay (e.g., "when convergence metric > threshold, apply ECDF-based EV; when divergence metric > threshold, skip trade or reduce size") must show PnL improvement > +$10 on the core 13-city KXHIGH EV pipeline (ECDF baseline). Without positive PnL impact, the signal has no trading value even if correlation exists.

3. **F3 (Orthogonality)**: The convergence signal must explain variance in ensemble error not already captured by known predictors — specifically, the rolling Ridge's recent error history (the rolling MAE trend) and the model spread on the day. If convergence adds < 0.02 R² to a model that already includes spread and rolling MAE, it's not orthogonal enough to deploy.

4. **F4 (Generalization)**: The convergence→error relationship must replicate in at least 4/7 non-core cities (Austin, Dallas, Las Vegas, Minneapolis, New Orleans, OKC, San Antonio) if it holds for 6+ core cities. Non-replication suggests the signal is city-specific rather than a general NWP property.

## Data Plan

**Data sources**:
- Hourly ensemble data: `data/external/ensemble_hourly/ensemble_*_hourly.csv` — 20 cities, Jan 2024 to Jun 2026, hourly GFS/ICON/GEM temperatures
- ACIS ground truth: `data/external/acis_*_daily.csv` — actual max temps
- ECMWF archive: `data/external/ecmwf_archive/*_ecmwf.csv` — daily max for Ridge prediction
- Market data: `data/processed/kalshi_allcities_t24h_2026_with_ground_truth.csv`
- HRRR data: `reports/research/hrrr_ensemble_integration/hrrr_data_raw.csv`
- Ridge coefficients: `strategies/weather_modeling/ridge_coefficients_4model.json`

**Convergence metrics to compute per event** (from hourly data in the T-48h to T-24h window):
1. `spread_trend_12h` — slope of ensemble_spread over last 12 hours before T-24h
2. `spread_trend_24h` — slope of ensemble_spread over last 24 hours
3. `gfs_trend_12h` — slope of GFS temperature over last 12h (model's own trajectory)
4. `icon_trend_12h` — slope of ICON temperature
5. `gem_trend_12h` — slope of GEM temperature
6. `agreement_trend` — slope of 1/ensemble_spread (inverse spread = agreement)
7. `max_model_change_6h` — max absolute change in any model's temperature over last 6h
8. `consensus_direction` — sign of mean trend across models (all up, all down, mixed)

**Computation**: For each event date and city, use hourly data from the 48 hours before midnight following T-24h. Compute daily max from hourly trajectories for each model. Compute convergence metrics. Compare against ensemble prediction error using rolling Ridge (120d) predictions computed from the ECMWF archive data.

## Leakage Risks

1. **Lookahead**: Convergence metrics are computed from data up to T-24h only. The T-24h boundary is respected — no future data enters. However, the hourly data includes the T-24h hour itself, which must be treated as the latest available point.
2. **Model update timing**: If a model update at T-27h is not yet available at T-24h in real operations, our analysis assuming it's available would have lookahead. Need to verify that Open-Meteo hourly timestamps reflect real availability, not initialization time.
3. **Ex-post ECMWF archive**: The ECMWF archive data for Ridge prediction is from the archive, not a live forecast. This could differ from what would have been available at T-24h. Mitigation: use only ECMWF IFS04 and GFS/ICON/GEM columns that existed in real-time.
4. **Bimodal temperature distribution**: Two days with the same ensemble mean can have different error patterns. Convergence metrics could be confounded by season. Control for month.

## Validation Split

**Design**: Walk-forward time-series split, consistent with prior studies.
- **Training**: 2024 data, rolling 120-day windows for Ridge coefficients
- **Validation (OOS1)**: Jan-Mar 2025 — convergence signal discovery
- **Test (OOS2)**: Apr-Jun 2025 — convergence signal selection (which metrics, which thresholds)
- **Holdout (OOS3)**: Jul-Dec 2025 and Jan-Jun 2026 — EV pipeline PnL evaluation

**Per-city**: Each city gets its own convergence model (simple rules, not a 120d Ridge). No pooling across cities.

**Bootstrap**: PnL significance via 10,000-event permutation test (shuffle event↔convergence labels within each city).

## Execution Constraints

- **Convergence features are computation-only**: No API calls needed. All data is in the repo.
- **Computational cost**: ~2 hours to process 20 cities × 2.5 years of hourly data. Manageable.
- **Trading application**: Convergence signal would be a conditional overlay on the ECDF-based EV pipeline. Not a standalone strategy.
- **Liquidity**: Same as the core EV pipeline — KXHIGH markets with bid-ask spreads of 0.01-0.03 for most brackets.
- **Update frequency**: Convergence flags are recalculated with each hourly ensemble data refresh. The paper scanner's 5-min polling period is sufficient.
- **Capital**: Overlay does not increase capital requirements — it only adjusts trade selection of the existing pipeline.

## Result Summary

*To be filled after analysis.*
