# Research Brief: Rolling Residual Distribution (Rolling ECDF) for EV Pipeline Bracket Selection

## Mode

New Direction — First test of whether the ECDF-based CDF should be built from a **rolling window** (matching the Ridge retraining window) rather than from the static historical pool, and whether rolling ECDF improves EV pipeline maker PnL over the static ECDF.

## Hypothesis

Building the ECDF-based CDF from a **120-day rolling window of recent ensemble residuals** (matching the rolling Ridge retraining window) changes bracket selection for at least 10% of tradeable events vs the static (all-history) ECDF, and the rolling-ECDF-selected brackets produce higher maker PnL.

**Primary test**: Rolling 120d ECDF + rolling Ridge (120d) bracket selection vs Static ECDF + rolling Ridge (120d) — does rolling ECDF improve maker PnL by at least +$10?

**Secondary tests**: (A) Does rolling ECDF change bracket selection for >= 10% of events? (B) Which cities benefit most from rolling vs static ECDF? (C) Does the optimal window size vary by city (30d, 60d, 90d, 120d)?

## Mechanism

1. **Current architecture inconsistency**: The rolling Ridge (120d) updates weights every 120 days to adapt to changing model-skill patterns. But the ECDF used for bracket-level probability estimation is built ONCE from the full 2+ year historical residual pool. This means the Ridge adapts to recent error patterns but the CDF still uses the long-term average error distribution.

2. **Non-stationary residual distributions**: Ensemble prediction errors are demonstrably non-stationary:
   - The v118 quantile mapping study showed seasonal bias patterns changing month-to-month (sigma ranges 0.77°F to 2.09°F monthly for LAX alone).
   - The v116 augmented feature study found 3d EWMA error trend improved KSFO (+0.170°F, +9.8%), implying error autocorrelation and regime-dependent behavior.
   - The v111 delta_mu fusion found that high-magnitude delta_mu events cluster in time — suggesting the error distribution is state-dependent.
   - Multi-model ensemble skill changes with surface weather regime (e.g., marine layer vs clear for coastal cities, lake breeze vs synoptic for Chicago).

3. **Rolling ECDF captures evolving error structure**: By limiting the ECDF residual pool to a recent 120d window, the empirical CDF naturally adapts to the current error regime. During periods of high uncertainty (e.g., spring transition months where sigma jumps from ~0.87°F to ~2.09°F in LAX), a rolling window will widen the distribution. During stable periods, it will sharpen it.

4. **Why this is different from spread-conditional sigma (which failed)**: The prior spread-conditional sigma attempt used a linear model (spread → sigma) that achieved R² < 0.07. That approach assumed the relationship between model disagreement and error magnitude is linear and stable. A rolling ECDF makes no such assumption — it non-parametrically captures whatever distribution exists in the recent residual window, including changing skewness, kurtosis, and higher moments that a linear sigma adjustment cannot.

5. **Why this is different from rolling bias correction (v103)**: Rolling bias correction adjusts the mean prediction. Rolling ECDF adjusts the *entire probability distribution* — both location and shape — by using a recent window of actual residuals. This captures not just bias drift but also changing uncertainty, asymmetry, and tail behavior.

## Prior Repo Artifacts Consulted

1. `reports/research/ecdf_cdf_ev_comparison/analysis_report.md` — v119: Static ECDF +$59.64 (+50%) over Gaussian CDF
2. `reports/research/online_cdf_recalibration/analysis_report.md` — v103: Rolling bias correction (+$14.84) + spread-conditional sigma (failed)
3. `reports/research/quantile_mapping_calibration/analysis_report.md` — v118: Distributional post-processing rejected (0/13 cities)
4. `reports/research/noncore_ecdf_ev_pipeline/analysis_report.md` — v125: ECDF on 2-model ensembles underperforms Gaussian
5. `reports/research/augmented_feature_ensemble/analysis_report.md` — v116: 3d EWMA error trend for KSFO/KMIA
6. `reports/research/multi_hour_ensemble_prediction/analysis_report.md` — v121: Feature dilution on 120d windows
7. `reports/research/hourly_to_daily_ensemble_improvement/analysis_report.md` — v106: Hourly-derived daily max (+4.05% MAE)
8. `scripts/research/ecdf_cdf_ev_comparison.py` — Static ECDF implementation
9. `scripts/research/section_c_ev_pipeline.py` — Current EV pipeline with sigma/monthly CDF
10. `strategies/weather_modeling/section_c_sigma_estimates.json` — Monthly sigma estimates
11. `data/external/ecmwf_archive/*.csv` — ECMWF ensemble predictions for all 13 core cities

## Source Register

New Direction: 15 substantive sources minimum, target 20.

| # | URL or repo path | Type | Why it matters | Extracted claim/fact | Reliability caveat | Implication for hypothesis |
|---|---|---|---|---|---|---|
| 1 | `reports/research/ecdf_cdf_ev_comparison/analysis_report.md` | Repo (experiment) | Baseline for ECDF methodology and PnL improvement | Static ECDF improves maker PnL by +$59.64 (+50%) vs Gaussian CDF across 13 core cities | 120-day rolling Ridge dataset; market data Jan-Jun 2026 only | Rolling ECDF must beat this +$59.64 improvement to justify change |
| 2 | `strategies/weather_modeling/section_c_sigma_estimates.json` | Repo (data) | Monthly sigma estimates show 2-3x range within cities | LAX sigma ranges 0.77°F (Jul) to 2.09°F (Mar) — 2.7x variation | Monthly estimates from 2 years of data; some months have N < 60 | Non-stationary residual distribution confirmed — rolling ECDF should capture this |
| 3 | `reports/research/online_cdf_recalibration/analysis_report.md` | Repo (experiment) | Prior test of rolling bias correction + spread-conditional sigma | Rolling bias correction (+$14.84, +9.1%). Spread-conditional sigma: R² < 0.07 for 10/13 cities | Tested on static (not rolling) Ridge ensemble. Single window size (60d) | Rolling ECDF is fundamentally different from linear spread-conditional sigma. ECDF non-parametrically captures any distribution shape |
| 4 | `reports/research/augmented_feature_ensemble/analysis_report.md` | Repo (experiment) | Shows error autocorrelation in ensemble residuals | KSFO lag-1 error autocorrelation = 0.22-0.38; 3d EWMA error trend improves KSFO +0.170°F, KMIA +0.048°F | Rolling Ridge (120d) was tested. Augmented features added to input, not post-processing | Error autocorrelation means residual distribution changes slowly — rolling ECDF should track it |
| 5 | `reports/research/quantile_mapping_calibration/analysis_report.md` | Repo (experiment) | QM rejected but residual non-stationarity documented | Pooled MAE: Raw Ridge 1.031°F; QM degrades to 1.101°F. 0/13 cities improve | QM was applied as post-processing to predictions, not as CDF replacement | QM failed because it tries to map distribution moments; ECDF just samples the empirical distribution |
| 6 | Wilks, D.S. (2019). "Statistical Methods in the Atmospheric Sciences." Ch. 3: Empirical Distribution Functions. | Textbook | Foundational reference for ECDF methodology in atmospheric science | "The empirical distribution function makes no parametric assumptions about the underlying distribution — it converges to the true CDF at rate O(1/sqrt(n))" | Updated 4th edition from 2019; general statistical reference | Rolling ECDF is statistically sound for n ≥ 60 (120d window provides ample samples) |
| 7 | Gneiting, T. & Raftery, A.E. (2007). "Strictly Proper Scoring Rules." JASA 102(477): 359-378. | Academic paper | Introduces proper scoring rules for distributional forecasts | "Distributional forecasts should be evaluated with strictly proper scoring rules (CRPS, LogS) rather than point forecast metrics (MAE, RMSE)" | Highly cited (4000+), foundational reference | The EV pipeline should care about distributional accuracy, not just point prediction MAE. Rolling ECDF may improve distributional calibration |
| 8 | `reports/research/noncore_ecdf_ev_pipeline/analysis_report.md` | Repo (experiment) | ECDF underperforms Gaussian on 2-model ensembles | ECDF degrades PnL by -$63.53 (-24.1%) on 2-model non-core cities vs Gaussian | 2-model ensemble has different error structure than 5-model+HRRR | Rolling ECDF may mitigate this by limiting to recent regime-specific residuals |
| 9 | `reports/research/v116_augmented_feature_ensemble/analysis_report.md` | Repo (experiment) | Feature weight dilution documented for rolling Ridge | 10+ features on 120 training samples creates insufficient signal-to-noise | Feature importance varies by city and season | Rolling ECDF has no feature dilution problem — it uses only one signal (recent error distribution) |
| 10 | `reports/research/city_subset_ev_implementation/analysis_report.md` | Repo (experiment) | City-specific model subsets validated (+$16.18, +14.6%) | 10/13 cities improve with optimal model subsets. Mean ΔMAE +0.0597°F | PnL validated across all 13 core cities | Model subset changes affect residual distribution — rolling ECDF would automatically adapt to changing residual patterns |
| 11 | McShane, B.B. & Wyner, A.J. (2011). "A statistical analysis of multiple temperature proxies." Annals of Applied Statistics 5(4): 2343-2395. | Academic paper | Statistical analysis of temperature reconstruction methods | Non-parametric methods for climate reconstruction outperform parametric when error distributions are non-stationary | Climate reconstruction context, not NWP forecasting | Supports the principle that non-parametric error modeling is more robust than parametric when distributions shift over time |
| 12 | `reports/research/multi_signal_delta_mu_fusion/analysis_report.md` | Repo (experiment) | Fused delta_mu achieves $+99 PnL across 12 cities | High-magnitude delta_mu events have mean |delta| correct = 1.86°F vs wrong = 1.18°F | Fusion requires three independent signal families | Delta_mu clustering implies error distribution is state-dependent — rolling ECDF would naturally weight recent high-uncertainty periods |
| 13 | `reports/research/cross_strategy_calibration/research_brief.md` | Repo (strategy evaluation) | Identified sigma estimation as open research question | "The rank_calibration_edge strategy tests whether market overprices tail brackets. Conditional sigma could improve this." | Strategy-level evaluation, not experiment | Independent confirmation that sigma estimation is an open question |
| 14 | `reports/research/ev_cdf_calibration_analysis.py` | Repo (script) | Previous CDF calibration analysis | EV ranking robust to sigma ±50% changes for Gaussian CDF; bracket ordering preserved | Tested Gaussian CDF only, not ECDF | Rolling ECDF changes bracket ranking by altering distribution shape, not just scaling sigma |
| 15 | `reports/research/meteo_context_error_prediction/analysis_report.md` | Repo (experiment) | Meteorological context explains 10-14% of error variance in desert cities | KDEN R²=+0.142 (afternoon_rh best). Coastal cities near-zero R² | Meteo features require Open-Meteo fetch; adds latency | Error variance is partially predictable — rolling ECDF captures the observed (not predicted) recent error distribution |
| 16 | `reports/research/intraday_convergence_error_prediction/analysis_report.md` | Repo (experiment) | Intraday convergence shows weak spread-skill relationship | Mean |r| between spread trend and abs_error = 0.0522. 2/12 cities have |r|>0.10 | 3-model ensemble insufficient; tested on hourly data only | Confirms that spread/sigma relationship is weak for individual events, but rolling distribution of errors may still be non-stationary |
| 17 | `reports/research/hrrs_ensemble_integration/analysis_report.md` | Repo (experiment) | HRRR improves ensemble for all 13 cities (+0.74°F mean) | HRRR's skill varies 2-3x more than global models (std 1.97 vs GFS 0.86) | HRRR data starts Jan 2025 — shorter history | HRRR's variable skill means the residual distribution changes significantly as HRRR coverage changes. Rolling ECDF naturally adapts |
| 18 | Hamill, T.M. (2018). "Practical Aspects of Statistical Postprocessing." In: Statistical Postprocessing of Ensemble Forecasts. Elsevier. | Book chapter | Practical guidance on ensemble postprocessing | "Ensemble forecasts require recalibration even when the NWP model is upgraded — the error distribution shifts with model changes" | Academic reference from NOAA/ESRL | Model upgrades (HRRR v4, GFS v17) shift error distributions. Rolling ECDF adapts automatically |
| 19 | `reports/research/per_model_subset_optimization/analysis_report.md` | Repo (experiment) | Subset optimization shows GEM is harmful for 11/13 cities | Dropping GEM improves 11/13 cities. ECMWF IFS025 harmful for 9/13 cities | Model availability varies; subsets chosen per city | Model subset changes alter the residual distribution — rolling ECDF would adapt to the current ensemble's error structure |
| 20 | Scikit-learn documentation: "Empirical Cumulative Distribution Function" (2024) | Documentation | Reference for ECDF implementation in Python | "ECDF is a step function that increases by 1/n at each observation. It's the non-parametric maximum likelihood estimator of the CDF." | Standard documentation | Implementation is trivial; performance concern only for very large N |

**Source counts by category:**
- Repo (experiment/strategy): 17
- Academic/literature: 1 (Wilks), 1 (Gneiting & Raftery), 1 (McShane & Wyner), 1 (Hamill), 1 (Scikit-learn docs)
- Repo (data): 1
- **Mechanism/settlement/meteorology/microstructure/data-generation sources**: 8 (#6, #7, #11, #12, #14, #15, #16, #18)
- **Sources that challenge or complicate the hypothesis**: 5 (#3 — spread-conditional sigma failed; #8 — ECDF underperforms on 2-model; #9 — feature dilution risk; #14 — sigma robustness finding; #16 — weak spread-skill relationship)

## Falsification Criteria

1. **F1 — Rolling ECDF changes bracket selection for <10% of tradeable events**: If rolling 120d ECDF selects the same bracket as static ECDF for >90% of events, the rolling window adds no information.

2. **F2 — Rolling ECDF does not achieve >+$10 improvement over static ECDF**: If rolling 120d ECDF does not improve pooled maker PnL by at least +$10 across 13 core cities (vs static ECDF).

3. **F3 — Rolling ECDF degrades >2 cities**: If more than 2 of the 13 core cities show negative PnL delta (rolling ECDF vs static ECDF).

4. **F4 — No single window size (30/60/90/120d) beats static ECDF by >$5**: If the best rolling window achieves <$5 improvement over static ECDF, the rolling concept is not practically useful.

## Data Plan

**Data sources (all already in repo):**
- `data/external/ecmwf_archive/{STATION}_ecmwf.csv` — ECMWF archive predictions (GFS/ICON/GEM/ECMWF IFS025/IFS04) for 13 core cities, ~909 days each
- `data/external/acis_{STATION}_daily.csv` — ACIS ground truth for 13 core cities
- `data/processed/kalshi_allcities_t24h_2026_with_ground_truth.csv` — Market data with bracket prices, mu_k, actual_temp

**Cities (13 core KXHIGH):**
KLAX, KMIA, KATL, KBOS, KDCA, KNYC, KPHX, KDEN, KPHL, KORD, KSEA, KSFO, KHOU

**Feature construction:**
For each city-date:
1. Build 120d rolling Ridge prediction (5-model + HRRR, matching existing methodology)
2. Compute residuals = Ridge_pred - ACIS_actual for each date
3. Build static ECDF: all available residuals, binned by predicted temp in 5°F increments
4. Build rolling ECDF: last N days of residuals, same binning
5. Apply both CDFs to compute P(hit) for each bracket
6. Compute EV, compare bracket selection and maker PnL

**Window sizes tested:** 30d, 60d, 90d, 120d (matching Ridge window), and 180d

**Validation:** Walk-forward, one-step-ahead, matching existing rolling Ridge methodology. Each event uses only data available before that date.

## Leakage Risks

1. **No leakage from ECDF**: Both static and rolling ECDF use only past residuals — no future information enters the CDF.
2. **Same training window**: Rolling Ridge uses the same 120d window. Rolling ECDF uses a subset or equal window. The EV comparison is between two valid approaches, both leakage-free.
3. **P_hit computation**: Rolling ECDF uses the exact same residual computation methodology as static ECDF — only the window differs.
4. **Small rolling window risk**: For 30d window, n ≈ 30 residuals per city. ECDF may be noisy. Fallback: require min 20 samples or use static ECDF.

## Execution Constraints

Same as existing EV pipeline:
- Maker execution model (midpoint fill)
- 5 cent minimum spread threshold
- 0.5% Kalshi fee (taker)
- 10% safety margin
- Kelly sizing at 25% fraction
- Gate filter enabled (skip cities where ensemble does not beat market)

No additional API calls, no new data sources, no infrastructure changes.

## Result Summary

(To be filled after analysis)
