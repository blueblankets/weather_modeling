# Loop State

Date: 2026-07-07 (update — Cross-Strategy Calibration And Ranking)

## Loop Control Guardrail

As of 2026-07-07, workers must not create successor Kanban tasks. This task completes a self-contained research arc without handoff.

## Completed Work

### Cross-Strategy Calibration And Ranking (New Direction) — COMPLETED 2026-07-07

**Mode**: New Direction — NEXT_ACTIONS.md direction #8

**Hypothesis**: The project has ~20 strategy folders and ~18 research reports with varying statistical confidence, economic viability, and operational readiness. A structured comparison across calibration, EV, liquidity, drawdown, and complexity will surface the true best candidate for deployment and create a decision rule for future research cycles.

**Research deliverable**: Created `reports/research/cross_strategy_calibration/` with:
- `research_brief.md` — Full brief with hypothesis, mechanism, 28 sources, falsification criteria, data/validation plan
- `source_register.md` — 28 substantive sources (12 mechanism/meteo/microstructure, 8 challenging)
- `full_text.md` — Complete strategy inventory and ranking with:
  - **Ranked strategy table** — All 20 strategies scored on 6 dimensions (statistical confidence, economic viability, liquidity, operational readiness, mechanism strength, diversification value)
  - **Tier 1 (ready for paper trading)**: #1 GFS vs market disagreement (4.2/5), #2 Cross-city R3 low-vol selling (3.9/5), #3 LOWT inside-spread market making (3.7/5)
  - **Tier 2 (validated but conditional)**: #4 Volatility curve trade, #5 Unified volatility + NWS, #6 Weather modeling ensemble, #7 Model spread/sigma mispricing
  - **Tier 3 (needs more evidence)**: #8 Precipitation markets, #9 Rank calibration edge, #10 NWS CLI vs METAR
  - **Tier 4 (rejected / do not revisit)**: delta_mu prediction (dead), R4+ deep tail (structural fillability block), empty folders (superseded by active strategies)
  - Fillability normalization applied to all strategies (empirical 12-50% fill rates per bracket type)
  - Fee normalization to correct Kalshi fee schedule
  - Correlation/signal overlap analysis — only 3 genuinely independent signal families
  - Decision tree for future research cycles
  - "Do not revisit" list saves future agents from retrying 5 rejected paths

**Key findings**:
1. **GFS vs market disagreement is the single best strategy** — 4.2/5 composite score. Walk-forward validated, 87.1% WR at 2.0F threshold, simple to deploy. After fill adjustment ($2.6-5.4K), still dominates all other strategies.
2. **Only 3 genuine independent signal families exist**: Directional (temperature vs market), Calibration (distribution width), Market Making (spread capture). All other signals are variants within these families.
3. **Fillability is the largest PnL distortion in the repo** — R4+ deep tail's raw PnL ($60.15) is 8x the fill-adjusted PnL ($7.30). Every strategy that assumes maker execution must apply a fillability penalty.
4. **5 strategies are definitively rejected**: delta_mu prediction (dead), R4+ deep tail (structural blocker), 3 empty folders (superseded).
5. **5 strategies are cleared for future work**: GFS disagreement deployment, station bias Phase 2, multi-city volatility curve expansion, precipitation pipeline, forecast timing + price data collection.

## Research Directions Status

### 1. Failing-City Ensemble Improvement
**Conclusion: DEFERRED (structural)**. All 3 failing cities confirmed structurally hard. KORD lake breeze 5-10F, KDEN terrain 3-5F — global NWP cannot resolve. Do not revisit.

### 2. Spread Forecasting From Existing Snapshots
**COMPLETED 2026-07-07**. Logistic regression AUC 0.880 (7 cities). Spread persistence dominates. Ready as a pre-scan filter for market making.

### 3. Prior Strategy Revival Only With New Evidence
Not triggered — no new evidence found for any previously rejected strategy.

### 4. Cross-City Weather Mechanism Research
**COMPLETED 2026-07-07**. All 3 failing cities confirmed structurally hard. See `resources/meteorology/`.

### 5. New Market Family Survey (Precipitation)
**COMPLETED 2026-07-07**. See `reports/research/precipitation_markets/`. Rain markets viable for Edge A research. Needs data pipeline.

### 6. Forecast Assimilation and Update Timing
**COMPLETED 2026-07-07**. See `reports/research/forecast_assimilation_timing/`. Fresher data 42-71% more accurate. Needs price-following data.

### 7. Station-Specific Settlement Mechanics
**COMPLETED 2026-07-07** (Phase 1). See `reports/research/station_settlement_mechanics/`. Phase 2 (wind-direction bias analysis) is the highest-upside refinement available.

### 8. Cross-Strategy Calibration And Ranking
**COMPLETED 2026-07-07** (this cycle). See `reports/research/cross_strategy_calibration/`.

### 9. Market Making — LOWT Inside-Spread
Ranked #3 Tier 1. Pending 14-day continuous data collection and adverse selection check.

### 10. GFS vs Market Disagreement — Automated Deployment
Ranked #1 Tier 1. Highest priority for next cycle — deploy the bracket scanner as a cron job.

## Automated (Do Not Touch)
- Jul 7 settlement capture (cron: `jul7_final_settlement` at 05:26 UTC Jul 8)
- Jul 9+ event availability checks
- Jul 8 peak heating checks
