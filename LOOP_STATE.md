# Loop State

Date: 2026-07-07

## Current Research Directions

Pick any one. These do not depend on waiting for timers or settlement.

### 1. Ensemble Improvement (failing cities)
10/13 cities pass the gate. The remaining 3 (KPHL, KORD, KDEN) need
city-specific features. See `strategies/weather_modeling/` and
`resources/market_mechanics/failing_cities_diagnosis.md`.

### 2. Market Making — Phase 1
LOWT inside-spread shows +$0.425/trade, 82.3% WR from 147 observations
over 30 minutes. This sample is too small. Build a continuous collection
script for GCP VM (or this machine) to gather 24-48h of order book
snapshots. See `strategies/market_making/research_plan.md`.

### 3. Section C — EV Pipeline
Improve the ensemble to beat the market in more cities, then expand
the EV pipeline. Currently 10 gate-passing cities. The failing 3 may
need different approaches. See `strategies/weather_modeling/`.

### 4. Spread Forecasting
Can we predict which brackets will have >100bps spread (making them
viable for inside-spread market making)? Uses existing order book
snapshots.

## Automated (Do Not Touch)

These are handled by cron jobs or background scripts. Do not work on
them — they will fire automatically:

- Jul 7 settlement capture (cron: `jul7_final_settlement` at 05:26 UTC Jul 8)
- New events check (runs after settlement via cron)
- Peak heating monitoring (scripts on disk, run once per cycle if positions exist)

## Recent Progress
- Ensemble gate expanded from 4 → 10 cities (SAFE features + Open-Meteo hourly data)
- 7 paper trades placed and resolved: 2W from Jul 6 (~$14 loss due to anomalous settlement), 3W/2L from Jul 7 expected +$2.555
- Market making candidate identified: LOWT inside-spread
- Value principle added to MASTER_PROMPT: automate monitoring, don't block on timers
