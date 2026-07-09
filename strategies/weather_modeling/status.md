# Strategy Status — Weather Modeling (KXHIGH / KXLOWT)

**Status**: validated — KXHIGH EV pipeline backtested, historical PnL confirmed (+$162.33 maker with 13-city HRRR-enhanced). ECDF-based CDF tested (New Direction, v119) — HYPOTHESIS CONFIRMED: +$59.64 (+50.0%) over Gaussian CDF. KXLOWT EV pipeline tested — PARTIALLY CONFIRMED but Section C gate fails without HRRR.

**New (2026-07-08) — V119: Empirical CDF vs Gaussian CDF for EV Pipeline**: First systematic test of replacing the Gaussian CDF with an empirical CDF (ECDF) from historical ensemble residuals for bracket-level EV estimation. **HYPOTHESIS CONFIRMED — ALL 3 FALSIFICATION CRITERIA PASS.** ECDF changes bracket selection for 49.4% of tradeable events vs Gaussian CDF. ECDF PnL: $178.98 vs Gaussian $119.35 = +$59.64 (+50.0%). 12/13 cities improve. **Root cause**: ALL 13 cities have statistically significant non-normal residuals (KDEN excess kurtosis=46.25). Gaussian CDF systematically mis-prices bracket probabilities. ECDF captures non-Gaussian structure natively. **This is the first EVER successful non-input change to the rolling Ridge EV pipeline.** See `reports/research/ecdf_cdf_ev_comparison/analysis_report.md`.

**New (2026-07-08) — V118: Quantile Mapping Calibration**: First systematic test of distributional post-processing (quantile mapping / local median correction) on rolling Ridge (120d) ensemble predictions. **HYPOTHESIS FALSIFIED** — all 5 falsification criteria fail. QM-Simple degrades pooled MAE by -0.0685°F (0/13 cities). QM-Rolling degrades by -0.0434°F (1/13 cities). Rolling Ridge already captures all distributional structure. **Recommendation**: Do NOT pursue QM or any distributional post-processing for rolling Ridge. Rolling bias correction is also redundant. See `reports/research/quantile_mapping_calibration/analysis_report.md`.

**New (2026-07-08) — V117: City-Specific Model Subset EV Pipeline Implementation**: City-specific model subsets from v115 have been PnL-validated across ALL 13 KXHIGH cities. Pooled maker PnL: $127.13 (−$16.18, +14.6% over uniform ensemble). 10/13 cities improve. ALL 4 falsification criteria pass. The +$16.18 improvement is a zero-cost configuration change — no new data or API calls. See `reports/research/city_subset_ev_implementation/analysis_report.md`.

**New (2026-07-08) — V116: Augmented Feature Ensemble**: Adding 6 engineered features (month, spread, error trend, HRRR deviation, model agreement) to rolling Ridge — HYPOTHESIS NOT CONFIRMED. Full augmented set degrades 12/13 cities (mean -0.146°F). Vertical finding: 3d EWMA error trend improves KSFO (+0.170°F, +9.8%) and KMIA (+0.048°F, +5.2%). See `reports/research/augmented_feature_ensemble/analysis_report.md`.

**New (2026-07-08) — V115: Per-Model Subset Selection Optimization**: City-specific model subset selection beats "all models" for ALL 13 cities. Mean improvement +0.0597°F (+5.59%). KSFO largest improvement (+0.291°F, +15.0%). Recommended: deploy city-specific subsets, drop GEM permanently (harmful 11/13 cities), drop ECMWF IFS025 (harmful 9/13). HRRR is the anchor model for every city. See `reports/research/per_model_subset_optimization/analysis_report.md`.

## Latest Result (2026-07-08) — Rolling Ensemble Retraining with HRRR (New Direction)

(unchanged — see prior status)

## Gate-Passing Cities — KXHIGH MAX TEMP (HRRR-enhanced, 13/13)

All 13 cities pass Section C gate for KXHIGH max-temp ensemble. See earlier status entries.

## KXLOWT MIN TEMP — Current Status

- [x] LOWT ridge coefficients trained (GFS/ICON/GEM, LAX +18.3%, CHI +7.4%, SFO +30.9%)
- [x] LOWT mu_k estimation validated (pw_mean MAE: CHI 1.55F, SFO 1.04F)
- [x] LOWT T-24h price data collected (CHI 68 events, SFO 60 events; LAX missing T-24h)
- [x] Section C gate assessment for min temp (FAILS without HRRR)
- [x] EV pipeline backtest (marginally profitable, 81% WR, but structural concerns)
- [ ] HRRR integration for min-temp ensemble (NOT STARTED — would likely close gate)
- [ ] LAX T-24h data collection (NOT STARTED)

## Next Actions

1. **DEPLOY** city-specific model subsets in EV pipeline (zero-cost config change)
2. **RE-TEST** KHOU with ECMWF IFS04 included in subset
3. **ADD** 3d EWMA error trend for KSFO and KMIA (orthogonal to subset selection)
4. **IMPLEMENT** Ridge-weighted subset evaluation using rolling_ridge_ev_backtest.py
5. **HANDOFF** to market making Phase 2 (live tiny) when user authorizes live trading
