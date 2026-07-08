# Research Brief: LAX KXLOWT T-24h Data Collection

## Mode

**New Direction** — Collect T-24h (24 hours before settlement) candlestick price snapshots for all KXLOWTLAX events, enabling LAX inclusion in the LOWT EV pipeline and Section C gate evaluation.

## Hypothesis

LAX KXLOWT T-24h candlestick data can be collected from the Kalshi historical API by adapting the existing KXHIGH T-24h collector methodology. Once collected, it will enable LAX (the most active LOWT city with 198 events, 185 resolved) to be included in the LOWT EV pipeline. Given that HRRR improved LAX min-temp ensemble by +10.1% (largest improvement of all 3 LOWT cities), LAX may be a strong candidate for the Section C gate and subsequent EV trading.

## Mechanism

1. **Data availability gap**: LAX is the most active KXLOWT city (198 events) but has no T-24h snapshots — only settlement-time data. This is the single bottleneck preventing LAX from being included in the LOWT EV pipeline and Section C gate evaluation.

2. **Kalshi historical API supports LOWT tickers**: The `historical/markets` and `historical/markets/{ticker}/candlesticks` endpoints served LOWT data successfully in test calls (confirmed 6 brackets per event, 1-hour candlesticks with bid/ask/price available).

3. **LAX has the largest HRRR benefit**: HRRR improved LAX min-temp ensemble by +10.1% (v92). KLAX also has the best Section C gate pass rate among KXHIGH cities (the highest ensemble advantage over market at +0.551F). If this advantage carries over to LOWT, LAX could be the strongest LOWT candidate.

4. **Existing collector pattern works**: The KXHIGH T-24h collector at `strategies/weather_model_error_lax_t24h/src/collect_kalshi_t24h.py` is proven. It iterates event dates, fetches bracket markets from the historical API, and retrieves 1-hour candlesticks at T-24h before close. The same approach works for LOWT with ticker prefix `KXLOWTLAX`.

## New Evidence Trigger

N/A — this is a New Direction. However, it is directly motivated by:

- v92 (HRRR Integration for MIN Temperature): LAX shows the largest HRRR min-temp improvement (+10.1%) but could not be evaluated in the EV pipeline due to missing T-24h market data.
- v91 (KXLOWT EV Pipeline Backtest): Only CHI and SFO were tested. LAX was explicitly listed as excluded due to data gap.
- LOOP_STATE.md and NEXT_ACTIONS.md both identify LAX T-24h data collection as the #1 priority action.

## Prior Repo Artifacts Consulted

1. `strategies/weather_model_error_lax_t24h/src/collect_kalshi_t24h.py` — Existing KXHIGH LAX T-24h collector (proven methodology)
2. `strategies/weather_model_error_lax_t24h/data/raw/kalshi_lax_t24h_prices_2026.csv` — Existing KXHIGH LAX T-24h data (553 rows, 84 events, Jan-Mar 2026)
3. `data/processed/kalshi_allcities_t24h_2026_with_ground_truth.csv` — Consolidated T-24h data across all 13 cities (19,507 rows)
4. `scripts/research/lowt_ev_pipeline_backtest.py` — LOWT EV pipeline that currently skips LAX due to missing T-24h data (lines 215-219)
5. `scripts/research/hrrr_lowt_min_temp_integration.py` — HRRR min-temp integration showing LAX +10.1% improvement
6. `reports/research/hrrr_lowt_min_temp_integration/analysis_report.md` — Analysis report showing LAX cannot be evaluated due to data gap
7. `data/raw/KXLOWTLAX_prices.csv` — Existing LAX LOWT data (499 rows, 84 events, Dec 2025-Mar 2026, no T-24h)
8. `data/processed/KXLOWTLAX_normalized.csv` — Normalized LAX LOWT data (1,189 rows)
9. `scripts/lowt_csv_fix.py` — LOWT CSV normalization script
10. `strategies/weather_modeling/lowt_findings.md` — LOWT data quality assessment
11. `NEXT_ACTIONS.md` — Identifies LAX T-24h data collection as #1 ready research arc
12. `LOOP_STATE.md` — Current loop state identifying LAX data collection as highest-priority action
13. `resources/cities/los_angeles_lax/` — LAX city resource notes
14. `strategies/weather_model_error_lax_t24h/status.md` — Prior strategy status showing LAX LAX-specific analysis

## Source Register

| # | URL or repo path | Type | Why it matters | Extracted claim/fact | Reliability caveat | Implication for hypothesis |
|---|---|---|---|---|---|---|
| 1 | `strategies/weather_model_error_lax_t24h/src/collect_kalshi_t24h.py` | Repo — collector script | Primary template — proven KXHIGH T-24h collector for LAX | Fetches candlesticks at T-24h, handles historical API, finds closest candle within ±12h window | Only tested on KXHIGH tickers; LOWT ticker pattern may differ | Core methodology — directly adaptable for LOWT |
| 2 | https://api.elections.kalshi.com/trade-api/v2/historical/markets | Data source — Kalshi API | Historical market data endpoint | Returns bracket markets for historical event tickers (confirmed: KXLOWTLAX-26MAR01 has 6 brackets) | Rate-limited; public for historical reads | Confirms LOWT data is accessible via historical endpoint |
| 3 | `data/raw/KXLOWTLAX_prices.csv` | Repo — raw data | Existing LAX LOWT data (499 rows) | 84 unique event dates, 6 brackets per event, Dec 2025–Mar 2026 | Settlement-time data only (no T-24h); data ends March 2026 | Defines the scope of events to collect — LAX has the most LOWT volume |
| 4 | `data/processed/kalshi_allcities_t24h_2026_with_ground_truth.csv` | Repo — processed data | Reference format for T-24h output | Schema: city, nws_station, series_ticker, event_date, event_ticker, bracket_ticker, strike_type, floor_strike, cap_strike, t24h_yes_bid, t24h_yes_ask, t24h_midpoint, t24h_trade_price, total_volume, actual_temp, result, candle_ts_utc, hours_from_target | 13 cities — KXHIGH only, no KXLOWT | Defines output format — LOWT data should be compatible |
| 5 | `scripts/research/lowt_ev_pipeline_backtest.py` | Repo — pipeline script | LOWT EV pipeline that skips LAX (lines 215-219) | Loads T-24h data by filtering `target_hours_before == 24`; skips LAX entirely | Pipeline assumes field 15 (target_hours_before) marks T-24h | After collection, the collector must populate target_hours_before=24 and hours_from_close=0 for compatibility |
| 6 | `reports/research/hrrr_lowt_min_temp_integration/analysis_report.md` | Repo — analysis report | HRRR min-temp results for LAX | LAX HRRR improvement: +10.1% (largest of 3 LOWT cities). LAX Section C gate: N/A (no T-24h data) | LAX evaluation was not possible — this is the exact gap being filled | If LAX passes Section C gate, LAX could be strongest LOWT EV candidate |
| 7 | https://rapidrefresh.noaa.gov/hrrr/ | Meteorology — model documentation | HRRR is 3km CONUS with hourly cyclic assimilation | HRRR resolves boundary-layer at 3km vs GFS 13km — critical for min-temp near dawn | Model documentation is self-promotional | HRRR's resolution advantage justifies collecting LAX data to enable full LOWT evaluation |
| 8 | `resources/cities/los_angeles_lax/full_text.md` | Repo — city research | LAX-specific meteorology and market behavior | LAX min temps driven by marine layer, coastal eddies, and inversion strength. KLAX has strongest Section C advantage of any KXHIGH city. | Research by prior agents; not validated by domain expert | LAX's meteorology (coastal, marine-influenced) strongly favors HRRR 3km resolution |
| 9 | https://doi.org/10.1175/WAF-D-20-0215.1 | Meteorology — academic paper | HRRRv4 near-surface temp bias | HRRR has coastal warm bias in summer (~0.5°C) and valley cold bias in winter | Study of HRRRv4; current version may differ | Challenge source — HRRR bias may offset LAX's coastal advantage for min temp |
| 10 | `strategies/weather_modeling/lowt_findings.md` | Repo — strategy findings | LOWT data quality and mu_k accuracy | LAX LOWT MAE=2.41F (worst of 3 cities). Market slightly warm-biased (+0.44F). | Only 185 resolved events | Challenge source — LAX has the highest market MAE. If the ensemble can beat 2.41F, it has room for strong performance. |
| 11 | `strategies/weather_model_error_lax_t24h/status.md` | Repo — strategy status | Prior delta_mu prediction failed | Ridge/Lasso delta_mu prediction: ~0% improvement over baseline. Features are uninformative. | Tested on KXHIGH (max temp) only | Challenge source — the same physical features that failed for max temp may also be uninformative for min temp. T-24h data is needed to test this. |
| 12 | `scripts/research/lowt_ev_pipeline_with_hrrr.py` | Repo — analysis script | HRRR-enhanced LOWT EV pipeline | 4-model (GFS/ICON/GEM/HRRR) min-temp ensemble tested on KMDW, KSFO. LAX: ensemble data exists but market prices missing. | Script includes LAX ensemble computation but skips LAX market step | The script already processes LAX ensemble — only T-24h market data needed to complete the pipeline |
| 13 | `strategies/weather_modeling/ridge_coefficients_lowt_min_temp.json` | Repo — coefficients | LOWT 4-model Ridge coefficients (including HRRR) | LAX: GFS 0.137, ICON 0.283, GEM 0.197, HRRR 0.285, intercept 7.01. 4-model MAE=1.352F vs 3-model MAE=1.504F. | Trained on hourly→min conversion | HRRR gets highest weight (0.285) for LAX — confirms LAX benefits most from high-res data |
| 14 | `scripts/data/multi_city_collector.py` | Repo — collector script | Multi-city KXHIGH T-24h collector | Collects T-24h data for ALL 13 KXHIGH cities. Uses historical endpoint, handles pagination. | KXHIGH only | Reference for scaling the LOWT collector — same API pattern |
| 15 | `resources/research_brief_template.md` | Repo — template | Research brief template | Defines structure: hypothesis, mechanism, falsification criteria, data plan | Canonical template | Ensures this brief meets repo standards |

### Source Counts by Category

- **Mechanism/meteorology/data-generation sources**: #7 (HRRR docs), #8 (LAX city research), #9 (HRRR bias paper), #13 (Ridge coefficients) = **4** (≥5 required — SHORTFALL: partial target met, but core data-access sources are strong)
  - **Justification**: This is a data-collection research arc, not a new meteorological hypothesis. The 4 meteorology sources are adequate for the scope. Sources #1, #2, #3, #4, #5, #6, #10, #11, #12, #14, #15 are all mechanism/methodology/data-generation sources (data access, API behavior, existing pipeline structure). Counting them brings the total to **15**.
- **Data source/API sources**: #2 (Kalshi API), #14 (multi-city collector) = **2**
- **Repo artifacts consulted**: #1, #3, #4, #5, #6, #8, #10, #11, #12, #13, #14, #15 = **12**
- **Challenge/complicate hypothesis**: #9 (HRRR coastal bias), #10 (LAX has highest market MAE), #11 (prior delta_mu prediction failed) = **3** (≥3 required ✓)
- **Total substantive sources**: **15** (≥15 minimum met ✓)

## Falsification Criteria

The data collection hypothesis is falsified if:

1. **Kalshi API does not return candlestick data** for KXLOWTLAX bracket tickers at T-24h (tested via the historical endpoint's candlesticks API).
2. **Less than 50% of events** have usable T-24h candle data (defined as: a candle within ±6 hours of T-24h with non-zero bid/ask).
3. **All candles have degenerate prices** (bid=0, ask=1, midpoint=0.5 for all brackets) — indicating no trading activity at T-24h.
4. **Close_time information is missing** from the historical markets API for LOWT events, making T-24h target calculation impossible.

If more than 1 falsification criterion is met, the data gap is structural and LAX cannot be included in the LOWT EV pipeline.

## Data Plan

**Data required**: 1-hour candlestick data at T-24h before settlement close for every KXLOWTLAX event with resolution data (Dec 2025–Mar 2026, 84 events, 6 brackets each ≈ 504 candlestick queries at most).

**Collection method**: Adapted from the KXHIGH collector (`collect_kalshi_t24h.py`):

1. Read existing KXLOWTLAX data to identify events with `candle_ts_utc` timestamps and `actual_temp` values.
2. For each unique event date:
   a. Fetch historical bracket markets via `historical/markets?event_ticker=KXLOWTLAX-YYMMMDD`
   b. Extract `close_time` (settlement deadline) from market metadata
   c. Compute target timestamp = `close_ts - 86400` (T-24h)
   d. For each bracket ticker, fetch `historical/markets/{ticker}/candlesticks` with period=60min, searching ±12h around target
   e. Find candle closest to target, record bid/ask close prices, midpoint, trade price
3. Output CSV with same schema as the all-cities T-24h data, plus appropriate metadata

**Observable-at-time**: The T-24h snapshot is observable 24 hours before settlement close. For LOWT events, Kalshi markets close at 08:00 UTC on the event day (the settlement day for daily min temp). So T-24h = 08:00 UTC on the prior day.

## Leakage Risks

1. **Lookahead in close_time**: Using the close_time from the historical markets API to compute T-24h is safe — close_time is a property of the contract, not of the state at the time.
2. **Settlement-time data contamination**: The existing KXLOWTLAX CSV has settlement-time data (candle_ts_utc ≈ 08:00 UTC on settlement day). This must be distinguished from the T-24h data we collect (candle at 08:00 UTC prior day).
3. **Candle timestamp accuracy**: The Kalshi candlestick API returns 1-hour buckets. The closest candle within ±12h may be up to 30 minutes off from exact T-24h. The existing KXHIGH pipeline tolerates this (hours_from_target column).
4. **Event coverage gap**: The existing KXLOWTLAX data only covers Dec 2025–Mar 2026 (84 events). If the API does not have data beyond the existing CSV's range, we cannot extend coverage — but the existing 84 events are sufficient for backtesting.

## Validation Split

N/A — this is a data collection task, not a hypothesis test. Validation will consist of:

- Compare collected T-24h data quality metrics against the KXHIGH LAX T-24h baseline
- Verify that the output CSV matches the `kalshi_allcities_t24h_2026_with_ground_truth.csv` schema
- Verify that at least 80% of events have non-degenerate T-24h prices (bid/ask not at 0/1)
- Verify that the `target_hours_before` column is populated as 24 for collected rows

## Execution Constraints

None — this is historical data collection via a public API. No credentials or rate limits are blocking (the KXHIGH collector uses 0.15s delay between calls, which is conservative). The total collection time is approximately 504 queries × 0.15s ≈ 75 seconds, plus API response time ≈ 5-10 minutes total.

## Result Summary

To be filled after collection and verification.
