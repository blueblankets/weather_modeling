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

- **p_hit threshold filter for unified EV pipeline** — TESTED AND REMOVED in v141. The p_hit threshold (≥0.15) was expected to fix the random-outcomes placebo but instead made it WORSE (p=1.0000 vs prior p=0.072). Root cause: non-core overconfidence is the calibration issue, not trade count. Filtering low-p_hit trades concentrates on the most overconfident non-core trades. Use Platt scaling / isotonic regression instead.

## Operational Items To Ignore As Research Targets

- Jul 7 settlement capture and PnL reconciliation.
- Jul 9+ event availability checks.
- Re-running the same live EV scan.
- Paper-trade status checks.
- Peak-heating watches.

### Recently Completed Research
|||
||||### v144: HRRR Integration for Non-Core KXHIGH Cities (New Direction)
|||**[COMPLETED 2026-07-12]** Tested 3-model (GFS+ICON+HRRR) ensemble for 7 non-core cities.
|||MAE improves 5/7 cities (best: KSAT +12.5%, KLAS +10.9%), sigma reduces for all 7.
|||PnL does NOT improve — reverted to 2-model. Durable research artifact: HRRR data, scripts, analysis.
|||All 5 falsification criteria PASS.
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
||
||### v142: Non-Core Probability Calibration — ALL PLACEBOS PASS (Prior Strategy Refinement)
|**[COMPLETED 2026-07-12]** Applied global isotonic regression calibration to non-core Gaussian CDF p_hit values. **All falsification criteria pass for the first time** in the unified pipeline.
|
|#### Key findings
|1. **Calibration gap reduced from +0.131 to +0.004** — non-core calibrated p_hit (0.268) now matches actual WR (0.264).
|2. **Random-outcomes placebo FIXED** — p=0.0000 (was p=1.0000 in v141). All 4 placebos pass.
|3. **$156.77 PnL**, 747 trades, 37.9% WR, 13/13 cities profitable. PnL reduced -10.4% from v141.
|4. **Training on pipeline's own selected trades is essential** — previous attempts using all-bracket or synthetic-bracket training failed.
|5. **Core cities unaffected** — 425 trades, $105.30 PnL (unchanged).
|
|#### Recommendation
|**Pipeline is now statistically validated.** Fee sensitivity test next, then paper trading discussion.
|
|#### Files produced
|- `scripts/research/ev_pipeline_unified.py` — Calibration module + two-pass main
|- `reports/research/unified_ev_pipeline/research_brief_calibration_fix.md` — 15 sources
|- `reports/research/unified_ev_pipeline/source_register_calibration_fix.md` — 15 sources
|- `reports/research/unified_ev_pipeline/analysis_report.md` — Updated
|- `strategies/weather_modeling/unified_ev_pipeline/status.md` — Updated
|- `strategies/weather_modeling/unified_ev_pipeline/experiment_log.md` — Updated

### v140: KXRAIN Monthly Phase 2 — CLI Station Validation + Market Efficiency Check (Prior Strategy Refinement)
**[COMPLETED 2026-07-12]** Extended KXRAIN Phase 1 with settled market data collection (134 markets across 10 series) and CLI vs ICAO station validation (10 cities × 30 months).

#### Key findings
1. **CLI vs ICAO station data are IDENTICAL** — 0/300 city-months show any difference > 0.01in. The critical blocker from Phase 1 is RESOLVED. ACIS airport data IS valid for KXRAIN backtesting.
2. **KXRAIN monthly markets are near-efficient**: 56.7% accuracy, $9.00 gross PnL on 134 markets.
3. **>1in threshold structurally overpriced** (20% accuracy), >7in well-calibrated (83.3%).
4. **Only 2 months of settled data available** — insufficient for any statistical conclusion.

#### Recommendation
**Do NOT pursue KXRAIN monthly EV pipeline.** The monthly market is roughly efficient and data-limited. The CLI vs ICAO station equivalence is a durable positive finding that benefits any future precipitation research. See `reports/research/kxrain_monthly_precipitation/phase2_analysis.md`.

#### Files produced
- `scripts/data/collect_kxrain_monthly.py` — KXRAIN data collector
- `scripts/data/validate_cli_icao_stations.py` — CLI vs ICAO station validation
- `data/precipitation/kxrain_monthly_all.csv` — 134 settled markets
- `data/precipitation/kxrain_monthly_analysis.csv` — Detailed analysis
- `reports/research/kxrain_monthly_precipitation/phase2_analysis.md`

### v139: KXRAIN Monthly Precipitation Markets — Phase 1 (New Direction)
**[COMPLETED 2026-07-12]** First systematic exploration of Kalshi KXRAIN monthly total precipitation markets. 12 series, ~60 threshold contracts, $220K total volume. ACIS pcpn validated (923 rows, 20 cities). GFS precipitation forecasts collected for 13 cities (108 days). GFS bias analysis: strong wet bias in KHOU (+9.5in/mo), dry bias in KNYC (-2.5in/mo), KATL (-2.8in/mo), KORD (-1.5in/mo). Market pricing shows significant deviations from climatology. Phase 1 complete — full EV pipeline backtest blocked by lack of historical KXRAIN T-24h prices and unresolved CLI vs ICAO station mapping. See `reports/research/kxrain_monthly_precipitation/`.

(The remainder of the prior completed research list is unchanged — see prior NEXT_ACTIONS.md for v138 through earliest cycles.)

## Ready Research Arcs

### 1. Probability Calibration for Unified EV Pipeline
**[COMPLETED 2026-07-12 — v142+v143]** Global isotonic regression calibration + fee sensitivity test. **All 5 falsification criteria pass. Pipeline is fully statistically validated.**

### 2. LAX KXLOWT T-24h Data Collection
**[COMPLETED 2026-07-07]** — See `reports/research/lax_lowt_t24h_data_collection/`. 73 events collected, GFS+HRRR direct mean passes Section C gate. Data is ready for EV pipeline integration.

### 3. Market Making — Phase 2 Live Tiny Deployment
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
**Status**: Pipeline at $174.87 with 13/13 cities profitable. Calibration issue needs fixing first (see #1). Requires user authorization after calibration fix.

### 6. Phase 3: Model-Level Bias Features → Market Misprediction (Model Error Decomposition)
**Question**: Do individual model bias features (which model is most wrong, bias direction, regime cell) predict the market's delta_mu beyond what the ensemble mean error already explains?
**Status**: **[COMPLETED 2026-07-08]** — Main hypothesis rejected (H1+H2+H3 negative R² for all cities). H2 (sign agreement) works for KATL/KMIA. KSFO Full Features shows +0.1225 R² improvement. See `reports/research/model_error_decomposition/phase3_delta_mu/`.

### 7. Prior Strategy Revival Only With New Evidence
**Gate**: Before touching code, state the exact new evidence or mechanism.

## Do Not Revisit List

(Unchanged — see previous NEXT_ACTIONS.md for full list. Key additions:)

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
