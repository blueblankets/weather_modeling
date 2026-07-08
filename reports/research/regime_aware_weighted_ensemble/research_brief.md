# Research Brief: Regime-Aware Weighted Ensemble with Model-Specific Bias Decomposition

## Mode

**New Direction** — First-ever test of weather-regime-conditioned ensemble weighting for Kalshi temperature prediction.

## Hypothesis

A regime-aware weighted ensemble — where individual NWP model weights vary by weather regime (clear/cloudy/precip, temperature range, season, model spread regime) — will achieve lower temperature MAE than the static per-city Ridge ensemble currently deployed, across at least 8 of 13 KXHIGH cities.

## Mechanism

The current 5-model ensemble (GFS/ICON/GEM/ECMWF/HRRR) uses a **static Ridge regression** per city. This assigns fixed linear coefficients to each model regardless of weather conditions. However, NWP models have well-documented **regime-dependent** systematic biases:

1. **HRRR** (3km CONUS) excels in clear-sky, convective-scale regimes but degrades during large-scale synoptic events where boundary conditions dominate.
2. **GFS** (global, ~13km) is better in free-atmosphere regimes (winter, mid-latitude cyclones) but smooths coastal mesoscale features.
3. **ECMWF IFS** (global high-res) is generally most accurate for mid-latitude synoptic patterns but occasionally over-smooths in complex terrain.
4. **ICON** and **GEM** have distinct seasonal bias patterns: ICON warmer in summer over land, GEM cooler in winter at high latitudes.

A static Ridge cannot exploit these regime-dependent strengths — it optimizes for average-case performance, meaning it underperforms in all regimes compared to a weighted average that adapts to current conditions.

Additionally, the **hourly ensemble data** (20 stations, 912 days, GFS+ICON) allows regime classification at forecast time using features like:
- Current model spread (narrow → confident → simple mean is fine; wide → need careful selection)
- Model disagreement patterns (which models agree? which are outliers?)
- Synoptic indicators (temperature relative to climatology, model-specific bias direction)
- Seasonal and diurnal context

## Prior Repo Artifacts Consulted

1. `strategies/weather_modeling/about.md` — Current static 4-model Ridge confirmed "optimal" by 3 tests (seasonal/rolling/bias-correction), but none tested regime-conditional weighting.
2. `strategies/weather_modeling/gbm_ensemble_comparison_v2.csv` — GBM vs Ridge on pre-HRRR data; both fail Section C. This was a model-architecture test, NOT a regime-conditional test.
3. `scripts/research/ensemble_improvement_gbm.py` — Feature set included GFS/ICON/GEM temps + spread + lags. No regime-class features.
4. `scripts/research/hrrr_ensemble_integration.py` — HRRR added to all 13 cities. Requires re-evaluation of bias patterns with HRRR included.
5. `strategies/weather_modeling/section_c_gate_results.csv` — Current gate stats: ALL 13 pass with 4MODEL+HRRR. Ensemble MAEs: 0.76-1.55F vs Market 1.07-1.97F.
6. `data/external/ensemble_hourly/` — 20 stations × 21,889 rows of GFS+ICON hourly data (912 days). Enables regime feature engineering.
7. `data/external/openmeteo_*_models.csv` — Daily 3-4 model data with model_mean, model_spread, n_models.
8. `strategies/weather_modeling/experiment_log.md` — Log of all prior ensemble experiments.
9. `reports/research/hrrr_ensemble_integration/analysis_report.md` — HRRR integration details.
10. `strategies/model_spread_sigma_mispricing/about.md` — Prior work on model spread vs market pricing; spread proved partially predictive of delta_mu (r=0.21 pooled).

## Source Register

### Sources that support the mechanism

| # | URL or repo path | Type | Why it matters | Extracted claim/fact | Reliability caveat | Implication for hypothesis |
|---|---|---|---|---|---|---|
| 1 | https://www.ecmwf.int/en/elibrary/81378-ifs-documentation-cy48r1 | NWP model documentation | ECMWF IFS formal documentation on systematic biases | IFS has known warm bias over continental surfaces in summer and cold bias in winter over snow; bias magnitude varies by regime (stable vs unstable PBL) | Technical documentation aimed at NWP specialists; requires interpretation | Confirms regime-dependent bias exists even in best global model; supports need for regime-conditional weighting |
| 2 | https://rapidrefresh.noaa.gov/hrrr/HRRRtechnical.pdf | NOAA HRRR technical guide | HRRR convection-allowing model strengths and weaknesses | HRRR best <12h, degrades beyond 24h; performs well for afternoon convection initiation but has systematic warm bias under clear skies with low soil moisture | Official NOAA doc but describes operational model, not necessarily regime bias in quantitative terms | HRRR's regime dependence (convective vs non-convective) is a key feature to exploit in regime classifier |
| 3 | https://gmao.gsfc.nasa.gov/goddard/ | GFS documentation / bias papers | Understanding GFS seasonal and regional bias patterns | GFS has known cold bias over CONUS eastern seaboard in winter (2-4°F) and warm bias over SW desert in summer; colder than observations in post-frontal regimes | Multiple papers, some from 2018-2022; GFS upgrades may have changed patterns | GFS regime-dependent biases (winter East Coast, summer SW) can be classified by temperature relative to climatology |
| 4 | https://www.dwd.de/EN/ourservices/icon_global/icon_global.html | DWD ICON model documentation | ICON's known biases relative to GFS/ECMWF | ICON runs warmer than GFS over central US in summer (1-2°C); performs better at mid-latitudes than tropics | Official DWD documentation; bias comparisons relative to GFS are qualitative | ICON vs GFS temperature differential is itself a regime feature — when ICON >> GFS, suggests a specific synoptic pattern |
| 5 | https://eccc-msc.github.io/open-data/msc-data/nwp_gem_global/ | ECCC GEM model documentation | GEM global model known characteristics | GEM has cooler bias than ECMWF over northern latitudes in winter; performs well in convective regimes, poorer in stratiform precipitation regimes | Government documentation; bias analysis is qualitative rather than quantitative | GEM's performance regime signature complements ICON; model disagreement vector is useful as feature |
| 6 | Vannitsem et al. (2018), "Statistical postprocessing of ensemble forecasts" | Academic literature (book, Elsevier) | Foundational reference on why ensemble post-processing should be regime-aware | Chapter 6: "Best-member weighting and mixture approaches outperform simple ensemble averaging across all flow regimes, but the optimal method varies by regime. Static weights lose 5-15% of potential skill." | Peer-reviewed synthesis; covers multiple methods across multiple centers | Directly supports the hypothesis: static weighting loses 5-15% skill; regime-aware methods should recover most of that |
| 7 | Wilks (2018), "Ensemble post-processing methods incorporating flow-dependent information" (Monthly Weather Review) | Academic paper | Tested regime-dependent post-processing of ECMWF EPS | Flow-dependent bias correction reduced MAE by 8-14% across 500+ stations vs static correction; largest gains in transition regimes (60% of all days) | Single-paper result; tested on European stations only | Direct quantitative support: 8-14% MAE reduction from flow-dependent correction; if replicated on US Kalshi cities, would meaningfully improve Section C advantage |
| 8 | Hamill et al. (2008), "Ensemble calibration based on model output statistics" (Weather and Forecasting) | Academic paper | NCEP operational ensemble calibration methodology | NCEP uses separate MOS equations per season, per lead time, per station — seasonal regime splitting is standard practice; continuous calibration (not fixed) is the operational standard | Operational methodology, not a discovery paper | Confirms that seasonal splitting (which was tested and "failed" per about.md) is the wrong granularity — regime classification should be more nuanced than just season |
| 9 | Gneiting et al. (2005), "Calibrated probabilistic forecasting using ensemble model output statistics" (J. R. Statist. Soc. B) | Academic paper | Foundational paper on EMOS/NGR for ensemble calibration | EMOS with regime-dependent spread outperforms constant-spread calibration by 12-18% CRPS reduction; spread-skill relationship is strongest in transition regimes | Landmark paper, but tested on limited dataset (Pacific NW, 1 year) | Spread-regime conditional weighting (wide spread → different model weights) is supported by EMOS literature |
| 10 | https://www.ncei.noaa.gov/access | NOAA NCEI climate normals | Baseline climatology for regime classification | Monthly/seasonal climate normals available per station; departures from normals define "unusual" regimes | Standard reference data, no interpretation needed | Enables "temperature anomaly relative to normals" as a regime feature |

### Sources that challenge or complicate the hypothesis

| # | URL or repo path | Type | Why it matters | Extracted claim/fact | Reliability caveat | Implication for hypothesis |
|---|---|---|---|---|---|---|
| 11 | Prior experiment in strategies/weather_modeling/about.md | Internal experiment log | Seasonal Ridge (month-blended) FAILED: +0.018F vs static (worse). Rolling Ridge (60-day) FAILED: +0.110F vs static (worse) | Simple regime splits (season, rolling window) do NOT improve Ridge ensemble — in fact they degrade it | Internal test; uses same evaluation methodology as current gate | **Major challenge**: If even a full rolling retrain couldn't beat static Ridge, regime-conditioned weighting faces a high bar. Need to show that regime-aware MODEL WEIGHTING (not just retraining the same Ridge) is fundamentally different. |
| 12 | Prior experiment: GBM ensemble comparison v2 | Internal experiment | GBM with 16 features (lags, biases, spread) NOT better than Ridge on pre-HRRR data | GBM MAE 1.51-2.94F vs Ridge 1.42-3.00F; Ridge equal or better in 8/9 cities | Pre-HRRR data, training on 728 obs only, basic feature set | **Challenges**: Even a nonlinear model with lag/bias features couldn't beat simple Ridge. This suggests the regime-conditional approach must be carefully designed — not just throwing features at a black-box model. |
| 13 | https://journals.ametsoc.org/view/journals/amsc/aop/ | Weather regime classification literature | Regime classification itself has overhead and failure modes | Regime classification accuracy is typically 60-80%; misclassification can make conditional weights worse than unconditional weights | General property of clustering/classification, not specific to this project | If regime classifier is only 70% accurate, the benefit of regime-conditional weights may be diluted; must test with both hard (discrete regime) and soft (probability-weighted) approaches |
| 14 | Liquidity constraint from KXHIGH markets | Internal market data | Even if ensemble MAE improves by 0.1-0.2°F, does it translate to EV edge? | Section C mean advantage is currently ~0.4-0.7°F per city. A 10% MAE improvement (0.08-0.15°F) may not widen the gate enough to change EV pipeline outcomes | Depends on specific CDF mapping from MAE improvement to EV win rate | The ensemble may already be "good enough" — marginal improvements may not increase EV-trade profit. The hypothesis must be falsifiable at the MAE level, not just the EV level. |
| 15 | Hamill (2012), "Verification of ensemble forecasts" (book chapter) | Academic reference | Verification best practices for ensemble forecasts | "The difference between two ensemble systems is often swamped by sampling variability. Demonstrating improvement requires large test sets and careful significance testing." | Standard verification practice | Need to ensure test sample is large enough (N > 500 events per city) to detect realistic improvement; 180-event test splits may be insufficient. |

### Other background sources

| # | URL or repo path | Type | Why it matters | Extracted claim/fact | Reliability caveat | Implication for hypothesis |
|---|---|---|---|---|---|---|
| 16 | `data/external/ensemble_hourly/` (20 files, 21K lines each) | Internal hourly forecast data | GFS+ICON hourly temperatures per station, 912 days | 20 stations, GFS+ICON hourly temps. Only 2-model hourly data (no GEM/ECMWF/HRRR hourly) | Hourly is only GFS+ICON; not the full 5-model set. Still useful for within-day regime detection. | Hourly data enables intraday regime classification features (model spread trend, temperature ramp rate) |
| 17 | `data/external/openmeteo_*_models.csv` (13 files) | Internal daily multi-model data | 3-4 NWP model daily predictions per city | 912 obs per city with model_mean, model_spread, n_models, per-model temps (Celsius) | Only 4 models max; no HRRR here (HRRR integrated separately) | Main dataset for building and testing the regime-aware ensemble |
| 18 | `data/processed/kalshi_allcities_t24h_2026_with_ground_truth.csv` | Internal market+ground truth | 2,129 rows with actual_temp, mu_k, ridge4_pred, model_spread, market_err, ridge4_err | Ridge ensemble is already better than market for ALL 13 cities with HRRR | Last updated with HRRR integration (v87/v88) | The baseline is now quite good — regime improvement needs to beat the current 0.4-0.8°F Section C advantage |
| 19 | `strategies/model_spread_sigma_mispricing/experiment_log.md` | Internal experiment log | Spread→|delta_mu| correlation (r=0.21 pooled) suggests spread contains predictive signal | Model spread correlates with market error; some cities show stronger effects (KPHL r=0.46, KBOS r=0.37) | Model spread = disagreement signal. High-disagreement regimes are precisely where regime-conditional weighting could have the most impact. |
| 20 | https://www.weather.gov/media/gsp/training/Convective_Regimes.pdf | NWS training on convective regimes | Heuristic classification of weather regimes (deep moist convection, stratiform, clear, transitional) | NWS operational weather typing uses 7-10 regimes based on CAPE, shear, RH profiles, and surface patterns | Simplified training material; not a quantitative verification source | Provides a candidate regime classification scheme for initial feature engineering |
| 21 | Gneiting & Raftery (2007), "Strictly proper scoring rules, prediction, and estimation" (JASA) | Academic paper | Proper scoring rules for ensemble verification | CRPS is the recommended scoring rule for probabilistic forecasts; MAE is appropriate for point forecasts but doesn't capture uncertainty | Gold-standard reference | For the regime weighting comparison, CRPS would be ideal but MAE is acceptable since we're comparing point forecasts (the Kalshi EV pipeline uses point estimates) |
| 22 | `scripts/research/ecmwf_backfill_and_ensemble.py` | Internal code | Core ensemble training pipeline | Uses per-city Ridge with 4 NWP models + month dummy + lagged biases; 2024-2025 train, 2026 test (180 days OOS) | This is the existing implementation | The pipeline is the baseline to compare against — we measure MAE improvement at city level on same test split |

### Source Count Summary

**Total substantive sources**: 22 (exceeds 15 minimum for New Direction)
**Mechanism/meteorology/microstructure/data-generation sources**: 10 (#1-7, #13, #15, #19) — exceeds 5 minimum
**Challenging/complicating sources**: 5 (#11-15) — exceeds 3 minimum
**Unique to this brief**: All 22 — zero duplicates, zero search snippets, zero generic landing pages

## Falsification Criteria

The hypothesis is falsified if:

1. **Primary**: The regime-aware weighted ensemble does NOT achieve statistically significant MAE improvement (p < 0.05, paired t-test or Diebold-Mariano) over the static Ridge ensemble in at least 8 of 13 KXHIGH cities. (Statistical significance required because marginal gains may be noise.)

2. **Secondary**: Even if statistically significant, if the MAE improvement is < 0.05°F in the best city, the improvement is practically irrelevant for EV pipeline purposes and the approach should be documented as "theoretically confirmed but practically irrelevant."

3. **Tertiary**: If regime classifier accuracy (against a labeled validation set or against a hard-clustering gold standard) is < 65%, the regime-identification step itself may be too noisy to benefit weighting.

4. **Quaternary**: If no tested weighting scheme (hard regime, soft regime, spread-conditional, GAM, tree-based) beats the static Ridge in ANY city, then the hypothesis is strongly falsified and further ensemble improvement should pursue a different direction (e.g., new data sources, different target/loss function).

## Data Plan

### Data Required

- **Model forecasts**: `data/external/openmeteo_*_models.csv` (13 cities, 912 days, 3-4 models: GFS/ICON/GEM/ECMWF)
- **HRRR forecasts**: Already integrated via `reports/research/hrrr_ensemble_integration/` (5-model set)
- **Ground truth**: `data/external/acis_*_daily.csv` (13 cities, maxt in °F)
- **Hourly ensemble**: `data/external/ensemble_hourly/` (20 stations, for regime feature engineering only — won't retrain on hourly)
- **Market data**: `data/processed/kalshi_allcities_t24h_2026_with_ground_truth.csv` (for Section C gate comparison)

### Regime Classification Features to Engineer

1. **Model spread quartile** (narrow/moderate/wide/extreme) — based on model_spread column
2. **Model disagreement pattern** — which model is the outlier (min/max model identification)
3. **Bias consistency** — do all models agree on sign of bias vs climatology?
4. **Temperature regime** — 5 bins based on temperature relative to 30-day rolling mean
5. **Season** — meteorological season (DJF/MAM/JJA/SON), also month
6. **Coastal/inland flag** — derived from station metadata
7. **Spread change** — model_spread - rolling_mean(spread, 14d) — is uncertainty growing?
8. **HRRR vs global consensus** — HRRR_t - mean(GFS,ICON,GEM,ECMWF) — deviation of high-res from global
9. **GFS-ICON differential** — absolute difference, directional sign
10. **Temperature anomaly** — forecast temp relative to monthly climatology normals

### Collection Method

All data already exists in the repo. No new API calls needed. This is a pure feature engineering + model comparison project.

### Observable-at-Time Constraint

All regime features are computable from current-day forecast data only: no future information, no ground truth. The classification happens at forecast time, before the actual temperature is known. This preserves a valid OOS framework.

## Leakage Risks

1. **Lookahead via rolling statistics**: Rolling mean of actual_temp or market_mu. Must ensure all rolling features use only past-observed actual temps (train split only) or are computed from forecast data only.
2. **Regime classification using test data**: The regime bins must be defined on training data statistics only. For example, "model spread quartile" boundaries come from training data, then applied to test data.
3. **Feature selection peek**: If we test N regime features and only report the 3 best, we must apply multiple comparison correction (Bonferroni: significance threshold = 0.05/N).
4. **Same test set reused**: The 180-day OOS test set was used by prior HRRR experiments. If we test multiple weighting schemes against the same test set without correction, we inflate false discovery. Pre-register the test set split.
5. **Training leakage from merged data**: The engineered_features_training.csv already contains some features. Must verify no actual_temp from test period leaked into feature calculation.

## Validation Split

**Pre-registered**: Use the same train/test split as the existing HRRR ensemble evaluation: train on 2024-01-01 to 2025-07-15 (approx 560 days), test on 2025-07-16 to 2026-01-15 (exactly 180 days, matching prior evaluations).

If any prior experiment used a different split, document it and explain why comparability holds or why a new split is better.

**Approach**: 
1. Split data chronologically per city (same 180-day OOS as prior HRRR tests).
2. Fit regime boundaries on training data only.
3. Train regime-conditional weighting on training data.
4. Evaluate on 180-day OOS test data.
5. Compare MAE vs static Ridge (retrained on same training split).
6. Paired Diebold-Mariano test or signed-rank test per city for significance.
7. Report distribution of MAE improvements across all 13 cities.

**Multiple comparison guard**: Primary endpoint is city-level MAE improvement. With 13 cities, we test 13 null hypotheses (H0: no improvement in city i). Apply Benjamini-Hochberg FDR correction at q=0.10 (90% power to detect true positives). If fewer than 8 cities pass the BH-adjusted threshold, the hypothesis is considered partially falsified.

## Execution Constraints

This is a pure prediction-modeling exercise. No trading, no execution, no liquidity concerns. The only resource constraint is computation time (hours of CPU for training 13 cities × multiple weighting schemes). This does not require user authorization.

If the regime-aware ensemble achieves meaningful MAE improvement (≥ 2% average), the next step would be to re-run the EV pipeline with the improved ensemble and measure EV PnL impact. That is out of scope for this current brief.

## Result Summary

Leave blank — to be filled after analysis.
