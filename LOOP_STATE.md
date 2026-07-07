# Loop State

Date: 2026-07-06 (21:39 UTC)

## Current Objective

Research and validate the LOWT inside-spread market making strategy.
See `strategies/market_making/research_plan.md` for the phased plan.

## Active Tasks (Time-Dependent)

These items are waiting on specific future times. An agent reading this
should NOT work on these items — they are handled by cron jobs or
background scripts. Instead, go to the Research Loop section below.

| Task | Wait Until | Handled By |
|------|-----------|-----------|
| Jul 6 trade settlement (~05:00 UTC Jul 7) | ~7h from now | settlement_watch.py (cron) |
| Jul 7 trade monitoring (NWS actuals at peak) | ~12-18Z Jul 7 | N/A — check once at peak |
| Jul 8 final settlement | ~48h from now | settlement_watch.py (cron) |

## Research Loop

These are the active research directions. Pick any one that doesn't
depend on waiting for time:

1. **LOWT inside-spread validation** — Phase 1 of the research plan.
   Collect more order book snapshots, run adverse selection check,
   build spread forecasting model. See `strategies/market_making/`.
2. **Section C EV pipeline** — improve ensemble to beat market in
   more cities. Feature engineering, bias correction, calibration.
   See `strategies/weather_modeling/`.
3. **Spread forecasting** — can we predict which brackets will have
   >100bps spread and when? Uses existing order book snapshots.

## Completed This Cycle

- 7 paper trades placed (4 Jul 6 losses awaiting settlement, 3 Jul 7
  trades on trade day today)
- LOWT inside-spread identified as best candidate (~$0.425/trade, 82% WR)
- KXHIGH fill probability measured: 16.3% at 60s, 41.9% at 120s, 52.9% at 300s
- Section C EV pipeline: sigma estimates per city-month, 19/167 brackets positive EV
- Value principle added to MASTER_PROMPT: automate monitoring, don't block on timers
