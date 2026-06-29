# NWP Model Schedule and Forecast Update Timing

Research from NCEP/NOAA documentation (June 2026).

## HRRR (High-Resolution Rapid Refresh)
- **Operator**: NOAA/NCEP
- **Resolution**: 3km, 50 vertical levels
- **Model core**: WRF-ARW (v4, since Dec 2020)
- **Update frequency**: Every hour (00-23 UTC cycles)
- **Forecast length**: 
  - Every cycle: 18-hour forecast
  - 00/06/12/18Z cycles: extended to 48 hours
- **Data availability**: ~20-30 minutes after cycle time
- **Data assimilation**: HRRRDAS (36-member EnKF with radar reflectivity, since v4)
- **PBL scheme**: MYNN (Mellor-Yamada-Nakanishi-Niino)
- **Land surface model**: RUC LSM
- **Status**: HRRRv4 was last operational upgrade (Dec 2020). Planned replacement by RRFS (FV3-based) was projected for ~2024 but timeline uncertain.

## GFS (Global Forecast System)
- **Update frequency**: Every 6 hours (00, 06, 12, 18 UTC)
- **Data availability**: ~3-4 hours after cycle time
- **Resolution**: ~13km global
- **Ensemble (GEFS)**: 31 members, same cycle schedule

## NAM (North American Mesoscale)
- **Update frequency**: Every 6 hours (00, 06, 12, 18 UTC)
- **Resolution**: 12km CONUS nest

## RAP (Rapid Refresh)
- **Update frequency**: Every hour
- **Resolution**: 13km
- **Relationship**: Provides boundary conditions + initial conditions for Alaskan HRRR

## NBM (National Blend of Models)
- **Update frequency**: Multiple times daily
- **Description**: Statistically post-processed blend of all major models
- **Relevance**: Corrects systematic biases through training on historical errors

## Key Browsing Observations

1. **HRRR is the most frequently updated model** (hourly), making it the most relevant for short-horizon strategies that exploit stale prices.

2. **GFS updates are 6 hours apart with a ~3-4 hour lag**. This means between 00Z GFS data becoming available (~03-04Z) and 06Z GFS data (~09-10Z), there's a 5-6 hour window where the market is pricing based on the old GFS run.

3. **The 00/06/12/18Z HRRR cycles have extended forecasts to 48h**. These coincide with the GFS cycle updates, suggesting coordinated data assimilation schedules.

4. **HRRR SFO 1km Nest** exists — NOAA has a special high-resolution nest for San Francisco, which likely means better model performance for coastal California (including LAX).

5. **HRRRv4 upgrade in Dec 2020** introduced HRRRDAS (ensemble data assimilation), which should have improved initial conditions. The original research notes (feature_research.md) describe biases that were documented for HRRRv3 — it's unclear if v4 corrected them.

6. **RRFS replacement still listed as "~2024"** — likely delayed. HRRRv4 remains the current operational model.

## Implications for Strategy Research

1. **Stale price detection**: If Kalshi prices don't update within 30 minutes of a new HRRR cycle, there may be an exploitable lag.

2. **GFS cycle edge**: The 3-4 hour delay before GFS data reaches users creates windows where ensemble-based market participants have an information advantage over retail participants using simple tools.

3. **NWS observation window**: The daily climate report (what Kalshi settles against) has a specific observation window that differs from "midnight to midnight" during DST — confirmed in earlier research.

4. **Model upgrade cycles**: Model biases change when models are upgraded (HRRRv4, RRFS). Any strategy based on documented HRRR biases must account for the possibility that the bias was addressed in v4.
