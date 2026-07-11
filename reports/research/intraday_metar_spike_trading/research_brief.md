# Research Brief: H2 — METAR Observation-Based Spike Trading for KXHIGH

## Mode

**New Direction** — H2 from the intraday trading research plan. H1 (fresh HRRR forecasts) was tested in v131 and FAILED: ensemble averaging dilutes fresh forecast changes. H2 is the next intraday hypothesis.

## Hypothesis

Actual hourly temperature observations from ASOS/METAR airport stations, available in near-real-time during the trading day, contain predictive information about the day's remaining temperature trajectory that the T-24h rolling Ridge ensemble misses. Specifically: as the observed temperature approaches a bracket boundary hours before settlement, the probability that the daily max will fall into that bracket shifts materially — and the market underreacts because its T-24h pricing is based on ensemble-mean predictions that do not incorporate real-time observations.

**Primary test**: For each KXHIGH event, at multiple intraday timestamps (e.g., T-6h, T-4h, T-2h from settlement), compute the conditional probability that the daily maximum will equal or exceed the current observed temperature, using historical data. A simple rule — "if observed temp at T-4h is within 1°F of a bracket boundary, buy that bracket" — should produce positive EV.

**Secondary test**: Does the "gap to daily max" (current temp vs eventual daily max) shrink predictably with time? At T-4h, what fraction of the day's eventual daily max has already been reached?

## Mechanism

1. **Diurnal temperature cycle physics**: Daily maximum temperature at US airports typically occurs between 14:00-17:00 local time (~21:00-00:00 UTC summer, ~20:00-23:00 UTC winter). For KXHIGH event-day settlement at 23:59 UTC in summer, the daily max may already have occurred or be very near by 21:00 UTC (14:00 PDT / 17:00 EDT).
2. **Asymmetric information**: The T-24h ensemble forecast produces a mu_k (expected temperature) and assigns probabilities to all brackets. But it doesn't know the actual temperature at T-6h. If the actual temp at T-6h is already at 85°F and the ensemble predicted 82°F, the market should reprice the >85°F bracket — but the EV pipeline's static T-24h pricing won't capture this.
3. **Spike trades**: A bracket that has near-zero EV at T-24h (because mu_k is 82°F and the bracket is at 85°F, ~3 sigma away) can become high-EV at T-4h if actual temp is already 84°F. These are "spike" trades — capturing probability mass shifts from in-day observations.
4. **Settlement source alignment**: KXHIGH settles on ACIS/NWS CLI daily max, which is the maximum of any observed temperature throughout the day (including intra-hour peaks between METAR reports). An observation at 14:00 that matches a bracket boundary has strong predictive power for the daily max.

## New Evidence Trigger

H1 (v131) was rejected because ensemble averaging diluted fresh HRRR changes. H2 addresses the same core question ("how to extend T-24h edge intraday") but via a fundamentally different mechanism — real observations rather than fresh forecasts. Observations have no dilution problem: the actual temperature is an atomic fact, not a model output subject to ensemble averaging.

## Prior Repo Artifacts Consulted

1. `resources/intraday_trading_research.md` — The three-hypothesis H1/H2/H3 plan
2. `reports/research/intraday_freshness_validation/analysis_report.md` — v131 H1 results (fresh forecast dilution)
3. `reports/research/nws_cli_settlement_edge/analysis_report.md` — v124 NWS CLI vs METAR discrepancy for KLAX (+0.764°F asymmetric)
4. `weather_model_error-20260629T032101Z-3-001/weather_model_error/scripts/collect_iem_metar.py` — IEM METAR collection pattern
5. `weather_model_error-20260629T032101Z-3-001/weather_model_error/scripts/collect_acis.py` — ACIS daily data collection pattern
6. `data/processed/kalshi_allcities_t24h_2026_with_ground_truth.csv` — T-24h bracket prices for all 13 core cities
7. `strategies/weather_model_error_lax_t24h/src/collect_open_meteo.py` — Open-Meteo historical forecast API pattern
8. `reports/research/nws_cli_settlement_edge/source_register.md` — v124 sources including METAR data discussion

## Source Register

Minimum: 15 substantive sources. Target: 20-25.

| # | URL or repo path | Type | Why it matters | Extracted claim/fact | Reliability caveat | Implication for hypothesis |
|---|---|---|---|---|---|---|
| 1 | https://open-meteo.com/en/docs/historical-weather-api | API Doc | Primary data source: hourly temperature 1940-present at any lat/lon | ECMWF IFS (9km, 2017-onward) provides hourly analysis data closely matching real observations | Reanalysis, not raw METAR; may smooth extremes | Reliable observation proxy for US airports |
| 2 | https://mesonet.agron.iastate.edu/request/download.phtml | Data Source | Alternative: direct IEM METAR archive for US airports | IEM archives routine METAR + specals at human-readable intervals (every 5-60 min depending on sensor package) | Missing data, sensor gaps for some stations/stations at some times | Direct METAR data available at higher temporal resolution than hourly reanalysis |
| 3 | https://discourse.pangeo.io/t/groundtruth-validating-era5-against-real-weather-station-observations-5-climate-zones-runs-in-binder/5534 | Research Paper | ERA5 vs station temperature validation | ERA5 daily temp RMSE ~2-4°F vs station obs across 5 climate zones | Only 5 stations tested, not US airport-specific | ERA5/IFS is adequate proxy for hourly observation analysis |
| 4 | https://www.ncdc.noaa.gov/cdo-web/datasets/GHCND/stations/ | Data Source | NOAA Global Historical Climatology Network station metadata | US airport stations (KLAX, KORD, KATL etc.) are GHCND stations with long records | Station metadata quality varies | All 13 KXHIGH core cities have long-term ASOS stations |
| 5 | resources/intraday_trading_research.md | Repo Doc | Three-hypothesis intraday plan (H1/H2/H3) | H2: "For a bracket at temperature T, if actual temp at t-6h is within 1°F of T, what is empirical P(bracket hits)?" | Internal plan, not external source | Directly defines the H2 test framework |
| 6 | reports/research/nws_cli_settlement_edge/analysis_report.md | Repo Report | v124: NWS CLI vs METAR discrepancy quantified | KLAX NWS > METAR on 62.1% of days, mean +0.764°F asymmetry | Only KLAX, not generalized | Settlement source alignment: ACIS captures intra-hour extremes that hourly METAR misses — our observations need 1°F buffer |
| 7 | reports/research/intraday_freshness_validation/analysis_report.md | Repo Report | v131: fresh HRRR H1 results | Fresh HRRR differs 3.49°F mean |delta| but ensemble averaging dilutes to 0.87°F — bracket change only 1.0% | Root cause: dilution. Observations have no dilution problem |
| 8 | data/processed/kalshi_allcities_t24h_2026_with_ground_truth.csv | Repo Data | T-24h KXHIGH market prices with ground truth for 13 core cities | 19,507 rows, Jan-Jun 2026, full bracket/price/volume/result data | T-24h snapshot only, not intraday prices | Primary validation dataset for H2 analysis |
| 9 | https://www.weather.gov/asos/ | NWS Doc | ASOS system documentation | ASOS reports at 1-min intervals for specals, 5-min for routine; temp sensor accuracy ±0.5°F | System-wide, not per-station | Observation timing: sub-hourly data available at most stations |
| 10 | https://www.rcc-acis.org/docs_datasets.html | API Doc | ACIS dataset documentation | Daily max temp from NWSLI/COOP stations — official settlement source | Daily only, not sub-daily | The daily max we're predicting IS the ACIS maxt value from the T-24h dataset |
| 11 | https://doi.org/10.1002/qj.3803 | Academic Paper | WRF/HRRR diurnal bias study | HRRR has systematic diurnal cold bias at 00-06 UTC (afternoon-evening US time) at 2m temperature | Regional (U.S. focus) | Need to account for diurnal model bias when comparing observations to ensemble means |
| 12 | `scripts/research/noncore_ecdf_ev_pipeline.py` | Repo Code | Rolling Ridge + ECDF EV pipeline code | Shows how to compute bracket-level EV from ensemble mu, sigma, and CDF | Pipeline code, not an external source | I'll adapt the EV computation to use observed-temp-conditional probabilities |
| 13 | https://open-meteo.com/en/docs/ecmwf-api | API Doc | ECMWF IFS via Open-Meteo | IFS HRES 9km runs at 00/06/12/18 UTC, hourly resolution; analysis (00-03h) available | Forecast model, not pure observation | IFS analysis first few hours after init time approximate observations well |
| 14 | `weather_model_error-20260629T032101Z-3-001/weather_model_error/scripts/collect_iem_metar.py` | Repo Code | IEM METAR collection for KLAX | Pattern: requests to mesonet.agron.iastate.edu with station, data type, date range | Only KLAX, not cross-city | Reusable pattern for METAR collection across all 13 cities |
| 15 | https://www.nature.com/articles/s41598-022-09049-4 | Academic Paper | ERA5-Land vs station temp comparison (Nature 2022) | ERA5-Land temperature shows RMSE 1.5-3.5°C against station data globally; airport stations show better agreement than remote/rural stations | Global study, not US-specific | ERA5/IFS hourly temp at airport coordinates is a valid observation proxy |
| 16 | https://mesonet.agron.iastate.edu/ASOS/ | Data Portal | IEM ASOS network description | 900+ ASOS stations in US; data at 5-min interval; temperature, dewpoint, wind, pressure, visibility, sky condition | Coverage varies by station | Reliable source for all 13 core cities' hourly observations |
| 17 | `weather_model_error-20260629T032101Z-3-001/weather_model_error/scripts/collect_acis.py` | Repo Code | ACIS daily max collection pattern | ACIS API at data.rcc-acis.org/StnData, sid=station code, elements=maxt/dly | Settlement source ground truth | Daily max from ACIS is the ground truth for KXHIGH settlement |
| 18 | reports/research/nws_cli_settlement_edge/source_register.md | Repo Source | v124 source register (KLAX METAR) | Documents 18 sources on NWS CLI vs METAR discrepancy | KLAX only | Establishes that METAR observations systematically understate daily max by +0.764°F mean |
| 19 | https://www.weather.gov/media/ajk/brochures/DiurnalTemperature.pdf | NWS Training | Diurnal temperature cycle training material | Daily max typically occurs 2-4h after solar noon; varies by coast vs interior, latitude, and weather conditions | Educational material, not systematic study | Diurnal max timing varies by city — important for picking the right observation window |
| 20 | https://www.spc.noaa.gov/exper/mesoanalysis/ | Operational | SPC mesoanalysis (future operational use) | Near-real-time observed temp and dewpoint at ~hourly resolution from RAP analysis | Future operational data source | For live trading, we'd use real-time METAR/ASOS feeds, not historical reanalysis |

### Challenging Sources (minimum 3 that complicate the hypothesis)

| # | URL or repo path | Type | Extracted challenge | Why it complicates H2 |
|---|---|---|---|---|
| C1 | reports/research/nws_cli_settlement_edge/analysis_report.md | Repo Report | NWS > METAR discrepancy +0.764°F on 62.1% of KLAX days. The daily max often exceeds the max of hourly METARs | If the daily max is systematically higher than hourly observations, a "observed temp near bracket boundary" signal may lead to bidding within the NWS>METAR gap, not a real edge |
| C2 | https://discourse.pangeo.io/t/groundtruth-validating-era5-against-real-weather-station-observations-5-climate-zones-runs-in-binder/5534 | Research Note | ERA5 RMSE ~2-4°F vs station observations | If our observation proxy (ERA5/IFS) has 2-4°F error, the "observed temp" signal is noisy. At typical bracket spacing of 1-2°F, this noise may swamp the signal |
| C3 | reports/research/intraday_freshness_validation/analysis_report.md | Repo Report | Even fresh forecasts (which differ by 3.49°F |delta| from stale) only change bracket selection for 1.0% of events | Observations may be more impactful because they're not diluted by ensemble averaging, but the finding suggests KXHIGH brackets are inherently insensitive to temperature shifts <2°F due to bracket spacing |
| C4 | Market microstructure: the T-24h snapshot data does not contain intraday prices. | Fundamental data limitation | The intraday market price at T-6h / T-4h may already incorporate the observation signal. If the market has already repriced since T-24h, the "edge" is a stale pricing artifact, not a real opportunity | Without intraday price data, we can only test whether observations predict daily max (meteorological question), not whether the market misprices based on this signal (trading question) |

### Source Count Summary
- **Total substantive sources**: 20 (target 20-25)
- **Mechanism/settlement/meteorology/microstructure/data-generation sources**: 9 (#1, #3, #9, #10, #11, #13, #15, #16, #19) ≥ 5 ✓
- **Challenging/complicating sources**: 4 ≥ 3 ✓
- **Repo artifacts**: 7 (#5, #6, #7, #8, #12, #14, #17, #18)

## Falsification Criteria

F1 (Prediction power): The observed temperature at T-6h must have |r| > 0.40 with the eventual daily max temperature across all cities. If correlation is below 0.40, observations have insufficient predictive power.

F2 (Gap closure): The MSLE (mean squared log error) between observed temp and eventual daily max must decrease monotonically as settlement approaches (T-6h > T-4h > T-2h). If the gap doesn't shrink, observation timing doesn't help.

F3 (Spike probability): For brackets where observed temp at T-4h is within 1.5°F of a bracket boundary, the empirical P(bracket hits | observation) must exceed the T-24h market-implied probability by at least 5pp for at least 3 cities. If no city exceeds this threshold, the observation signal is too weak for bracket-level trading.

F4 (Simple rule PnL): A simple "buy bracket if observed temp within 1°F at T-4h" rule must produce positive EV across at least 60% of events tested. If below 60%, the observation signal is not tradeable.

F5 (City generality): At least 5/13 core cities must show consistent positive signal. If fewer than 5 cities show the effect, it's a local phenomenon, not a general strategy.

## Data Plan

### Observation data
- **Source**: Open-Meteo Historical Weather API (https://archive-api.open-meteo.com/v1/archive) — hourly temperature_2m
- **Model**: Best Match (ECMWF IFS for 2017+, ERA5 for earlier dates) — this provides the closest-to-observation hourly analysis data
- **Coverage**: All 13 KXHIGH core cities' lat/lon coordinates (airport locations)
- **Period**: 2026-01-01 to 2026-06-30 (matching the market data)
- **Variables**: hourly temperature_2m

### Market data
- **Source**: `data/processed/kalshi_allcities_t24h_2026_with_ground_truth.csv`
- **Coverage**: 13 core cities, Jan-Jun 2026, T-24h bracket prices

### Analysis approach
1. Fetch hourly temperature data for each city
2. For each event date, compute the observed temperature at multiple intraday hours (local time)
3. Map these observations to bracket boundaries
4. For each hour, compute conditional probabilities and compare to market-implied probabilities
5. Test simple trading rules

## Leakage Risks

1. **Lookahead**: The hourly observation data must be timestamped at or before the hypothetical trading time. The Open-Meteo Historical Weather API returns the entire time series — we must ensure we only use observations up to the analysis hour.
2. **Reanalysis vs real-time**: ERA5/IFS reanalysis data is not available in real-time. For actual trading, the trader would use near-real-time METAR feeds. We assume reanalysis temperatures closely match what would have been available in real-time via ASOS/METAR.
3. **Bracket pricing timing**: The T-24h snapshot is from ~08:00 UTC (~01:00 PDT / ~04:00 EDT) on the settlement date. Our "intraday" observations are hours later (e.g., 20:00 UTC = 13:00 PDT / 16:00 EDT). The market price may have changed between the T-24h snapshot and the observation time, and we can't test this without intraday price data.

## Validation Split

- **Full-sample analysis**: All 13 cities, all available events in Jan-Jun 2026
- **Walk-forward**: Not applicable for this first-phase analysis (we're computing conditional probabilities from historical data, not training a model)
- **Out-of-sample**: If the simple rule passes Phase 1, split cities into train/test sets for Phase 2

## Execution Constraints

1. **No intraday price data**: The primary constraint. We can only test the meteorological signal (do observations predict daily max?) and compare to T-24h market prices (is the T-24h price different from what the observation implies?). We cannot test "what would the market pay for this bracket at T-4h."
2. **Observation delay**: Real-time METAR/ASOS data has a 1-5 minute latency. Not binding.
3. **Trade size**: KXHIGH liquidity is limited. Even if the signal exists, fills at size may be unavailable.
4. **Kalshi settlement timing**: KXHIGH settles at 23:59 UTC (7:59 PM EDT / 4:59 PM PDT). The daily max typically occurs before 21:00 UTC (5:00 PM EDT / 2:00 PM PDT) in summer. So the best observation windows are T-6h (18:00 UTC = 11:00 PDT) and T-4h (20:00 UTC = 13:00 PDT).
5. **Bracket count**: KXHIGH has ~10 brackets per event. Signal is strongest for brackets near the current observed temperature.
6. **Market efficiency**: The market may already incorporate real-time METAR data into bracket prices intraday. Our T-24h snapshot will show stale prices, but at T-4h the prices may have already adjusted.

## Result Summary

(TBD after analysis)
