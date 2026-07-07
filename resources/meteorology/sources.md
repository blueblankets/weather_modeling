# Meteorology Sources

## External Sources

| # | URL | Type | Access Date | Notes |
|---|-----|------|-------------|-------|
| 1 | https://www.weather.gov/wrh/timeseries?site=KDEN | NWS station data | 2026-07-07 | Denver International Airport official observations; elevation confirmed |
| 2 | https://forecast.weather.gov/MapClick.php?lat=39.85&lon=-104.66 | NWS point forecast | 2026-07-07 | KDEN elevation: 5,404 ft |
| 3 | https://journals.ametsoc.org/view/journals/bams/105/7/BAMS-D-23-0082.1.xml | Academic (BAMS) | 2026-07-07 | "Are Atmospheric Models Too Cold in the Mountains?" — Girotto et al. 2024. Confirms cold bias on mountain ridges/peaks, warm bias in valleys. |
| 4 | https://escholarship.org/uc/item/1906r408 | Academic repository | 2026-07-07 | Same paper (SAIL field campaign). Complex terrain creates model errors larger than standard bias corrections can fix. |
| 5 | https://agupubs.onlinelibrary.wiley.com/doi/10.1029/2021GL095101 | Academic (GRL) | 2026-07-07 | Patel et al. 2021: Strong diurnal cycle in GFS 2m temperature errors. 1°C warm bias at night, 2°C cold bias during day under 50-75% cloud cover. HRRR does not have this diurnal cycle. |
| 6 | https://repository.library.noaa.gov/view/noaa/67181/noaa_67181_DS1.pdf | NOAA Office Note | 2026-07-07 | Cui et al. 2025: BC-Unet reduces GFS cold bias by up to 0.8°C. Confirms GFS has "longstanding issue of cold biases in 2m temperature field." |
| 7 | https://www.wpc.ncep.noaa.gov/html/modeltxt.html | Operational | 2026-07-07 | WPC Model Biases page — maintained real-time monitoring of GFS temperature biases across CONUS. |
| 8 | https://stateclimatologist.isws.illinois.edu/climate-of-illinois/climate-of-chicago/ | State climatologist | 2026-07-07 | Illinois State Climatologist: Lake Michigan moderates Chicago temperatures — cooler summers, warmer winters. UHI adds ~2°F. Lake breeze dynamics described. |
| 9 | https://glisa.umich.edu/resources-tools/climate-impacts/ | Research (GLISA) | 2026-07-07 | Great Lakes Integrated Sciences + Assessments: avg temp +2.3°F since 1951; lake ice coverage declining; lake effect snow increasing. |
| 10 | https://pmc.ncbi.nlm.nih.gov/articles/PMC10664081/ | Academic (GeoHealth) | 2026-07-07 | Chakraborty et al. 2023: Urban vs Lake impacts on heat stress in Chicago. WRF simulations show lake breeze reduces summer heat stress near shore. |
| 11 | https://wethr.net/edu/market/philadelphia | Market reference | 2026-07-07 | Wethr.net Philadelphia guide: KPHL at 36 ft, Delaware River adjacent, UHI effect, bay breeze potential. CLI release at 05:57 UTC. |
| 12 | https://wethr.net/edu/market/chicago | Market reference | 2026-07-07 | Wethr.net Chicago guide: KMDW (NOT KORD) at 620 ft, 8 mi from lake. Notes Midway records 2-5°F higher summer temps than O'Hare. Lake breeze can make 10°F+ difference between lakefront and inland. |
| 13 | https://wethr.net/edu/market/denver | Market reference | 2026-07-07 | Wethr.net Denver guide: KDEN at 5,431 ft. 300 days of sunshine, Chinook winds (30-50°F rise in hours), 25-35°F diurnal range. |
| 14 | https://www.ncei.noaa.gov/cdo-web/datasets/GHCND/stations/GHCND:USW00013739/detail | NCEI station detail | 2026-07-07 | KPHL station elevation: 2.1m (6.9 ft) — NOTE: this differs from wethr.net's 36 ft. Needs verification. |
| 15 | https://www.mdpi.com/2072-4292/18/11/1829 | Academic | 2026-07-07 | Integrating ML with Adaptive Kalman Filtering for downscaling GFS temperature forecasts in mountainous areas (complex terrain application). |
| 16 | https://journals.ametsoc.org/view/journals/wefo/38/6/WAF-D-22-0213.1.xml | Academic (WAF) | 2026-07-07 | HRRR evaluation over CONUS using US Climate Reference Network — validation of 3km model performance. |
| 17 | https://gmd.copernicus.org/articles/18/4293/2025/ | Academic (GMD) | 2026-07-07 | Coupled lake-ice-atmosphere (CLIAv1) modeling for Great Lakes — quantifies lake thermal inertia effects. |
| 18 | https://journals.ametsoc.org/view/journals/wefo/41/5/WAF-D-24-0252.1.pdf | Academic (WAF) | 2026-07-07 | GFS 2m temperature bias analysis: cold bias in afternoon/evening/night (1800-0600 UTC), linked to nocturnal stable boundary layer. |

## Repo Artifacts Consulted

| # | Path | Type | Why it matters |
|---|------|------|---------------|
| R1 | resources/market_mechanics/failing_cities_diagnosis.md | Prior diagnosis | v58 diagnosis: 3 failing cities, their gaps, and bottleneck analysis |
| R2 | strategies/weather_modeling/about.md | Strategy definition | Ensemble building methodology, model evaluation, phase plan |
| R3 | strategies/weather_modeling/status.md | Strategy status | 10/13 cities passing; KPHL/KORD/KDEN gaps recorded |
| R4 | strategies/weather_modeling/section_c_gate_results.csv | Gate results | Raw MAE comparison: ensemble vs market per city |
| R5 | strategies/weather_modeling/experiment_log.md | Experiment history | 7 experiments on failing cities — all failed to close gaps |
| R6 | scripts/research/failing_cities_expanded_features.py | Experiment code | 5 feature sets, 6 cities — nonlinear terms, marine layer, seasonal interactions |
| R7 | scripts/research/failing_cities_nws_features.py | Experiment code | Open-Meteo hourly features for KSFO/KPHX/KSEA |
| R8 | scripts/research/ksfo_marine_layer_experiment.py | Experiment code | Marine layer features for coastal cities |
| R9 | data/external/openmeteo_KORD_models.csv | Dataset | KORD Open-Meteo multi-model data (912 rows, 2024-2026) |
| R10 | data/external/openmeteo_KPHL_models.csv | Dataset | KPHL Open-Meteo multi-model data (546 rows, 2025-2026 only) |
| R11 | data/external/openmeteo_KDEN_models.csv | Dataset | KDEN Open-Meteo multi-model data (546 rows, 2025-2026 only) |
| R12 | data/external/ecmwf_archive/KDEN_ecmwf.csv | Dataset | KDEN ECMWF archive (918 rows, 2024-2026) |
| R13 | data/external/acis_KDEN_daily.csv | Dataset | KDEN ACIS ground truth (912 rows) |
| R14 | resources/kalshi_weather_markets/full_text.md | Market reference | Kalshi weather market structure, settlement rules, station mapping |
