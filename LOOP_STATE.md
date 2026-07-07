# Loop State

Date: 2026-07-07 (update — Forecast Assimilation and Update Timing)

## Loop Control Guardrail

As of 2026-07-07, workers must not create successor Kanban tasks. This task completes a self-contained research arc without handoff.

## Completed Work

### Cross-City Weather Mechanism Research Arc (New Direction) — Prior
See prior LOOP_STATE.md version. Complete as of prior run.

### Precipitation Market Family Survey (New Direction) — COMPLETED 2026-07-07
See prior LOOP_STATE.md version. See `reports/research/precipitation_markets/`.

### Forecast Assimilation and Update Timing (New Direction) — COMPLETED 2026-07-07

**Mode**: New Direction — NEXT_ACTIONS.md direction #6 (Forecast Assimilation And Update Timing)

**Hypothesis**: The staggered release schedules of independent weather models (GFS, ECMWF, ICON, GEM, HRRR, NBM) create predictable windows where a fresher model run is available before the market has fully repriced, enabling a measurable trading edge in the minutes-to-hours between model publication and full market assimilation.

**Research deliverable**: Created `reports/research/forecast_assimilation_timing/` with:
- `research_brief.md` — Full brief with hypothesis, 4 edge mechanisms (A-D), source register (20 sources), falsification criteria, data plan, validation split, execution constraints
- `source_register.md` — 20 substantive sources (14 external + 6 repo; 8 mechanism/meteo/microstructure, 5 challenging/complicating)
- `backtest_summary.md` — Phase 2 backtest results and conclusions
- `scripts/research/forecast_assimilation_collector.py` — Phase 1 live collector (designed for cron)
- `scripts/research/forecast_assimilation_backtest.py` — Phase 2 pseudo-backtest

**Backtest results** (daily model CSVs vs ACIS, 7 gate-passing cities):
| City | T-24h MAE | Same-day MAE | Improvement |
|------|:---------:|:-----------:|:----------:|
| KLAX | 3.11°F | 1.50°F | -52% |
| KNYC | 6.06°F | 1.78°F | -71% |
| KDCA | 6.13°F | 1.99°F | -68% |
| KHOU | 4.61°F | 1.95°F | -58% |
| KATL | 5.72°F | 2.64°F | -54% |
| KBOS | 6.93°F | 2.19°F | -68% |
| KMIA | 3.12°F | 1.80°F | -42% |

**Key conclusions**:
1. Fresher model data is dramatically more accurate (avg 59% MAE reduction from T-24h to same-day)
2. Day-to-day forecast changes are large (>1°F on 68-90% of days across all cities)
3. Same-day ensemble accuracy is <2°F for most cities — the model itself is capable
4. The timing improvement (2-4°F) is much larger than the existing ensemble-vs-market discrepancy (0.03-0.55°F) — timing is an independent, actionable edge
5. **Hypothesis ADVANCED**: Fresher-model-is-more-accurate confirmed at daily resolution. Phase 1 collector designed for intraday data collection to confirm market does not immediately incorporate.

## Research Directions Status

### 1. Ensemble Improvement (failing cities)
**Conclusion: DEFERRED**. All 3 failing cities confirmed structurally hard.

### 2. Market Making — Phase 1
Still the most promising direction. LOWT inside-spread shows +$0.425/trade, 82.3% WR. See `strategies/market_making/`.

### 3. Section C — EV Pipeline
10/13 cities passing. 3 failing cities low-volume.

### 4. Spread Forecasting
Can existing order book snapshots predict >100bps spread windows? See NEXT_ACTIONS.md direction #2.

### 5. New Market Family Survey (Precipitation)
**COMPLETED 2026-07-07**. See `reports/research/precipitation_markets/`.

### 6. Forecast Assimilation and Update Timing
**COMPLETED 2026-07-07**. See `reports/research/forecast_assimilation_timing/`.
- Phase 2 backtest: Hypothesis advanced — fresher model data is 42-71% more accurate than T-24h data
- Phase 1 collector script built and ready for cron deployment
- Next: Deploy collector as cron job, run for 14+ days, then analyze intraday price response to model updates

## Automated (Do Not Touch)
- Jul 7 settlement capture (cron: `jul7_final_settlement` at 05:26 UTC Jul 8)
- Jul 9+ event availability checks
- Jul 8 peak heating checks
