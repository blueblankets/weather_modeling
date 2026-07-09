# Strategy Status — Weather Modeling (KXHIGH / KXLOWT)

**Status**: validated — KXHIGH EV pipeline backtested, historical PnL confirmed (+$162.33 maker with 13-city HRRR-enhanced). ECDF-based CDF tested (New Direction, v119) — HYPOTHESIS CONFIRMED: +$59.64 (+50.0%) over Gaussian CDF. KXLOWT EV pipeline tested — PARTIALLY CONFIRMED but Section C gate fails without HRRR.

**New (2026-07-08) — V121: Multi-Hour Ensemble Prediction (New Direction)**: First systematic test of using all 24 hourly GFS + 24 hourly ICON forecasts (48 features/day) as Ridge predictors of daily max ACIS temperature. **HYPOTHESIS FALSIFIED — ALL 4 FALSIFICATION CRITERIA FAIL.** 48-feature approach degrades MAE for 10/12 cities (mean -0.499°F). Feature dilution on 120-day windows is the binding constraint (48 features on ~180 training samples).

**Critical serendipitous finding: KSFO GFS h14 as single predictor achieves MAE=1.855°F vs 2.265°F daily-max baseline — +0.410°F (+18.1%) improvement, the largest per-city ensemble improvement in this project.** ICON adds noise for KSFO (GFS-only: 1.846°F, GFS+ICON: 2.265°F). **Recommendation**: Deploy KSFO GFS h14 as single predictor in rolling Ridge; drop ICON from KSFO ensemble. See `reports/research/multi_hour_ensemble_prediction/analysis_report.md`.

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

1. **DEPLOY** KSFO GFS h14 single-hour predictor in EV pipeline (18% MAE improvement)
2. **DROP** ICON from KSFO ensemble (ICON adds +0.419°F noise to GFS for KSFO)
3. **DEPLOY** ECDF-based CDF in EV pipeline (v119, +$59.64 PnL improvement)
4. **TEST** KSFO GFS h14 + h15 combined (achieved 1.768°F in preliminary test — better than h14 alone)
5. **INVESTIGATE** why GFS daily max from hourly data differs from GFS-supplied daily max for KSFO
6. **HANDOFF** to market making Phase 2 (live tiny) when user authorizes live trading
