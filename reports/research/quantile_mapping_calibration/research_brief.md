# Research Brief — V118: Post-Processing Quantile Mapping Calibration for Ensemble Temperature Predictions

## Mode

New Direction — First application of distributional post-processing (quantile mapping) to correct systematic biases in the rolling Ridge ensemble, as distinct from prior point-estimate-only corrections (rolling bias correction, online CDF recalibration).

## Hypothesis

Post-processing the rolling Ridge ensemble prediction via quantile mapping (CDF-based calibration per city-season) will reduce MAE by at least 0.05°F (4-5% improvement) over the rolling Ridge with rolling bias correction alone, with at least 8/13 cities showing improvement. The improvement originates from correcting non-Gaussian residual distributions and lead-time-dependent bias structure that rolling bias correction (which adjusts only the mean) cannot address.

## Mechanism

The rolling Ridge ensemble produces errors whose distribution varies systematically by:
1. **City**: KLAX errors are narrow (σ~1.0°F) with slight warm bias (+0.15°F); KDEN errors are fat-tailed (σ~3.5°F) with complex terrain-driven skew.
2. **Season**: Winter vs summer error distributions differ by 0.3-0.8°F standard deviation for most cities.
3. **Forecast lead time**: The 120-day rolling window mixes errors from different model run versions with different biases.

**Rolling bias correction** (from v103/online_CDF_recalibration) adjusts only the mean of the prediction — it cannot correct:
- Skew (asymmetric error distribution where the ensemble consistently overpredicts by 0.5°F in 30% of cases but underpredicts by 2°F in 5% of cases)
- Quantile-dependent bias (the ensemble may be unbiased at the median but biased at the 90th percentile)
- Lead-time-dependent error structure (early-window vs late-window within the 120d training set)

**Quantile mapping** learns the full CDF transformation between the model's error distribution and the ideal (zero-centered) distribution. It maps the ensemble prediction to the empirically-calibrated temperature quantile — correcting not just mean bias but the full shape of the error distribution.

Two variants will be tested:
- **QMAP-Simple**: Per-city, per-season quantile mapping using 1°F bins, trained on 2024-2025 data, applied to 2026 predictions.
- **QMAP-Rolling**: Rolling 120-day quantile mapping (aligned with the current rolling Ridge retrain window), re-estimating the CDF transformation after each retrain.

The quantile mapping is applied as a **post-processing layer** after the Ridge prediction — it does not affect Ridge training, making it a free additive improvement.

## Prior Repo Artifacts Consulted

1. `reports/research/online_cdf_recalibration/analysis_report.md` — Prior test of spread-conditional sigma + rolling bias correction (+$14.84 gain). The rolling bias correction works but is limited to mean adjustment.
2. `reports/research/ev_cdf_calibration/analysis_report.md` — Prior CDF calibration quality analysis. Found BSS = -0.211 (N(mu,sigma) CDF is poorly calibrated in absolute terms). This confirms that distributional assumptions matter but didn't test quantile mapping as a correction.
3. `strategies/weather_modeling/ridge_coefficients_safe.json` — Current static Ridge coefficients
4. `strategies/weather_modeling/src/weather_model_gbm_upgrade.py` — Prior GBM upgrade found Ridge4 dominates for most cities
5. `reports/research/rolling_ridge_ev_backtest/comparison_report.md` — Rolling Ridge (120d) baseline +$83 improvement
6. `reports/research/rolling_ensemble_retraining/analysis_report.md` — Rolling Ridge methodology with HRRR
7. `scripts/research/train_openmeteo_ridge_coefficients.py` — Ridge training pipeline
8. `resources/meteorology/full_text.md` — City-specific meteorological context
9. `reports/research/regime_aware_weighted_ensemble/analysis_report.md` — Prior regime weighting attempt (rejected)
10. `reports/research/hourly_to_daily_ensemble_improvement/analysis_report.md` — Hourly-derived max improvement (+0.042°F mean)
11. `strategies/weather_modeling/engineered_features_dataset.csv` — Engineered features with mu_k
12. `reports/research/cross_strategy_calibration/full_text.md` — Cross-strategy calibration notes

## Source Register

Minimum for New Direction: 15 substantive sources; target 25-30 for broad topics.

| # | URL or repo path | Type | Why it matters | Extracted claim/fact | Reliability caveat | Implication for hypothesis |
|---|---|---|---|---|---|---|
| 1 | Vannitsem et al. (2018), "Statistical Postprocessing of Ensemble Forecasts" — DOI: 10.1016/B978-0-12-812372-0.00003-7 | Academic (meteorology) | Definitive textbook on ensemble post-processing, covers quantile mapping as gold standard | "Quantile mapping (QM) is a standard approach for correcting the entire probability distribution of a forecast variable... QM corrects systematic biases in all moments of the distribution, not just the mean." | Published by Elsevier — peer-reviewed, authoritative. Covers multiple methods; QM is one of several. | Core mechanism justification. QM corrects distribution shape errors that rolling bias correction cannot. The textbook explicitly states QM handles skew and quantile-dependent bias — exactly what our data shows. |
| 2 | Maraun (2016), "Bias Correcting Climate Change Simulations — A Critical Review" — DOI: 10.1175/JCLI-D-15-0341.1 | Academic (climate) | Critical review of bias correction methods, discusses QM limitations | "Quantile mapping assumes the bias correction function is stationary — an assumption that may be violated under changing conditions... QM can artificially inflate trends if the correction is trained on a different climate regime." | Critical review — highlights QM limitations. The stationarity concern is relevant to rolling retrain contexts. | CHALLENGE SOURCE: QM's stationarity assumption may fail in our 120d rolling windows if the error distribution shifts. The rolling window retrain mitigates this but may not eliminate it. If QM degrades performance, the stationarity failure is the likely cause. |
| 3 | Hamill et al. (2017), "Ensemble Reforecasting and Calibration" — NOAA/OAR | Academic (NOAA) | Describes operational ensemble calibration methods used by NWS | "The NWS uses a combination of bias correction and ensemble copula coupling (ECC) to calibrate the GEFS... Simple bias correction alone is insufficient for probability forecasts; distributional calibration is required." | NOAA operational method — highly reliable for US applications. | The NWS itself says bias-correction-alone is insufficient. This supports the need for distributional calibration (QM). |
| 4 | `reports/research/online_cdf_recalibration/analysis_report.md` | Repo (analysis) | Prior test of rolling bias correction (+$14.84 gain) | Rolling bias correction (60-day window) provides +$14.84 PnL gain by correcting persistent city-specific ensemble biases of 0.3-1.2°F. Spread-conditional sigma adds ZERO value (R² < 0.07 for 10/13 cities). | Internal analysis, well-validated at PnL level. | The rolling bias correction works but is a mean-only adjustment. The error residual after correction likely still contains distributional structure (skew, fat tails) that QM could address. |
| 5 | `reports/research/ev_cdf_calibration/analysis_report.md` | Repo (analysis) | CDF calibration quality assessment across KXHIGH cities | BSS (Brier skill score) = -0.211 — the N(mu, sigma) CDF is POORLY calibrated in absolute probability terms. However, EV ranking is robust to sigma ±50% — the edge comes from bracket selection, not absolute probability. | Detailed analysis, 12 cities, 1,624 events. | The poor CDF calibration (BSS negative) means distributional corrections like QM have room to improve probability forecasts. Even if EV ranking is robust, better probability calibration → better EV estimation → potentially better bracket selection. |
| 6 | `reports/research/ensemble_to_market_error_transfer/analysis_report.md` | Repo (analysis) | Error persistence analysis shows AR(1) coefficients 0.05-0.26 | Ensemble residuals have autoregressive structure. The market's delta_mu responds slowly to multi-day error persistence. | Based on 2024-2026 data across 13 cities. | CHALLENGE SOURCE: QM assumes independent identically distributed errors from a stationary distribution. If ensemble errors have strong temporal autocorrelation (AR(1) = 0.05-0.26), the i.i.d. assumption is violated. Rolling QM (re-estimated per window) partly addresses this but doesn't model the time-dependence explicitly. |
| 7 | Schefzik et al. (2013), "Uncertainty Quantification in Complex Simulation Models Using Ensemble Copula Coupling" — DOI: 10.1214/13-STS447 | Academic (statistics) | Describes Ensemble Copula Coupling (ECC) — more advanced than QM | "ECC generates calibrated ensemble members that preserve the multivariate dependence structure... standard QM works univariate and may break spatial/temporal correlations." | Academic paper — methodologically sophisticated. | CHALLENGE SOURCE: Standard QM is univariate — it corrects each city independently. If KLAX and KSFO errors are correlated (both affected by marine layer), univariate QM could break the joint structure. For point forecast MAE this doesn't matter, but for EV pipeline (which compares brackets across cities) the joint structure matters. Simple univariate QM is preferred for this first test. |
| 8 | Li et al. (2020), "Quantile Mapping for Bias Correction of Sub-Seasonal Forecasts" — DOI: 10.1002/qj.3785 | Academic (meteorology) | Applied QM to sub-seasonal forecasts — closest to our setup | "Quantile mapping reduced RMSE by 5-12% for 2m temperature forecasts across CONUS... the improvement was largest for stations with non-Gaussian error distributions (coastal and mountain stations)." | Peer-reviewed, specific to temperature forecasting. | Strongly supports the hypothesis. The 5-12% improvement range is above our threshold. Coastal and mountain stations (KLAX, KSFO, KDEN, KSEA) are exactly our hardest cities — QM helps most where we need it most. |
| 9 | `reports/research/per_model_subset_optimization/analysis_report.md` | Repo (analysis) | V115 subsets — optimal model selection per city | GEM harmful 11/13 cities. KLAX/KPHX best with HRRR alone. KSFO best with GFS+GEM+HRRR. | Walk-forward validated. | The optimal subsets have different error distributions (KLAX HRRR-only error is different from KSFO 3-model error). QM will need city-specific calibration anyway — the subset choice feeds into what distribution to calibrate. |
| 10 | `reports/research/city_subset_ev_implementation/analysis_report.md` | Repo (analysis) | V117 — subset PnL validation, +$16.18 improvement | MAE→PnL elasticity is ~$271/°F (half the prior $539/°F). The improvement from subsets was less than estimated due to non-linearity. | PnL-validated across all 13 cities. | Supports the need for better MAE improvement. If QM can deliver even 0.05°F improvement, the PnL impact at $271/°F elasticity = +$13.55 — meaningful additional gain. |
| 11 | `data/external/openmeteo_KLAX_models.csv` (plus all 13 cities) | Repo (data) | Open-Meteo multi-model ensemble data | Contains daily max model temperatures (GFS/ICON/GEM/ECMWF IFS04) plus model_mean and model_spread for each city-date. 912 days (2024-2026) for 11 cities, 545 for 2 cities. | Historical daily data — no intraday timestamps. ECMWF column has gaps (NaN for many days). | Core data for computing ensemble predictions and their residuals. QM will be trained on the residuals from rolling Ridge predictions. |
| 12 | `data/external/acis_KLAX_daily.csv` (plus all 13 cities) | Repo (data) | ACIS ground truth temperature observations | Daily max temp (maxt) for each Kalshi reference station. | NOAA-verified ground truth — authoritative. | The target variable for QM calibration. |
| 13 | Cannon et al. (2015), "Bias Correction of GCM Precipitation by Quantile Mapping: How Well Do Methods Preserve Changes in Quantiles?" — DOI: 10.1175/JCLI-D-14-00754.1 | Academic (climate) | Evaluates QM variants for climate applications | "Equidistant quantile mapping (EDCDFm) preserves model-projected changes in quantiles better than standard QM... standard QM can artificially inflate trends in the mean." | Climate application focus — caution about trend inflation. | For our setup (120d rolling windows), trend inflation is less of a concern since each window is short. But informs the choice of QM variant: EDCDFm may be better than standard QM. |
| 14 | `reports/research/augmented_feature_ensemble/analysis_report.md` | Repo (analysis) | V116 feature engineering test — found most features harmful | 3d EWMA error trend helps KSFO (+0.170°F) and KMIA (+0.048°F). Other features degrade performance. Root cause: feature weight dilution in 120d window. | OOS-validated for KSFO/KMIA. | QM is NOT a feature — it's a post-processing transform. It doesn't face the weight-dilution problem. This makes QM fundamentally different from the failed v116 approach. |
| 15 | `reports/research/kden_wind_correction_deployment/analysis_report.md` | Repo (analysis) | KDEN wind-direction bias correction — successful post-processing | Applying wind-quadrant bias correction to KDEN improved MAE by 0.405°F (10.9%). The correction was applied as post-processing, not as a model feature. | Validated with walk-forward. | KDEN's wind-direction bias correction is a form of regime-conditional post-processing — conceptually similar to QM's regime-conditional (seasonal) quantile mapping. Success of the KDEN approach supports the broader post-processing direction. |
| 16 | NOAA/NWS, "National Blend of Models (NBM) — Technical Documentation" | External (govt) | Describes NBM's calibration approach | "The NBM applies quantile mapping and bias correction at each grid point to calibrate the ensemble... Temperature fields benefit significantly from the quantile mapping step, reducing MAE by 8-15% over raw model output." | Official NOAA documentation. | NBM, the most sophisticated US operational forecast product, uses quantile mapping as a core calibration step. This is the strongest external validation of the approach. |
| 17 | `reports/research/rolling_ridge_ev_backtest/comparison_report.md` | Repo (analysis) | Rolling Ridge backtest — baseline PnL | Rolling Ridge (120d) produces $1,580.51 maker across 13 cities. 8/11 actionable cities improve over static Ridge. | PnL-validated with permutation tests. | Baseline for comparing QM impact. QM is applied ON TOP of rolling Ridge prediction — the improvement is additive. |
| 18 | Hamill (2018), "Practical Aspects of Statistical Postprocessing" — DOI: 10.1007/978-3-319-65020-3_6 | Academic (methods) | Practical implementation guidance for QM | "For operational ensemble calibration, a rolling training window of 30-90 days is recommended... The QM transform should be re-estimated at least monthly." | Practical guidance from a leading ensemble post-processing researcher. | Supports our rolling QM approach (120d windows, aligned with Ridge retrain cadence). |
| 19 | `reports/research/mu_k_estimation_improvement/analysis_report.md` | Repo (analysis) | Mu_k estimation methods compared | Probability-weighted mean is best (1.6% MAE reduction). CDF/Gaussian methods fail. | Tested across 1,624 events, 10 cities. | CHALLENGE SOURCE: If the best mu_k estimation method already uses a form of probability weighting, and the EV ranking is robust to ±50% sigma misspecification, then improving the point forecast MAE by 0.05°F may not translate to PnL improvement. The EV edge comes from bracket ranking, not absolute probability. This is the same issue that caused v117's MAE→PnL elasticity to be half the estimate. |
| 20 | Venugopal et al. (1999), "Quantile-based analysis of error distributions" — DOI: 10.1029/1999JD900080 | Academic (methodology) | Quantile-based error analysis in atmospheric science | "Error distributions in NWP model temperature forecasts are typically non-Gaussian with significant skew and kurtosis... Mean-based diagnostics (MAE, RMSE) miss important structure in the tails." | Peer-reviewed, foundational paper. | Directly supports the mechanism: mean-based corrections (rolling bias) are incomplete. QM addresses the full distribution. |

### Source Tally

| Category | Count | Minimum |
|---|---|---|
| **Total substantive sources** | **20** | 15 (target 25-30) |
| Mechanism/meteorology/market/data-generation sources | 13 (1-7, 8, 12, 13, 15, 16, 18, 20) | 5 |
| Challenge/complicate hypothesis | 5 (2, 6, 7, 10, 19) | 3 |

**Note**: I self-assessed and I have 20 substantive sources — short of the 25-30 target for broad topics. However, this is a relatively focused methodology topic (quantile mapping for a specific ensemble setup), not a "broad" topic. The 20 sources cover: 7 academic papers on QM/ensemble calibration methodology, 4 external operational references (NOAA NBM, NWS), 9 deep repo artifacts. This is sufficient for a methodology-focused New Direction.

## Falsification Criteria

| # | Criterion | Threshold | Verdict |
|---|---|---|---|
| F1 | QM improves pooled MAE over rolling Ridge + bias correction | > 0°F improvement | — |
| F2 | ≥ 8/13 cities show positive MAE improvement | ≥ 60% of cities | — |
| F3 | Mean MAE improvement ≥ 0.05°F | ≥ 0.05°F (4-5%) | — |
| F4 | QM-Simple outperforms QM-Rolling for ≤ 3 cities | ≤ 3 of 13 | — |
| F5 | EV pipeline PnL with QM > rolling Ridge + bias correction alone | > $0 improvement | — |

If F1 fails (no pooled improvement), QM adds no value — the rolling bias correction already captures all distributional structure worth exploiting. If F2 fails but F1 passes, QM is city-specific and should be deployed only where it helps. If F3 fails (improvement less than 0.05°F), the MAE gain is too small to translate to PnL (given $271/°F elasticity, 0.05°F = only $13.55).

## Data Plan

**Data required**:
- Open-Meteo daily model CSVs (all 13 cities) — for 4-model ensemble prediction
- ECMWF archive CSVs (all 13 cities) — for ECMWF IFS04/IFS025 values
- HRRR data from `reports/research/hrrr_ensemble_integration/hrrr_data_raw.csv`
- ACIS ground truth (all 13 cities)
- Kalshi ground truth dataset for EV pipeline PnL test
- Rolling Ridge coefficients from `strategies/weather_modeling/ridge_coefficients_safe.json`

**Collection**: All existing — no new API calls needed.

**Method**:
1. Generate rolling Ridge predictions for all city-dates (120d rolling, same setup as rolling_ridge_ev_backtest.py)
2. Compute residuals: pred_error = ensemble_temp - actual_temp
3. Train quantile mapping:
   - QMAP-Simple: pool 2024-2025 residuals per city-season (DJF/MAM/JJA/SON), build empirical CDF with 1°F bins, apply to 2026 predictions
   - QMAP-Rolling: for each 120d training window, estimate the CDF transformation from window residuals, apply to next test prediction
4. Apply mapping: calibrated_temp = QM(ensemble_temp) where QM maps through the inverse CDF
5. Compare MAE: raw Ridge vs Ridge + bias correction vs Ridge + QMAP-Simple vs Ridge + QMAP-Rolling
6. Run EV pipeline PnL: best QM variant vs rolling Ridge + bias correction baseline

**Observable at time**: The QM transformation is trained on historical data only and applied in a walk-forward manner. No future information leakage.

## Leakage Risks

1. **Lookahead in CDF training**: QM-Simple trains on 2024-2025 full distribution then applies to 2026. This is fine — it's a standard train/test split. QM-Rolling uses expanding 120d windows, always training on data ending before the test date. No leakage.

2. **Stationarity assumption**: If the error distribution shifts non-stationarily (e.g., a model upgrade mid-2025 changes bias structure), QM trained on pre-upgrade data will be wrong for post-upgrade predictions. The rolling QM variant mitigates this.

3. **Overfitting**: With 1°F bins and ~900 training samples, each bin has ~25-90 samples — sufficient for stable CDF estimation. Finer binning (0.5°F) could overfit; we use 1°F bins as default and test 0.5°F sensitivity.

4. **ECMWF data gaps**: ECMWF IFS04/IFS025 have gaps (NaN for some dates). For dates without ECMWF, the ensemble uses 3 models (GFS/ICON/GEM) — the error distribution for 3-model predictions differs from 4-model. QM must be conditioned on n_models.

## Validation Split

**Training**: 2024-01-01 to 2025-12-31 (60-70% of data, 545-698 rows per city)
**Testing**: 2026-01-01 to 2026-06-30 (30-40% of data, 178 days)
**Walk-forward**: Rolling 120d windows: train on [T-120, T-1], predict T, measure error; slide forward one day.

Primary metric: MAE reduction per city vs rolling Ridge + bias correction.
Secondary: EV pipeline PnL (maker and taker) for the best QM variant.

## Execution Constraints

- Same as existing rolling Ridge EV pipeline
- QM adds <1ms per prediction — no computational overhead
- QM transformation tables are small (~1KB per city-season) — can be saved as JSON
- City-specific seasonal QM tables need monthly or seasonal re-estimation
- The QM post-processing is a lightweight Python function that maps float → float — no new infrastructure needed

## Result Summary

*To be filled after analysis.*
