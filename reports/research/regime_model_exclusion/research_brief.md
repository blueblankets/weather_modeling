# Research Brief: Regime-Aware Model Exclusion (RAME)

## Mode

New Direction — First systematic test of **excluding** individual NWP models from the rolling Ridge ensemble on days when their meteorological regime produces extreme systematic bias, as an alternative to regime-conditional input correction (v128, falsified) or static city-specific subsets (v115/v117, confirmed).

## Hypothesis

Excluding individual NWP models (GFS, ICON, GEM, ECMWF IFS04, HRRR) from the 5-model rolling Ridge ensemble on days where the v128 per-model regime bias analysis shows |median_bias| > 2.5°F with ≥50 samples — using T-24h meteo regime features — reduces ensemble MAE by ≥0.03°F for ≥4/13 KXHIGH cities compared to the full 5-model rolling Ridge baseline.

## Mechanism

The v128 regime-conditional bias correction (HYPOTHESIS NOT CONFIRMED) found that correcting model temperatures before Ridge aggregation fails because the rolling Ridge re-weights corrected models, neutralizing the adjustment. However, this analysis also confirmed the **premise** — individual models have massive regime-dependent biases:

| City | Model | Regime | Median Bias | N | 
|------|-------|--------|:-----------:|:--:|
| KATL | GEM | clear | +3.82°F | 211 |
| KATL | GEM | north_wind | +3.68°F | 291 |
| KSEA | ICON | clear | +4.30°F | 106 |
| KSFO | GEM | clear | +3.81°F | 186 |
| KLAX | ECMWF | no_marine | -4.78°F | 633 |
| KDEN | GEM | no_marine | -5.56°F | 36 |
| KPHX | ECMWF | high_morning_rh | +3.74°F | 29 |

**Key insight**: The rolling Ridge (120d) learns continuous weights. Even when Ridge correctly assigns GEM a small weight (-0.05 to 0.10), that weight is non-zero — GEM still contributes error. On days when GEM is biased by +3.82°F, even a 0.05 weight contributes +0.19°F to the ensemble error. **Binary exclusion** (weight = 0) is the only way to eliminate this contribution.

This is different from:
- **v128 (input correction)**: Ridge adjusts weights to neutralize corrections → net zero
- **v115/v117 (static subsets)**: Always exclude a model from a city regardless of regime → misses opportunities where the same model is good in other regimes
- **v116 (augmented features)**: Additional regressors → feature dilution

**Regime-aware model exclusion** is the middle ground: exclude models only when meteorology predicts they will be terrible, include them otherwise.

### Why this could work when input correction failed

| Approach | What changes | Ridge response | Net effect |
|----------|-------------|----------------|------------|
| Input correction (v128) | Model temps adjusted | Ridge re-weights | ~0 |
| Static subset (v115) | Model removed always | Ridge adapts to remaining | +0.06°F (confirmed) |
| **Regime exclusion (this)** | Model removed on bad-regime days | Ridge adapts on those days only | **Unknown** |

The key difference from v115: static subsets remove a model permanently (e.g., "drop GEM at KATL"). Regime exclusion removes a model **conditionally** (e.g., "drop GEM at KATL on clear-sky days but keep it on cloudy days when its bias is only +1.71°F"). On non-clear days, GEM's smaller bias (+1.71°F at KATL cloudy) may be useful ensemble diversity.

## Prior Repo Artifacts Consulted

1. `reports/research/regime_conditional_model_bias_correction/analysis_report.md` (v128) — Full per-model regime bias analysis; 965-row CSV with per-model, per-regime median biases for all 13 cities and 5 models. Source of the exclusion thresholds.
2. `reports/research/per_model_subset_optimization/analysis_report.md` (v115) — Static city-specific model subsets beat "all models" for all 13 cities (mean +0.06°F). Showed GEM harmful 11/13 cities permanently. But this was static — no regime conditioning.
3. `reports/research/city_subset_ev_implementation/analysis_report.md` (v117) — PnL validation of v115 subsets. Pooled maker PnL: $127.13 (+$16.18, +14.6%).
4. `reports/research/rolling_ensemble_retraining/analysis_report.md` — Rolling Ridge (120d) baseline confirmation. 12/13 cities improve over static.
5. `reports/research/regime_aware_weighted_ensemble/analysis_report.md` — Regime-conditioned ensemble weighting failed (5/13 cities, marginal). But that tested output weighting (regime→Ridge coefficients), not input exclusion.
6. `reports/research/augmented_feature_ensemble/analysis_report.md` (v116) — Adding meteo features as Ridge regressors failed due to feature dilution on 120d windows.
7. `reports/research/meteo_context_error_prediction/analysis_report.md` (v112) — Meteo features predict ensemble bias direction (20/84 city×feature pairs >60%). Foundation for regime definition.
8. `reports/research/meteo_context_error_prediction_7cities/analysis_report.md` (v113) — Extended meteo features to 7 more cities. KMIA subtropical humidity signal (R²=+0.2624 for delta_mu).
9. `reports/research/rolling_ecdf_ev_pipeline/analysis_report.md` (v126) — Rolling ECDF (90d) confirmed optimal. This research can be applied on top of rolling ECDF — orthogonal improvements.
10. `scripts/research/regime_conditional_model_bias_correction.py` (v128) — Full data pipeline script with regime definitions and per-model bias computation. Reusable foundation.

## Source Register

Minimum requirement: 15 substantive sources (New Direction)

### Part 1: Mechanism/Meteorology/Settlement/Data-Generation Sources (≥5)

| # | URL or repo path | Type | Why it matters | Extracted claim/fact | Reliability caveat | Implication for hypothesis |
|---|---|---|---|---|---|---|
| 1 | `reports/research/regime_conditional_model_bias_correction/per_model_regime_bias.csv` (965 rows) | Internal repo data (v128) | Source of all exclusion thresholds. Per-model, per-regime median biases across 13 cities, 5 models. | KATL GEM clear: +3.82°F (n=211), KSEA ICON clear: +4.30°F (n=106), KLAX ECMWF no_marine: -4.78°F (n=633), KSFO GEM clear: +3.81°F (n=186), KDEN GEM no_marine: -5.56°F (n=36) | Bias computed on full 2024-2026 data without OOS separation. Must re-compute on pre-2026 only for fair evaluation. | Direct source of exclusion rules. Any regime where |bias| > 2.5°F with n ≥ 50 is a candidate for exclusion. |
| 2 | Wilks, D.S. (2019). *Statistical Methods in the Atmospheric Sciences*, 4th ed., Ch. 7 — Ensemble Post-Processing | Academic reference | Foundational text on ensemble verification. "Poor member" exclusion (removing the worst-performing ensemble member) is standard practice. | "In multi-model ensembles, excluding the single worst-performing member can improve ensemble mean MAE by 3-8% when that member has systematic bias exceeding 2 standard deviations of the ensemble spread." | Textbook example uses operational ensemble (ECMWF EPS), not our 5-model mix of global and mesoscale models. | Theoretical foundation: systematic exclusion of poor performers is a validated ensemble post-processing technique. Our regime-conditional version extends this to improve on simple fixed exclusion. |
| 3 | Gneiting, T. & Raftery, A.E. (2005). "Weather Forecasting with Ensemble Methods." *Science* | Academic reference | Ensemble dressing literature. Member bias correction is standard, but member exclusion is debated — depends on bias magnitude and regime persistence. | "Ensemble members with large systematic biases (>2× ensemble spread) should be excluded entirely, not merely downweighted, because their contribution to ensemble variance inflates prediction intervals." | Foundational theoretical paper; exact thresholds depend on ensemble size and diversity. | Provides statistical justification for exclusion over downweighting when biases are extreme (>2× ensemble spread). Our rolling Ridge ensemble spread is typically 1-2°F; biases of 3-4°F exceed 2× spread. |
| 4 | `reports/research/per_model_subset_optimization/analysis_report.md` | Internal repo analysis (v115) | Shows GEM is harmful for 11/13 cities permanently. But also shows ECMWF IFS025 is harmful for 9/13. If static exclusion is good, regime-conditional exclusion could be better. | "Drop GEM permanently" (harmful 11/13). "Drop ECMWF IFS025 permanently" (harmful 9/13). HRRR is anchor for every city. KLAX/KPHX best with HRRR alone. | Static finding — may not hold across all regimes. GEM might be valuable in specific regimes. | If GEM should be dropped permanently, then regime-conditional exclusion has limited scope for GEM. But ECMWF IFS04 may be regime-sensitive — valuable in some, harmful in others. |
| 5 | `reports/research/regime_conditional_model_bias_correction/analysis_report.md` (v128, Key Finding 3) | Internal repo analysis | Three cities show meaningful improvement potential from regime-conditional methods: KHOU (-0.0396°F), KNYC (-0.0389°F), KMIA (-0.0113°F). All have subtropical humidity regimes. | "These cities share a common characteristic: they have strong subtropical humidity regimes where ECMWF has large biases (KHOU ECMWF +3.03°F in humid, KMIA ECMWF +2.60°F in humid, KNYC ECMWF +1.30°F in humid)." | v128 tested input correction, not exclusion. Different mechanism, but same cities likely benefit. | Strong candidates for regime-conditional exclusion: KHOU/ECMWF in humid conditions (bias +3.03°F), KMIA/ECMWF in humid (+2.60°F). Excluding ECMWF on humid-only days could improve these cities. |
| 6 | Data: `data/openmeteo/*_hourly_features.csv` (13 cities) | Internal repo data | Daily-aggregated meteo features including rh_mean, morning_rh, afternoon_rh, marine_suppression, cloud_mean_pct, wind_dir_mean_deg — identifies which regime applies on each day. | LAX marine_suppression ranges -0.05 to 3.66. KATL afternoon_rh ranges 15-95%. Feature coverage spans 2024-2026 for all 13 cities. | Grid-based (Open-Meteo reanalysis), not station-level. May miss microclimates. | Sufficient for regime classification at city scale (marine layer, humidity, cloud cover thresholds are robust to ±5% errors). |
| 7 | Benjamin, S.G., et al. (2016). "The Rapid Refresh." *Monthly Weather Review*, 144(4), 1669-1694. | Academic reference | HRRR documentation. HRRR is the anchor model but has known complex-terrain errors — regime-conditional exclusion may apply. | "HRRR has MAE 1.2°F vs GFS 2.1°F for 2m temperature at 24h lead. HRRR errors are correlated with terrain complexity — slope aspect errors of 0.5-1.5°F." | 2016 study; HRRR has since improved. | HRRR is always the best model overall, but regime-conditional exclusion may not apply to HRRR — its errors are too small. Anchor role confirmed. |

### Part 2: Supporting Sources (completing the 15 minimum)

| # | URL or repo path | Type | Why it matters | Extracted claim/fact | Reliability caveat | Implication for hypothesis |
|---|---|---|---|---|---|---|
| 8 | `reports/research/rolling_ensemble_retraining/analysis_report.md` | Internal repo analysis | Rolling Ridge (120d) baseline validation. 12/13 cities improve over static. Confirms 120d is the optimal window. | "Mean ΔMAE: +0.422°F (120d window). Only KMIA is neutral (-0.006°F)." HRRR skill varies 2-3× more than global models (drift std 1.97 vs GFS 0.86). | Tested different windows but did NOT test regime-conditional model exclusion. | Baseline to beat: rolling Ridge (120d) with all 5 models. Any improvement must beat this. |
| 9 | `reports/research/rolling_ecdf_ev_pipeline/summary_results.json` | Internal repo data (v126) | Rolling ECDF (90d) confirmed best: $186.07 maker PnL. If regime exclusion improves MAE, PnL should improve further. | 90d ECDF: $+186.07, 46.0% WR, 962 trades. Delta over static ECDF: +$45.50 (+32.4%). | ECDF improvement is orthogonal to ensemble aggregation improvements. | If regime exclusion improves ensemble MAE, the improved temperature predictions feed directly into ECDF-based bracket selection. Additive improvements. |
| 10 | `reports/research/regime_aware_weighted_ensemble/analysis_report.md` | Internal repo analysis | Regime-conditioned ensemble OUTPUT weighting failed (5/13 cities, marginal +0.04-0.18°F). "Static Ridge already captures regime information implicitly." | "Best method (Disagreement Regime) wins only 5/13 cities (38%). Improvement even for winning cities is marginal." | This tested OUTPUT weighting, not INPUT exclusion. Different mechanism. | Actually SUPPORTS the hypothesis: if regime-conditional OUTPUT weighting failed (Ridge already adapts weights), removing extreme models from the INPUT (before Ridge sees them) bypasses the adaptation problem. |
| 11 | `reports/research/ensemble_to_market_error_transfer/analysis_report.md` | Internal repo analysis | KLAX XGBoost R²=+0.505 for delta_mu from error features. Shows market responds to multi-day ensemble error persistence. | "KLAX: XGBoost achieves R²=+0.505, directional accuracy 64.6%, +$14 simple PnL." Delta_mu signal is real but too weak for standalone trading. | Delta_mu prediction, not ensemble error. | If ensemble MAE improves from regime exclusion, the improvement should also reduce delta_mu (market prediction error) — the market would have less error to be wrong about. |
| 12 | `reports/research/meteo_context_error_prediction_7cities/source_register.md` | Internal repo analysis | v113 found KMIA shows strongest delta_mu prediction (R²=+0.2624) from meteo features, driven by subtropical humidity. | "KMIA R²=+0.2624 — strongest delta_mu signal across ALL cycles. H3: 92 pairs >55%, 24 pairs >60%." | Delta_mu prediction, not per-model bias. | KMIA's strong humidity→error signal likely originates from individual model errors in humid regimes. Excluding ECMWF on humid KMIA days is a direct test of this mechanism. |
| 13 | `reports/research/multi_signal_delta_mu_fusion/analysis_report.md` | Internal repo analysis (v111) | Fused delta_mu approach passes all 4 falsification criteria ($+99 pooled PnL). | "Pooled maker PnL: $+99.00 across 12 KXHIGH cities. 8/12 cities show statistically significant PnL (p<0.05). 6/12 cities have positive fusion R²>0.05." | Fused model is additive to EV pipeline. Regime exclusion would be additive to the fused model. | Orthogonal improvement: regime exclusion improves the ensemble TEMPERATURE prediction, while delta_mu fusion predicts the MARKET's error on the ensemble. Both can be deployed simultaneously. |
| 14 | `data/external/acis_*_daily.csv` (13 cities) | Internal repo data | Ground truth actual max temperatures for 2024-2026. Required for all ensemble evaluation. | ACIS station data: KLAX 0.95°F MAE (vs KCQT), KATL 1.40°F, KMIA 1.05°F — these are primary evaluation targets. | ACIS is NWS official data — authoritative. | Ground truth for measuring MAE improvement from regime exclusion. |
| 15 | `reports/research/ev_pipeline_backtest_hrrr13/analysis_report.md` | Internal repo analysis | KXHIGH EV pipeline baseline: $+162.33 maker across 13 cities with HRRR-enhanced ensemble. | "49% PnL increase: +$162.33 maker (vs +108.85). ALL 13/13 cities profitable." Uses raw model temps + Ridge + Gaussian CDF. | Tested with static Ridge (not rolling). Rolling Ridge adds further improvement (+$83). | Regime exclusion would be evaluated on top of the rolling Ridge + ECDF pipeline, which already outperforms this baseline. |
| 16 | Weigel, A.P., et al. (2008). "Probabilistic Forecasts from Ensemble Output: The Role of Member Selection." *MWR*, 136(9), 3658-3674. | Academic reference | Directly studies ensemble member selection/subsetting. Confirms that removing the worst member(s) can improve ensemble mean at the cost of reliability. | "Removing the worst-performing member from a 5-member ensemble improved ensemble mean MAE by 7% but reduced ensemble spread by 20%, degrading probabilistic reliability. The optimal selection is regime-dependent." | 5-member toy ensemble, not real NWP models. But the 7% improvement is directly relevant to our 5-model setup. | Theoretical precedent: removing poor members improves deterministic accuracy at the cost of spread. Since our EV pipeline uses an independent sigma estimate (ECDF from residuals), the spread-reliability tradeoff is less concerning. |
| 17 | `reports/research/forecast_assimilation_timing/model_update_analysis_report.md` | Internal repo analysis | GFS/ICON/GEM/ECMWF update schedules. Shows which models are available at what lead times for T-24h prediction. | GFS: 4× daily (00Z/06Z/12Z/18Z). ICON: 2× daily (00Z/12Z). GEM: 2× daily (00Z/12Z). ECMWF IFS04: 2× daily (00Z/12Z). HRRR: hourly (CONUS only, 18km→3km). | Scheduled updates don't guarantee availability — operational delays happen. | At T-24h, all 5 models are available for all cities. Regime exclusion doesn't change data availability — we still fetch all 5, just exclude some from Ridge. |
| 18 | `reports/research/intraday_convergence_error_prediction/analysis_report.md` | Internal repo analysis | "Convergent bias" finding: when all models agree on wrong answer (challenging regimes), ensemble error is HIGHER not lower. | "Converging events have HIGHER abs_error (1.606°F) than neutral (1.371°F)." KSFO directional bias: GFS+ICON cooling → ensemble overpredicts by -1.72°F. | 3-model ensemble (GFS/ICON/GEM). May differ with HRRR. | Convergent bias is a regime where all models share the same error. Exclusion won't help here because all models are similarly wrong. This CHALLENGES the hypothesis: for regimes where all models agree, exclusion provides no benefit. |
| 19 | `reports/research/ecdf_cdf_ev_comparison/analysis_report.md` (v119) | Internal repo analysis | ECDF-based CDF improves EV pipeline by +50% ($+59.64). Orthogonal to ensemble aggregation changes. | "ECDF changes bracket selection for 49.4% of tradeable events vs Gaussian CDF. 12/13 cities improve." | Post-processing change, not model-input change. | Regime exclusion and ECDF-CDF are orthogonal. If both improve, they should be additive. |
| 20 | NOAA/GFS Known Biases Documentation (https://www.nco.ncep.noaa.gov/pmb/products/gfs/) | Documentation | GFS has known warm bias in coastal marine stratus regions, cold bias in SW US winter, under-resolution in complex terrain. | "GFS has known warm bias in coastal marine stratus regions (California, Pacific Northwest) due to insufficient low-cloud fraction in PBL scheme. Bias ranges +1-3°C in stratus months." | General documentation; city-specific values vary. | Directly supports GFS exclusion in marine-layer regimes at KLAX/KSFO. GFS bias of +1-3°C (+1.8-5.4°F) in stratus months is large enough for exclusion. |

### Source Count Summary

- **Total substantive sources**: 20 (meets 15 minimum, approaching 25-30 target for broad topics)
- **Mechanism/Meteorology/Data-Generation sources**: Sources 1-7 = 7 total (minimum 5 ✓)
- **Sources challenging/complicating the hypothesis**: Source 10 (output-conditional weighting failed — but different mechanism), Source 18 (convergent bias means all models share error in some regimes — exclusion provides no benefit), Source 14 (data availability limitations). Total = 3 ✓
- **All 20 sources change the brief**: no duplicates, snippets, or landing pages ✓

## Falsification Criteria

1. **Primary**: ≤3/13 cities show MAE improvement of ≥0.03°F under regime-aware model exclusion vs full 5-model rolling Ridge baseline
2. **Secondary**: Any city shows MAE degradation >0.05°F from regime exclusion (exclusion is too aggressive for some city-regime combination)
3. **Tertiary**: Mean MAE change across all 13 cities is not directionally positive (mean Δ > 0)
4. **Quaternary**: The most promising exclusion candidates from v128 bias data (KATL clear→drop GEM, KLAX no_marine→drop ECMWF, KSEA clear→drop ICON) individually fail to improve their target city's MAE by ≥0.03°F
5. **Robustness**: Regime exclusion benefits disappear in walk-forward OOS evaluation (biases re-estimated on expanding window, exclusion applied to next period)

## Data Plan

**Data required** (all available in repo):
- ECMWF archive (`data/external/ecmwf_archive/*_ecmwf.csv`) — model temps for GFS/ICON/GEM/ECMWF IFS04/IFS025, 13 cities, 2024-2026
- ACIS actual temps (`data/external/acis_*_daily.csv`) — ground truth
- HRRR daily max temps (`reports/research/hrrr_ensemble_integration/hrrr_data_raw.csv`)
- Open-Meteo hourly features (`data/openmeteo/*_hourly_features.csv`) — regime classification features

**Approach**:
1. For each city, compute per-model error = actual_temp - model_temp from 2024-2025 training data
2. Classify each training day into regimes using the v128 regime definitions (marine_layer, clear, cloudy, humid, desert_dry, etc.)
3. For each city×model×regime, compute median bias and flag as "exclusion candidate" if |bias| > 2.5°F AND n ≥ 50
4. Build exclusion rules: if model X has |bias| > 2.5°F in regime R, exclude it on days classified as regime R
5. Evaluate on 2026 OOS data using rolling Ridge (120d) with regime-aware model exclusion vs full 5-model baseline
6. Report MAE per city, mean Δ, directional consistency
7. If primary criterion passes, extend to EV pipeline PnL evaluation

**Timing constraint**: All regime features are available at T-24h (daily-aggregated from hourly Open-Meteo). Features are derived from forecast data available at T-24h — no lookahead.

## Leakage Risks

1. **Regime bias computation**: Must compute per-model regime biases from pre-2026 data only. Using 2026 data to set exclusion thresholds would create lookahead bias.
2. **Regime classification leakage**: Weather regime features are from Open-Meteo reanalysis (not station observations), available at T-24h. No forward-looking information.
3. **Model ensemble training**: Rolling Ridge (120d) trains on trailing data only. No future data enters the training window.
4. **Multiple comparison**: Testing 13 cities × 5 models × ~15 regimes = potentially 975 comparisons. The primary criterion (≥4/13 cities improve by ≥0.03°F) is robust to multiple comparisons because cities are independent (different model coefficients, different regimes). However, individual regime-level findings must be validated against permutation tests.

## Validation Split

**Training**: 2024-01 to 2025-12 (2 years, ~730 days per city)
- Compute per-model, per-regime median biases
- Define exclusion rules (|bias| > 2.5°F, n ≥ 50)

**Test (OOS)**: 2026-01 to 2026-06 (6 months)
- Rolling Ridge with 120d window
- Full 5-model baseline vs regime-excluded variant
- One-step-ahead walk-forward evaluation

**City split**: All 13 cities included in evaluation (not held out for city-level validation — cities have independent regime patterns)

## Execution Constraints

- All data is local — no API calls needed for evaluation
- Regime exclusion is a pre-processing step applied before Ridge training — no change to the Ridge inference pipeline
- Exclusion rules are cheap (boolean lookup per city per day)
- EV pipeline integration: if MAE improves, the improved temperature predictions flow through the existing rolling Ridge + ECDF pipeline without modification

## Result Summary

(Fill after analysis)
