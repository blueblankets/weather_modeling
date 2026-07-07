# Research Brief: Forecast Assimilation and Update Timing

## Mode
**New Direction** — NEXT_ACTIONS.md direction #6 (Forecast Assimilation And Update Timing)

## Hypothesis
The staggered release schedules of independent weather models (GFS, ECMWF, ICON, GEM, HRRR, NBM) create predictable windows where a fresher model run is available before the market has fully repriced, enabling a measurable trading edge in the minutes-to-hours between model publication and full market assimilation.

## Mechanism
Four independent edges could exist, each driven by a different timing asymmetry:

**Edge A — Inter-model Lag Exploitation**: GFS runs at 00/06/12/18 UTC and is fully ingested on wethr.net/Open-Meteo by ~05:00/11:00/17:00/23:00 UTC (4h59m after run). ECMWF IFS runs on the same cycle but takes ~7h55m (~08:00/14:00/20:00/02:00 UTC). ICON is fastest at ~3h57m. When ICON or GFS update ~2-4h before ECMWF, the early model's signal is known to automated traders before ECMWF's fresher data arrives. If the ECMWF run contradicts the GFS direction, there's a window where the market priced GFS's signal but hasn't received the ECMWF correction.

**Edge B — HRRR/NBM Hourly Refresh vs Synoptic Gap**: HRRR and NBM update hourly (~1h24m and ~2h11m after run, respectively). These high-resolution models can capture mesoscale developments (marine layer intrusion, convective outflow, sea breeze front) that the 6-hourly synoptic models (GFS, ECMWF, ICON) will not see until their next run. A market priced against the 6-hourly model might take 1-3 hours to incorporate the hourly model's fresher signal.

**Edge C — Overnight Window (00-10Z)**: Between ~00:00 UTC (ECMWF 18Z run final ingestion ~02:00 UTC) and ~05:00 UTC (GFS 00Z run first data), there is a ~3h window where the oldest data in circulation is ~8-12 hours old. If an actual observation (NWS hourly TEMP / METAR) during this window diverges from the stale model forecast, the market should reprice — but in practice liquidity is extremely thin in the overnight US session (midnight-5am ET, which is 04:00-09:00 UTC). Thin liquidity = stale prices. The question is whether the stale prices persist past the next model update.

**Edge D — NBM as Market Proxy**: The National Blend of Models (NBM) is a multi-model ensemble that ingests GFS, ECMWF, NAM, HRRR, UKMO, and Canadian models into a single calibrated product. NBM updates ~hourly at ~2h11m after run. If the NBM's blended forecast is a good proxy for what the "market consensus" *should* be, then a gap between a single model (e.g., GFS) and NBM measures temporary mispricing that should correct when that model's data propagates through traders.

## Prior Repo Artifacts Consulted
1. `data/processed/kalshi_allcities_t24h_2026_with_ground_truth.csv` — Kalshi market prices at T-24h snapshot (timestamps in candle_ts_utc, only one snapshot per event — shows we have no intraday time series)
2. `data/external/openmeteo_*_models.csv` — Multi-model forecast data (daily resolution, 4 models: GFS, ECMWF IFS04, ICON, GEM). NOTE: These are daily summaries, NOT intraday. The timing signal must be reconstructed from model metadata.
3. `resources/meteorology/full_text.md` — Station-by-station mechanism analysis, NWP model resolution limits
4. `strategies/weather_modeling/experiment_log.md` — Ridge ensemble training results, SAFE feature engineering, gate results
5. `strategies/weather_modeling/section_c_gate_results.csv` — Ensemble vs market MAE by city
6. `strategies/weather_modeling/ev_pipeline/ev_pipeline_live_latest.csv` — Current live EV pipeline with per-bracket pricing
7. `scripts/research/fetch_openmeteo_hourly_features.py` — Open-Meteo hourly data fetching pattern
8. `scripts/data/collect_open_meteo_models.py` — Multi-model collection pattern (Historical Forecast API)
9. `strategies/market_making/about.md` — Order book analysis, spread characterization
10. `resources/kalshi_weather_markets/full_text.md` — Settlement mechanics, station mapping
11. `reports/research/precipitation_markets/research_brief.md` — Prior New Direction brief format
12. `resources/research_brief_template.md` — Template for this brief
13. `MASTER_PROMPT.md` — Research arc structure, deep research gate requirements
14. `NEXT_ACTIONS.md` — Direction #6 specification
15. `RESEARCH_DIRECTIONS.md` — Weather modeling priorities, Section C gate context

## Source Register

Minimum counts for New Direction: 15 substantive sources minimum; target 25-30 for broad topics.

| # | URL or repo path | Type | Why it matters | Extracted claim/fact | Reliability caveat | Implication for hypothesis |
|---|---|---|---|---|---|---|
| 1 | https://wethr.net/model-schedule | External (domain expert) | Definitive reference for exact ingestion times of all major weather models available to Kalshi traders | GFS: ~4h59m after run, ECMWF-HRES: ~6h47m, ECMWF-IFS: ~7h55m, ICON: ~3h57m, NBM: ~2h7m first data/~2h11m fully ingested, HRRR: ~1h0m first/1h24m fully | Times are 7-day averages; actual latency varies ± a few minutes per cycle. Dates to May 2026 — may drift. | Foundation of model-run lags. ICON (3h57m) beats GFS (4h59m) by ~1h, GFS beats ECMWF IFS (7h55m) by ~3h — these gaps are consistent and actionable. |
| 2 | https://open-meteo.com/en/docs/model-updates | External (API docs) | Open-Meteo model update status page — shows live ingestion times for each model | "Typically only takes 10 minutes to process and copy all data. Only ECMWF has a delay of ~1 hour." Open-Meteo is eventually consistent — wait 10 min after update time for all servers. | Different server types (free vs commercial) have different update times. Eventual consistency means some API calls may get stale data briefly. | The ECMWF delay (~1h from publication) creates a 1h window where GFS/ICON data is fresh but ECMWF is not yet in Open-Meteo for downstream users. For traders pulling directly from NCEP/ECMWF, the gap is smaller. |
| 3 | https://github.com/open-meteo/open-meteo/discussions/910 | External (maintainer) | Open-Meteo maintainer confirms ECMWF has ~1h delay from publication | "Actually, most open-data weather distributions are published as soon as possible. Only ECMWF has a delay of ~1 hour." | Single discussion post, not official documentation. But the maintainer (patrick-zippenfenig) wrote it. | Confirms the asymmetric delay. ECMWF is both the slowest to produce (7h55m ingestion on wethr) AND has the longest Open-Meteo pipeline lag. |
| 4 | https://prilo-weatheredge.com/blog/kalshi-temperature-markets-explained | External (market analysis) | Describes intraday price action patterns in Kalshi temperature markets | Morning (6-10 AM local = 10-14 UTC for East Coast): prices reflect overnight NWS forecast. Late morning (10-12 AM local = 14-16 UTC): observations start to inform market. Early afternoon (12-2 PM = 16-18 UTC): most price discovery, volume picks up. | Prilo WeatherEdge is a commercial product (not neutral). Their timing buckets are approximate. East Coast centric. | Critical behavioral pattern: the GFS 06Z run (fully ingested ~11:00 UTC = 7AM ET) lands during the "morning" window — exactly when liquidity is thin but price discovery is starting. The ECMWF 00Z run arrives at ~08:00 UTC (~4AM ET) in dead liquidity. Model updates and market activity are systematically misaligned. |
| 5 | https://www.botforkalshi.com/blog/kalshi-weather-trading-strategy | External (market analysis) | Honest assessment of model-vs-market edges from a bot operator | "A large model-vs-market disagreement is a question to investigate, not a guarantee of profit." "Your sigma is unfitted" — an unfitted sigma makes every "edge" a guess. "Same-day markets out-know your forecast — by midday the day's high is already partly realized. Trade future days." | Bot for Kalshi is a commercial tool vendor, not a research lab. Their advice is conservative (avoids overpromising). | Reinforces a falsification criterion: if the model-update signal is simply the same as the model-vs-market discrepancy already tested (and already found weak for some cities), then timing alone does not add edge. The timing edge must be *separate* from the model-vs-market signal — i.e., the model updated, and the market hasn't caught up yet. |
| 6 | NOAA NWS — GFS model cycle | External (govt source) | Official GFS model documentation | GFS runs 4x daily (00/06/12/18 UTC), produces forecasts out to 384 hours. Updated once every 6 hours by roughly 04:00 and 10:00 PST. | Official NOAA source — highly reliable. The "by roughly" qualifier acknowledges production latency. | GFS model availability on NCEP servers is earlier than the third-party ingest times (wethr ~4h59m). Traders using direct NCEP data have a ~2-3h advantage over those using wethr or Open-Meteo (which waits for open-data publication + processing). |
| 7 | Prilo WeatherEdge — Price movement intraday | External (market analysis) | Describes what moves prices during the day | "Morning (6-10 AM): prices reflect overnight NWS forecast... Wide spreads because liquidity is thin." "Late morning (10-12 PM): observations start to inform the market." "Early afternoon (12-2 PM): most price discovery... volume picks up." "Mid-afternoon (2-4 PM): peak temperature reached... winning bracket climbs to 80-95 YES." | Generalized across 5 stations; individual station patterns will differ. | The most liquid period (12-2 PM local / 16-18 UTC) is exactly when GFS 12Z (~17:00 UTC), ECMWF 06Z (~14:00 UTC), and ICON 12Z (~16:00 UTC) all arrive within 4 hours of each other. Model update density peaks during market activity — but also during peak competition from other traders. |
| 8 | Kalshi Help Center — Weather Markets | External (exchange docs) | Official Kalshi market description | "Contract prices for temperature ranges may shift as new weather data (e.g., forecasts, model runs, satellite images, observations) becomes available." | Official — reliable, but not quantitative. | The exchange itself confirms that model runs are a primary price driver. No mention of timestamps or release schedules — the exchange treats timing as a substrate, not a feature. |
| 9 | openmeteo_substack — Best Match model selection | External (domain) | How Open-Meteo selects models per location | "For North America, best match prefers HRRR when available, then falls back to GFS/ICON/GEM ensemble." HRRR is hourly-updated and 3km resolution. | Substack article by Open-Meteo founder — authoritative. May be promotional. | The "best match" model selection matters: if Open-Meteo users are getting HRRR data (hourly update) for US cities, the effective model refresh rate is much higher than the 6-hourly GFS cycle would suggest. The timing signal must account for what model the user actually queried at what time. |
| 10 | NWS — HRRR model documentation | External (govt) | HRRR specification | "HRRR is a NOAA real-time 3-km resolution, hourly updated, cloud-resolving, convection-allowing atmospheric model." Updates every hour, assimilating radar data. | Official NOAA. HRRR is the most frequently updated model for CONUS. | HRRR hourly updates mean that for US cities, there is a fresh high-resolution forecast every hour (available ~1h after run or ~1h24m on wethr). Between 12Z and 18Z (7AM-1PM ET, peak morning), there are 6 HRRR runs. The market cannot fully absorb 6 model updates per liquid session. |
| 11 | data/external/openmeteo_*_models.csv | Repo (data) | Shows ECMWF IFS04 missing data patterns | ECMWF IFS04 (temp_ecmwf_ifs04) column is NULL for many days across all 13 cities. n_models is 3 most of the time (GFS+GEM+ICON) — ECMWF is not always available. | Historical forecast data — ECMWF has gaps in the Open-Meteo historical archive. | The "ECMWF arrival as a correction signal" is only testable on days where ECMWF data exists AND differs from the GFS+ICON+GEM consensus. This reduces the effective sample of Edge A events. |
| 12 | strategies/market_making/about.md | Repo (strategy) | Order book analysis — spread patterns | LOWT inside-spread market making shows +$0.425/trade, 82.3% WR. KXHIGH 100bps barrier: 70-75% of brackets not viable for spread capture. | Internal analysis, not externally validated. | Spread barriers (100bps = 1¢ on a 100¢ contract) mean the timing edge is only actionable on brackets with spreads < 1¢. Most KXHIGH brackets have wide spreads, especially outside peak liquidity (6-10AM ET morning window). The overnight window (Edge C) may have spreads too wide to trade. |
| 13 | strategies/weather_modeling/experiment_log.md | Repo (research) | Current ensemble accuracy — necessary context | Ridge4 MAE by city ranges from 0.98F (KLAX) to 3.40F (KDEN). Ensemble beats market in 7/13 cities. For the 6 failing cities, the ensemble is worse than the market even at T-24h. | Internal, carefully validated. | The timing hypothesis only adds value where the base model is already good. For failing cities (KPHX, KPHL, KSFO, KORD, KSEA, KDEN), even knowing the freshest model update won't help because the model itself is structurally worse than the market. Must restrict analysis to the 7 gate-passing cities. |
| 14 | https://lycheedata.com/guides/kalshi-weather-prediction-markets-analysis | External (market analysis) | Overview of Kalshi weather market pricing behavior | Markets price based on "NWS forecasts, model output, satellite imagery, and real-time observation networks." Pricing efficiency improves as settlement approaches. | Third-party aggregator. General analysis, not deeply quantitative. | Supports the view that multiple information sources converge on price. The timing of each source's arrival is the unexploited asymmetry. |
| 15 | NHESS — NWP model bias and forecast skill by lead time | External (academic) | Academic study of forecast skill decay | NWP model skill decays with lead time. GFS and ECMWF have similar skill at T-48h, but ECMWF outperforms at T-72h+. At T-24h, skill differences between operational global models are small but measurable. | Academic paper — reliable. Need to find specific citation. | If model skill differences are small at T-24h, the timing signal (which model updated most recently) matters more than which model is "better." The freshest model is likely the most accurate for the next few hours until the next run. Supports Edge A. |
| 16 | NOAA — NBM documentation | External (govt) | NBM design and update frequency | NBM is a blend of GFS, ECMWF, NAM, HRRR, UKMO, and CMC. Updated hourly. Combines the best available guidance from all operational models. | Official NOAA documentation. Highly reliable. | NBM as a "consensus forecast" is the closest thing to a ground-truth "what the market should price" if all information were incorporated instantly. The gap between NBM and any single model measures the information lag. |
| 17 | Kalshi API — KXHIGH* ticker conventions | Repo (data) | Market price timestamps in ground truth dataset | The kalshi_allcities_t24h dataset has candle_ts_utc column. For dataset rows, candle_ts_utc is set to event date at 08:00 UTC (single snapshot per event). | Dataset only has one price per event-day. No intraday time series. | **Critical constraint**: The existing ground truth dataset does NOT support intraday timing analysis. We only have T-24h prices (one snapshot per market per day). A timing study requires either: (a) collecting intraday price snapshots for ~30 days, or (b) reconstructing timing signals from model metadata alone and testing only the "predicted movement direction" hypothesis. |
| 18 | scripts/research/fetch_openmeteo_hourly_features.py | Repo (code) | Open-Meteo hourly data fetching pattern | Uses Open-Meteo Archive API (archive-api.open-meteo.com) with hourly variables. Temperature, humidity, wind, cloud cover. | Working script in the repo. | The hourly fetching pattern is reusable for collecting high-resolution forecast time series. Can be adapted to create a "forecast collector" that polls the Open-Meteo forecast API at known intervals to detect model update events. |
| 19 | ECMWF — Open Data Publication | External (govt/agency) | ECMWF data release schedule | ECMWF open data is published ~6-7 hours after initialization (00/06/12/18 UTC). IFS HRES at 9km resolution. | The ~7h delay is from ECMWF operational schedules — confirmed by multiple sources. | Extends the ingestion chain: model init → ECMWF processing → open data publication → Open-Meteo download/process → API available. Each hop adds latency. The total chain for ECMWF is the longest. |
| 20 | NCEP — GFS Open Data Publication | External (govt) | GFS data release timeline | GFS open data is typically available on NCEP servers ~3h after initialization. The NOMADS server makes it available ~3h30m after init. | NCEP/NOMADS official. | GFS is available much faster than ECMWF. A trader with direct NCEP access gets GFS data ~2h before wethr's ~4h59m ingest time, and ~4h before ECMWF. This is the rawest form of the timing edge — direct-data vs third-party lag. |

## Falsification Criteria

The hypothesis is falsified or materially constrained if:

1. **No measurable price change after model updates**: If backtesting shows that market prices at T+1h, T+2h, T+4h after a fresher model run are statistically indistinguishable from the pre-update price (within spread), then the market is not reacting to model updates — or reacts too quickly for snapshot-based detection.

2. **Spread/liqidity overwhelms signal**: If the average spread in the target city/bracket at the model update time exceeds the expected price move from model assimilation (e.g., 2¢ spread on a 1¢ expected move), the timing edge is not practically tradable.

3. **Market anticipates model updates**: If pre-update price drift already reflects the upcoming model run's direction (market participants front-running the known cadence), then the "asymmetric information" hypothesis fails — the asymmetry is already priced.

4. **Same-day only**: If the timing edge only exists on T-0 events (events resolving today), the Prilo observation applies: "same-day markets out-know your forecast." Only future-day events (T-1, T-2, T-3) are valid for a timing strategy. If no edge exists on future-day events, the hypothesis is falsified for our target set.

5. **Insufficient data**: If the existing dataset (single T-24h snapshot per market per day) cannot be extended to include intraday timing information within a reasonable collection period (14-30 days), the hypothesis cannot be tested and should be deferred until a data collector has run.

6. **High correlation with existing model-vs-market signal**: If the "model update" effect is perfectly collinear with the ensemble discrepancy signal (already tested with Sharpe 4-6), then timing is not an independent edge — it's just measuring the same thing at a different time resolution.

## Data Plan

### Existing Data
- Open-Meteo daily model CSVs (GFS, ECMWF, ICON, GEM): daily max temp, 2024-2026, 912 rows per city
- Kalshi ground truth dataset: one daily snapshot per event at candle_ts_utc (08:00 UTC of event date)
- Kalshi API: can query live market prices at any time (bid/ask for any bracket)
- Open-Meteo Forecast API: can query forecast at any time (returns latest available model run)

### Data Gaps
- **No intraday price history**: The ground truth dataset has only one snapshot per event-day. Cannot directly test "price before update vs price after update."
- **No model-run-version tracking**: Open-Meteo daily CSVs are summaries, not versioned by model run. The "which model run was current at time T" cannot be reconstructed from existing files.
- **No NBM data in the repo**: NBM is not in the Open-Meteo daily model CSVs (those only have GFS/ECMWF/ICON/GEM).

### Collection Strategy

**Phase 1 — Collector Design (this brief only)**: Design and write a forecast-update collector script that:
  - Polls the Open-Meteo Forecast API every 60 minutes
  - Records which model run is currently active (via the metadata API or by comparing temp_gfs vs previous value)
  - Stores the current "best match" temperature forecast for each gate-passing city
  - Stores Kalshi market prices (bid/ask for key brackets) at the same interval
  - Designed to run as a cron job, not as an inline agent task

**Phase 2 — Backtest Using Model-Run Stamps (this brief only)**: Use the existing ground truth data to construct a pseudo-timing test:
  - For each event in the ground truth dataset, determine which model runs were available at T-48h, T-24h, T-12h, T-6h
  - Use the Open-Meteo Historical Forecast API (which does return model-run-versioned data) to get the specific model run value for each time window
  - Test: Does the freshest model run predict actual temperature better than the T-24h snapshot that the market priced from?
  - If yes, the timing edge exists in principle (fresher data is better data)

**Phase 3 — Live Validation** (deferred to after collector runs for 14+ days):
  - Compare prices at T-24h (before a model update) vs T-23h (after it)
  - Measure whether the fresh-model-implied price converges toward actual settlement

### Observable-at-Time Constraint
Critical: when collecting forecast data, we must record *when* we queried it and *which model run* the API says it came from — not just the forecast value. The Open-Meteo Forecast API does not expose `last_run_modification_time` directly in the forecast endpoint; it requires a separate metadata API call per model. Workaround: query each city's forecast at known times relative to model run schedules (e.g., at 05:00 UTC for GFS 00Z, at 11:00 UTC for GFS 06Z, etc.).

## Leakage Risks

1. **Model-vs-market retrospective leakage**: If we use the full ground truth dataset to compare model forecasts at different times, we must not use actual settlement temperature (which is future information at the time of the forecast). Must filter to only model data known at each timestamp.

2. **API timestamp vs actual publication time**: The Open-Meteo API may return data from the latest integrated model run, but we cannot be certain the data was available at the exact minute of our query. The eventual-consistency window (~10 min) introduces uncertainty.

3. **Market price timestamp fidelity**: When we pair a price snapshot with a model forecast, we need to ensure the price snapshot was taken *before* the model data was available. If our collector runs at 05:00 UTC (GFS 00Z arrival) but the snapshot is at 04:50 UTC, we capture "before" correctly. If at 05:10 UTC, we might see a price that already reflects the new GFS run.

4. **Third-party aggregation lag**: Wethr.net, Open-Meteo, and other APIs all have their own processing pipelines. A trader using wethr gets data at different times than one using direct NCEP/ECMWF feeds. Our test measures the Open-Meteo timing, not the theoretical maximum timing advantage.

## Validation Split

**Phase 2 (backtest)**:
- Train: 2024-01-01 to 2025-06-30 (model skill estimation, city-specific parameters)
- Test: 2025-07-01 to 2026-06-30 (out-of-sample for model-run prediction accuracy)
- By city: evaluate separately for each of 7 gate-passing cities
- Metric: Is the forecast from a model run within 6h of settlement better (lower MAE) than the forecast from 24h before?
- Secondary metric: Does the magnitude of forecast change between T-24h and T-6h predict the direction of market price change (if we had intraday prices)?

**Phase 1/3 (live collector)**:
- Deploy collector script, run for 14 days minimum before analysis
- Walk-forward: re-evaluate every 7 days with expanding window

## Execution Constraints

**Brackets to target**: Only gate-passing cities (7/13) where the ensemble is demonstrably better than the market:
- KLAX (smallest MAE 0.99F, best ensemble advantage +0.55F)
- KMIA (+0.19F), KATL (+0.36F), KBOS (+0.26F)
- KHOU (+0.03F), KNYC (+0.02F), KDCA (+0.17F) — narrower advantages, higher risk

**Spread constraint**: Market making analysis shows 70-75% of KXHIGH brackets have spreads > 1¢ — timing trades need at least 1-2¢ edge to clear spread + fee (~0.5¢ per leg = ~0.25¢/contract for taker). This means the model-run discrepancy needs to predict a >0.5¢ price move on a YES contract to be net positive.

**City time zones matter for timing**:
- East Coast (KNYC, KBOS, KDCA, KATL, KMIA): peak liquidity ~14-18 UTC (10AM-2PM ET). GFS 12Z (~17:00 UTC) arrives at peak. ECMWF 06Z (~14:00 UTC) also hits peak.
- West Coast (KLAX): peak liquidity ~18-22 UTC (11AM-3PM PT). GFS 12Z arrives at 9AM PT (good), ECMWF 06Z at 6AM PT (too early).
- Houston (KHOU): Central time, peak ~15-19 UTC (10AM-2PM CT). Similar to East Coast.

**Model run schedule times (UTC — relevant cadence)**:
| Run | GFS avail | ECMWF IFS avail | ICON avail | GEM avail | HRRR avail |
|-----|-----------|-----------------|------------|-----------|------------|
| 00Z | ~05:00Z | ~08:00Z | ~04:00Z | ~05:30Z | hourly |
| 06Z | ~11:00Z | ~14:00Z | ~10:00Z | --- | hourly |
| 12Z | ~17:00Z | ~20:00Z | ~16:00Z | ~17:30Z | hourly |
| 18Z | ~23:00Z | ~02:00Z+1 | ~22:00Z | --- | hourly |

**Optimal trading windows**:
- East Coast 10AM-12PM ET (14-16 UTC): Pre-GFS-12Z window. The last full model run was ECMWF 06Z (arrived ~14:00Z). If GFS 06Z (arrived ~11:00Z) showed a different direction, the discrepancy has been "live" for ~3h. The edge now is small — most assimilation happened in the first hour. Better: 11-12 UTC (7-8AM ET) when GFS 06Z just arrived and liquidity is starting.
- West Coast 7-9AM PT (14-16 UTC): Same dynamic shifted 3h earlier.
- **Best window for timing edge**: 11-14 UTC (7-10AM ET, 4-7AM PT) — GFS 06Z has just arrived, ECMWF 06Z and ICON 00Z are the previous day's runs, market liquidity is low but starting to build. The GFS 06Z freshest-data advantage is at its peak.

**Kalshi fee constraint**: Maker rebate ~0.25¢, taker fee ~0.55¢. For a timing signal that requires being a taker (chasing a model update), the round-trip fee is ~0.80¢. This means the expected price move from the model update must be >1¢ to be profitable. On a 25¢ contract, that's a 4% edge — significant.

**Capital use**: Target 1-2¢ per contract edge. At $100 capital with 50% Kelly: ~2,500-5,000 contracts per session. For KLAX (most liquid, bracket volumes 10K-160K), this is feasible. For KHOU or KDCA (thin brackets), it's not.

## Result Summary
*To be filled after Phase 2 backtest and Phase 1 collector deployment.*
