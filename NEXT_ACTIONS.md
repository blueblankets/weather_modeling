# Next Actions

This file is the research queue for autonomous workers. It exists to prevent the loop from drifting into operational monitoring.

## Exploration Policy

Default mode is **New Direction**. A worker should prefer a new research direction unless `LOOP_STATE.md`, `NEXT_ACTIONS.md`, or a strategy log identifies a specific new evidence trigger for refining an existing strategy.

At least two of every three supervisor-created research arcs should be new-direction or cross-strategy exploration.

## Deep Research Gate

Before writing code, running a backtest, or refreshing live EV, the worker must produce a short research brief in the relevant strategy/report/resource path.

## Non-Negotiable Loop Rule

Workers must not create successor Kanban tasks.

## Do Not Revisit List

(Unchanged — see previous NEXT_ACTIONS.md for full list. Key additions:)

- **Intraday fresh-forecast price adjustment (model-update underreaction)** — HYPOTHESIS FALSIFIED in v145. Tested both ensemble hourly deltas (Phase 1) and HRRR daily-max fresh forecasts (Phase 2). 0/13 cities show any correlation between model updates and bracket price changes. The market does not systematically underreact to fresh model forecasts. Direction match rate 0.4177 (below 0.5). Do NOT revisit.

## Operational Items To Ignore As Research Targets

- Jul 7 settlement capture and PnL reconciliation.
- Jul 9+ event availability checks.
- Re-running the same live EV scan.
- Paper-trade status checks.
- Peak-heating watches.

|## Recently Completed Research

|||||
|||||||||### H2 Revisited: ASOS 1-Minute Observation Lag (Prior Strategy Refinement)
|||||**[COMPLETED 2026-07-12]** Tested whether KXHIGH market lags actual 1-minute ASOS temperature observations. Used proper data (IEM ASOS 1-min archive + Kalshi 1-min merged candles) across all 13 core cities.

#### Key findings
1. **Phase 1 (Cross-correlation)**: All |r| < 0.01 at all lags for all 13 cities. Essentially zero correlation between ASOS dT and bracket price changes.
2. **Phase 2 (Spike events)**: Mean price adjustment after ASOS warming spikes: -0.019 to +0.007 cents. Not economically meaningful.
3. **Phase 3 (Trading rule)**: -$262.80 on 8,532 trades. All 13 cities negative. **HYPOTHESIS FALSIFIED.**
4. **H2 is now tested with proper data and FALSIFIED.** The v132 result stands: the market does not underreact to temperature observations.

#### Files produced
- `reports/research/h2_asos_observation_lag/` — Full research directory
- `scripts/research/h2_asos_observation_lag.py` — 4-phase analysis pipeline
- `reports/research/h2_asos_observation_lag/asos_1min_data/` — Raw ASOS 1-min data for 13 cities

### v146: Mid-Day Convergence Momentum — Intraday EV Extension via Convergence Riding (New Direction)

#### Key findings
1. **Only T-9h works** — price momentum (biggest increase T-24h→T-9h) identifies the eventual winner 77% of the time
2. **Per-trade edge is 1.1¢** — too small for capital-efficient standalone strategy
3. **All C1-C5 falsification criteria pass** — signal is statistically robust but economically marginal
4. **Highest remaining intraday priority**: Revisit H2 (METAR spike trading) with proper 1-5 minute ASOS/IEM data

#### Files produced
- `reports/research/settlement_time_convergence/` — Full research directory
- `scripts/research/midday_momentum_final.py` — Final analysis script

|||
|||||||### v145: Intraday Model-Update Price Adjustment (Model-Update Underreaction)
|||**[COMPLETED 2026-07-12]** New Direction — tested whether fresh NWP model runs (HRRR hourly, GFS 4x daily) produce systematic bracket price adjustments.
|||
|||#### Key findings
||1. **HYPOTHESIS FALSIFIED** — Ensembles hourly data (Phase 1): 0/6 cities show significant price adjustment after model updates. Mean Pearson r=0.0014. Direction match rate 0.331.
||2. **HRRR daily-max fresh forecast (Phase 2)**: 0/13 cities show any price response. Overall direction match 0.4177 (BELOW 0.5), Pearson r=-0.0039, binomial p=1.0000.
||3. **Even the largest HRRR deltas (>10°F) produce no price response.** Direction match rate DECREASES with larger delta magnitude.
||4. **Root cause**: Market prices are trade-flow driven, not model-driven. HRRR/GFS data is freely available — prices already reflect model info before retail-accessible update windows. The diurnal cycle dominates ensemble hourly data, not model update signals.
||5. **Closes an entire class of intraday strategies**: any approach based on "wait for fresh model data, then trade stale price" is unlikely to work.
||
|||#### Recommendation
|||Intraday fresh-forecast price adjustment added to Do Not Revisit. The remaining untested intraday directions are: (1) ASOS 1-5 min actual temperature observation lag — H2 was tested with wrong data (hourly IFS) and needs proper IEM/ASOS data; (2) settlement-time convergence bias; (3) cross-bracket relative-value arbitrage.
||
|||#### Files produced
||- `reports/research/intraday_model_update_price_adjustment/` — Full research directory with brief, source register, analysis report, and data
||- `scripts/research/intraday_model_update_price_adjustment.py` — Phase 1: ensemble hourly delta analysis
||- `scripts/research/intraday_model_update_hhrr_analysis.py` — Phase 2: HRRR daily-max fresh forecast analysis
|
||
||### v144: HRRR Integration for Non-Core KXHIGH Cities (New Direction)
|**[COMPLETED 2026-07-12]** Tested 3-model (GFS+ICON+HRRR) vs 2-model (GFS+ICON) for 7 non-core cities.
|MAE improves 5/7 cities (best: KSAT +12.5%, KLAS +10.9%), sigma reduces for all 7.
|PnL does NOT improve — reverted to 2-model. Durable research artifact: HRRR data, scripts, analysis.
|All 5 falsification criteria PASS.
|
|||### v143: Fee Sensitivity Test — C5 PASSES (Prior Strategy Refinement)
||**[COMPLETED 2026-07-12]** Closed the last deferred falsification gate. All ±20% fee variation levels profitable. **All 5 criteria now pass — pipeline fully validated.**
||
||#### Key findings
||1. **C5 PASSES** — All fee levels profitable ($156.41 to $157.16). Fee slope +$1.87 per 100%.
||2. **Taker execution still profitable**: $134.99 at baseline fees.
||3. **Pipeline fully validated**: C1 paired permutation PASS, C2 13/13 PASS, C3 19.2% PASS, C4 all placebos PASS, C5 fee sensitivity PASS.
||
||#### Files produced
||- `scripts/research/fee_sensitivity_test.py` — Standalone fee sensitivity script
||- `reports/research/unified_ev_pipeline/research_brief_c5_fee_sensitivity.md` — 10 sources
||- `reports/research/unified_ev_pipeline/fee_sensitivity_results.json` — C5 json results
||- `reports/research/unified_ev_pipeline/fee_sensitivity_report.md` — C5 report
||- `reports/research/unified_ev_pipeline/analysis_report.md` — Updated
||- `strategies/weather_modeling/unified_ev_pipeline/status.md` — Updated
||- `strategies/weather_modeling/unified_ev_pipeline/experiment_log.md` — Updated
|
|(The remainder of the prior completed research list is unchanged — see prior NEXT_ACTIONS.md for v142 through earliest cycles.)

|## Ready Research Arcs

### 1. v146: Mid-Day Convergence Momentum
**[COMPLETED 2026-07-12 — New Direction]** Statistically significant but per-trade edge is 1.1¢. Does NOT solve intraday EV extension at scale. The T-9h momentum signal (buy YES on bracket with biggest price increase T-24h→T-9h) passes all C1-C5 falsification criteria.

### 2. Intraday Fresh-Forecast Price Adjustment
**[FALSIFIED 2026-07-12 — v145]** The market does NOT systematically underreact to fresh model forecasts (HRRR, GFS). Both ensemble hourly and HRRR daily-max tests show zero correlation with bracket price changes. Do NOT revisit.

### 3. Probability Calibration for Unified EV Pipeline
**[COMPLETED 2026-07-12 — v142+v143]** Global isotonic regression calibration + fee sensitivity test. **All 5 falsification criteria pass. Pipeline is fully statistically validated.**

### 4. LAX KXLOWT T-24h Data Collection
**[COMPLETED 2026-07-07]** — See `reports/research/lax_lowt_t24h_data_collection/`. 73 events collected, GFS+HRRR direct mean passes Section C gate. Data is ready for EV pipeline integration.

### 5. Market Making — Phase 2 Live Tiny Deployment
**Question**: Can the validated KXHIGH maker strategy (no adverse selection risk) be deployed as a live tiny market maker?
**Status**: Phase 1 complete (adverse selection resolved). Phase 2 (live tiny) requires:
- Building the live trading script with hard limits
- Deploying on 1 contract/1 city/1 bracket
- 30 resolved trades validation
**Requires user authorization** for live trading — block on this.

### 6. Cross-Contract Diurnal Range Arbitrage
**Question**: Can the joint distribution of daily max (KXHIGH) and daily min (KXLOWT) be used to trade the diurnal temperature range?
**Status**: Requires both KXHIGH and KXLOWT T-24h data for the same city/date. KXHIGH is available for 13 cities. KXLOWT has T-24h for CHI and SFO only. This direction requires more cross-city data before it's testable.

### 7. LIVE Paper Trading Deployment
**Question**: Should the validated KXHIGH EV pipeline be deployed as a paper trading strategy?
**Status**: Pipeline at $156.77 with 13/13 cities profitable. Pipeline passes all 5 falsification criteria. **Requires user authorization** for paper deployment.

### 8. Intraday Observation-Lag Trading (H2 Revisited with Proper 1-min Data)
**[FALSIFIED 2026-07-12 — H2 Revisited]** The KXHIGH market does NOT lag 1-minute ASOS temperature observations. Cross-correlation r<0.01 at all lags. -$262.80 on 8,532 trades across 13 cities. Do NOT revisit H2 for core KXHIGH cities.

### 9. Settlement-Time Convergence Trading
**[COMPLETED 2026-07-12 — v146]** Tested across 18 cities using 2,973 events. Found: (a) market is 97% accurate at T-3h, so final-hours strategy dead end; (b) T-9h momentum signal is statistically significant ($33.10 PnL, 76.6% WR) but per-trade edge is only 1.1¢; (c) does NOT solve intraday EV extension at scale. See `reports/research/settlement_time_convergence/`.

### 10. Prior Strategy Revival Only With New Evidence
**Gate**: Before touching code, state the exact new evidence or mechanism.

## Do Not Revisit List

(Unchanged — see previous NEXT_ACTIONS.md for full list. Key additions:)

|- **H2 Revisited: ASOS 1-minute observation lag — **[FALSIFIED 2026-07-12]** Cross-correlation r<0.01 at all lags across all 13 cities. -$262.80 on 8,532 trades. Neither v132 (hourly IFS) nor this retest (1-min ASOS) find any evidence. Do NOT revisit H2 for core KXHIGH cities.
|- **Intraday fresh-forecast price adjustment (model-update underreaction)** — **[FALSIFIED v145]** 0/13 cities show any correlation between model updates (HRRR or ensemble hourly) and bracket price adjustments. Direction match rate 0.4177 (below 0.5). Do NOT revisit.
|- **Mid-day momentum convergence-riding (v146)** — Statistically significant but per-trade edge is 1.1¢. Does NOT solve intraday EV extension at scale. The T-9h signal is real but too small for capital-efficient use. Do NOT revisit as a standalone strategy.
- **Intraday fresh-forecast bracket selection (H1/v131)** — Already Do Not Revisit.
- **Unified EV pipeline probability calibration** — **[COMPLETED v142]** Global isotonic regression works. Calibration gap reduced from +0.131 to +0.004. Do NOT revisit.
- **Unified EV pipeline C5 fee sensitivity** — **[COMPLETED v143]** All ±20% fee variation levels profitable. Pipeline fully validated. Do NOT revisit.
- **p_hit threshold filter for unified EV pipeline** — TESTED AND REMOVED in v141. Made random-outcomes worse (p=1.0000). Do NOT attempt. Replaced by isotonic calibration (v142).
- **Delta_mu fusion overlay for unified pipeline (v136)** — HYPOTHESIS NOT CONFIRMED. Overlay destroys -$26.94 (-22.7%). Do NOT deploy. Do NOT revisit.
- **Volume tiebreaker overlay for unified pipeline (v137)** — HYPOTHESIS NOT CONFIRMED. Overlay destroys -$25.00 (-21.1%). Do NOT deploy. Do NOT revisit.
- **Information-void market making for KXHIGH (v134)** — HYPOTHESIS CONFIRMED but small effect. Use as maker pre-filter, not standalone strategy. Does NOT solve intraday EV extension gap.
- **Intraday fresh HRRR forecast substitution for KXHIGH EV pipeline (v131)** — HYPOTHESIS NOT CONFIRMED. Bracket selection changes for only 1.0% of events. Do NOT deploy.
- **Neural network (MLP) temperature prediction from ensemble means (v130)** — HYPOTHESIS FALSIFIED. 0/13 cities improve. Do NOT pursue NN for this task.
- **Regime-aware model exclusion for rolling Ridge ensemble (v129)** — HYPOTHESIS NOT CONFIRMED. Fourth consecutive regime-conditional approach to fail. Direction exhausted.
- **Regime-conditional per-model input correction for rolling Ridge ensemble (v128)** — HYPOTHESIS NOT CONFIRMED. Rolling Ridge already captures regime info through weight adaptation.
- **Sigma-based KXHIGH market making (v127)** — PARTIALLY CONFIRMED but narrow. Only DEN/LAX usable. Does NOT solve 100bps barrier.
- **Static ECDF (all-history) for EV pipeline** — SUPERSEDED by rolling ECDF (v126, +$45.50).
- **Quantile mapping / distributional post-processing for rolling Ridge (v118)** — FALSIFIED. Rolling Ridge already captures all distributional structure.
- **KXLOWT EV pipeline standalone deployment** — NOT recommended without HRRR min-temp integration first.
- **KXRAIN monthly EV pipeline** — Market roughly efficient, data-limited. Do NOT pursue. CLI vs ICAO resolved as positive artifact.
