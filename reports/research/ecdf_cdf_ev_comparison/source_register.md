# Source Register: ECDF vs Gaussian CDF for EV Pipeline

## Mode
New Direction

## Source Count
- Total substantive sources: 18
- Mechanism/meteorology/microstructure: 10 (sources 1, 2, 4, 5, 6, 10, 11, 12, 15, 17)
- Challenge/complicate: 5 (sources 8, 9, 11, 12, 18)
- External sources: 3 (sources 8, 9, 10, 16)
- Repo artifacts: 14

| # | URL or repo path | Type | Why it matters | Extracted claim/fact | Reliability caveat | Implication for hypothesis |
|---|---|---|---|---|---|---|
| 1 | `reports/research/ev_cdf_calibration/analysis_report.md` | R, M | Prior calibration study — source of baseline metrics and the gap we aim to fill | "Gaussian CDF BSS = −0.211. Only 1/12 cities have uniform PIT. ECDF may not improve PnL." | Conjecture about ECDF was untested | Directly motivates ECDF test. The "unlikely to improve PnL" claim was an opinion, not a tested result. |
| 2 | `scripts/research/rolling_ridge_ev_backtest.py` | R, M | Current EV pipeline implementation with Gaussian CDF | Rolling Ridge (120d) baseline: +$1,580.51 maker PnL across 13 cities | Backtest design may have survivorship/selection biases | We fork this script and replace CDF_N with ECDF for direct comparison |
| 3 | `reports/research/online_cdf_recalibration/spread_sigma_regressions.csv` | R | Shows per-city R² for spread→sigma relationship | Best city KSFO R² = 0.186. 10/13 cities R² < 0.07 | Limited to static ensemble era | ECDF avoids parametric sigma estimation entirely |
| 4 | `strategies/weather_modeling/section_c_sigma_estimates.json` | R, M | Month-level sigma used in current Gaussian CDF | Sigma ranges 0.77F (LAX Jul) to 3.2F (DCA Mar) | Monthly binning is coarse (60-93 obs/month) | ECDF can use finer binning (temperature-range bins) |
| 5 | `data/processed/kalshi_allcities_t24h_2026_with_ground_truth.csv` | R, M | Source dataset: 19,506 rows, market prices + ensemble predictions + actuals | 13 cities × ~150 events × 6+ brackets | Single T-24h snapshot | Rich ground-truth for computing ECDF and comparing bracket selection |
| 6 | `data/external/ecmwf_archive/` (13 files) | R, M | ECMWF backfill: 917 daily model temps per city | Each file: date, gfs, icon, gem, ecmwf temps in °C | Raw model output, not bias-corrected | Source data for computing ensemble residuals and constructing ECDF bins |
| 7 | `reports/research/hrri_ensemble_integration/gate_comparison.csv` | R | HRRR gate results: shows HRRR advantages by city | KLAX 0.143F, KDEN 1.827F, KSFO 0.767F improvement | Pre-rolling Ridge era | Different cities have systematically different error distributions |
| 8 | Gneiting et al. (2007), "Probabilistic Forecasting" | E, M, C | Calibration-sharpness framework for probabilistic forecasts | "Probabilistic forecasts must be calibrated and sharp" | Theoretical framework, not applied to Kalshi markets | **Challenges hypothesis**: calibration improvement may not translate to PnL |
| 9 | Hamill (2018), "Practical Aspects of Statistical Post-Processing" | E, M, C | NGR and ensemble dressing methods | "Simple CDF with constant sigma is suboptimal" | Academic reference; methods may not translate | **Challenges hypothesis**: ECDF is simpler than ensemble dressing |
| 10 | Wilks (2011), "Statistical Methods in the Atmospheric Sciences" | E, M | Non-parametric density estimation for ensemble forecasts | ECDF is valid when ensemble members are exchangeable | Textbook reference; general methodology | Supports ECDF as valid non-parametric approach |
| 11 | `reports/research/city_subset_ev_implementation/analysis_report.md` | R, C | City subsets improve PnL by +$16.18 | 10/13 cities improve; KDEN +43.4%, KSFO +51.8% | Subset selection used equal-weight ensemble | **Challenges hypothesis**: even without CDF improvement, existing refinements add >$100 PnL |
| 12 | `reports/research/quantile_mapping_calibration/analysis_report.md` | R, M | QM applied to rolling Ridge residuals | Pooled MAE degrades by −0.07°F | QM targeted temperature prediction, not CDF | **Challenges hypothesis**: if rolling Ridge residuals are normal, ECDF = Gaussian CDF |
| 13 | `reports/research/multi_signal_delta_mu_fusion/analysis_report.md` | R | Delta_mu fusion improves PnL by +$99 | Orthogonal signal fusion works when individual signals fail | Different mechanism | Supports: small orthogonal improvements can compound |
| 14 | `data/external/openmeteo_KLAX_models.csv` (sample) | R, M | Multi-model CSV schema validation | Has model_mean, model_spread, n_models, per-model temps | Only 3 models for LAX | ECDF can use individual model temps as ensemble members |
| 15 | `scripts/research/ev_pipeline_city_subset.py` | R | EV pipeline fork for subset comparison | Dual-strategy backtest comparing two configurations | Same methodology | Template for forking EV pipeline to compare Gaussian vs ECDF |
| 16 | NOAA/NWS: "Forecast Verification Methods" | E, M | NWS verification standards | Ranked Probability Score (RPS) preferred for multi-category forecasts | NWS operational guidance | RPS is more appropriate than Brier for 6-bracket markets |
| 17 | `reports/research/per_model_subset_optimization/analysis_report.md` | R | Per-model MAE and error distributions by city | KSFO GEM error autocorrelation = 0.22; ECMWF harmful 9/13 | Pre-rolling Ridge | ECDF distribution shape varies by city |
| 18 | `strategies/weather_modeling/experiment_log.md` (v118: QM entry) | R, C | Quantile mapping experiment details | "Rolling Ridge residuals are approximately i.i.d. zero-mean normal" | Residual normality assessed informally | **Challenges hypothesis**: if residuals are truly normal, ECDF = Gaussian CDF |
