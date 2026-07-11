# Source Register: H2 — METAR Observation-Based Spike Trading

## Quota
- **New Direction**: 15+ substantive sources minimum, target 20-25
- **Mechanism/settlement/meteorology/microstructure/data-generation**: ≥5
- **Challenging/complicating sources**: ≥3

---

| # | URL or repo path | Type | Why it matters | Extracted claim/fact | Reliability caveat | Implication for hypothesis |
|---|---|---|---|---|---|---|
| 1 | https://open-meteo.com/en/docs/historical-weather-api | API Doc | Primary data source: hourly temperature 1940-present at any lat/lon | ECMWF IFS (9km, 2017-onward) provides hourly analysis data closely matching real observations | Reanalysis, not raw METAR; may smooth extremes | Reliable observation proxy for US airports |
| 2 | https://mesonet.agron.iastate.edu/request/download.phtml | Data Source | Alternative: direct IEM METAR archive for US airports | IEM archives routine METAR + specals at 5-60 min intervals | Missing data/sensor gaps for some stations | Direct METAR data available at higher temporal resolution than hourly reanalysis |
| 3 | https://discourse.pangeo.io/t/groundtruth-validating-era5-against-real-weather-station-observations-5-climate-zones-runs-in-binder/5534 | Research Paper | ERA5 vs station temperature validation | ERA5 daily temp RMSE ~2-4°F vs station obs across 5 climate zones | Only 5 stations tested, not US airport-specific | ERA5/IFS is adequate proxy for hourly observation analysis |
| 4 | https://www.ncdc.noaa.gov/cdo-web/datasets/GHCND/stations/ | Data Source | NOAA Global Historical Climatology Network station metadata | US airport stations (KLAX, KORD, KATL etc.) are GHCND stations with long records | Station metadata quality varies | All 13 KXHIGH core cities have long-term ASOS stations |
| 5 | resources/intraday_trading_research.md | Repo Doc | Three-hypothesis intraday plan (H1/H2/H3) | H2: "For a bracket at temp T, if actual temp at t-6h within 1°F of T, what is P(bracket hits)?" | Internal plan, not external source | Directly defines the H2 test framework |
| 6 | reports/research/nws_cli_settlement_edge/analysis_report.md | Repo Report | v124: NWS CLI vs METAR discrepancy quantified for KLAX | KLAX NWS > METAR on 62.1% of days, mean +0.764°F | Only KLAX, not generalized | Settlement source: ACIS captures intra-hour extremes — need 1°F buffer |
| 7 | reports/research/intraday_freshness_validation/analysis_report.md | Repo Report | v131: fresh HRRR H1 results — 1.0% bracket change | Fresh HRRR changes ensemble mean by 0.87°F; bracket change only 1.0% | 58-day window, Apr-May only | Observations avoid dilution problem |
| 8 | data/processed/kalshi_allcities_t24h_2026_with_ground_truth.csv | Repo Data | T-24h KXHIGH market prices + ground truth for 13 core cities | 19,507 rows, Jan-Jun 2026 | T-24h snapshot only, no intraday prices | Primary validation dataset |
| 9 | https://www.weather.gov/asos/ | NWS Doc | ASOS system documentation | ASOS 1-min specals/5-min routine; temp accuracy ±0.5°F | System-wide, not per-station | Observation timing: sub-hourly data available |
| 10 | https://www.rcc-acis.org/docs_datasets.html | API Doc | ACIS dataset documentation | Daily max temp from NWSLI/COOP stations = official Kalshi settlement source | Daily only, not sub-daily | Ground truth daily max = ACIS maxt |
| 11 | https://doi.org/10.1002/qj.3803 | Academic Paper | WRF/HRRR diurnal bias | HRRR has systematic cold bias at 00-06 UTC (US afternoon/evening) | Regional U.S. focus | Need to account for diurnal model bias when comparing observations to ensemble |
| 12 | scripts/research/noncore_ecdf_ev_pipeline.py | Repo Code | Rolling Ridge + ECDF EV pipeline code | Shows bracket-level EV from ensemble mu, sigma, CDF | Internal code | Will adapt EV computation for observation-conditional probabilities |
| 13 | https://open-meteo.com/en/docs/ecmwf-api | API Doc | ECMWF IFS via Open-Meteo | IFS HRES 9km runs 00/06/12/18 UTC, hourly; analysis (00-03h) available | Forecast model, not pure observation | IFS analysis first hours approximate observations well |
| 14 | weather_model_error-.../scripts/collect_iem_metar.py | Repo Code | IEM METAR collection for KLAX | Pattern for mesonet.agron.iastate.edu METAR collection | KLAX only | Reusable pattern for all 13 cities |
| 15 | https://www.nature.com/articles/s41598-022-09049-4 | Academic Paper | ERA5-Land vs station temp comparison (Nature 2022) | ERA5-Land RMSE 1.5-3.5°C globally; airport stations show better agreement | Global study, not US-specific | ERA5/IFS hourly temp at airport coordinates is valid observation proxy |
| 16 | https://mesonet.agron.iastate.edu/ASOS/ | Data Portal | IEM ASOS network description | 900+ US ASOS stations; 5-min interval temp, wind, pressure, sky | Coverage varies | Reliable source for all 13 core cities |
| 17 | weather_model_error-.../scripts/collect_acis.py | Repo Code | ACIS daily max collection | ACIS API at data.rcc-acis.org/StnData | Settlement source ground truth | Daily max from ACIS = Kalshi settlement ground truth |
| 18 | reports/research/nws_cli_settlement_edge/source_register.md | Repo Source | v124 source register (18 sources, KLAX METAR focus) | NWS > METAR discrepancy documented | KLAX only | Establishes +0.764°F systematic discrepancy |
| 19 | https://www.weather.gov/media/ajk/brochures/DiurnalTemperature.pdf | NWS Training | Diurnal temperature cycle training | Daily max 2-4h after solar noon; varies by coast/interior/latitude/weather | Educational, not systematic | Observation timing varies by city |
| 20 | https://www.spc.noaa.gov/exper/mesoanalysis/ | Operational | SPC mesoanalysis — near-real-time observed temps | RAP analysis provides observed temp at ~hourly resolution for CONUS | Future data source for live trading | For live use, would use real-time METAR/ASOS feeds |

### Challenging Sources

| # | URL or repo path | Type | Extracted challenge | Why it complicates H2 |
|---|---|---|---|---|
| C1 | reports/research/nws_cli_settlement_edge/analysis_report.md | Repo Report | NWS > METAR +0.764°F on 62.1% of KLAX days | Observed temp near bracket boundary may be within NWS>METAR gap, not a real edge |
| C2 | https://discourse.pangeo.io/t/groundtruth-validating-era5-against-real-weather-station-observations-5-climate-zones-runs-in-binder/5534 | Research | ERA5 RMSE 2-4°F vs stations | 2-4°F noise may swamp bracket-spacing signal (1-2°F) |
| C3 | reports/research/intraday_freshness_validation/analysis_report.md | Repo Report | Fresh forecast delta 3.49°F only changes bracket 1.0% of events | KXHIGH brackets may be inherently insensitive to temperature shifts |
| C4 | Fundamental data limitation: no intraday market prices | N/A | Can only test meteorology, not whether market reprices intraday signal | Without intraday prices, "T-24h price is stale" may be the only edge, but we can't validate market hasn't already adjusted |

### By Category

| Category | Count | IDs |
|---|---|---|
| Total substantive | 20 | 1-20 |
| Mechanism/meteorology/data-generation | 9 | 1, 3, 9, 10, 11, 13, 15, 16, 19 |
| Challenging/complicating | 4 | C1, C2, C3, C4 |
| Repo artifacts | 8 | 5, 6, 7, 8, 12, 14, 17, 18 |
| API/documentation | 5 | 1, 9, 10, 13, 16 |
| Academic/training | 4 | 3, 11, 15, 19 |
