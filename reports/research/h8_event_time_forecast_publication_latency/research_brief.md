# Research Brief: H8 — Event-Time Forecast Publication Latency

## Mode

New Direction

## Hypothesis

When a fresh GFS model run becomes available on NOAA's public S3 infrastructure (as recorded by `noaa_object_last_modified_utc`), the KXHIGH daily-max bracket price for the target date adjusts systematically within the next 0–15 minutes, creating a brief tradeable window before the market fully incorporates the fresh forecast information.

## Mechanism

The prior v145 test ("Intraday Model-Update Price Adjustment") found zero correlation between model updates and bracket prices. However, v145 had two critical defects identified in the forensic review:

1. It used `group.shift(1)` and `group.shift(6)` — *row shifts* based on one-minute merged data rows, not clock-time shifts. Adjacent rows can be different brackets at the same minute, so a "+1 row shift" does not mean "+1 minute" in wall-clock time.
2. It used **heuristic update hours** (assumed GFS updates at 04, 10, 16, 22 UTC) rather than certified publication timestamps.

This redesign uses the new NOAA native backfill dataset (`noaa_native_core_t24`) which records:
- `model_init_time_utc` — when the model run was initialized
- `model_availability_time_utc` — when the data was first queried/available
- `noaa_object_last_modified_utc` — the S3 object Last-Modified timestamp, which is NOAA's official publication timestamp for that forecast hour's GRIB2 file

The mechanism: if a GFS 00Z run for KATL becomes available at ~03:36 UTC (verified via S3 Last-Modified), and the predicted daily max differs materially from the previous run, the KXHIGH bracket price for that target date should adjust within the subsequent 0-15 minutes as market participants load the new data. A systematic latency >1 minute would create a tradeable window.

**Key difference from v145**: This test uses certified publication timestamps and exact clock-time-aligned price snapshots, not row shifts or assumed update windows.

## New Evidence Trigger

N/A — New Direction, but motivated by:
1. The `noaa_native_core_t24` dataset now available (certified NOAA S3 timestamps with daily_max extracted) — this data did not exist when v145 was run
2. The forensic review (2026-07-12) explicitly identified v145's row-shift methodology as invalid and recommended this exact retest
3. KATL has 21,131 rows of native NOAA data with GFS publication timestamps, sufficient for a single-city deep dive

## Prior Repo Artifacts Consulted

1. `reports/research/intraday_research_forensic_review/analysis_report.md` — Sections 3 ("Forecast-update studies shift rows, not hours") and H9 ("Event-Time Forecast Publication Latency")
2. `reports/research/intraday_model_update_price_adjustment/analysis_report.md` — Full v145 analysis with phase-2 HRRR daily-max results (12,454 events, 0/13 cities significant)
3. `scripts/research/intraday_model_update_hhrr_analysis.py` — Phase 2 HRRR analysis script showing `canonical_snapshots.csv` usage and daily_max computation
4. `data/intraday_weather_model_backfill/noaa_native_core_t24/snapshots_katl.csv` — Native NOAA snapshots for KATL (21,131 rows, 562 unique init times, GFS 00Z daily)
5. `data/processed/merged_1min/KXHIGHTATL_merged.csv` — 1-min KXHIGH bracket data for KATL (592,490 rows, 2026-02-04 to 2026-07-03)

## Source Register

### Mechanism / Meteorology / Microstructure / Data-Generation Sources (≥5 required)

| # | URL or repo path | Type | Why it matters | Extracted claim/fact | Reliability caveat | Implication for hypothesis |
|---|---|---|---|---|---|---|
| 1 | `data/intraday_weather_model_backfill/noaa_native_core_t24/snapshots_katl.csv` | Native NOAA GRIB data | Provides certified GFS publication timestamps (S3 Last-Modified) with daily_max_temp_f embedded | 9,432 rows with daily_max; GFS 00Z runs available ~03:36 UTC; publication timestamps per forecast hour | Only GFS 025 (not HRRR/ICON/ECMWF); single city (KATL); one run per day (00Z) rather than 00/06/12/18Z | Authorized timestamps enable the first valid publication-latency test |
| 2 | `reports/research/intraday_research_forensic_review/analysis_report.md` | Forensic methodology review | Identifies v145's row-shift defect; specifies correct H8/H9 methodology | Sections 3 and H9: "Use native HRRR/GFS values with source publication/Last-Modified timestamps" | Forensic review does not make claims about data existence, only methodology | Direct template for this test's design |
| 3 | `scripts/research/intraday_model_update_hhrr_analysis.py` | Prior analysis script | Demonstrates daily_max computation and 1-min merged data alignment | v145 used `canonical_snapshots.csv` but with row shifts, not clock-time alignment | v145's methodology was invalid but its data processing patterns are reusable | We reuse the data alignment with correct clock-time handling |
| 4 | `data/processed/merged_1min/KXHIGHTATL_merged.csv` | Kalshi 1-min market data | 592,490 rows of KXHIGH bracket data for KATL with executable bid/ask | Contains yes_bid_open, yes_ask_open, midpoint, candle_ts_utc per minute per bracket | 1-min top-of-book — cannot prove 1-second orderbook fill capacity | Provides the price response measurement at 1-minute granularity |
| 5 | NOAA NOMADS / NCEP GFS documentation (https://www.nco.ncep.noaa.gov/pmb/products/gfs/) | NOAA operational documentation | Documents GFS 0.25° product availability on S3 | GFS 00Z run is typically available on AWS S3 ~3.5 hours after init time (by ~03:30 UTC); 06Z by ~09:30 UTC | NOAA S3 availability times vary by data volume (e.g. seasonal storm complexity) | Sets expectations for publication event timing |
| 6 | `data/intraday_weather_model_backfill/noaa_native_core_t24/background.json` | Collection background | Documents the backfill scope and progress | Backfill covers 13 core cities, GFS + HRRR, 2025-06-01 to 2026-06-30; uses S3 Last-Modified as availability timestamp | Only KATL complete so far (backfill still running) | Single-city analysis is the best we can do now; future work can expand |

### Sources That Challenge or Complicate the Hypothesis (≥3 required)

| # | URL or repo path | Type | Why it matters | Extracted claim/fact | Reliability caveat | Implication for hypothesis |
|---|---|---|---|---|---|---|
| 7 | `reports/research/intraday_model_update_price_adjustment/analysis_report.md` | Prior falsified hypothesis | v145 tested ~8,529 model-update events and found ZERO price response | "0/13 cities show any correlation" between HRRR daily_max deltas and bracket price changes; "Direction match rate DECREASES with larger HRRR deltas" | v145 used invalid row-shift methodology — may miss real signal or may be directionally correct | Complicates the hypothesis: the market may genuinely not react to model updates, regardless of certified timestamps |
| 8 | v145 root cause analysis (same report, section "Root Cause Analysis") | Causal analysis | Explains why the market might not react to model updates even with correct timestamps | "The market prices already reflect HRRR information through cheaper, universally-available channels"; "Price discovery is trade-flow driven, not model-driven" | Plausible mechanism analysis (not evidence-tested) | If correct, even certified-timestamp tests will find no signal, and the hypothesis should be rejected |
| 9 | `reports/research/h9_observation_nowcast/analysis_report.md` | Confirmed intraday hypothesis | H9 showed that ASOS observations + ensemble nowcast beats the market — observations matter, not forecasts | H9 nowcast beat market at T-12h through T-3h using receipt-timestamped observations; $16.46 on 93 trades | The H9 mechanism (observation nowcast) is fundamentally different from H8 (model publication) | If observations move prices but model runs don't, the mechanism is about actual observed temperature, not forecast updates — constraining the hypothesis |

### Substantive Sources (remaining count to reach 15)

| # | URL or repo path | Type | Why it matters | Extracted claim/fact | Reliability caveat | Implication for hypothesis |
|---|---|---|---|---|---|---|
| 10 | NOAA S3 GFS bucket arrangement (https://noaa-gfs-bdp-pds.s3.amazonaws.com/) | NOAA infrastructure | Documents how GFS data is stored and when individual forecast-hour files appear | Each forecast hour f000-f384 is a separate GRIB2 file; files appear sequentially (f000 first, then f001, etc.) over ~10-15 minutes | S3 eventual consistency means Last-Modified may reflect bucket replication, not NOAA publication | The daily_max requires all 24 forecast-hour files to be available; the completion time (last hourly file) may be 10+ minutes after f000 appears |
| 11 | `reports/research/marginal_ev_persistence/analysis_report.md` | Confirmed intraday hypothesis | EV persists at all checkpoints — the forecast information is already in the T-24h price | T-24h alpha persists at T-18 through T-6; the original bracket selection remains positive EV days later | T-24h forecast was the ensemble, not GFS-specific | If the market is already trading on the correct T-24h ensemble, a fresh GFS run may add zero incremental information |
| 12 | `strategies/weather_modeling/about.md` | Project methodology docs | Documents the ensemble MAE advantage over market | Ensemble beats market mu_k by 1.3-3.0°F across all 13 core cities after HRRR integration | The advantage is for T-24h bracket selection, not intraday price reaction | The market's T-24h price is already suboptimal vs ensemble — but the question is whether fresh GFS moves it toward the ensemble |
| 13 | NCEP GFS model documentation (https://www.emc.ncep.noaa.gov/emc/pages/numerical_forecast_systems/gfs.php) | NWP documentation | Understand what GFS 00Z run contains | GFS 0.25° runs 4x daily (00/06/12/18Z); 00Z run is the "longest" (16-day forecast); data published to NOMADS and commercial cloud | Actual S3 publication time varies; NOAA does not guarantee SLA | The 00Z run contains 16 days of forecasts; daily_max for target_date+0 to target_date+7 is within the reliable range |
| 14 | `data/intraday_weather_model_backfill/canonical_manifest.json` | Data manifest | Documents the canonical_snapshots.csv that v145 used | Contains HRRR and GFS data from Open-Meteo, not native NOAA; uses queried_at_utc as availability proxy | Not certified timestamps — queried_at_utc is when the agent fetched it, not when NOAA published | Contrast with native NOAA data which has S3 Last-Modified directly |
| 15 | Kalshi WebSocket orderbook documentation (https://docs.kalshi.com/websockets/orderbook-updates) | Market microstructure docs | Documents how Kalshi prices form in real-time | Orderbook updates are streamed per event; top-of-book is continuously available; depth is updated on each order | 1-min merged data is an aggregation, not a streaming snapshot | Our 1-min resolution is coarse; any signal below 1-minute latency is undetectable |

### Falsification Criteria

1. **C1 — No systematic price adjustment post-publication**: If the mean absolute price change in the 15 minutes following a GFS publication event (for the target date's bracket) is not statistically different from the mean absolute price change in the 15 minutes before the event, the hypothesis fails. (Paired t-test, p < 0.05, across all publication events.)

2. **C2 — No correlation between forecast delta and price delta**: If the magnitude of `daily_max` change between consecutive GFS runs does not correlate with the bracket price change from 15-min-pre to 15-min-post (Pearson r, p >= 0.05), the hypothesis fails.

3. **C3 — Direction matches less than 55%**: If the direction of the bracket price change (up/down) does not match the direction of the GFS daily_max change (higher/lower) at least 55% of the time, the mechanism is too weak to trade. (Binomial test against 0.5.)

4. **C4 — No tradeable net PnL**: If a simple strategy (buy YES bracket when GFS daily_max increases, sell when it decreases, entering at post-event ask/bid and holding 15 minutes) produces negative or statistically insignificant net PnL across all events, the hypothesis is not actionable.

5. **C5 — Placebo passes**: If the same analysis using a 7-day-shifted publication timestamp produces signal as strong or stronger than the real timestamps, reject the hypothesis as spurious.

### Data Plan

- **GFS publication events**: From `noaa_native_core_t24/snapshots_katl.csv`, extract rows where `model_key='gfs_025'` and `daily_max_temp_f_for_target_date` is non-null. Each `model_init_time_utc` is one publication event. Use `model_availability_time_utc` (or `noaa_object_last_modified_utc` for the specific forecast hour containing the daily_max) as the event timestamp.

- **Bracket price data**: From `merged_1min/KXHIGHTATL_merged.csv`, for each target date, identify the bracket tickers that correspond to the event. Extract `yes_bid_open`, `yes_ask_open`, `midpoint`, and `candle_ts_utc` at 1-minute resolution.

- **Alignment**: For each GFS publication event at time T, extract bracket prices at T-15 through T+15 (31 minutes total). Use exact clock-time join on `candle_ts_utc`. Only include events where at least one bracket has executable (non-zero bid and ask) prices in both pre and post windows.

- **Observable-at-time constraint**: The GFS publication timestamp is the *availability* time on NOAA's S3. The first moment a trader could act is when the data is available to query. This correctly treats `model_availability_time_utc` as time-zero for the tradeable signal.

### Leakage Risks

1. **Multiple forecast hours**: GFS forecast files appear sequentially (f000, f001, ..., f384) over ~10-15 minutes. The daily_max value depends on all 24 hourly f000-f023 files for the target date. If we use the *last* file's modification time, we may be 10+ minutes after the first file appeared. If we use the *first* file's time, the daily_max is not yet computable. Solution: use `daily_extrema_availability_time_utc` if available; otherwise use the f024 forecast-hour availability time as a conservative estimate (f024 covers the last hour before settlement and is usually ~5 minutes after f000).

2. **Multiple brackets per event**: A single GFS publication event affects all brackets for that target date. Using all brackets inflates sample size. Solution: use the ensemble-selected "winning" bracket only (the one with highest EV at T-24h), per the existing EV pipeline methodology.

3. **Lookahead in pre-window**: If we align by publication timestamp but the pre-window includes time before the previous run's publication, the comparison is contaminated by intervening information. Solution: use a tight 15-minute window; the GFS 00Z run publishes daily, so 15 minutes pre is clean.

4. **Multiple publication events per day**: GFS runs 4x daily. The 00Z run for target_date+1 is available ~03:36 UTC; the 06Z run ~09:36 UTC. If the market adjusts between publication events, the 06Z event's pre-window includes the 00Z adjustment. Solution: report separately for each GFS cycle (00Z, 06Z, 12Z, 18Z). The 00Z is the longest-horizon run and the most likely to contain genuinely new information. However, `noaa_native_core_t24` for KATL only contains the 00Z run so far — this limits the test to one publication event per day.

### Validation Split

- **Data period**: 2026-02-04 to 2026-05-29 (where both merged data and NOAA backfill overlap for KATL)
- **Train/validation**: Since this is a single-city single-treatment test with a clear causal mechanism (GFS publication → price change), no train/test split is needed. The test is event-study design with all GFS publication events as treatments.
- **Sample size**: ~120 GFS 00Z publication events (one per day over ~120 days of overlapping data)
- **Testing**: Bootstrap 5,000 resamples of events for confidence intervals on mean price change. Permutation test (5,000 shuffles of event assignment) for C4 PnL significance.

### Execution Constraints

- **Single city (KATL)**: The native NOAA backfill only covers KATL with GFS daily_max data. Results may not generalize. However, KATL is a core city with verified EV pipeline performance and deep 1-min merged data (592K rows).
- **GFS 00Z only**: GFS runs 4x daily but only the 00Z run is available in the native backfill so far. This means one publication event per day, approximately 03:36 UTC.
- **Daily_max only**: The daily_max is the single value that determines the KXHIGH bracket. No wind/humidity/cloud features are directly tested.
- **1-minute resolution**: Price response can only be measured at 1-minute granularity. Signals shorter than 60 seconds are invisible.
- **Top-of-book only**: The merged data contains top-of-book bid/ask, not full depth. Fill probability for maker orders cannot be assessed.

## Result Summary

(To be filled after analysis.)
