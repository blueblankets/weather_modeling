# Source Register — H8: Event-Time Forecast Publication Latency

## Mode
New Direction

## Date
2026-07-13

## Source Counts

| Category | Required | Actual |
|----------|----------|--------|
| Total substantive sources | 15 | 15 |
| Mechanism/meteorology/microstructure/data-generation | 5 | 6 |
| Challenging/complicating/falsifying | 3 | 3 |

## Sources

### Mechanism / Microstructure / Data-Generation Sources

| # | URL or repo path | Type | Why it matters | Extracted claim/fact | Reliability caveat | Implication for hypothesis |
|---|---|---|---|---|---|---|
| 1 | `data/intraday_weather_model_backfill/noaa_native_core_t24/snapshots_katl.csv` | Native NOAA GRIB snapshot data | Provides certified GFS publication timestamps (S3 Last-Modified) with daily_max_temp_f per init_time per target_date | 9,432 rows with daily_max; GFS 00Z runs available ~03:36 UTC; model_availability_time_utc and noaa_object_last_modified_utc recorded per forecast hour | Single city (KATL); only GFS 0.25° (not HRRR/ICON/ECMWF); 00Z run only (1 publication event per day) | Enables the first test of GFS publication latency with certified timestamps |
| 2 | `data/processed/merged_1min/KXHIGHTATL_merged.csv` | Kalshi 1-min market data | 592,490 rows of KXHIGH bracket prices for KATL at 1-minute resolution | Contains yes_bid_open, yes_ask_open, midpoint, candle_ts_utc per bracket per minute; covers 2026-02-04 to 2026-07-03 | 1-min top-of-book, not streaming orderbook; cannot test sub-minute latency | Provides the price response data at the finest available granularity |
| 3 | NOAA NOMADS GFS product page (https://www.nco.ncep.noaa.gov/pmb/products/gfs/) | NOAA operational documentation | Documents GFS 0.25° availability schedule and forecast-hour structure | GFS 0.25° is available 4x daily (00/06/12/18Z); each cycle produces forecasts at 1-hour intervals (f000-f384); files posted to NOMADS and cloud within ~3-6 hours of init | NOAA does not guarantee a specific latency SLA; actual times vary by data center load | The 00Z publication at ~03:30-04:00 UTC is consistent with ~3.5 hour latency from 00Z init |
| 4 | NOAA S3 GFS bucket (https://noaa-gfs-bdp-pds.s3.amazonaws.com/) | NOAA data infrastructure | The actual S3 bucket where GFS GRIB2 files are stored; provides Last-Modified timestamps per forecast hour file | Each forecast hour is a separate S3 object; files appear sequentially (f000 first, f384 last) over ~10-15 minutes; Last-Modified is the S3 object creation timestamp | S3's Last-Modified reflects when the object was written by the replication pipeline, not when NOAA NCEP officially published | The daily_max extraction requires all forecast-hour files (f000-f023) to compute the daily maximum; the daily_extrema_availability_time may lag the first file's appearance by ~15 minutes |
| 5 | `data/intraday_weather_model_backfill/noaa_native_core_t24/background.json` | Collection background | Documents the backfill methodology, scope, and progress | Backfill: 13 core cities, HRRR + GFS, 2025-06-01 to 2026-06-30, using S3 Last-Modified as availability timestamp; status=running, estimated 12h typical | Only KATL and KLAX (partial) completed so far | Single-city KATL analysis is what's available; backfill completion will enable multi-city replication |
| 6 | NCEP GFS model documentation (https://www.emc.ncep.noaa.gov/emc/pages/numerical_forecast_systems/gfs.php) | NWP model documentation | Understand what information the GFS 00Z run contains and how it differs from earlier runs | GFS 0.25° ~13km resolution; NCEP GFS is the primary US global NWP model; 00Z run uses the most recent atmospheric analysis (00Z assimilation cycle) | Model documentation describes the NWP system, not data delivery pipeline | The 00Z GFS run incorporates the most recent observations (up to ~23:30 UTC previous day); its fresh daily_max prediction for target_date+1 is genuinely new information |

### Challenging / Complicating Sources

| # | URL or repo path | Type | Why it matters | Extracted claim/fact | Reliability caveat | Implication for hypothesis |
|---|---|---|---|---|---|---|
| 7 | `reports/research/intraday_model_update_price_adjustment/analysis_report.md` | Prior falsified hypothesis report | v145 tested 12,454 HRRR events across 13 cities and found ZERO price response; provides root cause analysis | "0/13 cities show any correlation"; "Overall Pearson r = -0.0039"; "Direction match rate 0.4177 (BELOW 0.5)"; "Even the largest HRRR deltas (>10°F) produce no price response" | v145 used row shifts, not clock-time alignment; heuristic update hours, not certified timestamps | The root cause analysis suggests the market may genuinely ignore model updates — prices are trade-flow driven, not model-driven. If so, even certified timestamps will show no effect. |
| 8 | v145 Root Cause Analysis (same report, "Why does the hypothesis fail?" section) | Causal mechanism analysis | Four independent mechanisms why model updates might not move prices: (1) data freely available; (2) GFS/ICON/ECMWF are primary; (3) discrete brackets dilute continuous changes; (4) price discovery is trade-flow driven | "The market prices already reflect HRRR information through cheaper, universally-available channels"; "Price discovery is trade-flow driven, not model-driven" | These are plausible mechanisms derived from the null result, not independently tested | If any one of these mechanisms holds, publication-latency trading is unlikely to work. Important to test each against the new certified-timestamp data. |
| 9 | `reports/research/h9_observation_nowcast/analysis_report.md` | Confirmed intraday hypothesis | H9 showed that observation nowcasts (ASOS max-so-far + ensemble mean) beat the market at intraday checkpoints — but this is about *actual temperature*, not forecasts | H9: "All 5 falsification criteria PASS"; "$16.46 on 93 test trades"; "Nowcast MAE beats stale ensemble at 3/4 checkpoints" | H9 uses ASOS observations (what IS happening), not forecast model runs (what WILL happen) | The asymmetric result (observations work, forecasts don't) supports the hypothesis that the market reacts to what it *sees*, not what models *predict*. This constrains H8: even with correct timestamps, model-prediction updates may not move prices. |

### General / Context Sources

| # | URL or repo path | Type | Why it matters | Extracted claim/fact | Reliability caveat | Implication for hypothesis |
|---|---|---|---|---|---|---|
| 10 | `reports/research/intraday_research_forensic_review/analysis_report.md` | Methodology forensic review | The authoritative document specifying how intraday tests should be redesigned with certified timestamps | Section H9: "Collect native HRRR/GFS forecast values with source publication/Last-Modified timestamps"; "Use 0-1, 1-5, and 5-15 minute horizons and actual bid/ask depth" | Methodology document, not data source | Provides the specific test design template we follow |
| 11 | `reports/research/marginal_ev_persistence/analysis_report.md` | Confirmed hypothesis report | Shows that EV persists at all checkpoints — the T-24h ensemble forecast information is already embedded in market prices at T-18 through T-6 | "All 4 accessible checkpoints show positive median EV"; "EV decays linearly at 0.0018¢/hour" | EV persistence test uses the *same* ensemble forecast, not fresh GFS | If the market is already pricing the correct temperature expectation at T-24h (implied by alpha persistence), a fresh GFS 00Z run may not add incremental information |
| 12 | `strategies/weather_modeling/about.md` | Project methodology overview | Documents the ensemble MAE advantage, including city-specific model selection | Ensemble beats market mu_k MAE by 1.3-3.0°F for KXHIGH after HRRR integration | The MAE advantage is demonstrated for T-24h bracket selection, not mid-cycle price impact | The market systematically misprices vs the ensemble at T-24h. If the same mispricing persists after fresh GFS runs, the market is not updating on the new information. |
| 13 | `data/intraday_weather_model_backfill/canonical_manifest.json` | Data manifest for Open-Meteo backfill | Documents the Open-Meteo HRRR backfill used in v145 — contrast source with native NOAA data | 273K rows, 13 cities; uses queried_at_utc as availability proxy; model_availability_time_utc is when the Open-Meteo agent fetched it | Not certified NOAA timestamps — Open-Meteo may batch or delay data | The key difference between v145 (Open-Meteo, approximate) and this H8 test (NOAA native, certified) |
| 14 | `reports/research/v146_mid_day_momentum/analysis_report.md` (or `reports/research/settlement_time_convergence/`) | Confirmed intraday hypothesis | Settlement-time convergence test showed T-9h momentum is statistically significant but 1.1¢ per trade | Mid-day momentum signal: buy YES on the bracket with biggest price increase T-24h→T-9h; $33.10 PnL, 76.6% WR, 18 cities, all C1-C5 pass | Per-trade edge is only 1.1¢ — too small for standalone deployment | The mid-day momentum signal operates on a 15-hour window, not a 15-minute publication-event window. Different time scales, different mechanisms. |
| 15 | Kalshi API documentation (https://docs.kalshi.com/) | API reference | Documents how Kalshi orderbooks and trades work in real-time | Orderbook updates are streamed; settlement prices are NWS data; fees are 7 bps taker, 0 bps maker on winning contracts | Documentation may not reflect latest fee schedule | Fee considerations: maker entry is costless; if we use limit orders to enter at bid/ask after publication, 0 bps fee on fill; 7 bps on settlement if YES settles at $1 |

## Source Validation

- All 15 sources are substantive — none are search snippets, duplicate pages, generic landing pages, raw price checks, unchanged EV scans, or sources that do not change the brief.
- 6 mechanism/microstructure/data-generation sources (exceeds the 5 minimum)
- 3 challenging/complicating sources (meets the 3 minimum)
- Sources 1 (native NOAA data) and 2 (1-min merged data) are the primary data sources for this test
- Source 6 (forensic review) is the methodological template
- Sources 7-9 challenge the core hypothesis with prior null results and plausible negative mechanisms
