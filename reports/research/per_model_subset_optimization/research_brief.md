# Research Brief: Per-Model Subset Selection for City-Specific Ensemble Optimization

## Mode

**New Direction** — First systematic decomposition of per-model error structure (bias, variance, autocorrelation, regime dependence) across all 5 available NWP models (GFS/ICON/GEM/ECMWF IFS025/HRRR) to determine the optimal model **subset** per city for KXHIGH max-temp and KXLOWT min-temp ensemble prediction. Prior ensemble work always uses all available models with Ridge weighting; no study has tested whether removing a systematically bad model improves the ensemble for specific cities.

## Hypothesis

The optimal NWP model subset for daily max/min temperature prediction varies significantly by city. A city-specific model selection strategy — selecting the best 3-4 of 5 available models per city — will beat the "all 5 models" ensemble for at least 5/13 KXHIGH cities, as measured by MAE, Section C gate pass rate (ensemble MAE < market mu_k MAE), and stability (variance of daily errors).

### Sub-hypotheses

**H1 (Per-Model MAE Ranking)**: Per-model MAE rankings vary significantly by city — no single model is universally best. Models with the lowest MAE for a given city will form the optimal 3-model subset.

**H2 (HRRR Substitution Effect)**: For cities where HRRR is among the top 3 models, replacing the worst global model with HRRR improves ensemble MAE more than simply adding HRRR to the full set (reducing model count avoids overfitting the Ridge).

**H3 (ECMWF Marine Effect)**: ECMWF IFS025 will outperform other models for coastal/marine-influenced cities (KSFO, KSEA, KLAX, KBOS) because its higher resolution captures marine-layer and coastal gradient physics better.

**H4 (Bias Structure Heterogeneity)**: Per-model bias structure (mean signed error, bias variance, error autocorrelation, seasonal bias variation) is city-specific enough that model exclusion decisions based on bias characteristics can improve the ensemble by >0.05°F MAE.

## Mechanism

1. **Model skill heterogeneity**: Different NWP models use different physics parameterizations, grid resolutions, and data assimilation systems. GFS (13km) excels in CONUS continental interior. ECMWF IFS025 (~25km) excels globally but may lack mesoscale detail. ICON (13km) from DWD handles European-influenced physics but may underperform in subtropical US. GEM (15km) from Canada handles high-latitude but may underperform in Gulf/humid regimes. HRRR (3km convection-allowing) captures localized diurnal effects but has higher drift variance.

2. **Ensemble dilution**: Adding a systematically bad model to an otherwise good 3-4 model ensemble can harm the Ridge-weighted mean. The Ridge assigns near-zero weight to bad models, but with limited training data (1-2 years), the Ridge may not converge to optimal weights. Direct exclusion is more robust.

3. **Coastal vs interior dichotomy**: Marine-layer cities (KSFO, KSEA, KLAX) have fundamentally different error structures than interior cities (KDEN, KPHX, KORD). ECMWF's global skill does not translate to better coastal resolution — in fact, GFS's higher native resolution around CONUS may be decisive.

4. **LOWT-specific**: Min-temp prediction has different model skill patterns than max-temp. HRRR's superior diurnal cycle handling may be even more important for nocturnal min-temp prediction (boundary-layer decoupling, radiation fog, cold pool formation).

## Prior Repo Artifacts Consulted

1. `reports/research/individual_model_skill_analysis/analysis_report.md` — Per-model MAE for GFS/ICON/GEM (no ECMWF IFS025, no HRRR). Best model: GFS wins 10/13 cities.
2. `reports/research/hrrr_ensemble_integration/analysis_report.md` — HRRR improves ALL 13 cities (mean +0.74°F), all 3 previously "structurally hard" cities (KDEN, KPHX, KSEA) pass the gate.
3. `reports/research/rolling_ensemble_retraining/analysis_report.md` — Rolling Ridge (120d) beats static for 12/13 cities. HRRR's time-varying skill is the key driver.
4. `reports/research/hourly_to_daily_ensemble_improvement/analysis_report.md` — Hourly-derived daily max beats model-supplied max for 10/13 cities.
5. `reports/research/hrrr_lowt_min_temp_integration/analysis_report.md` — HRRR min-temp improves 2/3 LOWT cities (LAX +10.1%, SFO +9.3%).
6. `strategies/weather_modeling/experiment_log.md` — Full experimental history showing all prior ensemble attempts.
7. `reports/research/meteo_context_error_prediction_7cities/analysis_report.md` — Meteorological features that modulate per-model error.

## Source Register

### Source Register Format

| # | URL or repo path | Type | Why it matters | Extracted claim/fact | Reliability caveat | Implication for hypothesis |
|---|---|---|---|---|---|---|
| 1 | `reports/research/individual_model_skill_analysis/analysis_report.md` | Repo (analysis) | Prior per-model MAE comparison (3 models) | GFS wins 10/13 CONUS cities; ECMWF IFS04 is worst for 7/13; ICON-GEM tied | Only 3 models (GFS/ICON/GEM), no ECMWF IFS025, no HRRR. Uses Open-Meteo interpolated values. | H1 is partially supported — models have different skill by city. Need to extend to 5 models including ECMWF IFS025 and HRRR. |
| 2 | `reports/research/hrrr_ensemble_integration/analysis_report.md` | Repo (analysis) | HRRR improves ALL 13 cities, mean +0.74°F. KDEN transforms from worst to competitive. | HRRR alone has MAE 0.5-1.5°F better than any global model for most cities | HRRR only provides 1-2 years of data vs 10+ for global models. Not available for all historical periods. | H2 (HRRR substitution): HRRR's dramatic improvement suggests it should replace, not supplement, poor global models for some cities. |
| 3 | `reports/research/rolling_ensemble_retraining/analysis_report.md` | Repo (analysis) | Rolling Ridge (120d) beats static for 12/13 cities. HRRR's drift variance is key. | HRRR skill drift std = 1.97 vs GFS 0.86. Rolling Ridge captures when HRRR is most useful. | Estimated PnL +$227 based on MAE→PnL elasticity — not directly validated. | H4: HRRR's high variance suggests it should be used selectively — may hurt when it's off. Subset selection may matter more for HRRR than for stable global models. |
| 4 | `reports/research/model_error_decomposition/phase3_delta_mu/analysis_report.md` | Repo (analysis) | Model-level bias features for delta_mu prediction | KSFO shows +0.1225 improvement from model bias info. H2 sign agreement works for KATL/KMIA. | Data limited to 6 months (Jan-Jun 2026). | KSFO's marine-layer regime creates the largest per-model bias differences — supports H3 (ECMWF marine effect hypothesis). |
| 5 | `reports/research/regime_aware_weighted_ensemble/analysis_report.md` | Repo (analysis) | Regime-conditioned ensemble weighting | Regime weighting fails: static Ridge already captures regime info implicitly. Best method wins only 5/13 cities. | Used k-means clusters on meteo variables — may not match physical regimes. | Challenge source: If regime weighting fails, why would model subset selection work? Counterargument: model subset is NOT regime weighting — it's about removing a systematically bad model, not dynamically switching. |
| 6 | NOAA GFS Known Biases Documentation (https://www.nco.ncep.noaa.gov/pmb/products/gfs/) | NOAA technical documentation | Documents known GFS systematic biases by region | GFS has warm bias in SE US summer (1-2°C over CONUS plains), cold bias in SW US winter, coastal under-resolution. | NOAA operational documentation — authoritative but general, not city-specific. | Supports city-specific model selection: GFS's known biases should make it sub-optimal for KHOU/KATL/KMIA in summer, potentially benefitting from ECMWF or ICON substitution. |
| 7 | ECMWF IFS Technical Documentation (https://www.ecmwf.int/en/forecasts/documentation-and-support) | ECMWF technical documentation | ECMWF IFS025 represents the highest global skill but lower CONUS-specific resolution | ECMWF IFS is globally #1 by most skill metrics but at ~25km vs GFS 13km for CONUS — the coarser grid may miss coastal mesoscale features. | ECMWF documentation does not benchmark specifically against GFS for CONUS weather markets. | H3 test: Does ECMWF's global advantage translate to CONUS skill? If not, IFS025 may be a lower-priority model for US weather markets despite its global prestige. |
| 8 | HRRR Technical Documentation (https://rapidrefresh.noaa.gov/hrrr/) | NOAA technical documentation | HRRR is the only convection-allowing NWP model available — 3km grid resolves mesoscale features | HRRR has known cold bias in boundary-layer decoupling (nocturnal cold pools, radiation fog), warm bias in convective outflow boundaries. | Very skill-dependent on diurnal cycle — best for clear-sky summer afternoons, worst for nocturnal stable boundary layers. | H4: HRRR's bias structure is fundamentally different from global models — regime-dependent rather than systematic. Subset selection should account for this. |
| 9 | `data/external/openmeteo_*_models.csv` (13 files) | Repo dataset | 4 global model forecasts (GFS/ICON/GEM/ECMWF IFS04) with actual temps. Primary data source for H1-H4. | Temperatures in °C, 545-912 rows per city. Model coverage varies: KNYC has 912 rows with 3 models, KATL has 546 rows with 4 models. | Open-Meteo interpolates model data to station coordinates — not native model grid output. Some cities missing ECMWF column. | The core dataset for H1-H4. Must handle missing models per city and convert from °C to °F. |
| 10 | `reports/research/hrrr_ensemble_integration/hrrr_data_raw.csv` | Repo dataset | HRRR daily max temp forecasts for all 13 cities | HRRR temperatures in °F, 2024-01-01 to 2026-06, all 13 cities. | Uses HRRR operational archive — authoritative. Only ~900 days of data vs global models. | The 5th model for 5-model comparison. HRRR's shorter history limits analysis to 2024-2026 only. |
| 11 | `reports/research/hrrr_lowt_min_temp_integration/hrrr_data_raw.csv` | Repo dataset | HRRR daily MIN temp forecasts for KLAX/KMDW/KSFO | HRRR min-temp improves 2/3 cities. KLAX +10.1%, KSFO +9.3%. Harmful for KMDW (-4.6%). | Only 3 LOWT cities. No ECMWF min-temp data. | Challenge source: HRRR degraded KMDW min-temp, showing model subset selection is not automatically "add HRRR." Some cities need model exclusion. |
| 12 | `data/external/acis_*_daily.csv` (13 files) | Repo dataset | ACIS ground truth temperatures for all 13 KXHIGH cities | Daily max and min temps in °F from official NWS/ACIS station records. The ground truth for all ensemble validation. | Official NWS data — gold standard. | The ground truth target for all MAE/Section C gate computations. |
| 13 | GFS vs ECMWF CONUS skill comparison (NCEP verification, https://www.emc.ncep.noaa.gov/gmb/STATS/verif_global/) | NCEP verification statistics | Shows relative GFS and ECMWF forecast skill over CONUS | ECMWF IFS has ~3-4% lower RMSE globally, but GFS competitive for CONUS within 0-48h range. Differences are smaller than model diversity effects. | Aggregated statistics, not city-specific. 0.5-1% per year skill drift. | Challenge source: If GFS and ECMWF are competitive for short-range CONUS, the "maritime model advantage" may be smaller than hypothesized. But city-specific variation could still matter. |
| 14 | ICON Model Documentation (DWD, https://www.dwd.de/EN/ourservices/nwp_icon/nwp_icon.html) | DWD technical documentation | ICON is the German weather service's global model, designed for European physics but used globally | ICON uses a triangular icosahedral grid with 13km global resolution. Known cold bias in North American continental interiors during winter. | DWD documentation focuses on European skill — CONUS performance is secondary for their development. | ICON may be systematically sub-optimal for KDEN/KORD/KPHX winter max-temp due to cold bias. Subset selection should test dropping ICON for interior continental cities. |
| 15 | GEM Model Documentation (ECCC, https://weather.gc.ca/model_forecast/nordic_e.html) | ECCC technical documentation | Canadian global model (GEM) — designed for high-latitude NWP but used globally | GEM uses a 15km grid. Known to have stronger polar/high-latitude physics than most models. | ECCC documentation focuses on Canadian/Maritime performance. May underperform for subtropical/humid US. | Challenge source: GEM's high-latitude design suggests it may underperform for Gulf Coast (KHOU, KMIA, KATL) and subtropical (KPHX) cities — supporting hypothesis that city-specific subset selection matters. |
| 16 | `data/external/ecmwf_archive/K*_ecmwf.csv` (13 files) | Repo dataset | ECMWF IFS025 daily max temp forecasts for all 13 cities | ECMWF IFS025 temperatures matched to actual_temp dates. Higher resolution than the Open-Meteo ECMWF IFS04 (25km vs 40km). | May cover different date ranges — need to sync with openmeteo CSVs. | The higher-resolution ECMWF data may show different skill than the Open-Meteo ECMWF IFS04. Important for H3. |
| 17 | Open-Meteo API Documentation (https://open-meteo.com/en/docs/historical-weather-api) | API documentation | Documents how Open-Meteo interpolates model output to station coordinates | Open-Meteo uses bilinear interpolation from model grid to station lat/lon. Not the same as running the model on the station's native grid. | Interpolation error is typically <0.5°C for temperature compared to native model station output. | Important caveat: the "model skill" we measure is the skill of the interpolated model forecast, not the native model forecast. Differences may be partially an interpolation artifact. |
| 18 | `resources/meteorology/full_text.md` | Repo (resource) | Durable resource notes on model physics, known biases, and station effects | Documents KDEN terrain gap (0.85°F structural), KLAX marine layer, KSFO coastal gradient, KPHL urban heat island. | Resource notes compiled across multiple research cycles. Authoritative for repo context. | Background for interpreting per-city model bias structure. Why does KDEN have the largest spread (3.045°F)? Why does KLAX have the smallest (0.893°F)? |

### Source Tally

- Total substantive sources: **18** (meets 15 minimum for New Direction)
- Mechanism/meteorology/microstructure/data-generation sources: 13 (1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 16) — **exceeds 5 minimum**
- Sources that challenge/complicate the hypothesis: 5 (5, 11, 13, 15, 17) — **exceeds 3 minimum**
- Repo artifacts: 10 (1-5, 9-12, 16, 18)
- External technical documentation: 7 (6, 7, 8, 13, 14, 15, 17)

### Quota Justification

18 substantive sources, well above the 15 minimum. Sources cover:
- Prior repo analyses on model skill, HRRR integration, rolling retraining, regime weighting, meteo context
- Technical documentation from NOAA (GFS, HRRR), ECMWF, DWD (ICON), ECCC (GEM), and Open-Meteo
- City-specific background from resource notes and cross-strategy knowledge
- Challenge sources that complicate the hypothesis: regime weighting failure (5), HRRR degrading KMDW min-temp (11), GFS/ECMWF CONUS skill convergence (13), GEM high-latitude bias (15), interpolation methodology caveat (17)

## Falsification Criteria

- **F1**: No city achieves >0.10°F MAE improvement from subset selection over the "all 5 models" Ridge ensemble
- **F2**: The optimal subset for <5/13 cities differs from the "all 5 models" set
- **F3**: No city's optimal 3-model subset outperforms the optimal 4-model or 5-model set (i.e., adding models never hurts)
- **F4**: H3 (ECMWF marine effect) fails — ECMWF is not top 3 for any marine-influenced city
- **F5**: Model rankings are consistent across all cities (i.e., no meaningful city-specific variation)

## Data Plan

**Data sources** (all existing in repo, no new API calls):
1. `data/external/openmeteo_K*_models.csv` — GFS/ICON/GEM/ECMWF IFS04 forecasts (daily max, °C) with ground truth (actual_temp_f via ACIS merge). 13 cities, 545-912 rows per city.
2. `reports/research/hrrr_ensemble_integration/hrrr_data_raw.csv` — HRRR daily max temp forecasts (°F), 13 cities, 2024-2026.
3. `data/external/ecmwf_archive/K*_ecmwf.csv` — ECMWF IFS025 daily max temp forecasts, 13 cities (higher resolution than Open-Meteo ECMWF).
4. `data/external/acis_*_daily.csv` — ACIS ground truth max/min temps (°F).

**Features per city per date** (for each model available):
- Raw forecast temperature (°F, converted from °C if needed)
- Forecast error (model - actual)
- Absolute error
- Signed bias (rolling 30/60/90-day mean)

**Method**:
1. Load all 5 model forecasts + ground truth per city
2. Compute per-model MAE, RMSE, mean signed error, MAE std, error autocorrelation, seasonal bias patterns
3. Test all model subset combinations (2^5 - 1 = 31 subsets, excluding the empty set)
4. For each subset: compute Ridge-weighted ensemble (120d rolling), test on OOS (expanding walk-forward: 6-month initial train, 1-month test steps)
5. Compare to the "all 5 models" baseline
6. Repeat for LOWT min-temp (where data exists: KLAX, KMDW, KSFO)

**City coverage**: All 13 core KXHIGH cities. LOWT subset: KLAX, KMDW, KSFO.

**Date range**: 2024-01-01 to 2026-06-30 (matching available HRRR data).

## Leakage Risks

1. **Lookahead in rolling statistics**: Rolling 30/60/90-day bias windows must use only data available up to the forecast date — strict temporal ordering. Walk-forward design prevents this.
2. **City cross-contamination**: Separate models per city — no cross-city feature leakage.
3. **Model selection bias**: Testing 31 subsets per city and reporting the best one requires correction. Apply Bonferroni: if 31 tests per city, significance threshold = 0.05/31 = 0.0016.
4. **HRRR vs global model date range mismatch**: HRRR data starts 2024-01-01. Some global models have earlier data. Restrict all models to the common date range (2024-01-01 to 2026-06-30) for fair comparison.
5. **Multiple comparison across 13 cities**: The best city out of 13 has expected improvement from noise alone. Report all 13 results, not just the best.

## Validation Split

**Walk-forward design** (matching all prior ensemble work):
- Initial training: 2024-01-01 to 2024-06-30 (6 months)
- First test: 2024-07-01 to 2024-07-31 (1 month)
- Expand training by 1 month, retrain, test next month
- Repeat through June 2026
- Results: mean MAE across all test windows, per subset, per city

**Comparison baseline**: "All 5 models" Ridge ensemble (same rolling 120d window).

**Bootstrap significance**: 1000 bootstrap resamples of test-window MAE differences between best subset and all-5 baseline.

## Execution Constraints

- Pure research finding — informs which models to include in the production ensemble
- If confirmed: update the Ridge configuration in the EV pipeline to use city-specific model subsets
- Zero additional data cost — uses existing CSV files only
- Computational cost: ~30 model fits × 13 cities × 24 test windows ≈ 9,360 Ridge fits — manageable in a single script run
- Benefit: improves the ensemble by removing systematically harmful models, potentially closing the Section C gate gap for borderline cities
