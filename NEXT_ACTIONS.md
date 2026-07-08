# Next Actions

This file is the research queue for autonomous workers. It exists to prevent the loop from drifting into operational monitoring.

## Exploration Policy

Default mode is **New Direction**. A worker should prefer a new research direction unless `LOOP_STATE.md`, `NEXT_ACTIONS.md`, or a strategy log identifies a specific new evidence trigger for refining an existing strategy.

At least two of every three supervisor-created research arcs should be new-direction or cross-strategy exploration. Prior-strategy refinement is allowed, but it must start by naming the new evidence, mechanism, dataset, market regime, or failed assumption that justifies returning to the old strategy.

Valid research modes:
- New Direction: investigate a materially different market, weather mechanism, data source, city regime, or execution question.
- Prior Strategy Refinement: improve an active strategy using a new mechanism, feature, validation method, or failure analysis.
- Strategy Revival: reopen a rejected or weak strategy only when there is new evidence that could change the prior conclusion.

## Deep Research Gate

Before writing code, running a backtest, or refreshing live EV, the worker must produce a short research brief in the relevant strategy/report/resource path. The brief must include:
- Hypothesis in one sentence.
- Mechanism explaining why the edge could exist.
- Prior repo artifacts consulted, with at least three files or datasets named.
- A source register meeting the mode-specific quota.
- Falsification criteria.
- Data plan, leakage risks, validation split, execution constraints.

A cycle is too shallow if it only checks current prices, reruns a live EV scan, updates a paper-trade status, or reports that an existing signal is unchanged.

## Non-Negotiable Loop Rule

Workers must not create successor Kanban tasks. A worker should finish one coherent research arc inside its own task, then mark that task done.

## Operational Items To Ignore As Research Targets

- Jul 7 settlement capture and PnL reconciliation.
- Jul 9+ event availability checks.
- Re-running the same live EV scan.
- Paper-trade status checks.
- Peak-heating watches.

## Recently Completed Research

### KXHIGH Historical Adverse Selection Analysis (New Direction)
**[COMPLETED 2026-07-08]** Tested whether KXHIGH maker limit order fills suffer from adverse selection across ALL 13 gate-passing cities using 1-minute merged OHLC data (179K simulated maker order attempts). **HYPOTHESIS STRONGLY CONFIRMED** — only 7.5% of fills show adverse midpoint movement. Net PnL: +$0.0419/trade, 92.7% positive rate. All 5 falsification criteria passed. Model update windows are NOT more toxic (7.3% vs 7.5%). The adverse selection concern blocking Phase 1 of market making is resolved. See `reports/research/kxhigh_adverse_selection_historical/`.

### HRRR Ensemble Integration (New Direction)
**[COMPLETED 2026-07-08]** Added HRRR (3km CONUS) daily max temperature forecasts to the 4-model global ensemble. HRRR improves the ensemble for ALL 13/13 cities by an average of 0.74°F. ALL 3 previously "structurally hard" cities (KPHL, KORD, KDEN) now pass the Section C gate — 13/13 cities total. Key: KDEN 3.068F→1.242F (-1.827F), KORD 2.229F→1.186F (-1.044F), KPHL 1.801F→1.043F (-0.758F). The "structurally hard" conclusion was a data-resolution problem, not a fundamental limitation. See `reports/research/hrrr_ensemble_integration/`.

### 13-City HRRR-Enhanced EV Pipeline Backtest (Prior Strategy Refinement)
**[COMPLETED 2026-07-08]** Re-ran the validated EV pipeline backtest with HRRR-enhanced ensemble predictions across ALL 13 gate-passing cities. **HYPOTHESIS STRONGLY CONFIRMED** — 49% PnL increase over original 10-city 4-model baseline: +$162.33 maker (vs +108.85). ALL 13/13 cities profitable (was 8/10). Previously losing cities turned: KHOU -$5.48 → +$2.71, KSEA -$0.65 → +$3.41. New cities: KPHL +$12.63, KMDW +$10.13, KDEN +$5.01. HRRR blend beats Ridge-only by +$33.48 (+26%) on same trades. See `reports/research/ev_pipeline_backtest_hrrr13/`.

### CDF Calibration Quality for Bracket-Level EV Estimation (New Direction)
**[COMPLETED 2026-07-08]** Tested whether the EV pipeline's N(mu, sigma) CDF-based bracket probability estimates are well-calibrated across 12 gate-passing cities using Ridge-calibrated ensemble predictions from ECMWF archive data. **HYPOTHESIS FALSIFIED for absolute probability** — Brier Skill Score -0.211, only 1/12 cities pass calibration checks. **BUT: EV pipeline NOT invalidated** — EV ranking is robust to sigma ±50% (0.0% of events change ranking). The edge comes from correct bracket selection via relative EV comparison, not accurate absolute probability estimation. No pipeline changes needed. See `reports/research/ev_cdf_calibration/`.

### Mu_k Estimation Method Comparison (New Direction)
**[COMPLETED 2026-07-08]** Compared 5 methods for estimating market-implied temperature (mu_k) from T-24h KXHIGH bracket prices across 1,624 events and 10 gate-passing cities. **PARTIALLY CONFIRMED** — probability-weighted mean reduces market MAE by 1.6% overall (5/10 cities improve). CDF interpolation and Gaussian fitting fail (6-bracket resolution too coarse). All 10 cities still pass the Section C gate regardless of method — ensemble advantage robust to mu_k estimation. **Recommendation**: Switch default mu_k to probability-weighted mean. See `reports/research/mu_k_estimation_improvement/`.

### EV Pipeline + Intraday Exit Timing (New Direction)
**[COMPLETED 2026-07-07]** Tested whether combining EV pipeline bracket selection with T-8h→T-1h intraday exit produces better PnL. **HYPOTHESIS FALSIFIED** — Combined PnL is $20.37 (81% less than EV hold-to-settlement baseline of $109.50). The EV signal decays over the day — EV-identified brackets are cheapest at T-24h and already priced in by T-8h. Key finding: EV pipeline and drift strategy identify DIFFERENT brackets and should run as separate orthogonal strategies. See `reports/research/ev_pipeline_intraday_exit/`.

### EV Pipeline Historical Backtest (New Direction)
**[COMPLETED 2026-07-07]** Full historical backtest of the Section C EV pipeline across all 10 gate-passing cities (Jan-Jun 2026). **HYPOTHESIS CONFIRMED** — Total maker PnL: +$108.85 (2,057 trades), taker PnL: +$66.22 (2,233 trades). 8/10 cities profitable. KLAX strongest ($0.1306/trade, 74.2% WR). All 6 falsification criteria survived. The EV pipeline is validated as a tradeable strategy for KXHIGH markets. See `reports/research/ev_pipeline_backtest/`.

**Key insight**: Even taker execution (paying full spread + 0.55¢ fee) is profitable — the signal is strong enough to withstand realistic execution costs.

**Next steps**: Incorporate SAFE features, OM features for KSEA/KSFO, intraday exit simulation, multi-contract scaling analysis.

### Pre-Event Drift Trading Strategy — PnL Simulation (New Direction)
**[COMPLETED 2026-07-07]** Turned the confirmed pre-event drift phenomenon (v81) into a tradeable strategy. Key finding: hold-to-settlement is NOT profitable (entry price premium kills it), but the T-8h→T-1h exit strategy with maker execution IS consistently profitable across all 10 cities: +$73.84 total, +$0.0465/trade, 1,589 trades. Drift is persistent throughout the day — the bracket that drifts up early keeps drifting up until settlement approach. See `reports/research/pre_event_drift_trading/`.

### Pre-Event Price Drift Detection (New Direction)
**[COMPLETED 2026-07-08]** New Direction — tested whether KXHIGH bracket prices drift systematically toward the eventual settlement outcome during the trading day. Confirmed across ALL 10 gate-passing cities: the bracket with maximum positive drift is the correct bracket 41-63% of the time vs 16.7% expected by chance (6 brackets). All p < 10⁻⁶. Signal is present from T-8h (not dependent on model-update accumulation). Mean drift of correct bracket = $0.536, incorrect = -$0.046. Coastal cities outperform (KLAX: 63.4%, KSFO: 63.3%, KHOU: 61.0%). See `reports/research/pre_event_price_drift/`.

### KDEN Wind-Direction Bias Correction as Engineered Feature
**[COMPLETED 2026-07-07]** New Direction — tested whether wind-direction quadrant features can close KDEN's Section C gate. Wind features reduce MAE by 10.4% (0.32F) but 0.85F structural gap remains. Post-hoc additive correction (Phase 2, +18.3%) is more effective than Ridge-integrated features (+10.4%). HYPOTHESIS FALSIFIED — KDEN deferred. See `reports/research/kden_wind_correction_deployment/`.

|### Individual Model Component Analysis for Ensemble Skill
**[COMPLETED 2026-07-07]** New Direction — tested whether equal-weight ensemble (model_mean) is suboptimal vs per-city best-model selection. GFS dominates 10/13 cities (avg improvement +0.29°F, p<0.10 in 12/13). ECMWF IFS is the WORST model for 7/13 CONUS cities — despite higher resolution. Production Ridge coefficients already handle GFS dominance (KLAX: 97% GFS weight). Direction CLOSED — no production changes needed. See `reports/research/individual_model_skill_analysis/`.

### Multi-City Volatility Curve Trade Expansion
**[COMPLETED 2026-07-07]** 19-city replication of the Buy R1, Sell R3+ volatility curve trade. Sigma overpricing confirmed in 14/19 cities. HOU significant at trade PnL level (Sharpe +3.26, p=0.046). 5-city coastal/desert cluster averages +0.92 maker Sharpe. Continental cities show no overpricing — clear climate regime pattern. See `reports/research/volatility_curve_multi_city/`.

### Cross-Strategy Calibration & Ranking
**[COMPLETED 2026-07-07]** See `reports/research/cross_strategy_calibration/`.

### Station Settlement Mechanics Phase 2
**[COMPLETED 2026-07-07]** 13-city wind-direction bias analysis complete. KDEN bias correction actionable (+18.3% OOS). See `reports/research/station_settlement_mechanics/`.

### Precipitation Markets — Phase 2 (Rain Overpricing Validation)
**[COMPLETED 2026-07-07]** 18.2% overpricing confirmed across 33 KXRAINNYC daily events at $0.98+. June strongest (28.6% overpricing). Low-price accuracy 100% (30/30). BUT: KXRAINNYC is the only daily rain market — no scalability. Monthly markets use threshold brackets (not binary) with no settled data yet. Trade simulation: +$0.154/taker share EV.

Key limitation: the overpricing pattern is confirmed and positive-EV but confined to a single daily market. Monthly rain markets are structurally different and can't be validated with the same methodology.

See `strategies/precipitation_edge/status.md` and `reports/research/precipitation_markets/phase2_results/`.

## Ready Research Arcs

### 1. GFS vs Market Disagreement — Automated Deployment (COMPLETED 2026-07-07)

**[COMPLETED 2026-07-07]** Cron job `gfs-vs-market-daily-signal` deployed. Runs daily at 14:00 PST. Script: `scripts/research/live_signal_monitor.py`. Output: `reports/research/live_signal_monitor/signal_{timestamp}.json`.

**During deployment**: Live scan found 1 combined actionable signal (KBOS: -2.85F disc, Buy YES 76-77F cool). Ridge signals on KATL (+2.74F) and KDCA (+1.52F) sub-threshold.

**Post-deployment recommendation**: After 30 days, compare signal frequency and accuracy against actual settlements. Consider adding delivery notification for Telegram/Discord.

### 2. KDEN Wind-Direction Bias Correction Deployment

**[COMPLETED 2026-07-07]** Tested and resolved. Wind-direction bias correction as engineered Ridge feature reduces KDEN MAE by 10.4% (+0.32F) but remaining gate gap is 0.85F — structural. Post-hoc additive correction (Phase 2) is better (+18.3% OOS) but still leaves ~0.46F gap.

|**Result**: Do NOT deploy as standalone. KDEN confirmed structurally hard for 4-model ensemble. **SUPERSEDED** by HRRR integration (2026-07-08) — the 5-model+HRRR ensemble closes the gate (MAE 1.242F vs market 1.928F, +0.686F advantage).

**Lessons learned**:
- Ridge regularization shrinks wind-quadrant features compared to post-hoc additive correction
- Post-hoc bias correction is more effective than Ridge-integrated features for this problem
- Daily wind direction captures only ~12% of KDEN residual variance; 88% comes from unresolved mesoscale physics
- KDEN joins KORD and KPHL as deferred — all 3 structurally hard

### 3. Multi-City Volatility Curve Trade Expansion
**[COMPLETED 2026-07-07]** See `reports/research/volatility_curve_multi_city/`.

**Result**: PARTIALLY SUPPORTED. Sigma overpricing confirmed in 14/19 cities. HOU significant at trade PnL level (Sharpe +3.26, p=0.046). Coastal/desert cluster (HOU, LA, LV, MIA, PHX) averages +0.92 maker Sharpe. Continental cities show no edge.

**Next step**: Conditional strategy (low-sigma days) + multi-city portfolio construction to reduce variance. HOU live tiny deployment possible.

### 4. Forecast Assimilation — Price-Following Data Analysis

**Question**: After 14+ days of continuous intraday price + forecast data collection, does the market price incorporate fresher NWP model data within the first hour?

**Status**: **Phase 3 COMPLETED 2026-07-08 — Hypothesis CONFIRMED using merged 1-minute data across all 10 gate-passing cities.** Price changes after model temperature updates are 1.4-2.6x the null distribution. 38/40 city × lookahead combinations significant.

**Phase 2 backtest**: fresher data 42-71% more accurate (confirmed earlier).

**Phase 3 direct test**: merged 1-min KXHIGH data shows statistically significant midpoint change within 5-60 minutes of model temp changes. Effect is robust across coastal, continental, and transition cities.

**Live collector deployed**: cron `forecast-assimilation-collector` running every 60 minutes for 7 gate-passing cities.

**Next**: Model-specific breakdown, hour-of-day analysis, bracket depth filtering, LOWT replication.

### 6. Prior Strategy Revival Only With New Evidence

**Gate**: Before touching code, state the exact new evidence or mechanism. If the only reason is "check again," do not revive it.

## Do Not Revisit List

1. **delta_mu prediction with Tier C features** (weather_model_error_lax_t24h) — Lasso zeroes all features. Dead.
2. **R4+ deep tail selling** (r4plus_deep_tail_characterization) — 12.1% fillability, structural blocker.
3. **Tree-based models for temperature prediction** (GBM/XGB/LightGBM in weather_modeling) — Ridge4 wins 11/13 cities.
|4. **KPHL/KORD/KDEN ensemble improvement** — All 3 confirmed structurally hard with 4-model ensemble. HRRR integration (2026-07-08) reopens all 3 — now passing the gate with 5-model+HRRR ensemble. Original conclusion still valid for 4-model-only ensemble but superseded by HRRR integration.
5. **Empty/superseded folders** — never started or superseded by active strategies.
6. **Precipitation markets (Edge A + Phase 2)** — Edge A FALSIFIED (GFS vs market no tradeable signal). Phase 2 PARTIALLY SUPPORTED (18.2% overpricing, N=33) but single-market (KXRAINNYC only daily rain market). Monthly markets use threshold brackets — different structure. Full precipitation arc complete.
7. **Individual model component analysis / per-model weighting search** — COMPLETED AND CLOSED 2026-07-07. GFS beats ensemble in 12/13 cities. Production Ridge already handles this optimally. No further work on equal-weight ensemble improvement.
|8. **ECMWF IFS for CONUS temperature prediction** — SYSTEMATICALLY WORSE than GFS for 7/13 CONUS cities. Despite higher resolution (9km vs 13km), ECMWF underperforms GFS for US temperature. Do not increase ECMWF weight in the ensemble. (Note: HRRR integration at 3km is a different resolution class and should be preferred.)
9. **KDEN wind-direction bias correction as Ridge feature** — COMPLETED AND FALSIFIED 2026-07-07. Wind features reduce MAE by 10.4% but 0.85F structural gap remains. Post-hoc additive correction is better (+18.3%) but still insufficient (~0.46F gap). KDEN deferred — superseded by HRRR integration (2026-07-08) which closes the gate with 5-model+HRRR ensemble.
10. **Model-specific market assimilation (GFS vs ICON vs GEM)** — COMPLETED AND CLOSED 2026-07-08. Per-model Δ-correlation is zero (ρ=0.0003). No single model drives KXHIGH prices at 1-min resolution. Direction closed due to structural data limitation (all models update at identical merged-data timestamps). Do not revisit without sub-minute per-model timestamp data.
11. **CDF Interpolation / Gaussian fitting for mu_k estimation from T-24h bracket prices** — COMPLETED AND FAILED 2026-07-08. Both methods produce MAE 3-5x worse than baseline mu_k (CDF: MAE=5.01F, Gaussian: MAE=7.04F). Root cause: 6-bracket resolution (5°F intervals) provides insufficient granularity for CDF fitting. Multi-modal likelihood with only 6 data points. Probability-weighted mean is the only robust multi-bracket method.
