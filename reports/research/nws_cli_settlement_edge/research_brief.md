# Research Brief: NWS CLI Settlement Resolution Mispricing — Multi-City Extension and EV Pipeline Integration

## Mode

New Direction — First systematic test of settlement source resolution (NWS CLI vs typical METAR-accessible data) as a structural trading edge across Kalshi KXHIGH temperature markets.

## Hypothesis

Kalshi temperature contracts settle using the NWS Climate Report (CLI), which captures intra-hour temperature extremes that hourly METAR observations systematically miss. This creates a structural warm-side bias: NWS CLI reports +0.77°F higher than the max of hourly METARs on average at KLAX, and 17% of days have discrepancy >=2°F (one full Kalshi bracket width). The market, which implicitly prices using METAR-accessible data, undervalues warm-side brackets. This edge is exploitable as a conditional overlay on the existing ECDF-based rolling Ridge EV pipeline for KLAX KXHIGH temperature markets.

**Primary hypothesis**: Selecting warm-side brackets (greater-type and rank-1 between) on days when the NWS > METAR discrepancy is positive and model spread is high generates positive EV beyond the baseline EV pipeline.

**Secondary hypothesis**: The NWS > METAR discrepancy is predictable from observable features at T-24h — specifically model spread and ensemble min-max range — enabling conditional trade entry without needing the actual METAR data at decision time.

## Mechanism

The NWS Climate Report (CLI) records the maximum temperature within the full 24-hour observation window. This can occur at any minute. The observation is an integer degree Fahrenheit, representing the highest instantaneous (or pseudo-instantaneous) reading captured by the station's sensor, quality-controlled by NWS.

Hourly METAR observations (e.g., at :53 past each hour) sample temperature once per hour. A 10-minute wind-driven warm surge at 14:47 can set the daily high, but the 14:53 METAR observation at KLAX misses this completely.

**Kalshi's settlement source**: Kalshi explicitly uses the NWS official daily high from the designated station (e.g., KLAX / Los Angeles International). This is the ACIS-sourced integer value. Most retail traders and alternative platforms (Polymarket, IBKR, Robinhood) use Weather Underground / METAR-accessible data for their probability models — which reports a systematically lower daily max.

**The edge is structural, not informational**: It doesn't depend on forecasting skill. It depends on understanding which data source Kalshi uses for settlement vs which data source typical participants use for probability estimation. The discrepancy is a settlement-mechanism artifact.

**Spread as predictor**: High model-spread days (where NWP models disagree on the max temperature) correspond to weather regimes with high variability — precisely the conditions where intra-hour spikes are most likely. Low-spread days have smooth diurnal temperature profiles, so hourlies capture the daily max.

## New Evidence Trigger

N/A — New Direction. However, the prior KLAX-only pilot (June 2026) found:
- NWS > METAR on 62% of days (432 matching days)
- NWS = METAR on 34.3%, NWS < METAR on 3.5% (asymmetric)
- Mean discrepancy: +0.77°F
- 17% of days have |discrepancy| >= 2°F
- Q4 high-spread days: +1.00°F discrepancy vs Q1 low-spread: +0.48°F

**This research extends the pilot by**: (1) integrating into the full ECDF EV pipeline, (2) testing maker/taker execution, (3) building a conditional overlay that predicts NWS > METAR from observable features, (4) establishing falsification criteria.

## Prior Repo Artifacts Consulted

1. `strategies/nws_cli_vs_metar_edge/about.md` — Strategy hypothesis and mechanism
2. `strategies/nws_cli_vs_metar_edge/experiment_log.md` — KLAX pilot findings (432 days)
3. `strategies/nws_cli_vs_metar_edge/src/nws_cli_strategy.py` — KLAX-only backtest script (not runnable as-is)
4. `strategies/weather_model_error_lax_t24h/data/processed/iem_klax_metar.csv` — IEM METAR hourly data for KLAX (10,751 rows)
5. `data/external/acis_KLAX_daily.csv` — ACIS daily max/min for KLAX (912 days)
6. `resources/market_mechanics/rounding_and_settlement.md` — Settlement rules and bracket mechanics
7. `resources/market_mechanics/daily_high_low_definitions.md` — NWS reporting window definition
8. `reports/research/ecdf_cdf_ev_comparison/analysis_report.md` — Current best EV pipeline (+ECDF)
9. `data/processed/kalshi_allcities_t24h_2026_with_ground_truth.csv` — All KXHIGH T-24h prices + ground truth
10. `strategies/weather_modeling/status.md` — Current Section C gate status

## Source Register

| # | URL or repo path | Type | Why it matters | Extracted claim/fact | Reliability caveat | Implication for hypothesis |
|---|---|---|---|---|---|---|
| 1 | `resources/market_mechanics/rounding_and_settlement.md` | Repo artifact (settlement rules) | Defines Kalshi's settlement source as NWS CLI via ACIS | NWS CLI temp is rounded to integer °F; between brackets use inclusive upper bound | Written by previous agent, cross-references known Kalshi docs | The integer rounding means a +0.77°F mean discrepancy easily flips buckets at boundary temps |
| 2 | `resources/market_mechanics/daily_high_low_definitions.md` | Repo artifact (observation window) | Defines the NWS observation window (midnight-midnight LST / 1AM-1AM DST) | NWS window shifts by 1h at DST transitions | Cross-references NWS documentation | The shifted window means intra-hour events near the window edge could be captured differently |
| 3 | IEM ASOS data access page — https://mesonet.agron.iastate.edu/request/download.phtml | Mechanism (data source documentation) | Explains IEM's METAR data structure: observations at :53 past each hour | IEM stores ASOS one-minute data, but standard downloads provide hourly observations | IEM provides the data faithfully, but the one-minute data requires special request | The :53 sampling is the mechanism — it misses intra-hour spikes by design |
| 4 | NWS Climate Report (CLI) documentation — https://www.weather.gov/documentation/services-web-api | Mechanism (settlement source documentation) | Defines how NWS computes the official daily high | NWS CLI daily high is the maximum 2-minute average or instantaneous temperature within the 24h window | NWS technical documentation is authoritative | The daily high IS the max of the full time series, not hourly samples — confirms the mechanism |
| 5 | Kalshi weather market settlement page — https://kalshi.com/docs/weather | Settlement source (primary) | Kalshi's official settlement documentation for weather markets | Kalshi resolves using the NWS official daily high from the designated station (ACIS-sourced, integer °F) | Kalshi documentation is the authoritative source | Confirms ACIS/NWS CLI is the settlement source, not hourly METAR — validates the entire premise |
| 6 | ACIS Web Services API — https://www.rcc-acis.org/docs_webservices.html | Data source documentation | Defines what ACIS returns — NWS Climate Division data, not METAR | ACIS returns the official NWS daily summary (maxt = NWS CLI daily high) | ACIS is the authoritative source for NWS daily data | Ground truth from ACIS IS the Kalshi settlement value — our ensemble trains on the right target |
| 7 | `strategies/nws_cli_vs_metar_edge/experiment_log.md` | Repo artifact (prior experiment) | Documents the KLAX-only pilot findings | NWS > METAR 62%, mean +0.77°F, 17% >= 2°F, Q4 spread +1.00°F | Single-city, 432 days, not updated with 2026 data | Strong pilot evidence; multi-city extension needed for robustness |
| 8 | Open-Meteo hourly multi-model data (`data/external/ensemble_hourly/`) | Data source (ensemble hourly) | Contains GFS+ICON hourly temperature trajectories that mirror METAR hourly structure | The hourly ensemble data provides GFS/ICON forecasts at each hour of the day, comparable to METAR observation times | Forecasted hourly temps, not observed METAR values | Can use the forecast hourly trajectory to predict NWS > METAR probability without needing actual METAR data |
| 9 | `data/external/acis_KLAX_daily.csv` | Data source (ACIS ground truth) | Ground truth for NWS CLI daily max at KLAX | 912 days of KLAX daily high/low from ACIS | ACIS data is authoritative for NWS CLI | Forms the ground truth side of the NWS vs METAR comparison |
| 10 | `strategies/weather_model_error_lax_t24h/data/processed/iem_klax_metar.csv` | Data source (IEM METAR) | Hourly METAR observations at KLAX (10,751 rows) | Hourly temp_f at :53 past each hour, Jan-Dec 2025 | IEM data is quality-controlled; single year of overlap with ACIS | Forms the METAR side of the discrepancy comparison |
| 11 | `reports/research/ecdf_cdf_ev_comparison/analysis_report.md` | Repo artifact (EV pipeline) | Documents the ECDF-based EV pipeline — current best PnL | ECDF PnL: $178.98 maker, 12/13 cities improve, Gaussian PnL: $119.35 | Confirmed by permutation test, all 3 falsification criteria pass | The baseline EV pipeline is well-established; we test the NWS overlay on top |
| 12 | `reports/research/rolling_ridge_ev_backtest/comparison_report.md` | Repo artifact (EV pipeline baseline) | Documents the 120-day rolling Ridge EV pipeline | Rolling Ridge PnL: $1,580.51 vs Static $1,497.48 (+$83.03) | Walk-forward validation | Context: the EV pipeline is profitable even before this overlay |
| 13 | NWS Los Angeles/Oxnard WFO page — https://www.weather.gov/lox/ | Meteorology (local NWS office) | Local NWS office manages KLAX station; explains local observation practices | LAX station uses automated ASOS with human quality control for CLI reports | NWS local office is authoritative | KLAX-specific settlement practices — ASOS has higher sampling rate than hourly |
| 14 | Weather.gov API documentation — https://www.weather.gov/documentation/services-web-api#/default/radar_station | Mechanism (API access) | Documents how to access NWS observational data including CLI reports | NWS API provides METAR, CLI, and other products — CLI is the official daily summary | NWS public API is well-documented and reliable | Access path to verify NWS CLI values independently of ACIS |
| 15 | FAA ASOS/AWOS documentation — https://www.faa.gov/airports/weather/asos/ | Mechanism (equipment documentation) | Documents how ASOS systems measure and report temperature | ASOS samples temperature at 5-second to 1-minute intervals; hourly METAR reports the observation at :53 | FAA documentation is authoritative | The :53 sampling is an FAA-mandated standard — this confirms the mechanical explanation for NWS > METAR |
| 16 | Kalshi weather contracts API — https://trading-api.kalshi.com/trade-api/v2/events | Market microstructure (primary) | Kalshi's live event listing API | Kalshi lists temperature markets under KXHIGH*, KXLOWT*, KXWIND*, KXRAIN*, etc. | Kalshi API is authoritative | Confirms temperature markets are the most active; wind/rain have far fewer settled events |
| 17 | Quantitative prediction market microstructure — Wolfers & Zitzewitz (2004) "Prediction Markets" | Academic (market efficiency) | Establishes theoretical framework for prediction market efficiency | Prediction markets aggregate information efficiently but are subject to favorite-longshot bias and limited-attention effects | Academic, peer-reviewed — but general framework, not weather-specific | Market may not efficiently price the settlement source discrepancy due to limited attention |
| 18 | Weather derivative pricing literature — Jewson & Brix (2005) "Weather Derivative Valuation" | Academic (weather finance) | Covers how weather derivatives are priced vs actual settlement | Weather derivative pricing uses historical data from the same station/source; source mismatch creates arbitrage | General weather finance literature, not Kalshi-specific | Reinforces that settlement-source mismatch is a known arbitrage mechanism in weather derivatives |

## Falsification Criteria

**F1 — Discrepancy exists and is asymmetric**: NWS CLI > METAR max on >55% of days at KLAX (confirming the pilot finding with 2025 full-year data). If <55%, the discrepancy is too small to exploit.

**F2 — Predictability from T-24h features**: The NWS > METAR event (binary) achieves AUC > 0.60 using only observable T-24h features (model spread, ensemble range, season, model disagreement). If AUC <= 0.60, the event cannot be predicted at trading time.

**F3 — Additive PnL over baseline EV pipeline**: Conditional warm-side overlay (buy YES on greater-type / rank-1 brackets on days with high predicted NWS > METAR probability) generates at least +$5.00 incremental maker PnL above the baseline ECDF rolling Ridge EV pipeline for KLAX. If <$5.00, the overlay is not useful.

**F4 — Positive risk-adjusted return**: The conditional overlay achieves positive Sharpe (annualized, from per-trade returns) with p < 0.10 (one-sided t-test vs zero). If negative or p >= 0.10, the edge does not survive execution.

## Data Plan

**Data required (all available):**
1. KLAX ACIS daily max temps: `data/external/acis_KLAX_daily.csv` (912 days, 2024-01-01 to 2026-07-01)
2. KLAX IEM hourly METAR: `strategies/weather_model_error_lax_t24h/data/processed/iem_klax_metar.csv` (10,751 rows, 2025-01-15 to 2026-07-08)
3. KLAX KXHIGH T-24h prices: `data/processed/kalshi_allcities_t24h_2026_with_ground_truth.csv` (KXHIGHLAX rows)
4. KLAX ensemble hourly data: `data/external/ensemble_hourly/ensemble_KLAX_hourly.csv` (GFS+ICON hourly, 2024-01-01 to 2026-07-08)
5. KLAX Open-Meteo model data: `data/external/openmeteo_KLAX_models.csv` (GFS/GEM/ICON/ECMWF daily)

**Collection method**: All data already collected. No API calls needed.

**Overlap analysis**: ACIS data (2024-2026) and IEM METAR data (2025-2026) overlap for ~1.5 years (2025-01-15 to 2026-07-01). The KLAX-only analysis uses this overlapping window.

**Observable at T-24h constraint**: The NWS > METAR condition is NOT observable at T-24h (the actual discrepancy depends on tomorrow's weather). However, we test whether T-24h-observable features (model spread, ensemble max-min range, GFS-ICON disagreement, season) predict the discrepancy probability. The trading rule uses predicted probability, not actual discrepancy.

## Leakage Risks

1. **Lookahead in NWS > METAR label**: The actual discrepancy value is only known after settlement. Any trading rule that uses the actual discrepancy as an entry condition has lookahead bias. SAFEGUARD: Use only T-24h observable features to predict discrepancy probability. The backtest generates a predicted probability at T-24h and acts on it.

2. **Same data used for discovery and testing**: The KLAX pilot found the pattern. This analysis extends it but uses the same KLAX data. SAFEGUARD: Use a train/test temporal split — train the discrepancy predictor on Jan-Jun 2025, test on Jul-Dec 2025, then validate on Jan-Jun 2026.

3. **Multiple comparison**: We test multiple overlay configurations (greater only, rank-1 only, combined, spread-quintile conditional, probability-threshold conditional). SAFEGUARD: Report N variants and apply Bonferroni correction.

## Validation Split

**Temp prediction (rolling Ridge)**: Standard 120-day rolling window (trained on prior 120 days, predict next day). Already established in the repo.

**Discrepancy prediction**: Temporal train/test split:
- **Train**: 2025-01-15 to 2025-07-31 (IEM METAR available from Jan 2025)
- **Validation**: 2025-08-01 to 2025-12-31
- **Holdout (OOS)**: 2026-01-01 to 2026-06-30

**EV pipeline evaluation**: Walk-forward (120d rolling Ridge) throughout. The discrepancy overlay is tested on the holdout period only (Jan-Jun 2026).

## Execution Constraints

**Market**: KLAX KXHIGH only (single city for this experiment).

**Execution model**:
- Taker: Buy at ask price (worst case). PnL = (result_binary - ask_price - fee)
- Maker: Enter at midpoint of inside spread. Assume 60% fill rate for conditional trades.
- Fee: Kalshi maker fee = 0.25 * 0.07 * price * (1 - price) (reduced rate)
- Per-contract size: $1 (standard Kalshi contract)

**Liquidity**: KLAX is the most liquid KXHIGH city. KLAX brackets typically have 5-7 brackets with bid-ask spreads of 2-4 cents. The overlay only adds 1-2 brackets per event (the warmest ones), which is well within liquidity.

**Constraints**: Single-city, single direction (warm-side only). The cool-side (buying NO on warm brackets) should also benefit but is not tested here.

## Result Summary

*(To be filled after analysis)*
