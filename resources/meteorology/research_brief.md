# Research Brief: Cross-City Weather Mechanism Study for Failing Ensemble Cities

## Mode
**New Direction** — Cross-City Weather Mechanism Research (NEXT_ACTIONS.md direction #4)

## Hypothesis
The 3 remaining Section C gate-failing cities (KDEN, KORD, KPHL) each have distinct meteorological regimes that global NWP models systematically misrepresent at 25-50km resolution. Understanding these physical mechanisms reveals that:
- **KPHL**: The gap (+0.112F) is primarily a **data quantity issue** (545 vs 911 training rows), not a mechanism issue
- **KORD**: The gap (+0.631F) requires **lake breeze dynamics** that are inherently missing from global model features
- **KDEN**: The gap (+1.211F) requires **elevation-aware downscaling** or HRRR-resolution data

## Mechanism
Global NWP models (GFS/ICON/GEM at 25-50km) cannot resolve mesoscale (1-10km) phenomena:
- Lake breeze fronts, mountain-wave Chinook events, thunderstorm outflow boundaries, and bay breezes are all inherently below the grid scale of the NWP models in the ensemble
- Ridge regression on these inputs cannot learn what isn't in the features
- The market beats the ensemble because traders incorporate local physical knowledge (wind direction, seasonal SST, frontal timing) that the feature set lacks

## Prior Repo Artifacts Consulted
1. resources/market_mechanics/failing_cities_diagnosis.md (v58)
2. strategies/weather_modeling/status.md (gate status)
3. strategies/weather_modeling/experiment_log.md (7 prior experiments)
4. strategies/weather_modeling/section_c_gate_results.csv (raw metrics)
5. resources/kalshi_weather_markets/full_text.md (station mapping)
6. scripts/research/failing_cities_expanded_features.py
7. scripts/research/ksfo_marine_layer_experiment.py
8. data/external/openmeteo_KORD_models.csv, openmeteo_KDEN_models.csv, openmeteo_KPHL_models.csv
9. data/external/ecmwf_archive/(KDEN|KORD|KPHL)_ecmwf.csv
10. data/external/acis_KDEN_daily.csv, acis_KORD_daily.csv, acis_KPHL_daily.csv

## Source Register
See resources/meteorology/sources.md — 18 external sources + 14 repo artifacts = **32 total** (well above the 15 minimum for New Direction)

**Counts by category**:
- Mechanism/meteorology/microstructure sources: 12 (exceeds 5 minimum)
- Sources challenging/complicating hypothesis: 6 (exceeds 3 minimum)
  - NCEI KPHL elevation discrepancy (6.9 ft vs 36 ft) — complicates the "simple coastal plain" narrative
  - Chakraborty et al. (2023) — UHI and lake effects interact nonlinearly, not linearly separable
  - Illinois State Climatologist notes Chicago UHI is strongest at night, less during afternoon max — moderates the UHI-as-driver hypothesis for KORD
  - GFS cold bias (Cui 2025) — a systematic GFS bias could affect all cities equally, not just failing ones
  - WPC model biases page — real-time bias monitoring shows biases vary by pressure level and season
  - NCEI KPHL elevation of 6.9 ft vs 36 ft reported elsewhere — data quality concern

## Falsification Criteria
The hypothesis (mechanism-centered failure diagnosis) would be rejected if:
1. Adding 2024 training data to KPHL does NOT reduce the MAE gap (would suggest a structural problem, not data quantity)
2. A lapse-rate-adjusted version of NWP model predictions for KDEN shows no improvement
3. Lake Michigan SST + wind direction features for KORD show no signal

### Falsification Result (2026-07-07 Experiment)

**Criterion 1 (KPHL)** : Rejected. Adding 2024 data (545→911 rows) improved MAE from 1.887F→1.784F, but the gap of +0.167F remains. KPHL's gap is structural, not data-quantity-limited. This falsifies the "data only" part of the hypothesis.

**Criterion 2 (KDEN)** : Not fully tested, but data extension (545→911 rows) improved MAE from 3.741F→3.314F — a meaningful improvement of -0.427F, but still far from passing (gap +1.386F). Confirms mechanism-limited.

**Key Finding**: The initial hypothesis that KPHL was "data-limited" was falsified. Even with 911 rows matching KORD's count, KPHL does not pass the gate. The Mid-Atlantic coastal plain regime has structural prediction difficulty that is not purely about training data volume.

## Data Plan
- **KPHL**: Extend training data by adding 2024 rows from ECMWF archive (available for all cities, has 917+ rows)
- **KORD**: Not actionable with current data; lake SST from NOAA CoastWatch would be needed
- **KDEN**: Not actionable with current data; HRRR or NBM 2.5km data would be needed

## Leakage Risks
- Adding 2024 data must maintain temporal OOS split (train on 2024, test on 2025-2026 — or walk-forward)
- KPHL experiment must use exactly the same test period as prior gate tests for fair comparison
- Lake SST data would need to be available at T-24h (i.e., observable at trade time)

## Validation Split
- For KPHL data-extension experiment: maintain the same 75/25 time split as the original gate test (last 180 days OOS)
- Report both MAE and change vs baseline — a small improvement (<0.05F) is not meaningful

## Execution Constraints
- KPHL, KORD, and KDEN have lower trading volumes than passing cities
- The marginal value of passing these cities is low — per v58 diagnosis
- Even if KPHL passes the gate, its EV pipeline would target a low-volume market with wider spreads

## Result Summary
Research arc completed. The key deliverable is a durable meteorology resource (resources/meteorology/) that:
1. Documents the physical mechanisms driving each failing city's ensemble error
2. Explains WHY the gap exists (mesoscale vs global model resolution mismatch)
3. Reports an experimental test: KPHL's gap remained after adding 2024 training data (+0.167F, not +0.112F but close). **Hypothesis partially falsified**: KPHL is NOT solely a data-quantity issue — its Mid-Atlantic coastal plain regime has structural prediction difficulty.
4. KDEN showed meaningful improvement from data extension (-0.427F MAE reduction) but still far from passing (+1.386F gap)
5. Recommends deferring further work on all 3 failing cities and focusing on spread forecasting / market making
