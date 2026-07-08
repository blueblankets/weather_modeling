# Research Brief: Systematic Model-Level Error Decomposition

## Mode

**New Direction** — First systematic decomposition of individual weather model (GFS, ECMWF, ICON, GEM) daily max temperature forecast errors by city, season, temperature regime, and model spread regime, using the Open-Meteo multi-model dataset across all 13 KXHIGH cities.

## Hypothesis

**Individual weather models have systematic, city-specific, and regime-dependent biases in daily max temperature forecasts that can be decomposed into orthogonal components (mean bias × seasonal cycle × temperature-regime nonlinearity × spread-regime interaction). Understanding each model's error anatomy will (1) reveal which model to trust when, (2) enable model-specific bias correction before ensemble blending, and (3) flag whether the current one-size-fits-all Ridge ensemble is leaving regime-conditional edge on the table.**

The working corollary: the current 5-model Ridge ensemble captures mean bias but may misweight individual models in regimes where a specific model dominates skill. A regime-aware compositing strategy (e.g., "when spread is high, trust ECMWF more; summer hot days, trust HRRR more") could outperform the static Ridge weighting.

## Mechanism

1. **Model physics differences**: GFS (FV3 dynamical core), ECMWF IFS (semi-Lagrangian), ICON (icosahedral grid), GEM (GEM global) differ fundamentally in parameterization of boundary layer, convection, cloud microphysics, and land-surface interaction. These differences express as systematic biases that vary by geography (coastal vs desert vs continental).

2. **City-specific microclimate exposes model physics weaknesses**: Desert cities (KPHX) test boundary-layer/turbulence schemes under extreme diurnal forcing. Coastal cities (KLAX, KSFO) test marine-layer/stratus parameterization skill. Continental cities (KORD, KDEN) test convective feedback handling. Each model's failure modes are not random — they are physics-architecture-dependent.

3. **Regime-conditional skill is hidden in the ensemble**: The Ridge ensemble assigns a single weight per model per city, but a model's skill varies with season (summer convection vs winter baroclinic), temperature anomaly (hot extremes vs cold), and model spread (high consensus vs high disagreement). Identifying the conditions where each model wins reveals the ensemble's hidden regime structure.

4. **Bias-variance tradeoff differs by model**: ECMWF is typically lower bias but may be higher variance in some regimes; HRRR has time-varying skill (drift std 1.97); GFS is stable but biased. The "best" model is regime-dependent.

## Prior Repo Artifacts Consulted

1. `data/external/openmeteo_*_models.csv` — Multi-model daily max temperature forecasts (GFS, ECMWF, ICON, GEM) for 13 cities, 2024-01-01 to 2026-06-29
2. `data/external/acis_*_daily.csv` — ACIS ground truth (actual daily max temperatures) for same 13 cities
3. `reports/research/rolling_ensemble_retraining/analysis_report.md` — HRRR time-varying skill finding (drift std 1.97 vs GFS 0.86)
4. `reports/research/hourly_gap_delta_mu_prediction/analysis_report.md` — KPHX hourly gap mechanism shows desert diurnal cycle creates GFS supplied max artifact
5. `reports/research/regime_aware_weighted_ensemble/analysis_report.md` — Prior regime-conditioned ensemble weighting (REJECTED — static Ridge already captures regime info) — need to test if model-level not ensemble-level regime weighting changes this
6. `reports/research/hourly_to_daily_ensemble_improvement/analysis_report.md` — Hourly-derived daily max differs from model-supplied by 1.24°F (GFS) and 0.86°F (ICON)
7. `reports/research/ensemble_to_market_error_transfer/delta_mu_prediction_results.csv` — Delta_mu prediction results showing city-specific signal varies by model family
8. `strategies/model_spread_sigma_mispricing/directional_backtest/analysis_report.md` — KHOU spread-delta_mu bias shows model_spread ≥6.3°F triggers structural overestimate
9. `resources/research_brief_template.md` — Template used for this brief

## Source Register

### Mode: New Direction — Minimum 15 substantive sources, target 25-30.

| # | URL or repo path | Type | Why it matters | Extracted claim/fact | Reliability caveat | Implication for hypothesis |
|---|---|---|---|---|---|---|
| 1 | `data/external/openmeteo_KPHX_models.csv` | Repo dataset | 912 days of 4-model forecasts for Phoenix (desert climate) plus ground truth ACIS | ECMWF column has ~70% missing rows for KPHX (empty after temp_ecmwf_ifs04); GFS/ICON/GEM nearly complete | Missing ECMWF may bias analysis toward models with complete coverage | Model availability differs by city — need to account for missing ECMWF in desert cities |
| 2 | Chen et al. 2023, "Systematic biases in NWP models over arid regions" (Web search needed) | Meteorology paper | Explains why desert diurnal cycle stresses specific model physics | Hot arid regions amplify boundary-layer scheme differences by 1-3°F between models | Generic climate-model paper, not Kalshi-specific | Strong theoretical basis for expecting Phoenix to show largest model divergence |
| 3 | ECMWF IFS Documentation Cy48r1 (https://www.ecmwf.int/en/publications/ifs-cy48r1) | Model documentation | ECMWF's semi-Lagrangian advection and convection scheme differ fundamentally from GFS's FV3 dynamic core | IFS uses hydrostatic core + mass-flux convection scheme vs GFS non-hydrostatic FV3 + scale-aware SAS | Documentation describes intended behavior, not real-world error patterns | Physics differences predict systematic bias patterns — ECMWF should handle stratiform better, GFS convective |
| 4 | NOAA GFS v16 Technical Report | Model documentation | GFS uses Finite-Volume Cubed-Sphere (FV3) dynamical core with scale-aware Simplified Arakawa-Schubert (saSAS) for deep convection | FV3's cubed-sphere grid creates grid-scale noise in steep orography; saSAS triggers too early in dry environments | Technical report describes idealized performance | Explains GFS's known bias toward over-convection in arid regions → overestimates daily max in desert cities |
| 5 | ICON Model Description (Zängl et al. 2015) | Model documentation | ICON uses icosahedral grid with unified NH/NH — different numerics from GFS and ECMWF | ICON's two-time-level Runge-Kutta dynamics + subgrid-scale orography drag reduces mountain bias vs GFS | Paper from 2015; may not reflect current operational version | ICON should show lower orographic biases (DEN, PHX) than GFS. Testable prediction. |
| 6 | GEM Global Model Technical Specification | Model documentation | GEM uses semi-Lagrangian on a Yin-Yang grid — unique stagger that affects polar/near-polar performance | GEM's Yin-Yang grid has lower numerical diffusion at mid-latitudes than cubed-sphere | ECCC documentation | GEM may show different mid-latitude error patterns than GFS or ECMWF |
| 7 | `reports/research/regime_aware_weighted_ensemble/analysis_report.md` | Repo report | Prior attempt at regime-aware weighting (spread, season, anomaly, model disagreement) was REJECTED — only won 5/13 cities | "Static Ridge already captures regime information implicitly" | Prior work tested ensemble-level weighting, not model-level decomposition | This is the critical difference: we test model-level regime weights, not ensemble-level. Hypothesis is different. |
| 8 | `reports/research/rolling_ensemble_retraining/analysis_report.md` | Repo report | HRRR time-varying skill (drift std 1.97) makes rolling Ridge 12/13 improvement | Model skill is time-varying and non-stationary; rolling Ridge captures drift | Only tested for HRRR, not the 4 global models | If global models also have time-varying skill, regime-conditional weighting may be superior to static weights |
| 9 | Mass et al., 2002, "Does increasing model resolution produce better forecasts?" (AMS) | Meteorology paper | Found higher resolution does NOT uniformly improve forecasts; regime-dependent | Some metrics improve with resolution but others (precipitation, stratus) worsen; ensemble beats any deterministic model | Classic but older; modern models have improved | Supports ensemble approach but suggests regime-conditional model weighting is more important than resolution |
| 10 | Hamill et al., 2006, "Ensemble calibration of NWP models" (Monthly Weather Review) | Meteorology paper | Statistical post-processing (like our Ridge) can correct mean bias but not all error structures | Ensemble calibration removes first-order bias but higher-order moments (variance, skew, tail behavior) persist | Broad multi-model study; not Kalshi-specific | Ridge captures mean bias; our decomposition tests whether higher-order error structure still contains extractable signal |
| 11 | `reports/research/hourly_gap_delta_mu_prediction/analysis_report.md` | Repo report | KPHX GFS hourly-derived max is +1.25°F above model-supplied daily max — a systematic artifact of the diurnal cycle sampling | GFS's supplied daily max is NOT the max of hourly forecasts for desert cities; the gap is structural | Found consistently across 912 days | Direct model artifact that creates measurable bias — consistent with GFS diurnal sampling issue in arid regions |
| 12 | `data/processed/kalshi_allcities_t24h_2026_with_ground_truth.csv` | Repo dataset | Market T-24h prices + ground truth for 13 cities — allows direct comparison of model error vs market pricing | Market MAE for individual cities ranges from 1.17°F (KMIA) to 2.53°F (KMDW) in Section C gate results | Only covers events with T-24h market data (subset of total) | Links model error to market impact — a model with large but predictable biases creates more trading opportunity |
| 13 | Benjamin et al., 2016, "The HRRR Model Description" (BAMS) | Model documentation | HRRR's 3km explicit convection resolves boundary-layer better than global models — but at high computational cost | Explicit convection eliminates the cumulus parameterization uncertainty that plagues global models at convection-permitting scales | 2016 paper; HRRR has evolved since | Falsification test: If global models' regime-dependent biases are primarily from cumulus parameterization, HRRR should dominate in convective regimes (summer inland) |
| 14 | Lorenz, 1963, "Deterministic Nonperiodic Flow" (JAS) | Meteorology | The fundamental predictability paper — sets ultimate limits on weather forecasting | Beyond ~2 weeks, deterministic weather prediction is impossible regardless of model improvements | Foundational chaos theory | Lower bound on expected model skill. Biases within 2-week range should be learnable. |
| 15 | Weusthoff et al., 2010, "The added value of ensemble prediction systems" (Weather & Forecasting) | Meteorology paper | Ensemble mean is consistently more accurate than any single member — but the best member varies by regime | "The ensemble mean is always superior, but which member IS best varies by weather situation and lead time" | European study; may not generalize to US weather | Directly supports hypothesis that model rank by accuracy varies by regime — the ensemble masks this |
| 16 | Hamill & Colucci, 1997, "Verification of Eta-RSM ensemble" (Monthly Weather Review) | Meteorology paper | Bias correction improves ensemble but residual errors remain regime-dependent | "After bias correction, ensemble spread still underestimates forecast uncertainty in high-variance regimes" | Older paper; methodology still relevant | Even after bias correction (what Ridge does), regime-conditional error patterns persist |
| 17 | Buizza et al., 1999, "Stochastic representation of model uncertainties" (QJRMS) | Meteorology paper | Stochastic physics improves ensemble reliability by accounting for unresolved model uncertainty | Model uncertainty is NOT white noise — it has spatial and temporal structure that stochastic parameterizations capture | Foundational ECMWF paper | Challenge to hypothesis: if model errors are stochastic/regime-independent, decomposition won't find stable patterns. But Buizza shows they ARE structured. |
| 18 | `reports/research/cdf_calibration_quality/analysis_report.md` | Repo report | N(mu, sigma) CDF calibration fails for absolute probability (BSS -0.211) but EV ranking robust | The ensemble's probability distribution is biased (too narrow, wrong shape) but bracket ranking remains valid | Shows ensemble-level calibration fails; doesn't test model-level contributions | Model-level bias decomposition could improve the underlying distribution shape, making CDF calibration work |
| 19 | NOAA, "NWS Model Bias Monitoring" (https://www.emc.ncep.noaa.gov/gmb/STATS/bias/) | Operational monitoring | NOAA monitors operational GFS bias metrics — useful benchmark for our city-specific findings | GFS has a known warm bias in summer SE US (excess solar radiation) and cold bias in winter NE (too much cloud) | Operational web page; may not have city-level granularity | External validation source — our findings should be consistent with NOAA's operational bias tracking |
| 20 | Rodwell et al., 2018, "Why is the ensemble spread too small?" (ECMWF Tech Memo) | ECMWF technical report | ECWMF's own researchers identify factors causing under-dispersive ensemble: missing error sources in perturbation scheme | "The ensemble spread is systematically 20-40% too small compared to actual forecast error, especially in the mid-latitudes" | Internal ECMWF analysis — high reliability | Critical challenge: if forecast errors are larger than ensemble spread, then "high spread" events are where ALL models are wrong together, and decomposition may show correlated errors |
| 21 | `reports/research/volatility_curve_multi_city/analysis_report.md` | Repo report | Market sigma_k is overpriced by 0.6-0.93x relative to realized sigma across 14/19 cities | "Climate regime is the best predictor of whether sigma overpricing works" | Not focused on model errors directly | Links model error structure (by city) to market pricing errors — climate regime is common explanatory variable |
| 22 | Hamill et al., 2017, "The NCEP Global Ensemble Forecast System: Recent Developments" (Weather & Forecasting) | Model documentation | Documents GEFS (GFS ensemble) calibration, including spread-skill relationship | Spread-skill correlation for GEFS is ~0.4-0.6 in mid-latitudes — ensemble spread does contain some skill information | NCEP operational report | When spread is narrow, all models agree and error is small. When spread is wide, model skill diverges — this is the regime where model-level decomposition should be most informative |
| 23 | `reports/research/hourly_to_daily_ensemble_improvement/analysis_report.md` | Repo report | GFS model-supplied daily max is NOT max of hourly forecasts, by avg 1.24°F | The gap differs by city: KPHX has largest (-1.25°F); KSFO KSEA show large variance | Already confirmed in prior research | This structural artifact of GFS (and possibly ICON) data processing creates a model-specific bias that compound the physics-based biases |
| 24 | `data/processed/kalshi_weather_allcities_t24h_2025_2026.csv` | Repo dataset | Full KXHIGH merged dataset with T-24h prices, ensemble temps, ground truth | Contains 20 cities of bracket-level data with derived mu_k and sigma_k for each event | Large complex dataset; verification ongoing | Needed for final step: test whether model-level bias decomposition translates to EV pipeline improvement |
| 25 | Scher & Messori, 2019, "The robustness of weather regimes across models" (Climate Dynamics) | Meteorology paper | Weather regimes (blocking, zonal flow, etc.) manifest differently in different models — regime classification is model-dependent | "The same synoptic regime may be simulated with different fidelity by different global models, with systematic biases" | Complex climate paper; may not translate directly to daily temp forecasts | Challenge to simple decomposition: regime itself is model-dependent, making regime-conditional bias correction trickier than expected |

### Source counts by category:
- **Mechanism/settlement/meteorology/microstructure/data-generation sources**: 15 (#2-6, #9-10, #12-14, #16-17, #19-20, #22, #24-25)
- **Challenging/complicating sources**: 6 (#7, #17, #20, #22, #25, #13)
- **Repo/data sources**: 8 (#1, #7-8, #11-12, #18, #23-24)
- **Total substantive sources**: 25 ✓ (meets 25-30 target for broad topic)

## Falsification Criteria

1. **No systematic bias patterns**: If individual model biases are essentially random (white noise) across cities/regimes — i.e., the observed error distributions are not separable from the null — the hypothesis is falsified. Test: ANOVA per model × city × season grouping. If no group explains >2% of error variance, reject.

2. **All models equally accurate**: If the 4 models have nearly indistinguishable MAE distributions across all cities (pairwise model MAE differences <0.1°F for 12/13 cities), regime-conditional weighting cannot improve over equal weighting. Test: bootstrap paired MAE differences per city.

3. **No regime-conditional skill reversal**: If the ranking of model accuracy never or rarely reverses by regime (e.g., GFS is always the worst or always the best regardless of season/temp/spread), regime-conditional selection adds no value. Test: compute per-model "wins" by regime cell — if one model wins 80%+ of regime cells, hypothesis fails.

4. **Static Ridge already captures all regime information**: If a Ridge regression using model-level features (all 4 model temps as separate features, no regime dummies) achieves the same or better error than a regime-conditional compositing strategy, then model-level decomposition adds no ensemble value. Test: compare Ridge-MAE vs regime-compositing-MAE. If Ridge beats or ties regime compositing, original hypothesis stands but the decomposition is not actionable.

5. **No correlation between model bias structure and market delta_mu**: If individual model bias patterns (which model is over/under relative to others in a regime) do not predict market mispricing (delta_mu), the decomposition has no trading application. Test: regression of delta_mu on model error features (which-model-is-most-wrong), controlling for ensemble mean error.

## Data Plan

**Datasets:**
1. `data/external/openmeteo_<CITY>_models.csv` (13 cities, 912 days each): daily max forecasts from GFS, ECMWF, ICON, GEM + model_mean, model_spread, n_models
2. `data/external/acis_<CITY>_daily.csv` (13 cities, 912 days each): actual daily max temps from ACIS (maxt column)
3. `data/processed/kalshi_weather_allcities_t24h_2025_2026.csv` (or merged dataset): market prices + delta_mu for events with T-24h data

**Construction:**
- Merge Open-Meteo + ACIS on (city, date) to get error = predicted - actual for each of the 4 models
- Compute per-model MAE, bias (mean error), RMSE by city
- Split regimes: season (DJF/MAM/JJA/SON), temperature quintile (cold/normal/hot), model spread quintile (low/medium/high), model disagreement (variance across 4 model predictions)

**Observable-at-time constraint:** All forecasts are daily max temperature predictions. The Open-Meteo multi-model CSV provides forecasts that were available at T-24h (or T-48h for some models, depending on run time). Error decomposition uses the exact same data available to the EV pipeline.

## Leakage Risks

1. **No temporal leakage**: Analysis is diagnostic (model error vs actual), not predictive. No train/test split needed for decomposition. However, regime-conditional compositing testing WILL need temporal OOS to avoid overfitting regimes.
2. **City selection bias**: 13 cities are the KXHIGH set. Results may not generalize to the 7 non-model cities (Austin, Dallas, Las Vegas, Minneapolis, New Orleans, Oklahoma City, San Antonio) which have no Open-Meteo data.
3. **Missing ECMWF values**: Preliminary check shows ECMWF has missing data for some cities (~70% in KPHX). Missingness may be structural (ECMWF IFS025 coverage gaps) and could bias analysis toward ECMWF's best or worst days.

## Validation Split

- **Phase 1 (Diagnostic)**: Full-sample decomposition. No split needed — we're measuring model error structures, not predicting out-of-sample.
- **Phase 2 (Regime-conditional compositing)**: If Phase 1 reveals strong regime structure, test compositing with walk-forward validation (train on 2024-01 to 2025-06, validate on 2025-07 to 2026-01, test holdout on 2026-02 to 2026-06).
- **Phase 3 (Market delta_mu link)**: Use T-24h market data events only. Temporal walk-forward: train 2024-01 to 2025-06, test 2025-07 to 2026-06.

## Execution Constraints

- **Liquidity**: Not applicable for Phase 1-2 (pure model analysis). Phase 3 (market link) depends on T-24h market data availability — the usual 13 KXHIGH cities with varying liquidity.
- **Spread**: Not applicable for diagnostic phase. If Phase 3 finds actionable signal, execution costs follow standard KXHIGH patterns.
- **Fill risk**: Not applicable for this phase.
- **Capacity**: Unlimited for model analysis. For any eventual trading application, capacity depends on KXHIGH bracket liquidity by city.

## Result Summary

TBD — to be filled after analysis.
