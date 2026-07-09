# Next Actions

This file is the research queue for autonomous workers. It exists to prevent the loop from drifting into operational monitoring.

## Exploration Policy

Default mode is **New Direction**. A worker should prefer a new research direction unless `LOOP_STATE.md`, `NEXT_ACTIONS.md`, or a strategy log identifies a specific new evidence trigger for refining an existing strategy.

At least two of every three supervisor-created research arcs should be new-direction or cross-strategy exploration.

## Deep Research Gate

Before writing code, running a backtest, or refreshing live EV, the worker must produce a short research brief in the relevant strategy/report/resource path.

## Non-Negotiable Loop Rule

Workers must not create successor Kanban tasks.

## Operational Items To Ignore As Research Targets

- Jul 7 settlement capture and PnL reconciliation.
- Jul 9+ event availability checks.
- Re-running the same live EV scan.
- Paper-trade status checks.
- Peak-heating watches.

## Recently Completed Research

### v118: Quantile Mapping Calibration — Post-Processing Correction (New Direction)
**[COMPLETED 2026-07-08]** First systematic test of quantile mapping / local median correction as a post-processing step on rolling Ridge (120d) ensemble predictions for KXHIGH max temp across 13 cities. **HYPOTHESIS FALSIFIED — ALL 5 FALSIFICATION CRITERIA FAIL.** Pooled MAE: Raw Ridge 1.0310°F, BC 1.0329°F, QM-Simple 1.1014°F (-0.0685°F), QM-Rolling 1.0763°F (-0.0434°F). 0/13 cities improve with QMS, 1/13 (KPHL, +0.010°F) with QMR. EV PnL: -$5.71 (-2.9%). **Root cause**: rolling Ridge already captures all distributional structure through weight adaptation — residuals are i.i.d. zero-mean normal. Post-processing adds noise. **Recommendation**: Do NOT pursue quantile mapping or any distributional post-processing for rolling Ridge. Rolling bias correction is also redundant. See `reports/research/quantile_mapping_calibration/analysis_report.md`.

### v117: City-Specific Model Subset EV Pipeline Implementation (Prior Strategy Refinement)
**[COMPLETED 2026-07-08]** First empirical PnL validation of v115 city-specific model subsets in the EV pipeline across all 13 KXHIGH cities. **HYPOTHESIS CONFIRMED — ALL 4 FALSIFICATION CRITERIA PASS.** Pooled maker PnL: $127.13 vs $110.95 uniform baseline = **+$16.18 (+14.6%)**. 10/13 cities improve (77%). KDEN breakout: ECMWF IFS04+HRRR alone (+$4.84, +43.4%). KSFO breakout: GFS+GEM+HRRR (+$4.50, +51.8%). MAE→PnL elasticity measured at ~$271/°F (half the prior $539/°F estimate). **Recommendation**: DEPLOY city-specific subsets as zero-cost config change. Re-test KHOU with ECMWF IFS04. Add 3d EWMA error trend for KSFO and KMIA as orthogonal follow-up. See `reports/research/city_subset_ev_implementation/analysis_report.md`.

### v116: Augmented Feature Ensemble for City-Specific Ridge Prediction (New Direction)
**[COMPLETED 2026-07-08]** First systematic test of augmenting Ridge regression features (beyond raw model temperatures) with explicit bias-correction and regime-aware variables (month sin/cos, model spread, 3d EWMA error trend, HRRR deviation, model agreement) for KXHIGH max-temp ensemble prediction across 13 cities with 120d rolling Ridge. **HYPOTHESIS NOT CONFIRMED** — full augmented set degrades performance for 12/13 cities (mean -0.146°F). H1 (month) actively harmful for all cities due to overfitting within 120d windows. H2 (spread) weak positive for KBOS (+0.036°F). H4 (HRRR dev) weak positive for KBOS (+0.027°F). **H3 (Error Trend) PARTIALLY CONFIRMED — KSFO +0.170°F (+9.8%), KMIA +0.048°F (+5.2%).** The error trend feature captures persistent bias in cities with high error autocorrelation (KSFO lag-1=0.22-0.38, KMIA 0.15-0.22). **Root cause**: feature weight dilution — 10+ features on 120 training samples creates insufficient signal-to-noise ratio for Ridge; rolling Ridge already solves bias-drift through sample selection, not feature engineering. **Recommendation**: Do NOT deploy full set. Add 3d EWMA error trend to KSFO and KMIA rolling Ridge only (free feature, orthogonal to rolling mechanism). See `reports/research/augmented_feature_ensemble/analysis_report.md`.

### v113: Meteorological-Context Extension to 7 Core Cities (Prior Strategy Refinement)
**[COMPLETED 2026-07-08]** First extension of v112's meteorological-context error prediction from 6 cities to all 13 core KXHIGH cities. Fetched Open-Meteo hourly features for KLAX, KHOU, KATL, KMIA, KNYC, KBOS, KDCA. Ran Ridge/RidgeCV H1/H2/H3 analysis with 120d rolling Ridge ensemble. **HYPOTHESIS CONFIRMED — 4/4 FALSIFICATION CRITERIA PASS.** H2 (Delta_mu) BREAKTHROUGH: 3 cities show positive ΔR² — KMIA +0.2624 (strongest delta_mu signal across ALL cycles), KBOS +0.2205 (DirAcc=76.7%), KHOU +0.1547 (DirAcc=64.3%). H3 (Bias Direction) CONFIRMED: 92 pairs >55%, 24 pairs >60%. **KHOU afternoon_rh at 66.5%** beats v112's best (KSEA 64.1%). H1 (Error Regime) weaker than v112 — only KMIA r=0.208 >0.20; no desert cities in this set. **KMIA mechanism**: subtropical humidity creates regime-dependent NWP errors that the market doesn't price. **Recommendation**: Deploy KMIA/KBOS/KHOU meteo features in v111 fusion. Add KHOU afternoon_rh, KNYC wind_dir, KBOS morning_rh, KMIA rh_mean as bias direction overlays. Do NOT deploy H1 for these cities. See `reports/research/meteo_context_error_prediction_7cities/analysis_report.md`.

### v114: Market Microstructure Features for Delta_mu Prediction (New Direction)
**[COMPLETED 2026-07-08]** First systematic test of purely market-observable microstructure features (spread, volume, bid-ask asymmetry, bracket concentration, pricing coherence) as predictors of Kalshi KXHIGH delta_mu. All prior delta_mu approaches used weather-model features (error persistence, hourly gap, model bias, meteo context). **PARTIALLY CONFIRMED — 4/4 FALSIFICATION CRITERIA PASS, SIGNAL NARROW (2/12 cities).** Pricing Coherence (H4) is the strongest signal family: `greater_less_diff` (difference between greater-type bracket mean mids and less-type bracket mean mids) achieves Spearman r=+0.294 with delta_mu — the strongest individual feature correlation of any delta_mu study in this project. **KNYC BREAKTHROUGH**: microstructure features achieve R²=+0.1645, **DirAcc=67.0% (walk-forward OOS, p=0.002)** — the highest directional accuracy of ANY delta_mu approach. H1 (Spread/Volume) weak at R²=+0.0094 global. H2 (Bid-Ask) and H3 (Bracket Concentration) rejected. Global Ridge OOS R²=+0.1048. **Recommendation**: Do NOT deploy standalone. Add H4 pricing coherence features to KNYC-specific v111 fusion model. Features are free (computed from existing bracket CSV, no API calls). KNYC microstructure signal may generalize to KXLOWTNYC — test if data exists. See `reports/research/market_microstructure_delta_mu/analysis_report.md`.

### v112: Meteorological-Context-Aware Error Prediction (New Direction)
**[COMPLETED 2026-07-08]** First systematic test of using exogenous meteorological variables (humidity, cloud cover, wind, pressure, radiation, marine suppression) to predict ensemble error and delta_mu across 6 cities with Open-Meteo hourly features data (KDEN, KORD, KPHL, KPHX, KSEA, KSFO). **PARTIALLY CONFIRMED — H3 (Bias Direction) PASSES** (20 feature×city pairs >60% accuracy; KSEA morning_rh at 64.1%). **KSFO delta_mu breakout**: meteo features + ensemble error achieve R²=+0.344 (RidgeCV), ΔR²=+0.1299 over error alone, directional accuracy 74.0% — replicating the v109 Phase 3 KSFO finding using purely exogenous features. **H1 (Error Regime)**: KDEN R²=+0.142 (afternoon_rh best variable), but only 1/126 feature×city pairs exceed r=0.20. Meteo features explain 10-14% of error variance in desert cities but near-zero in coastal cities. **H2 (Delta_mu)**: only KSFO positive ΔR² (other 4 cities negative). **Recommendation**: Deploy meteo-context bias direction as simple rule overlay (KSEA morning_rh, KDEN wind_dir, KPHL rh_mean). Add afternoon_rh + cloud_humidity_prod + marine_suppression to KSFO delta_mu fusion model. Extend hourly features to remaining 7 core cities. See `reports/research/meteo_context_error_prediction/analysis_report.md`.

### v111: Multi-Signal Delta_mu Fusion (New Direction)
**[COMPLETED 2026-07-08]** First fusion of three independent delta_mu prediction signal families (error persistence v103, hourly gap v107, model-level bias Phase 3) into a single unified prediction framework. **HYPOTHESIS CONFIRMED — ALL 4 FALSIFICATION CRITERIA PASS.** Pooled maker PnL: **$+99.00** across 12 KXHIGH cities — the first time any delta_mu prediction approach has exceeded $50 pooled in this project. 8/12 cities show statistically significant PnL (p < 0.05). 6/12 cities have positive fusion R² > 0.05. 7/12 cities have DirAcc > 60%. Critical mechanism: high-magnitude delta_mu events are correctly predicted (mean |delta| correct=1.86°F vs wrong=1.18°F, +0.68°F gap). Prior standalone studies each failed; fusion of orthogonal city coverage succeeds. **Recommendation**: Deploy fused model as EV pipeline overlay (not standalone). Integrate into rolling Ridge EV pipeline for additive ~$99 edge. See `reports/research/multi_signal_delta_mu_fusion/analysis_report.md`.

### v110: Weather-Model EV Extension to 7 Non-Core KXHIGH Cities (New Direction)
**[COMPLETED 2026-07-08]** First application of weather-model-based EV pipeline to 7 non-core KXHIGH cities (Austin, Dallas, Las Vegas, Minneapolis, New Orleans, Oklahoma City, San Antonio) using hourly-derived GFS+ICON ensemble. **HYPOTHESIS CONFIRMED — ALL 4 FALSIFICATION CRITERIA PASS.** Section C gate passes for 4/7 cities with equal-weight ensemble (Oklahoma City +0.483°F p=0.0001, New Orleans +0.466°F p=0.0000, San Antonio +0.401°F p=0.0004, Dallas +0.305°F p=0.0064). Rolling Ridge beats market for ALL 7 cities (mean +0.583°F advantage). Weather-model EV pipeline generates **$+309.30 realized maker PnL** across 1,598 trades, outperforming buy_highest_vol by +50.9% on the same event-days. Every city profitable (range $30-57). Non-core cities may have higher per-city PnL potential than core 13 because the market is less informed about them. **Recommendation**: DEPLOY weather-model EV pipeline for all 7 non-core cities. Replace buy_highest_vol with weather-model EV for these cities. See `reports/research/7city_weather_ev_extension/analysis_report.md`.

### Phase 3: Model-Level Bias Features for delta_mu Prediction (New Direction)
**[COMPLETED 2026-07-08]** Tested whether individual model-level bias features (bias leader, sign agreement, model rank reversal, regime-conditional bias) predict the market's delta_mu beyond ensemble mean error across 13 KXHIGH cities (1974 events, Jan-Jun 2026) with Ridge, XGBoost, walk-forward validation. **MAIN HYPOTHESIS NOT CONFIRMED** — Combined H1+H2+H3 features achieve negative R² for ALL 12 cities (mean -0.43). The market already prices individual model bias information into ensemble estimates. However, two sub-findings: (1) **H2 (Sign Agreement)** works standalone for KATL (R²=+0.1314, DirAcc=70.2%) and KMIA (R²=+0.0900, DirAcc=67.8%) — when all 3 models err in same direction, delta_mu is more predictable. (2) **KSFO Full All Features** achieves R²=+0.3458 vs ensemble error alone +0.2233 (+0.1225 improvement) — the largest incremental gain from model-level features, driven by KSFO's marine-layer regime (largest bias range 2.36°F from v108). **Data limitation is binding** — all 3 delta_mu studies (v103/v107/Phase 3) share the same 6-month market data window; model bias features need >1 year for stable estimation. **Recommendation**: Do NOT deploy model-level bias features standalone. H2 sign agreement is a cheap boolean overlay for KATL/KMIA combined delta_mu models. KSFO Full Features justifies follow-up with longer training windows. Re-run with 2024+ market data when available. See `reports/research/model_error_decomposition/phase3_delta_mu/analysis_report.md`.

### Hourly-Gap delta_mu Prediction (New Direction)
**[COMPLETED 2026-07-08]** Tested whether the gap between hourly-derived daily max and model-supplied daily max ("hourly gap") predicts the market's implied temperature error (delta_mu) across 13 KXHIGH cities with Ridge, XGBoost, GBM, and walk-forward validation. **HYPOTHESIS CONFIRMED — All 4 falsification criteria pass.** The hourly gap has a consistent positive correlation with delta_mu across 11/13 cities (mean GFS Spearman +0.217). Strongest city: KPHX (Ridge R²=+0.154, XGBoost R²=+0.158, 62.7% directional accuracy). KSEA Ridge R²=+0.104. KSFO Ridge R²=+0.076. High-gap events have 0.39°F higher |delta_mu| than low-gap events (1.845°F vs 1.455°F). **CRITICAL FINDING**: The hourly-gap signal is ORTHOGONAL to v103's error persistence signal — v103 found KLAX signal, this study finds KPHX/KSEA/KSFO signal. Combined model could achieve stronger delta_mu prediction than either alone. **Recommendation**: Do NOT deploy standalone. Add hourly gap features to a combined delta_mu prediction model for KPHX and KSEA. Use high-gap quintile as EV pipeline overlay for confidence weighting. See `reports/research/hourly_gap_delta_mu_prediction/analysis_report.md`.

### Hourly-to-Daily Aggregation for Ensemble Improvement (New Direction)
**[COMPLETED 2026-07-08]** Tested whether computing daily max temperatures from hourly forecast trajectories (max of hourly GFS/ICON) improves the 5-model rolling Ridge ensemble over model-supplied daily max. **HYPOTHESIS CONFIRMED — 10/13 cities improve, mean ΔMAE +0.042°F (+4.05%), binomial p=0.0461.** Estimated EV pipeline PnL improvement: +$107 (+6.8%) on top of $1,580 rolling Ridge baseline. Strongest in diurnal-sensitive cities (KSEA +14.6%, KHOU +9.3%, KPHL +9.5%). All 4 falsification criteria pass. **Recommendation**: Deploy — replace GFS/ICON daily max with hourly-derived values before each rolling Ridge retrain. Low cost, no new API calls needed. See `reports/research/hourly_to_daily_ensemble_improvement/analysis_report.md`.

### Cross-Signal Fusion: EV Pipeline + Volume (New Direction)
**[COMPLETED 2026-07-08]** Tested whether the rolling Ridge EV pipeline ($1,580.51 maker) and buy_highest_vol ($96.99 on core 13) select orthogonal brackets for the same event, and whether combining them yields additive PnL. **HYPOTHESIS PARTIALLY CONFIRMED — Combined PnL reaches $1,702.83 (+$122.31, +7.7%).** Signals overlap 52.5% of events (higher than hypothesized <30%) but the 47.5% of non-overlapping events contribute genuine additive value. Key finding: the volume signal is BETTER when it disagrees with the EV pipeline (p=0.0000), because when they select the same bracket the volume ask-entry kills the edge. Per-city overlap ranges from 26.0% (KLAX) to 68.0% (KPHX). **Recommendation**: Deploy fusion with city-specific rules — only add volume bracket when not already in EV trade set. Skip volume add-on for high-overlap cities (KMIA, KSEA, KHOU, KPHX). See `reports/research/signal_fusion_ev_volume/analysis_report.md`.

### Pure Market Bracket Selection — 7 Non-Model Cities (New Direction)
**[COMPLETED 2026-07-08]** Tested weather-forecast-free bracket selection using only market-observable features (volume, price, spread, bracket rank) on 7 non-model KXHIGH cities (Austin, Dallas, Las Vegas, Minneapolis, New Orleans, Oklahoma City, San Antonio). **HYPOTHESIS STRONGLY CONFIRMED — buy_highest_vol generates +$237.94 maker across all 20 KXHIGH cities (p=0.001, Z=15.18).** The strategy: at T-24h, buy the bracket with highest total_volume. Strongest on low-information cities ($0.13/trade on extra 7 vs $0.045 on core 13). Cross-city tail selling (sell_rank3_low_vol) validates on extra 7 cities (+$71.07). **Recommendation**: Deploy buy_highest_vol as standalone pure-market strategy on 17 positive cities (exclude LAX, MIA, PHX). Test on KXLOWT and non-weather markets. See `reports/research/pure_market_bracket_selection_7cities/analysis_report.md`.

### Ensemble Error Persistence → Market Misprediction Transfer (New Direction)
**[COMPLETED 2026-07-08]** Tested whether lagged ensemble prediction errors (1-7 days, rolling MAE, error streaks) predict the market's implied temperature error (delta_mu) using Ridge, XGBoost, and GBM across 9 KXHIGH cities with walk-forward validation. **HYPOTHESIS PARTIALLY CONFIRMED** — tree-based models (XGBoost) find a real but small delta_mu signal, especially for KLAX (R²=+0.505, 64.6% directional accuracy, +$14 simple PnL). Prior delta_mu prediction attempts used only linear models on static features and found 0% improvement — this is the first positive R². However, pooled PnL of +$38 across all cities is too small for standalone trading after execution costs. **Recommendation**: Do NOT deploy standalone. Consider KLAX-only conditional Kelly overlay. Do NOT pursue cross-city delta_mu prediction further. See `reports/research/ensemble_to_market_error_transfer/analysis_report.md`.

### Rolling Ridge EV Pipeline Backtest (New Direction)
**[COMPLETED 2026-07-08]** First end-to-end EV pipeline backtest with 120-day rolling 5-model Ridge (GFS/ICON/GEM/ECMWF/HRRR) retraining using real bracket prices across 13 KXHIGH cities. **HYPOTHESIS STRONGLY CONFIRMED** — Rolling Ridge PnL: $1,580.51 vs Static $1,497.48 → **+$83.03 (+5.5%)**, paired permutation p=0.0000. Win rate: 65.5% vs 62.7%. 8/11 actionable cities improve. The v101 estimated +$227 improvement was over-optimistic (linear MAE→PnL elasticity assumption), but the real +$83 improvement is statistically significant. **Recommendation**: Deploy 120-day rolling Ridge as standard ensemble method for KXHIGH EV pipeline. Keep static fallback for KBOS (rolling Ridge underperforms by -$7.64). See `reports/research/rolling_ridge_ev_backtest/comparison_report.md`.

### Rolling Ensemble Retraining with HRRR (New Direction)
**[COMPLETED 2026-07-08]** Tested continuous rolling Ridge retraining (30/60/90/120d windows) with 5-model HRRR-enhanced ensemble across all 13 KXHIGH cities. **HYPOTHESIS STRONGLY CONFIRMED — 12/13 cities improve.** Mean ΔMAE: +0.422°F (120d window). Only KMIA is neutral (-0.006°F). The prior v83 finding (rolling Ridge worse than static) is REVERSED because HRRR's skill varies 2-3x more than global models (drift std 1.97 vs GFS 0.86). Estimated EV pipeline PnL improvement: +$227 (+140%). **Recommendation**: Deploy 120-day rolling Ridge as new standard ensemble method. See `reports/research/rolling_ensemble_retraining/analysis_report.md`.

### Regime-Aware Weighted Ensemble (New Direction)
**[COMPLETED 2026-07-08]** Tested whether regime-conditioned ensemble weighting (spread, season, temperature anomaly, model disagreement, and k-means clustering) improves MAE over static Ridge across 13 cities. **HYPOTHESIS REJECTED** — best method (Disagreement Regime) wins only 5/13 cities (38%), far below the 8/13 threshold. Improvement even for winning cities is marginal (+0.04-0.18°F vs Section C advantage of 0.4-0.8°F). Static Ridge already captures regime information implicitly. **Recommendation**: Do not pursue regime-aware ensemble further. See `reports/research/regime_aware_weighted_ensemble/analysis_report.md`.
**[COMPLETED 2026-07-08]** Tested cross-market joint diurnal range hypothesis using hourly ensemble forecasts (GFS+ICON) for both daily max and min temperatures across 3 cities with KXLOWT T-24h data. **BREAKTHROUGH discovery: Hourly ensemble min-temp Section C gate PASSES for ALL 3 KXLOWT cities** (KMDW: 1.42F vs 2.53F market, KSFO: 0.72F vs 1.98F, KLAX: 1.84F vs 2.41F). Prior 0/3 failure was an artifact of using max-temp-trained Ridge for min-temp. **Cross-market diurnal range strategy REJECTED** — range delta is dominated by ensemble bias, not market mispricing. Chicago KXHIGH +$14.23 from existing EV signal, not range filter. Hourly ensemble data (20 stations, 912 days) is a new reusable asset. See `strategies/diurnal_range_arbitrage/analysis_report.md`.

### Online CDF Recalibration: Spread-Conditional Sigma + Rolling Bias Correction (New Direction)
**[COMPLETED 2026-07-07]** Tested two-layer post-hoc recalibration (spread-conditional sigma + rolling bias correction) on the CDF-based EV pipeline. **PARTIALLY CONFIRMED — +$14.84 (+9.1%) improvement.** Rolling bias correction (60-day window) is the primary driver: it corrects persistent city-specific ensemble biases (0.3-1.2°F) that accumulated after the static Ridge was trained on 2024-2025 data. Spread-conditional sigma adds no value (R² < 0.07 for 10/13 cities). **Recommendation**: Deploy rolling bias correction as a 10-line code change in the EV pipeline. Do NOT deploy spread-conditional sigma. See `reports/research/online_cdf_recalibration/analysis_report.md`.
**[COMPLETED 2026-07-07]** Tested whether ensemble model spread predicts the market's temperature error (delta_mu = actual_temp - market_mu_k) across 12 KXHIGH cities (1,974 events). **PARTIALLY CONFIRMED (correlation) — REJECTED (trading edge).** The spread→|delta_mu| correlation is real (pooled r=0.21, KPHL r=0.46, KBOS r=0.37) and directional bias on high-spread days is confirmed for 4 cities. But a directional-bias trading strategy fails at execution costs: -$3.14 maker PnL (p=0.670). This is the second failed delta_mu prediction approach (Tier C physical features also failed). **Recommendation**: Do not continue this specific approach. Consider spread as a regime filter for the EV pipeline instead. See `strategies/ensemble_disagreement_delta_mu/analysis_report.md`.

### Directional Bias Backtest (Prior Strategy Refinement)
**[COMPLETED 2026-07-07]** Backtested the v95 directional bias findings across 4 cities (KBOS, KNYC, KLAX, KHOU) with actual bracket prices, fills, and fees. **Hypothesis PARTIALLY REJECTED with one actionable signal.** Coastal LONG (KBOS/KNYC/KLAX buy YES) is NOT tradeable — execution costs consume the edge. **KHOU SHORT (sell YES on high-spread days) is CONFIRMED**: 21 trades, +$3.89 maker (p=0.008 perm), 90.5% WR. The asymmetry is structural: selling YES captures bid-side premium; buying YES must cross the spread. **Recommendation**: Deploy KHOU short-YES as conditional overlay on high-spread days (model_spread ≥ 6.3°F); do NOT trade the coastal LONG direction. See `strategies/model_spread_sigma_mispricing/directional_backtest/`.

### Multi-City Model Spread / Sigma Mispricing (New Direction)

### LAX KXLOWT EV Pipeline Backtest (New Direction)
**[COMPLETED 2026-07-08]** Tested the full EV pipeline on LAX KXLOWT (min temp) using T-24h prices (v93) and two ensemble configurations. **GFS+HRRR direct mean**: 212 trades, +$20.24 maker ($0.0955/trade), 14.2% WR, permutation p=0.0500 (borderline). Section C gate passes (-0.016°F). **4-model Ridge**: 228 trades, +$28.08 maker, p=0.0035, but Section C gate FAILS (MAE=3.344°F). The edge comes from structural SELL bias, not prediction skill. **Recommendation**: LAX LOWT does NOT add a strong new signal. LOWT remains a conditional overlay only. KXHIGH max-temp (13 cities, +$162.33 maker) remains the primary EV pipeline focus. See `reports/research/lax_lowt_ev_pipeline_backtest/`.

### LAX KXLOWT T-24h Data Collection (New Direction)
**[COMPLETED 2026-07-07]** Collected T-24h candlestick prices for 73 LAX KXLOWT events (438 rows, Dec 2025–Mar 2026). All 4 falsification checks passed: 100% midpoint coverage, 0 degenerate events, avg 0.08h from target. **GFS+HRRR direct mean PASSES the Section C gate** (-0.016F advantage). LAX now has T-24h data ready for EV pipeline integration. See `reports/research/lax_lowt_t24h_data_collection/`.

### HRRR Integration for MIN Temperature (New Direction)
**[COMPLETED 2026-07-08]** Added HRRR (3km CONUS) daily min temperature forecasts to the LOWT ensemble for 3 cities (KLAX, KMDW, KSFO). HRRR improves 2/3 cities (KLAX +10.1%, KSFO +9.3%) but degrades Chicago (-4.6%). Section C gate closes for **KSFO** (3-model FAIL → 4-model PASS, -0.035°F advantage). KMDW passes on 3-model alone (different OOS methodology vs v91). LAX has no T-24h market data. KSFO EV pipeline with HRRR: +$18.53 maker, 61.9% WR. **Recommendation**: deploy KSFO LOWT as conditional overlay; collect LAX T-24h data as priority. See `reports/research/hrrr_lowt_min_temp_integration/`.

### KXLOWT EV Pipeline Backtest (New Direction)
**[COMPLETED 2026-07-08]** Tested the EV pipeline on KXLOWT (min temperature) markets for Chicago (66 events) and San Francisco (60 events) using 3-model Ridge (GFS/ICON/GEM). **PARTIALLY CONFIRMED with critical caveat**: Pipeline is profitable (+$36.60 maker, 81% WR) BUT Section C gate fails for both cities (ensemble MAE > market MAE). Edge comes from bracket selection not absolute probability accuracy. Permutation test fails (p=0.996) — PnL driven by structural SELL bias more than predictive skill. **Recommendation**: Do not deploy standalone; requires HRRR integration for min temp first. See `reports/research/lowt_ev_pipeline_backtest/`.

### KXHIGH Historical Adverse Selection Analysis (New Direction)
**[COMPLETED 2026-07-08]** Tested KXHIGH maker limit order fills for adverse selection across ALL 13 gate-passing cities (179K simulated order attempts). **HYPOTHESIS STRONGLY CONFIRMED** — only 7.5% of fills show adverse midpoint movement. Net PnL: +$0.0419/trade, 92.7% positive rate. All 5 falsification criteria passed. Adverse selection concern blocking Phase 1 of market making resolved. See `reports/research/kxhigh_adverse_selection_historical/`.

### HRRR Ensemble Integration (New Direction)
**[COMPLETED 2026-07-08]** Added HRRR (3km CONUS) daily max temperature forecasts to the 4-model global ensemble. HRRR improves the ensemble for ALL 13/13 cities by an average of 0.74°F. ALL 3 previously "structurally hard" cities pass — 13/13 total. See `reports/research/hrrr_ensemble_integration/`.

### 13-City HRRR-Enhanced EV Pipeline Backtest (Prior Strategy Refinement)
**[COMPLETED 2026-07-08]** Re-ran the EV pipeline with HRRR-enhanced ensemble across ALL 13 cities. **HYPOTHESIS STRONGLY CONFIRMED** — 49% PnL increase: +$162.33 maker (vs +108.85). ALL 13/13 cities profitable. See `reports/research/ev_pipeline_backtest_hrrr13/`.

### CDF Calibration Quality for Bracket-Level EV Estimation (New Direction)
**[COMPLETED 2026-07-08]** Tested N(mu, sigma) CDF calibration across 12 cities. HYPOTHESIS FALSIFIED for absolute probability (BSS -0.211) BUT EV pipeline NOT invalidated — EV ranking robust to sigma ±50%. Edge from bracket selection.

### Mu_k Estimation Method Comparison (New Direction)
**[COMPLETED 2026-07-08]** Compared 5 methods across 1,624 events and 10 cities. Probability-weighted mean wins (1.6% MAE reduction). CDF/Gaussian fail. Recommendation: switch default to pw_mean.

## Ready Research Arcs

### 1. LAX KXLOWT T-24h Data Collection
**[COMPLETED 2026-07-07]** — See `reports/research/lax_lowt_t24h_data_collection/`. 73 events collected, GFS+HRRR direct mean passes Section C gate. Data is ready for EV pipeline integration.

### 2. Market Making — Phase 2 Live Tiny Deployment
**Question**: Can the validated KXHIGH maker strategy (no adverse selection risk) be deployed as a live tiny market maker?
**Status**: Phase 1 complete (adverse selection resolved). Phase 2 (live tiny) requires:
- Building the live trading script with hard limits
- Deploying on 1 contract/1 city/1 bracket
- 30 resolved trades validation
**Requires user authorization** for live trading — block on this.

### 4. Cross-Contract Diurnal Range Arbitrage
**Question**: Can the joint distribution of daily max (KXHIGH) and daily min (KXLOWT) be used to trade the diurnal temperature range?
**Status**: Requires both KXHIGH and KXLOWT T-24h data for the same city/date. KXHIGH is available for 13 cities. KXLOWT has T-24h for CHI and SFO only. This direction requires more cross-city data before it's testable.

### 5. LIVE Paper Trading Deployment
**Question**: Should the validated KXHIGH EV pipeline be deployed as a paper trading strategy?
**Status**: The KXHIGH EV pipeline is validated across 13 cities (+$162.33 maker, +$99.69 taker, all falsification checks passed). A paper trading implementation would demonstrate live feasibility. Requires user authorization.

### 6. Phase 3: Model-Level Bias Features → Market Misprediction (Model Error Decomposition)
**Question**: Do individual model bias features (which model is most wrong, bias direction, regime cell) predict the market's delta_mu beyond what the ensemble mean error already explains?
**Status**: **[COMPLETED 2026-07-08]** — Main hypothesis rejected (H1+H2+H3 negative R² for all cities). H2 (sign agreement) works for KATL/KMIA. KSFO Full Features shows +0.1225 R² improvement. See `reports/research/model_error_decomposition/phase3_delta_mu/`.

### 7. Prior Strategy Revival Only With New Evidence
**Gate**: Before touching code, state the exact new evidence or mechanism.

## Do Not Revisit List

(Unchanged — see previous NEXT_ACTIONS.md for full list. Key additions:)
- **Quantile mapping / distributional post-processing for rolling Ridge ensemble** — v118 HYPOTHESIS FALSIFIED. Rolling Ridge (120d) already captures all distributional structure. QM degrades MAE by -0.07°F (0/13 cities). See `reports/research/quantile_mapping_calibration/`.
- **Rolling bias correction for rolling Ridge ensemble** — Redundant. The v103 finding (+$14.84) was specific to the static ensemble. With 120d rolling Ridge, bias correction adds -0.002°F MAE. Skip it.
- **KXLOWT EV pipeline standalone deployment** — NOT recommended without HRRR min-temp integration first. Permutation test fails.
- **KMDW LOWT standalone** — 48% WR, near-random. Do not deploy standalone.
- **KSFO LOWT with HRRR** is the only LOWT configuration with verified Section C gate passing. Recommended for conditional overlay deployment.
- **LAX LOWT T-24h data gap** — NOW RESOLVED. LAX joins KSFO as LOWT cities with T-24h data and verified Section C gate pass (GFS+HRRR direct mean). LAX has the most LOWT events and 3 of 4 monthly periods show ensemble advantage.
- **LAX LOWT EV pipeline standalone** — Do NOT deploy. Permutation test borderline (p=0.0500), 14.2% WR, edge from structural SELL bias not prediction skill. LAX LOWT does not add a strong new signal to the LOWT pipeline.
- **Delta_mu prediction with linear models on static features** — Rejected. Two prior attempts (Tier C physical, model-spread) showed 0% improvement. Temporal features + tree-based models (XGBoost) found real but weak signal for KLAX (R²=+0.505).
- **Delta_mu prediction with standalone signal families** — Three independent attempts (error persistence v103, hourly gap v107, model bias Phase 3) all failed standalone. HOWEVER, **multi-signal fusion (v111) passes all 4 falsification criteria** — $+99 pooled PnL. Delta_mu prediction is revived as a fused overlay. See `reports/research/multi_signal_delta_mu_fusion/`.
