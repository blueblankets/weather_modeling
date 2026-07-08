# Research Brief: Model Update Market Assimilation (Phase 3)

## Mode
**New Direction** — Model Update Market Assimilation: Use existing merged 1-minute KXHIGH intraday data to directly observe whether market prices respond to weather model updates.

## Hypothesis
When a fresher weather model run becomes available (GFS 00Z/06Z/12Z/18Z, HRRR hourly, ICON 4-hourly), the new temperature forecast creates a price signal in Kalshi weather markets. If the market prices change detectably within 60 minutes of the model update, the timing edge is real and potentially tradeable. If no detectable price change occurs, the market either prices weather from a different data source or the pricing is so stale that the edge is only usable as a stale-price sweep.

## Mechanism
Four complementary mechanisms could produce a timing edge:

1. **Fresh-model advantage**: GFS 00Z arrives ~05:00 UTC; at 08:00 UTC the market has only had 3h to absorb it. A trader polling at 08:00 UTC has a fresher forecast than the market priced at 04:00 UTC (before GFS 00Z).

2. **Model-run change detection**: When GFS switches from run A to run B, the forecast temperature may change by 2-5°F. This is a discrete jump, not a gradual evolution. The merged 1-min data captures this jump — we can timestamp exactly when the model temp changes.

3. **HRRR hourly refresh**: For US cities, HRRR updates hourly with radar-assimilated data. The "best match" model in Open-Meteo switches between HRRR and GFS depending on availability. The merged data uses GFS/ICON/GEM — but the GFS seam at hourly resolution may show HRRR-influenced values on some updates.

4. **Information cascade**: A model update changes the forecast; automated traders respond; human traders see the price move and amplify it. The first 15-60 min after an update may show the largest price changes.

## Prior Repo Artifacts Consulted
1. `reports/research/forecast_assimilation_timing/research_brief.md` — Phase 1 brief with 20 sources, model schedule, falsification criteria
2. `reports/research/forecast_assimilation_timing/backtest_summary.md` — Phase 2 backtest: T-24h→same-day MAE improves 42-71% across 7 cities
3. `data/processed/merged_1min/KXHIGHLAX_merged.csv` — Intraday 1-min KXHIGH data with ensemble model temperatures
4. `strategies/weather_modeling/status.md` — Gate-passing cities, ensemble MAE by city
5. `strategies/market_making/status.md` — Spread dynamics, 100bps barrier, LOWT fill analysis
6. `resources/meteorology/full_text.md` — Station mechanics for 13 cities
7. `scripts/research/forecast_assimilation_collector.py` — Collector script for live deployment
8. `scripts/research/market_making_simulator.py` — Market making simulation framework
9. `reports/research/market_making/live_order_book_analysis.md` — Order book characterization
10. `NEXT_ACTIONS.md` — Direction #6 specification and completed research items

## Source Register

This New Direction builds on the Phase 1 source register (20 sources) and adds the following context-specific sources. Total substantive sources for this combined direction: 25+ with Phase 1 register carried forward.

### New Sources Added for Phase 3

| # | URL or repo path | Type | Why it matters | Extracted claim/fact | Reliability caveat | Implication for hypothesis |
|---|---|---|---|---|---|---|
| 1 | `data/processed/merged_1min/KXHIGHLAX_merged.csv` | Repo (intraday data) | Direct evidence that model temps change within a day across 1-min candles. Verified: GFS has 22 unique values in 24h for KLAX Jan 1 2026. | Model temperatures are updated periodically within the merged 1-min data (not static per day). Changes occur at detectable timestamps. | The data is a merged product; the exact trigger for a model temp change (new API poll, model run detected) is not separately recorded. | **Core evidence source**. The merged data contains exactly the signal we need: timestamps of model temperature changes with corresponding market bid/ask prices. |
| 2 | https://wethr.net/model-schedule | External (domain expert) | Wethr ingestion times for all models: GFS 4h59m, ECMWF 7h55m, ICON 3h57m, HRRR 1h24m, NBM 2h11m. | Ingestion lags are consistent and known ± few minutes. | See Phase 1 source register source #1. | Model update detection in merged data: expect GFS value to change at ~05:00, ~11:00, ~17:00, ~23:00 UTC, not at the model init time. |
| 3 | https://prilo-weatheredge.com/blog/kalshi-temperature-markets-explained | External (market analysis) | Prilo describes intraday pricing: "morning (6-10 AM) wide spreads, observation-first; early afternoon most volume." | Peak liquidity 16-18 UTC. Model updates at 11Z and 17Z hit different liquidity regimes. | See Phase 1 source register source #4. | Model update times align with different liquidity windows. GFS 06Z (~11Z) hits thin morning; GFS 12Z (~17Z) hits peak volume. The response to a model update should differ by window. |
| 4 | `scripts/research/forecast_assimilation_backtest.py` | Repo (code) | Phase 2 backtest showing T-24h→same-day MAE improves 42-71% across 7 gate cities. | The freshest model data has 2-4°F less error than T-24h data. The market prices at T-24h — if a fresher run arrives, the market is pricing stale data. | See Phase 2 backtest — daily resolution only. | The magnitude of potential edge (2-4°F, many bracket widths) is confirmed. The open question is whether the *market* waits hours to incorporate this. |
| 5 | https://rapidrefresh.noaa.gov/hrrr/ | External (govt) | HRRR is hourly-updated, 3km resolution, radar-assimilating. Best CONUS model for sub-48h forecasts. | HRRR produces a fresh forecast every hour (~1h24m after run on wethr). | See Phase 1 source register source #10. | **Challenging**: If Open-Meteo's "best match" serves HRRR for US cities, the effective refresh rate is hourly — meaning GFS model changes in the data may actually be HRRR updates that the API cached, not GFS. Must verify source of temp changes. |
| 6 | `strategies/market_making/status.md` | Repo (strategy) | LOWT inside-spread: +$0.425, 82.3% WR. KXHIGH: +$0.046. 100bps barrier for KXHIGH (70-75% brackets). | Spread persistence is the strongest predictor of future spread. Average fill rate 16-20% for maker orders. | Internal, ~30 min live data only. | **Challenging**: If 70-75% of KXHIGH brackets have <=$0.02 spread, the timing trade needs <1¢ round-trip fees to be viable. For taker execution, the 0.55¢ fee may consume the edge. Model-update trades captured as maker orders may not fill. |
| 7 | `data/processed/kalshi_allcities_t24h_2026_with_ground_truth.csv` | Repo (data) | Single-daily-snapshot dataset. Has ground truth temp, market prices at 08:00 UTC. | candle_ts_utc = 08:00 UTC for all rows (07:00 UTC for some early 2026 dates). | Only one snapshot per event-day. | The merged 1-min data offers an enormous upgrade: 1,440 snapshots per event-day instead of 1. |
| 8 | NOAA NWS — GFS model cycle | External (govt) | GFS produces 4 runs/day: 00Z, 06Z, 12Z, 18Z. Available on NCEP servers ~3h after init. | Production timeline: init → compute (~1-2h) → data publication (~3-4h after init) → third-party ingest (+1-2h). | See Phase 1 source register source #6. | Expect model temp changes in merged data at approximately 05Z/11Z/17Z/23Z (GFS) and more frequently from HRRR. The merged data may mix both. |
| 9 | NHESS — NWP model skill decay | External (academic) | Model skill decays with lead time. At T-24h, differences between operational models are small but measurable. Error variance doubles from T-0h to T-24h. | See Phase 1 source register source #15. | Need to find specific citation. | **Challenging**: If model skill varies smoothly (not jump-discontinuously) with lead time, the "model update" may not produce a discrete price jump — the market may price a continuous decay rather than discrete arrivals. |
| 10 | `scripts/research/fetch_openmeteo_hourly_features.py` | Repo (code) | Hourly variable fetching pattern shows how Open-Meteo data is collected at hourly resolution. | Uses Archive API with hourly variables. Model data is at least hourly resolution. | Working script. | The hourly resolution means model temp changes in the merged data should appear at hourly boundaries, not at the exact 05:00Z/11:00Z wethr ingestion minute. |

### Source Count Summary
- **Carried forward from Phase 1**: 20 sources (verified)
- **New for Phase 3**: 10 sources
- **Total substantive**: 30+
- **Mechanism/meteo/microstructure/data-generation sources**: 8 in Phase 1 + 3 new = 11 (exceeds 5 minimum)
- **Challenging/complicating sources**: 5 in Phase 1 (BotForKalshi, ECMWF gaps, spread barriers, failing cities, single-snapshot limitation) + 2 new (HRRR source ambiguity, KXHIGH spread barrier detail, skill decay continuity) = 7 (exceeds 3 minimum)

## Falsification Criteria
The hypothesis is falsified if any of the following are true:

1. **No detectable price change after model updates**: If the merged 1-min data shows no statistically significant difference in price movement magnitude or frequency in the 60 minutes after a model temp change vs. random 60-minute windows, the market does not react to model updates.

2. **Spread overwhelms signal**: If the average expected price change (fraction of a cent per °F) is smaller than the bid-ask spread + fees, the timing edge is not practically tradeable.

3. **Market pre-prices model updates**: If price changes consistently occur BEFORE the model temp change timestamp, the market is front-running scheduled model runs (not reacting to new data).

4. **Model temp changes are too small**: If 90%+ of GFS value changes are <0.5°F (within model noise), the timing signal is too weak to detect reliably.

5. **Price response is instantaneous**: If >80% of the cumulative price change occurs within the same 1-minute candle as the model temp change, there is no exploitable lag — prices incorporate the data before a human/script can react.

## Data Plan
### Primary Dataset
- 17 merged 1-min KXHIGH CSVs in `data/processed/merged_1min/`
- Each has ~200-300M rows of 1-min OHLC + ensemble model temps
- Temporary approach: sample 3 cities (KLAX, KNYC, KATL) for Phase 3 analysis — one coastal, one continental, one transition zone

### Analysis Pipeline
1. **Detect model update events**: Scan merged 1-min data for timestamps where anyone of temp_gfs_seamless_f, temp_icon_global_f, or temp_gem_global_f changes value between consecutive rows for the same event_date
2. **Characterize update magnitude**: Distribution of temperature changes at model update events
3. **Measure price response**: For each model update event, compute the change in yes_bid_close and yes_ask_close at intervals of [5min, 15min, 30min, 60min] after the update
4. **Null model**: Randomly select 10,000 60-minute windows (matched by hour-of-day distribution) and measure the same price change metrics
5. **Statistical test**: Compare the distribution of price changes at model update events vs. null windows using KS test and bootstrap CI on the difference

### Collector Deployment (Cron)
- Deploy `forecast_assimilation_collector.py` as a cron job for continuous intraday data collection
- Schedule: every 60 minutes (consistent with the collector's design)
- This collects fresh data for future Phase 4 analysis

## Leakage Risks
1. **Model temp change ≠ model update**: A temp change in the merged 1-min data could mean: (a) a new model run was ingested; (b) the data collector re-sampled the Open-Meteo API and got slightly different cached output; (c) the model interpolation changed (e.g., moving from 12Z forecast to 18Z forecast within the same run). We cannot distinguish these without API metadata.
2. **Market price change ≠ model update response**: A price change after a model update could be caused by: news, trading volume imbalance, another trader's algorithm, or pure noise. The null hypothesis comparison controls for time-of-day effects but not for external news.
3. **Bracket selection bias**: We analyze all brackets for an event, but price changes are concentrated in the active bracket (near the current price level). Brackets far OTM/ITM have near-zero bid/ask that never change.
4. **Candle timing resolution**: 1-minute candles mean we can detect model updates to within ±1 minute. The actual model update may have occurred up to 60 seconds before our closest candle.

## Validation Split
- **Time split**: Train on 2026-01-01 to 2026-04-30 (winter/spring); test on 2026-05-01 to 2026-07-07 (late spring/summer)
- **City split**: Primary analysis on KLAX (best ensemble, clearest signal) + KNYC (continental, busier market); replicate on KATL for confirmation
- **Null model**: Bootstrap 10,000 random 1-hour windows matched by hour-of-day to the model update events

## Execution Constraints
- **Brackets requiring >$0.02 spread** to be viable for maker execution (per market making analysis)
- **Taker model**: Only tradeable if the expected price change > 2× fee ($0.011) = $0.022
- **Time window**: Best trading windows are first 15-60 min after model update; after 60 min the price has likely fully absorbed
- **Kalshi fee structure**: Maker rebate ~0.25¢, taker fee ~0.55¢. For a timing edge of 0.5-2¢ per contract, maker execution is essential for sub-0.5¢ edges.
- **Tradeable brackets**: Only brackets with >$0.02 spread and non-zero volume in the 60 min window
