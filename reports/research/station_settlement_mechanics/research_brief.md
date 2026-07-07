# Research Brief: Station-Specific Settlement Mechanics — Phase 2

## Mode

**Prior Strategy Refinement** — Phase 2 of the Station-Specific Settlement Mechanics research arc. Phase 1 produced a station catalog with qualitative descriptions of wind-direction-dependent biases. Phase 2 quantifies those biases numerically using the repo's existing ensemble residuals and hourly wind data from Open-Meteo.

## Hypothesis

The 4-model Ridge ensemble's prediction error (residual vs ACIS ground truth) can be partitioned by daily mean wind direction, revealing consistent, systematic biases of >0.5°F in specific wind quadrants for KDCA (SW warm bias), KORD (E/NE lake-breeze cold bias), KSFO (W marine layer cool), KBOS (onshore sea breeze), and KLAX (marine layer modulation). Quantifying these biases produces a `station_bias_corrections.json` that reduces ensemble MAE for thin-margin gate-passing cities.

## New Evidence Trigger

This is a Prior Strategy Refinement (Phase 2). The new evidence is:
1. **Phase 1 identified wind direction as the common conditioning variable** across 5+ cities with documented station biases.
2. **Open-Meteo Archive API** can provide hourly wind direction data for all 13 cities at no cost, enabling the partitioning analysis.
3. **The ridge coefficients already exist** — we don't need to retrain the ensemble, just compute residuals and explore the wind-direction structure.

## Prior Repo Artifacts Consulted

1. `reports/research/station_settlement_mechanics/full_text.md` — Phase 1 station catalog
2. `strategies/weather_modeling/ridge_coefficients_4model.json` — Per-city Ridge coefficients
3. `strategies/weather_modeling/status.md` — Section C gate results
4. `data/external/openmeteo_K*_models.csv` (13 files) — Multi-model forecast data in °C
5. `data/external/acis_K*_daily.csv` (13 files) — ACIS ground truth daily max temp in °F
6. `resources/meteorology/full_text.md` — Cross-city mechanism analysis
7. `scripts/research/fetch_openmeteo_hourly_features.py` — Template for fetching hourly wind data
8. `reports/research/station_settlement_mechanics/source_register.md` — Updated source register

## Source Register

See `source_register.md` — 17 substantive sources (meets 8 minimum for Prior Strategy Refinement). 7 mechanism/settlement/meteorology/microstructure sources. 4 challenging sources.

## Falsification Criteria

This hypothesis is falsified or materially weakened if:

1. **No quadrant has >0.5°F mean bias**: If the maximum mean bias across all 8 wind quadrants (N/NE/E/SE/S/SW/W/NW) for all 13 cities is <0.5°F, the biases are smaller than the rounding noise floor and not actionable.
2. **Within-quadrant variance > between-quadrant variance**: If wind direction explains <5% of residual variance (R² < 0.05) for the best city, wind direction is not a useful conditioning variable.
3. **Biases are not consistent over time**: If the bias in a quadrant flips sign between 2024 and 2025, it's noise, not a systematic effect.
4. **Applying corrections does not improve ensemble MAE**: If the corrected ensemble does not reduce MAE vs the uncorrected ensemble for at least 2 gate-passing cities.

## Data Plan

**Data already available:**
- Open-Meteo multi-model forecasts (`data/external/openmeteo_K*_models.csv`) — 4 models (GFS, ECMWF, ICON, GEM) per city, 2024-present, in °C
- ACIS ground truth (`data/external/acis_K*_daily.csv`) — daily max temp in °F
- Ridge coefficients (`ridge_coefficients_4model.json`) — per-city weights

**Data to fetch:**
- Hourly wind direction and speed from Open-Meteo Archive API for all 13 cities

**Method:**
1. For each city, load model temps (°C) and compute Ridge prediction (°C)
2. Convert Ridge prediction to °F using: °F = °C × 9/5 + 32
3. Load ACIS maxt (°F) and compute residuals = ACIS - Ridge_pred_F
4. Fetch hourly wind direction data from Open-Meteo Archive API
5. Compute daily mean wind direction (circular mean) and partition residuals into 8 wind quadrants + 1 calm category
6. Measure bias (mean residual) and bias stability (std/season) per quadrant
7. Compute within-quadrant to between-quadrant variance ratio
8. Apply corrections and test MAE improvement

## Leakage Risks

1. **Circular mean of wind direction**: A daily mean of 180° could mean consistent S wind or equal N+S. Use circular variance as a quality filter — exclude days with high directional variance.
2. **Temporal overlap**: The same data period (2024-2026) is used for both discovery and validation. Use 2024 as discovery, 2025-2026 for OOS validation.
3. **Data snooping**: If we test all 13 cities for quadrant effects and report only the significant ones, we inflate Type I error. Apply Bonferroni correction: p < 0.05 / (13 cities × 8 quadrants) = ~0.0005.

## Validation Split

- **Discovery**: 2024 data — compute quadrant biases
- **OOS Validation**: 2025-2026 data — test whether applying 2024's quadrant biases reduces MAE in the out-of-sample period
- **Sanity check**: Verify that the same quadrants show same-sign biases in both periods (not just MAE reduction by random chance)

## Execution Constraints

1. **Open-Meteo Archive API has rate limits**: Query 1 city at a time with 0.3s delay. 13 cities × 3 years → manageable (~40 requests total with yearly chunks).
2. **Output**: `station_bias_corrections.json` in `reports/research/station_settlement_mechanics/`
3. **No operational costs**: Open-Meteo Archive API is free with no auth
4. **Wind direction is not the only useful variable**: Cloud cover, humidity, and pressure may also partition residuals. Start with wind direction as the highest-ROI feature.

## Result Summary

*To be filled after analysis.*
