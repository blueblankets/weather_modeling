# Research Brief: Station-Specific Settlement Mechanics

## Mode

**New Direction** — NEXT_ACTIONS.md direction #7 (Station-Specific Settlement Mechanics). No prior repo work on this topic — this is the first systematic survey.

## Hypothesis

Which Kalshi settlement stations have documented observation gaps, siting issues, microclimate effects, sensor conventions, or operational quirks that cause systematic divergence between NWP model predictions and the actual settlement temperature, and can these quirks be catalogued into actionable trading intelligence for edge detection and market-making overlay?

## Mechanism

Kalshi temperature contracts settle against the NWS CLI (Climatological Report) from a *specific* ASOS station (always the named airport, e.g., KLAX, KNYC/Central Park, KDCA). That station has:
- A precise sensor location with local microclimate (runway asphalt, proximity to water, elevation)
- Hardware with known calibration tolerances (HO-1088 hygrothermometer, ±0.2-0.5°F accuracy in ideal conditions)
- A two-layer rounding pipeline: sensor→Celsius→rounded→Fahrenheit→rounded
- A 5-minute running average extreme-selection methodology (not instantaneous max)
- Documented systematic biases depending on wind direction, time of day, and season
- For stations with incomplete records or missing data, well-defined backup procedures

If an NWP model predicts temperature at a 25-50km grid cell, but the ASOS sensor sits on a runway heat island 2 miles from a lake, the model prediction has a *station-specific systematic error* that no generic ensemble can correct. Cataloguing these errors by station:
1. Makes the existing Ridge ensemble more interpretable (separate model error from station error)
2. Identifies bracket-threshold trades where measurement noise dominates signal
3. Creates an overlay for market-making strategies (avoid quoting near measurement-ambiguous boundaries)
4. Flags settlement-station substitution risks (e.g., what happens if KMDW replaces KORD?)

## New Evidence Trigger

N/A — this is a New Direction with no prior work in the repo. The trigger is the observation from the failing-cities research (resources/meteorology/) that KORD's lake breeze, KDEN's complex terrain, and KPHL's urban heat island each defeat global NWP models for structurally different reasons. These are not forecast errors — they are *settlement station microclimate* errors that the market may already price but the ensemble cannot.

## Prior Repo Artifacts Consulted

1. `resources/meteorology/full_text.md` — Cross-city mechanism analysis for 3 failing cities (KPHL, KORD, KDEN)
2. `resources/meteorology/abridged.md` — Summary of why global NWP fails at each station
3. `strategies/weather_modeling/about.md` — Ensemble building methodology and station mapping
4. `strategies/weather_modeling/status.md` — Section C gate results showing which cities pass/fail
5. `scripts/data/collect_acis_weather.py` — Station ID mapping used for ACIS data collection
6. `scripts/data/collect_open_meteo_models.py` — Station coordinate mapping for model data
7. `scripts/data/build_master_dataset.py` — Kalshi ticker-to-station mapping

## Source Register

See `source_register.md` — 21 substantive sources (meets 15 minimum for New Direction). 8 mechanism/settlement/meteorology/microstructure/data-generation sources (exceeds 5 minimum). 4 sources challenging/complicating the hypothesis (exceeds 3 minimum).

## Falsification Criteria

This hypothesis would be falsified or materially weakened if:

1. **No station-specific bias found**: If all 13 cities' ASOS stations have indistinguishable measurement characteristics (same hardware, same siting quality, same microclimate relative to model grid), the catalog reduces to a null result.
2. **Biases already priced**: If the Kalshi market already reflects all station-specific nuances and no predictable discrepancy remains.
3. **Station effects are random**: If station biases are uncorrelated with any observable feature (wind direction, season, time of day, weather regime), they are noise and not exploitable.
4. **Bias magnitude < rounding noise**: If the average station bias (e.g., 0.3°F) is smaller than the two-layer rounding uncertainty (±0.5°F), it is practically irrelevant for bracket-threshold trading.

## Data Plan

### Phase 1 — Station Metadata Collection (this arc)
Compile for each of the 13 cities:
- ICAO code and full station name
- ASOS or AWOS type, installation year
- Sensor model (HO-1088 or successor)
- Siting: distance from runways, surrounding surface type (asphalt/grass/water)
- Elevation (affects lapse-rate correction to model grid)
- Proximity to coastline, lake, or other large water body
- Known relocation history (if any)
- Backup/redundancy sensor details
- Nearby reference stations for comparison
- Documented wind-direction-dependent bias studies (from external sources)

### Phase 2 — Historical Bias Analysis (future arc — requires code)
Compare for each station:
- NWS CLI-reported daily max temp vs. the 4-model Ridge ensemble prediction
- Partition residuals by season, wind direction, cloud cover, and time of day
- Measure bias magnitude and direction by regime
- Compare station-to-station correlation of residuals

### Phase 3 — Trading Implication (future arc)
- Identify bracket thresholds where station bias ± rounding uncertainty exceeds the market spread
- Recommend minimum EV thresholds per city that account for station-measurement noise
- Create a "trust score" per station for market-making quoting decisions

## Leakage Risks

1. **Survivorship bias in station metadata**: Stations that had major relocations or sensor changes may have been excluded from the ACIS dataset used for training.
2. **Circularity**: If the Ridge ensemble was trained on ACIS data at the same station, the residual already contains station bias — cataloguing it separately requires an independent reference.
3. **Variable importance**: Station metadata is static (elevation, distance from water) — these can't change over time and may be collinear with city-level features already in the model.

## Validation Split

This is a cataloguing and survey project, not a predictive backtest. Validation is:
- **Cross-source consistency**: For each station, compare ACIS records (current training data) against an independent source (NOAA ISD hourly data, NWS CLI reports, wethr.net time series)
- **Published literature**: Validate station bias claims against peer-reviewed literature and NOAA technical reports
- **Spatial consistency**: Compare adjacent stations where available (e.g., KNYC Central Park vs KLGA LaGuardia vs KJFK JFK)

## Execution Constraints

1. **Station metadata is mostly static** — once compiled, it doesn't need frequent refresh. This is a durable research artifact.
2. **No API rate limits** on the data sources used (ACIS, ISD, NWS text products are all public).
3. **The key operational question** is whether these notes change how we set minimum EV thresholds or minimum spread requirements per city — that heuristic must be simple enough to use in a live pipeline.
4. **Station substitution risk** (e.g., if the primary ASOS fails and a backup is used) is a tail risk worth documenting but probably not worth hedging against.
