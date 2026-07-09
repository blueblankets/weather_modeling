# Research Brief: Empirical CDF vs Gaussian CDF for EV Pipeline Bracket Selection

## Mode

New Direction

## Hypothesis

Replacing the Gaussian CDF (N(μ, σ)) with an **empirical CDF (ECDF)** derived from historical ensemble prediction errors (binned by city and predicted temperature range) will change bracket EV ranking for at least 5% of KXHIGH events, and the ECDF-based bracket selection will produce higher realized PnL than Gaussian-based selection.

## Mechanism

The current EV pipeline estimates P(bracket hits) using:
  P(hit) = CDF_N(cap, μ, σ) − CDF_N(floor, μ, σ)

This assumes ensemble residuals are normally distributed with constant sigma per city-month. The CDF Calibration study found:
- Pooled Brier Skill Score = −0.211 (worse than base rate)
- Only 1/12 cities show uniform PIT (KHOU)
- Residuals have heavy tails, skew, and systematic bias

The Gaussian assumption introduces systematic error in probability estimation. Even though the prior study showed EV ranking is robust to sigma ±50% variation, that test only **scaled the same Gaussian**. An ECDF can capture:
- **Skew**: asymmetric error distributions (coastal cities have different tails for overpredictions vs underpredictions)
- **Heavy tails**: extreme errors happen more often than Gaussian predicts
- **Multimodality**: errors may cluster by regime (e.g., marine-layer-active vs inactive for KSFO)

If ECDF changes bracket selection for even 5-10% of events, the PnL impact could be material because:
1. Switched brackets have an EV difference > 0 by definition (one was chosen, one was not)
2. If ECDF is better calibrated, the switched brackets should have higher actual edge

## New Evidence Trigger

Not applicable — this is a New Direction, not a refinement or revival.

## Prior Repo Artifacts Consulted

1. `reports/research/ev_cdf_calibration/analysis_report.md` — Found Gaussian CDF is miscalibrated (BSS = −0.211). Found EV ranking is robust to sigma ±50%. **Conjectured** ECDF would not improve PnL, but never tested it.
2. `reports/research/online_cdf_recalibration/analysis_report.md` — Found spread-conditional sigma adds no value (R² < 0.07 for 10/13 cities). Rolling bias correction (+9.1% PnL) was the only effective recalibration.
3. `reports/research/rolling_ridge_ev_backtest/comparison_report.md` — Rolling Ridge (120d) baseline: +$1,580.51 maker PnL across 13 KXHIGH cities. Current EV pipeline architecture.
4. `reports/research/quantile_mapping_calibration/analysis_report.md` — Post-processing rolling Ridge via quantile mapping fails (MAE degrades by −0.07°F). Confirmed rolling Ridge captures all distributional structure in the temperature domain.
5. `scripts/research/rolling_ridge_ev_backtest.py` — Main EV pipeline backtest script. Contains EV computation, CDF calculation, maker execution model.
6. `scripts/research/ev_cdf_calibration_analysis.py` — Prior CDF calibration analysis showing BSS and PIT results.
7. `strategies/weather_modeling/section_c_sigma_estimates.json` — Per-city, per-month sigma values.
8. `strategies/weather_modeling/experiment_log.md` — Detailed log of all previous experiments.

## Source Register

### Category Legend
- R = Repo artifact
- E = External source
- M = Mechanism/settlement/meteorology/microstructure/data-generation (counts toward 5-source quota)
- C = Challenges/complicates the hypothesis (counts toward 3-source quota)

| # | URL or repo path | Type | Why it matters | Extracted claim/fact | Reliability caveat | Implication for hypothesis |
|---|---|---|---|---|---|---|
| 1 | `reports/research/ev_cdf_calibration/analysis_report.md` | R, M | Prior calibration study — source of baseline metrics and the gap we aim to fill | "Gaussian CDF BSS = −0.211. Only 1/12 cities have uniform PIT. ECDF may not improve PnL." | Conjecture about ECDF was untested | Directly motivates ECDF test. The "unlikely to improve PnL" claim was an opinion, not a tested result. |
| 2 | `scripts/research/rolling_ridge_ev_backtest.py` | R, M | Current EV pipeline implementation with Gaussian CDF | Rolling Ridge (120d) baseline: +$1,580.51 maker PnL across 13 cities | Backtest design may have survivorship/selection biases | We fork this script and replace CDF_N with ECDF for direct comparison |
| 3 | `reports/research/online_cdf_recalibration/spread_sigma_regressions.csv` | R | Shows per-city R² for spread→sigma relationship | Best city KSFO R² = 0.186. 10/13 cities R² < 0.07 | Limited to static ensemble era | ECDF avoids parametric sigma estimation entirely — no need for sigma model |
| 4 | `strategies/weather_modeling/section_c_sigma_estimates.json` | R, M | Month-level sigma used in current Gaussian CDF | Sigma ranges 0.77F (LAX Jul) to 3.2F (DCA Mar) | Monthly binning is coarse (60-93 obs/month) | ECDF can use finer binning (temperature-range bins instead of month bins) |
| 5 | `data/processed/kalshi_allcities_t24h_2026_with_ground_truth.csv` | R, M | Source dataset: 19,506 rows, market prices + ensemble predictions + actuals | 13 cities × ~150 events × 6+ brackets | Single T-24h snapshot | Rich ground-truth for computing ECDF from historical residuals and comparing bracket selection outcomes |
| 6 | `data/external/ecmwf_archive/` (13 files) | R, M | ECMWF backfill: 917 daily model temps per city | Each file: date, gfs, icon, gem, ecmwf temps in °C | Raw model output, not bias-corrected | Source data for computing ensemble residuals and constructing ECDF bins |
| 7 | `reports/research/hrri_ensemble_integration/gate_comparison.csv` | R | HRRR gate results: shows HRRR advantages by city | KLAX 0.143F, KDEN 1.827F, KSFO 0.767F improvement | Pre-rolling Ridge era | Different cities have systematically different error distributions — ECDF can model these per-city differences without parametric assumptions |
| 8 | Gneiting et al. (2007), "Probabilistic Forecasting" | E, M, C | Calibration-sharpness framework for probabilistic forecasts | "Probabilistic forecasts must be calibrated (statistical consistency) and sharp (concentrated predictive distributions)" | Theoretical framework, not applied to Kalshi markets | **Challenges hypothesis**: Calibration improvement may not translate to PnL if the market prices the same calibration pattern |
| 9 | Hamill (2018), "Practical Aspects of Statistical Post-Processing" | E, M, C | NGR (Non-homogeneous Gaussian Regression) and ensemble dressing methods | "Simple CDF with constant sigma is suboptimal. Ensemble dressing better captures spread-skill relationship." | Academic reference; methods may not translate | **Challenges hypothesis**: Ensemble dressing is more sophisticated than ECDF — ECDF is a simpler but less elegant approach |
| 10 | Wilks (2011), "Statistical Methods in the Atmospheric Sciences" | E, M | Standard reference on forecast verification, reliability diagrams, PIT | Chapter 8: Non-parametric density estimation for ensemble forecasts. ECDF is valid when ensemble members are exchangeable. | Textbook reference; general methodology | Supports ECDF as valid non-parametric approach for ensemble probability estimation |
| 11 | `reports/research/city_subset_ev_implementation/analysis_report.md` | R, C | City subsets improve PnL by +$16.18 (+14.6%) | 10/13 cities improve; KDEN +43.4%, KSFO +51.8% | Subset selection used equal-weight ensemble, not rolling Ridge | **Challenges hypothesis**: Even without any CDF improvement, city subsets (+$16.18) and rolling Ridge (+$83) separately improve PnL. ECDF must show additive benefit beyond these |
| 12 | `reports/research/quantile_mapping_calibration/analysis_report.md` | R, M | QM applied to rolling Ridge residuals | Pooled MAE degrades by −0.07°F. "Rolling Ridge already captures all distributional structure" | QM targeted the temperature prediction, not the probability CDF | **Challenges hypothesis**: If rolling Ridge residuals are i.i.d. zero-mean normal as found, ECDF of the residuals will match the Gaussian CDF and produce identical bracket selection. ECDF only improves if residuals have persistent non-normality. |
| 13 | `reports/research/multi_signal_delta_mu_fusion/analysis_report.md` | R | Delta_mu fusion improves PnL by +$99 | Orthogonal signal fusion works when individual signals fail | Different mechanism (delta_mu prediction vs probability calibration) | Supports the principle: small orthogonal improvements can compound |
| 14 | `data/external/openmeteo_KLAX_models.csv` (sample) | R, M | Multi-model CSV schema validation | Has model_mean, model_spread, n_models, and per-model temps | Only 3 models for LAX (no ECMWF IFS04) | ECDF can use individual model temps as ensemble members for distribution-free probability |
| 15 | `scripts/research/ev_pipeline_city_subset.py` | R | Ev pipeline fork for subset comparison | Dual-strategy backtest comparing two configurations | Same methodology as rolling_ridge_ev_backtest.py | Template for forking EV pipeline to compare Gaussian vs ECDF |
| 16 | NOAA/NWS: "Forecast Verification Methods" (https://www.nws.noaa.gov/oh/hrl/hsmb/hsmb.html) | E, M | NWS verification standards for probability forecasts | Ranked Probability Score (RPS) is preferred for multi-category probability forecasts. Brier score for binary. | NWS operational guidance | RPS is more appropriate than Brier for 6-bracket KXHIGH markets |
| 17 | `reports/research/per_model_subset_optimization/analysis_report.md` | R | Per-model MAE and error distributions by city | KSFO GEM error autocorrelation = 0.22; KLAX HRRR-only optimal; ECMWF harmful 9/13 | Pre-rolling Ridge | ECDF distribution shape varies by city — supports the need for non-parametric approach |
| 18 | `strategies/weather_modeling/experiment_log.md` (2026-07-08: v118 entry) | R | Quantile mapping experiment details | "Rolling Ridge residuals are approximately i.i.d. zero-mean normal" | Residual normality assessed informally | **Directly challenges hypothesis**: If residuals are truly normal, ECDF = Gaussian CDF and no improvement possible. Need to formally test residual normality per city before proceeding. |

### Source Count Summary
- **Total substantive sources**: 18 (exceeds 15 minimum for New Direction)
- **Mechanism/meteorology/microstructure sources**: 10 (sources 1, 2, 4, 5, 6, 10, 11, 12, 15, 17) — exceeds 5 minimum
- **Challenging/complicating sources**: 5 (sources 8, 9, 11, 12, 18) — exceeds 3 minimum
- **External sources**: 3 (sources 8, 9, 10, 16)
- **Repo artifacts**: 14 (sources 1-7, 11, 12, 13, 14, 15, 17, 18)

## Falsification Criteria

The hypothesis would be CONFIRMED if ALL of the following pass:

1. **F1 — Residual non-normality**: Rolling Ridge (120d) ensemble residuals show statistically significant non-normality (p < 0.05 on Shapiro-Wilk or D'Agostino-Pearson test) for at least 3 cities.

2. **F2 — ECDF changes bracket selection**: The ECDF-based P(hit) produces a different highest-EV bracket than the Gaussian CDF for at least 5% of tradeable events (where a tradeable event has at least one bracket with |EV| > $0.08).

3. **F3 — ECDF PnL improvement**: The ECDF-based EV pipeline achieves higher pooled maker PnL than the Gaussian-based pipeline, with PnL advantage > +$5 on the full 13-city KXHIGH dataset.

4. **F4 — ECDF calibration improvement**: The ECDF-based P(hit) shows better Brier Skill Score than Gaussian CDF (less negative or positive BSS).

The hypothesis is FALSIFIED if:
- Residuals are normal for all cities (F1 fails), OR
- ECDF and Gaussian CDF produce identical bracket selection for >95% of events (F2 fails), OR
- ECDF PnL is within ±$5 of Gaussian PnL (F3 fails)

## Data Plan

**Primary data**: ECMWF archive (GFS/ICON/GEM/ECMWF IFS025/HRRR) + ACIS ground truth + market data from `kalshi_allcities_t24h_2026_with_ground_truth.csv`.

**Steps**:
1. Run 120d rolling Ridge for all 13 KXHIGH cities to produce daily ensemble predictions
2. Compute residuals (predicted − actual) per city-date
3. Test residual normality (Shapiro-Wilk, skew, kurtosis, q-q plots)
4. Bin residuals by predicted temperature range (5°F bins) per city
5. Construct ECDF per city-temperature-bin from historical residuals
6. For each event, compute P(hit) using both Gaussian CDF (current) and ECDF (proposed)
7. Compare bracket EV rankings between the two methods
8. Run full EV pipeline backtest with ECDF-based bracket selection
9. Compute PnL, WR, BSS for both methods

## Leakage Risks

1. **Lookahead in ECDF construction**: If bins are constructed from all historical residuals including future dates, there's leakage. Must use only prior residuals up to the prediction date.
2. **Small bin sizes**: With only ~900 days per city, binning by 5°F temperature ranges could leave some bins with <20 observations. Need minimum bin size guardrail (fallback to broader bin or Gaussian).
3. **Residual non-stationarity**: If the rolling Ridge error distribution changes over time (model upgrades, seasonal effects), pooled ECDF may be stale for recent periods.
4. **Rolling Ridge already normalizes residuals**: v118 found rolling Ridge residuals are i.i.d. zero-mean normal. If this holds for all cities, ECDF = Gaussian CDF and no improvement is possible by construction.

## Validation Split

- Train: Rolling Ridge retrained on rolling 120d window (standard approach)
- Validation: Last 180 days OOS for each city (same as Section C gate methodology)
- Binning: Use prior residuals up to the prediction date for ECDF construction (rolling window: 120d of residuals)
- Fallback: For bins with <30 observations, use Gaussian CDF for that bin

## Execution Constraints

- No live trading needed — purely a backtest comparison
- Computation: Moderate (~1-2 minutes per city for full pipeline)
- Risk: None (research only)
- Dependencies: numpy, pandas, scipy, sklearn, matplotlib (existing project deps)

## Result Summary

(To be filled after analysis.)
