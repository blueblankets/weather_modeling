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

## Recently Completed Research

### v141: Unified EV Pipeline ACIS Refinement + Calibration Analysis (Prior Strategy Refinement)
**[COMPLETED 2026-07-12]** Refined unified EV pipeline with ACIS ground truth for all 7 non-core KXHIGH cities. Full statistical validation reveals probability calibration gap: $174.87 PnL (1,431 trades, 25.9% WR, 13/13 cities profitable).

#### Key findings
1. **ACIS-augmented pipeline $174.87 PnL** — +$56.21 (+47.4%) over pre-ACIS $118.66.
2. **Probability calibration gap discovered** — 2-model GFS+ICON ensemble produces overconfident p_hit (avg 0.31 vs actual WR 0.18 for non-core). $76.55 calibration loss (30.4% of expected).
3. **Core cities are underconfident** — 5-model ensemble + rolling ECDF produces conservative p_hit (avg 0.34 vs WR 0.45).
4. **p_hit threshold NOT effective** — Removed. Concentration on overconfident non-core trades.
5. **Trading skill confirmed**: C1 paired perm p=0.0000, reversed signals -$865.87. Only calibration fails.

#### Recommendation
**Fix non-core calibration** via Platt scaling/isotonic regression. Estimated +$50-120 PnL. Highest-priority remaining improvement.

#### Files produced
- `reports/research/unified_ev_pipeline/analysis_report.md` — Updated report with calibration analysis
- `reports/research/unified_ev_pipeline/research_brief_acis_refinement.md` — 25 sources
- `reports/research/unified_ev_pipeline/source_register_acis_refinement.md` — 25 sources
- `strategies/weather_modeling/unified_ev_pipeline/status.md` — Updated with calibration findings
- `scripts/research/ev_pipeline_unified.py` — Updated with shifted-dates placebo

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
**Question**: Can Platt scaling or isotonic regression on non-core city p_hit values eliminate the 30.4% calibration loss and bring the random-outcomes placebo to passing?
**Status**: Calibration gap identified in v141. ~$76.55 calibration loss on 1,431 trades. Non-core overconfidence is the primary driver.
**Approach**: Train Platt scaler (logistic regression on logit p_hit) or isotonic regressor on rolling Ridge residual window. Apply to non-core Gaussian CDF p_hit values before bracket selection.
**Estimated impact**: +$50-120 PnL improvement, passing random-outcomes placebo.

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

- **Unified EV pipeline probability calibration** — The single biggest remaining improvement. Do NOT attempt p_hit threshold filters again (tested in v141, made things worse). Use Platt scaling / isotonic regression instead.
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
