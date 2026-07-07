# Loop State

Date: 2026-07-07 (update — Station-Specific Settlement Mechanics)

## Loop Control Guardrail

As of 2026-07-07, workers must not create successor Kanban tasks. This task completes a self-contained research arc without handoff.

## Completed Work

### Station-Specific Settlement Mechanics (New Direction) — COMPLETED 2026-07-07

**Mode**: New Direction — NEXT_ACTIONS.md direction #7

**Hypothesis**: Specific ASOS stations have documented siting issues, microclimate effects, sensor conventions, and operational quirks that cause systematic divergence between NWP model predictions and actual settlement temperatures.

**Research deliverable**: Created `reports/research/station_settlement_mechanics/` with:
- `research_brief.md` — Full brief with hypothesis, mechanism, 4 falsification criteria, data plan, leakage risks, validation split
- `source_register.md` — 21 substantive sources (9 mechanism/meteo/microstructure, 4 challenging)
- `full_text.md` — Complete station-by-station catalog for all 13 cities covering: station metadata, microclimate notes, documented biases, wind-direction effects, rounding noise analysis, and trading implications
- `abridged.md` — Condensed summary with trading recommendation table per city

**Key findings**:
1. The settlement pipeline has 3 layers of measurement convention NWP models don't model (5-min average, C→F rounding, first-published CLI rule)
2. **Wind direction is the single most informative missing feature** — at least 4 stations (KDCA, KORD, KLAX, KBOS) have wind-direction-dependent biases
3. KDCA SW flow warm bias (~1.2°F) is the highest-value single correction — alone could close the thin +0.075F gap
4. KHOU has a station-ID inconsistency (Kalshi ticker KHOU → actual ASOS KIAH)
5. The two-layer rounding creates an irreducible ±0.5-1.0°F noise floor — trades within ~1.5°F of a bracket boundary are partially bets on measurement noise

## Research Directions Status

### 1. Ensemble Improvement (failing cities)
**Conclusion: DEFERRED**. All 3 failing cities confirmed structurally hard. Station mechanics catalog confirms KORD (lake breeze), KDEN (complex terrain), KPHL (data-limited).

### 2. Market Making — Phase 1
Still the most promising direction. LOWT inside-spread shows +$0.425/trade, 82.3% WR. See `strategies/market_making/`.

### 3. Section C — EV Pipeline
10/13 cities passing. 3 failing cities confirmed structurally hard. Station-mechanics overlay (wind-direction correction) could improve thin margins at KDCA (+0.075F) and KSFO (+0.044F).

### 4. Spread Forecasting
Can existing order book snapshots predict >100bps spread windows? See NEXT_ACTIONS.md direction #2.

### 5. New Market Family Survey (Precipitation)
**COMPLETED 2026-07-07**. See `reports/research/precipitation_markets/`.

### 6. Forecast Assimilation and Update Timing
**COMPLETED 2026-07-07**. See `reports/research/forecast_assimilation_timing/`.

### 7. Station-Specific Settlement Mechanics
**COMPLETED 2026-07-07**. See `reports/research/station_settlement_mechanics/`.

| 8. Cross-Strategy Calibration And Ranking

### 9. Spread Forecasting From Existing Snapshots
**COMPLETED 2026-07-07**. See `reports/research/spread_forecasting/`.

**Result**: Logistic regression model predicts maker-viable spreads (>$0.02) with mean AUC 0.880 (range 0.838-0.948 across 7 cities). Cross-city generalization AUC 0.871-0.945 (train on 5, test on 14). Walk-forward validated. Key finding: ensemble spread is NOT a useful predictor — spread persistence dominates. Model deployed as a lightweight pre-scan filter.

**Key artifacts created**:
- `scripts/research/spread_forecast_model.py` — Full model pipeline
- `reports/research/spread_forecasting/research_brief.md` — 15 sources
- `reports/research/spread_forecasting/source_register.md` — 15 categorized sources
- `reports/research/spread_forecasting/model_results.md` — Full results
- LOOP_STATE.md, NEXT_ACTIONS.md, strategy status/experiment log updated

## Automated (Do Not Touch)
- Jul 7 settlement capture (cron: `jul7_final_settlement` at 05:26 UTC Jul 8)
- Jul 9+ event availability checks
- Jul 8 peak heating checks
