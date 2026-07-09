# Strategy Status — Weather Modeling (KXHIGH / KXLOWT)

**Status**: validated — KXHIGH EV pipeline backtested, historical PnL confirmed (+$162.33 maker with 13-city HRRR-enhanced). ECDF-based CDF tested (v119, CONFIRMED: +$59.64, +50.0% over Gaussian). **Rolling ECDF tested (v126, CONFIRMED: +$45.50, +32.4% over static ECDF).**

**New (2026-07-09) — V128: Regime-Conditional Per-Model Bias Correction (New Direction)**: First systematic test of correcting individual NWP model temperatures for regime-dependent systematic bias (using meteorological features: humidity, cloud cover, marine suppression, wind direction, season) BEFORE ensemble aggregation rather than predicting ensemble error/delta_mu from meteo features AFTER aggregation. **HYPOTHESIS NOT CONFIRMED — PRIMARY FALSIFICATION CRITERION FAILS (C1: 0/13 cities ≥0.05°F improvement).** 9/13 cities improve directionally (69.2%) but mean Δ = only -0.0038°F. Root cause: the 120d rolling Ridge already captures regime information through weight adaptation — explicit regime correction is redundant. **However, the premise IS CONFIRMED** — individual models have large regime-dependent biases (GEM +3.82°F clear-sky KATL, ECMWF -4.78°F no-marine KLAX, ICON +4.30°F clear-sky KSEA). The per-model regime bias CSV (965 rows) is a reusable research asset. **Do NOT deploy. Do NOT pursue this direction further.** See `reports/research/regime_conditional_model_bias_correction/analysis_report.md` (20 sources).

**New (2026-07-09) — V126: Rolling ECDF EV Pipeline (New Direction)**: First test of building the ECDF-based CDF from a rolling window (30/60/90/120/180d) of recent ensemble residuals rather than from the static (all-history) residual pool. **HYPOTHESIS CONFIRMED — ALL 4 FALSIFICATION CRITERIA PASS.** Rolling ECDF (60-120d) consistently beats static ECDF. Best: 90d window achieves $+186.07 (+$45.50, +32.4%) vs static ECDF at $140.57. Bracket selection changes for 16-24% of events. **Root cause**: Rolling Ridge (120d) adapts weights to current conditions but ECDF was using all-history residuals — a mismatch. Rolling ECDF fixes this by using only recent residuals, naturally tracking seasonal error regimes. **Recommendation**: DEPLOY rolling ECDF (90d or 120d) in EV pipeline. See `reports/research/rolling_ecdf_ev_pipeline/analysis_report.md` (20 sources).

**New (2026-07-08) — V124: NWS CLI Settlement Resolution Mispricing — KLAX (New Direction)**: First systematic test of settlement source resolution (NWS CLI vs hourly METAR) as a structural trading edge for KLAX KXHIGH temperature markets. **HYPOTHESIS FALSIFIED — 1/4 FALSIFICATION CRITERIA PASS.** NWS > METAR discrepancy confirmed (+0.764°F, 62.1% of days, p<0.000001) but does NOT produce a tradeable edge. NWS > METAR Predictor AUC = 0.5508. Warm-side overlay on high-spread days generates -$84.03 maker vs +$617.87 on low-spread days. **Root cause**: The +0.764°F effect is too small relative to market uncertainty pricing. The rolling Ridge + ECDF pipeline already captures the NWS CLI settlement source. **Do NOT deploy the warm-side overlay.** See `reports/research/nws_cli_settlement_edge/analysis_report.md`.

**New (2026-07-08) — V123: KORD Lake Michigan SST Lake-Breeze Error Correction (New Direction)**: First test of Lake Michigan SST + wind-direction features as KORD 5-model rolling Ridge ensemble error predictor. **HYPOTHESIS FALSIFIED — ALL FALSIFICATION CRITERIA FAIL.** 5-model + HRRR baseline achieves 0.9445°F MAE for KORD. SST features degrade MAE by -0.0266°F (-2.87%). ΔT vs abs_error correlation: -0.0234. Lake-breeze days (N=10) show +0.1218°F improvement but are too sparse; non-breeze days degrade (-0.0342°F). **Root cause**: HRRR at 3km already resolves lake-breeze effects. SST adds no new information. **Do NOT deploy lake SST features. Do NOT pursue KORD-specific ensemble improvement further.** The "KORD needs lake SST" hypothesis from prior meteorology notes is refuted. See `reports/research/kord_lake_breeze_correction/analysis_report.md`.

**New (2026-07-08) — V122: KSFO GFS h14 Single-Hour Predictor in ECDF-based EV Pipeline (New Direction)**: First test of the v121 KSFO GFS h14 serendipitous finding (MAE=1.855°F vs 2.265°F baseline, +18.1%) in the ECDF-based rolling Ridge EV pipeline. **HYPOTHESIS FALSIFIED — ALL FALSIFICATION CRITERIA FAIL.** GFS h14 underperforms the 5-model baseline: KSFO MAE 1.739°F vs 1.551°F, KSFO Maker PnL $6.94 vs $15.25 (-54.5%). **Root cause**: v121 finding valid against old 2-model static Ridge (2.265°F) but cannot beat current 5-model rolling Ridge + HRRR (1.551°F). **The v121 KSFO GFS h14 recommendation is SUPERSEDED — do NOT deploy.** 5-model rolling Ridge + ECDF remains the strongest KSFO configuration. See `reports/research/ksfo_gfs_h14_ev_pipeline/research_brief.md`.

**NOTE**: The v121 KSFO GFS h14 finding (MAE=1.855°F, +18.1%) was valid against the old 2-model static Ridge baseline but is SUPERSEDED by v122 — GFS h14 underperforms the current 5-model rolling Ridge + ECDF (MAE=1.739°F vs 1.551°F). Do NOT deploy GFS h14 for KSFO.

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

1. **DEPLOY** rolling ECDF (90d or 120d) in EV pipeline — zero-cost code change, +$45.50 PnL improvement
2. **DEPLOY** ECDF-based CDF in EV pipeline (v119, +$59.64 PnL improvement)
3. **DROP** ICON from KSFO ensemble (ICON adds noise — confirmed v115/v121)
4. **HANDOFF** to market making Phase 2 (live tiny) when user authorizes live trading
