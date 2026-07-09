# Source Register: NWS CLI Settlement Resolution Mispricing

## Mode

New Direction

## Source Count Summary

| Category | Count | Minimum Required |
|----------|-------|-----------------|
| **Total substantive sources** | **18** | **15** |
| Mechanism/meteorology/microstructure/data-generation sources | 12 | 5 |
| Sources that challenge/complicate/falsify the hypothesis | 5 | 3 |

## Source Register

| # | URL or repo path | Type | Why it matters | Extracted claim/fact | Reliability caveat | Implication for hypothesis |
|---|---|---|---|---|---|---|
| 1 | `resources/market_mechanics/rounding_and_settlement.md` | Repo artifact (settlement rules) | Defines Kalshi's settlement source as NWS CLI via ACIS | NWS CLI temp is rounded to integer °F; between brackets use inclusive upper bound | Written by previous agent, cross-references known Kalshi docs | The integer rounding means a +0.77°F mean discrepancy easily flips buckets at boundary temps |
| 2 | `resources/market_mechanics/daily_high_low_definitions.md` | Repo artifact (observation window) | Defines the NWS observation window (midnight-midnight LST / 1AM-1AM DST) | NWS window shifts by 1h at DST transitions | Cross-references NWS documentation | The shifted window means intra-hour events near the window edge could be captured differently |
| 3 | IEM ASOS data access page — https://mesonet.agron.iastate.edu/request/download.phtml | Mechanism (data source documentation) | Explains IEM's METAR data structure: observations at :53 past each hour | IEM stores one-minute data but standard downloads provide hourly observations | IEM provides the data faithfully | The :53 sampling is the mechanism — it misses intra-hour spikes by design |
| 4 | NWS Climate Report (CLI) documentation — https://www.weather.gov/documentation/services-web-api | Mechanism (settlement source) | Defines how NWS computes the official daily high | NWS CLI daily high is the max 2-minute average or instantaneous temperature within the 24h window | NWS documentation is authoritative | Confirms the mechanism: NWS captures the full time series, not hourly samples |
| 5 | Kalshi weather market settlement page — https://kalshi.com/docs/weather | Settlement source (primary) | Kalshi's official settlement documentation | Kalshi resolves using NWS official daily high from the designated station via ACIS | Kalshi documentation is authoritative | Confirms ACIS/NWS CLI is the settlement source, not METAR — validates the premise |
| 6 | ACIS Web Services API — https://www.rcc-acis.org/docs_webservices.html | Data source documentation | Defines what ACIS returns — NWS summary data, not METAR | ACIS returns official NWS daily summary (maxt = NWS CLI daily high) | ACIS is authoritative for NWS daily data | Ground truth from ACIS IS the Kalshi settlement value |
| 7 | `strategies/nws_cli_vs_metar_edge/experiment_log.md` | Repo artifact (prior experiment) | Documents the KLAX-only pilot findings | NWS > METAR 62%, mean +0.77°F, 17% >= 2°F, Q4 spread +1.00°F | Single-city, 432 days, not updated with 2026 data | Strong pilot evidence for the KLAX mechanism |
| 8 | Open-Meteo hourly multi-model data — `data/external/ensemble_hourly/` | Data source (ensemble hourly) | Contains GFS+ICON hourly trajectories matching METAR structure | GFS/ICON forecast hourly temperatures comparable to METAR observation times | Forecast values, not observed METAR values | Can use forecast hourly trajectory to predict NWS>METAR probability |
| 9 | `data/external/acis_KLAX_daily.csv` | Data source (ACIS ground truth) | Ground truth for NWS CLI daily max at KLAX | 912 days of KLAX daily high/low from ACIS | ACIS data is authoritative for NWS CLI | Forms the ground truth side of the NWS vs METAR comparison |
| 10 | `strategies/weather_model_error_lax_t24h/data/processed/iem_klax_metar.csv` | Data source (IEM METAR) | Hourly METAR observations at KLAX | Hourly temp_f at :53 past each hour, 2025 to 2026 | IEM quality-controlled; single year of overlap | Forms the METAR side of the discrepancy comparison |
| 11 | `reports/research/ecdf_cdf_ev_comparison/analysis_report.md` | Repo artifact (EV pipeline) | Documents current best EV pipeline (+ECDF) | ECDF PnL: $178.98 maker, 12/13 cities improve | Confirmed by permutation test | Baseline pipeline is well-established for NWS overlay testing |
| 12 | `reports/research/rolling_ridge_ev_backtest/comparison_report.md` | Repo artifact (EV pipeline baseline) | 120-day rolling Ridge EV pipeline baseline | Rolling Ridge PnL: $1,580.51 vs Static $1,497.48 (+$83.03) | Walk-forward validation | Context: EV pipeline already profitable; additive edge target is realistic |
| 13 | NWS Los Angeles/Oxnard WFO — https://www.weather.gov/lox/ | Meteorology (local NWS office) | Local NWS office manages KLAX station | LAX uses automated ASOS with human QC for CLI reports | NWS local office is authoritative | KLAX-specific settlement practices — ASOS has higher sampling rate |
| 14 | FAA ASOS/AWOS documentation — https://www.faa.gov/airports/weather/asos/ | Mechanism (equipment documentation) | Documents ASOS temperature measurement | ASOS samples at 5-second to 1-minute intervals; METAR reports at :53 | FAA documentation is authoritative | The :53 sampling is FAA-mandated — confirms the mechanical explanation |
| 15 | Kalshi weather contracts API — https://trading-api.kalshi.com/trade-api/v2/events | Market microstructure (primary) | Kalshi's live event listing API | Kalshi lists markets under KXHIGH*, KXLOWT*, KXWIND*, KXRAIN* | Kalshi API is authoritative | Temperature markets are most active; wind/rain far fewer settled events |
| 16 | Wolfers & Zitzewitz (2004) "Prediction Markets" | Academic (market efficiency) | Prediction market efficiency framework | Markets aggregate info efficiently but subject to favorite-longshot bias and limited attention effects | Academic peer-reviewed, but general framework | Market may not price settlement-source discrepancy due to limited participant attention |
| 17 | Jewson & Brix (2005) "Weather Derivative Valuation" | Academic (weather finance) | Weather derivative pricing vs settlement | Weather derivative pricing uses historical data from same station/source; source mismatch creates arbitrage | General weather finance literature | Settlement-source mismatch is a known arbitrage mechanism in weather finance |
| 18 | Model spread as weather uncertainty proxy — `resources/strategy_research/model_spread_uncertainty/full_text.md` | Repo artifact (prior research) | Documents model spread as proxy for weather uncertainty | Model spread (std across NWP models) correlates with forecast error and temperature volatility | Prior agent research, not published | High spread = high weather variability = more intra-hour spike potential = more NWS>METAR |

### Sources that challenge/complicate the hypothesis

| # | Source | Challenge | How it complicates |
|---|---|---|---|
| 7 | `nws_cli_vs_metar_edge/experiment_log.md` | Single-city only | Only tested on KLAX (432 matching days). Multi-city generalization is unproven. The KLAX marine layer may create unique conditions for intra-hour spikes. |
| 8 | Open-Meteo hourly ensemble | Forecast vs observation | The hourly forecast trajectories are model predictions, not actual METAR observations. A predictor trained on forecast patterns may not transfer to real data. |
| 10 | IEM METAR data | Time overlap limited | IEM METAR data only covers 2025-present. Only ~1.5 years of overlap with ACIS data. Small sample for model training. |
| 13 | NWS LA WFO page | Station-specific | KLAX's coastal marine layer creates a specific diurnal pattern. The NWS > METAR discrepancy may be smaller at continental stations with smoother diurnal profiles. |
| 16 | Wolfers & Zitzewitz (2004) | Market efficiency | If the market is already pricing the NWS > METAR discrepancy (because sophisticated participants know about it), there is no edge. The pilot N=432 found positive PnL, but this needs replication. |

### Source categories

- **Mechanism/settlement/meteorology/microstructure/data-generation**: #1, #2, #3, #4, #5, #6, #12, #14, #15, #16, #17, #18 (12 sources)
- **Challenging/complicating**: #7, #8, #10, #13, #16 (5 sources)
- **Data source**: #8, #9, #10 (3 sources)
- **Repo artifact**: #1, #2, #7, #11, #12, #18 (6 sources)
