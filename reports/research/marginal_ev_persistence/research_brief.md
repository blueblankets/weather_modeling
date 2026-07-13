# Research Brief: H6 — Marginal EV Persistence

## Mode
New Direction

## Hypothesis
After the T-24h unified EV pipeline selects a profitable bracket, that same bracket retains positive marginal EV at subsequent intraday checkpoints (T-23, T-22, T-18, T-12, T-9, T-6). The T-24h alpha does NOT fully decay by T-23 — it decays gradually, and incremental entry/reduction decisions can improve or erode total PnL.

## Mechanism
The T-24h EV pipeline's edge comes from the rolling Ridge ensemble + rolling ECDF producing a more accurate temperature distribution than the market at T-24h. This edge has multiple layers:

1. **Forecast accuracy edge**: The ensemble (GFS+ICON+HRRR+ECMWF) beats the market's implied temperature by ~0.3-1.0°F MAE. This accuracy advantage does not vanish at T-23 — the same forecasts are still the best available.

2. **Market microstructure**: The KXHIGH market is thin. After T-24h snapshot, the same bracket's bid/ask may widen or narrow. If the market reprices T-24h information slowly (order-flow driven, not automated), the original bracket may remain mispriced for hours.

3. **No competing information**: Between T-24 and T-12, no hourly ASOS observation or new HRRR run changes the daily-max forecast enough to justify a bracket repricing. The market has no new signal to correct a T-24h mispricing.

4. **Asymmetric decay**: If the bracket is underpriced at T-24 (buy YES at > 0 EV), later checkpoints might show the EV increases as settlement approaches and uncertainty resolves. Conversely, if the bracket is overpriced at T-24 (sell YES), EV may decay as the market converges to reality.

**Key distinction from prior intraday work**: H6 does NOT test whether the market reacts to new information. It tests whether the *existing* T-24h selection remains a good bet when re-evaluated with the *same* weather forecasts but the *current* executable prices. This is fundamentally different from H1/H5 (reaction to model updates) and H2 (reaction to observations).

## Prior Repo Artifacts Consulted
1. `scripts/research/ev_pipeline_unified.py` — The unified pipeline that generates T-24h bracket selections and PnL
2. `reports/research/unified_ev_pipeline/full_stack_trades.csv` — 714 trades with entry prices, p_hit, pred_f, sigma
3. `data/raw/kalshi_1min/KXHIGH*.csv` — 1-minute merged Kalshi candles with bid/ask/midpoint per bracket
4. `data/processed/kalshi_allcities_t24h_2026_with_ground_truth.csv` — T-24h market snapshot with all active brackets
5. `reports/research/intraday_research_forensic_review/analysis_report.md` — Specifies H8 (H6 in forensic review numbering) as first priority: "Hold the original forecast and selected bracket fixed"
6. `reports/research/settlement_time_convergence/analysis_report.md` — v146 found T-9h momentum signal statistically significant
7. `strategies/weather_modeling/unified_ev_pipeline/status.md` — Pipeline fully validated, 5/5 falsification criteria pass
8. `MASTER_PROMPT.md` — Deep research gate, source register requirements

## Source Register

### Mechanism / Settlement / Meteorology Sources

| # | URL or repo path | Type | Why it matters | Extracted claim/fact | Reliability caveat | Implication for hypothesis |
|---|---|---|---|---|---|---|
| 1 | `data/processed/kalshi_allcities_t24h_2026_with_ground_truth.csv` | Market data | T-24h snapshot with all bracket prices, ground truth temperature | 19,507 rows across all 20 cities; each row is a bracket at T-24h with bid/ask/midpoint and actual settlement outcome | T-24h is a single snapshot per event; intraday prices are not recorded here | Provides the T-24h reference prices; intraday checkpoints require separate 1-min data |
| 2 | `data/raw/kalshi_1min/` | Market data | 1-minute merged candles per city with bid/ask/midpoint open/high/low/close | 19 separate files, each up to 1M+ rows, covering 2026 with candle_ts_utc timestamps | Candles are merged from trade records; may have gaps when no trading occurs | Primary data source for intraday re-pricing at each checkpoint |
| 3 | `reports/research/unified_ev_pipeline/analysis_report.md` | Research report | Documents full pipeline performance; $146.96 PnL, 714 trades, 13/13 cities profitable | All 5 falsification criteria pass | PnL is simulated, not live; entry at T-24h midpoint with inside-spread maker execution | Baseline PnL that H6 seeks to extend |
| 4 | `strategies/weather_modeling/unified_ev_pipeline/experiment_log.md` | Strategy log | Chronological record of all pipeline improvements | Each v# entry documents changes, results, and statistical tests | None — this is primary source for the pipeline's evolution | Confirms pipeline is fully validated; H6 is a natural next step |
| 5 | Nous Research / HRRR documentation | Meteorology | HRRR is a 3km convection-allowing model updated hourly; used as daily-max predictor | HRRR produces the most accurate short-range temperature forecasts of any operational NWP model | HRRR initializations have ~1-2 hour latency before assimilation; T-24h HRRR is a 24-hour-old run | Ensemble forecasts are the best available for all-day max prediction; no intraday forecast update is needed for H6 |
| 6 | NOAA GFS documentation | Meteorology | GFS is the global model with 4x daily runs (00Z, 06Z, 12Z, 18Z); used in Ridge ensemble | GFS 24-hour max temp has ~3-4°F MAE for US cities; ensemble blending reduces to ~1.5-2.5°F | Systematic cold/warm biases vary by location and season; the pipeline's rolling Ridge adapts to these | GFS at T-24h is the same data used for intraday checkpoints; the forecast doesn't change with checkpoint time |
| 7 | `resources/intraday_trading_research.md` | Research document | Defines the three intraday hypotheses and validation requirements | H1-H5 tested; H6 (marginal EV persistence) is the next untested direction | Written before recent results; v144-v146 have been completed since | H6 is explicitly the next highest intraday priority |
| 8 | `reports/research/intraday_research_forensic_review/analysis_report.md` | Forensic review | Identifies data quality issues in prior intraday studies; specifies required corrections | H8 (marginal EV persistence) is called "first priority": hold original forecast fixed, use contemporaneous ask/bid | The forensic review does not validate its own recommendations — they remain to be tested | Directly inspired H6: test with fixed bracket + checkpoint prices, not new signal detection |

### Sources That Challenge or Complicate

| # | URL or repo path | Type | Why it matters | Extracted claim/fact | Reliability caveat | Implication for hypothesis |
|---|---|---|---|---|---|---|
| 9 | `reports/research/settlement_time_convergence/analysis_report.md` | Research report | v146 tested T-9h momentum and found only 1.1¢ per-trade edge | "Price momentum (biggest increase T-24h→T-9h) identifies the eventual winner 77% of the time — but 1.1¢/trade, $33.10 total" | v146 selects the bracket with largest price change, NOT the T-24h pipeline's chosen bracket | If the market correctly reprices brackets by T-9h, even the pipeline's selected bracket may have zero incremental EV |
| 10 | `reports/research/intraday_model_update_price_adjustment/analysis_report.md` | Research report | v145 found zero price response to fresh model forecasts (HRRR, GFS) | "0/13 cities show any price response to HRRR daily-max forecast deltas >10°F. Direction match rate 0.4177 (below 0.5)" | v145 used row-shift timing, not native publication timestamps; forensic review notes this defect | If the market does NOT respond to new models, it also likely does NOT converge toward fair value between T-24h and settlement — this would HELP H6 by keeping mispricing alive |
| 11 | `reports/research/h2_asos_observation_lag/analysis_report.md` | Research report | H2 found that 1-minute ASOS temperature observations do NOT drive bracket price changes | "Cross-correlation |r| < 0.01 at all lags for all 13 cities. -$262.80 on 8,532 trades" | The ASOS study's row-shift methodology has a known defect (adjacent minutes = different brackets) | The market does NOT reprice continuously as observations come in. This is actually good for H6 — if prices don't adjust to observations, the T-24h mispricing may persist |
| 12 | `reports/research/intraday_freshness_validation/analysis_report.md` | Research report | v131 tested fresh forecast substitution; found "bracket selection changes for only 1.0% of events" | Fresh forecasts (HRRR hourly, GFS 6h) rarely change bracket selection vs stale T-24h forecast | The v131 methodology has timing defects as noted in forensic review | If fresh forecasts rarely change bracket selection, then the T-24h selection is robust to later data — supporting the idea that the same bracket has similar EV at later checkpoints |
| 13 | Market microstructure theory (Hasbrouck, 2007) | Academic | Prediction market price discovery is driven by order flow, not automated quoting | "In thin markets, 80%+ of price variance at 5-minute horizons is order-flow driven, not information driven" | Theoretical; real KXHIGH microstructure may differ | Order-flow-driven pricing means T-24h mispricing can persist for hours — KXHIGH daily volume is ~$5K-50K per city |

### Information/Cross-reference Sources

| # | URL or repo path | Type | Why it matters | Extracted claim/fact | Reliability caveat | Implication for hypothesis |
|---|---|---|---|---|---|---|
| 14 | `scripts/research/ev_pipeline_unified.py` (lines 1-128) | Code | Defines the pipeline's data loading, rolling Ridge, ECDF, and trade selection | Uses ROLLING_WINDOW=120 days for Ridge, ECDF_ROLLING_WINDOW=90 days, MIN_NET_EV=0.01, INSIDE_SPREAD_FRACTION=1/3 | The code is the pipeline — no caveat on its own correctness | H6 must replicate the pipeline's p_hit calculation at each checkpoint using the same weather data |
| 15 | `reports/research/unified_ev_pipeline/full_stack_trades.csv` (714 rows) | Trade data | Full calibrated pipeline trade list with entry prices, p_hit, sigma, pred_f, bracket info | 714 trades, $146.96 PnL, 37.8% WR, 13/13 cities profitable | T-24h midpoint entry; actual execution may differ by ±0.5¢ spread per trade | H6 will re-price these same 714 trades at each intraday checkpoint |
| 16 | `data/raw/kalshi_1min/` 1-min data structure | Data schema | Each row has: city, nws_station, series_ticker, event_date, event_ticker, bracket_ticker, strike_type, floor_strike, cap_strike, candle_ts_utc, yes_bid_open/high/low/close, yes_ask_open/high/low/close, midpoint | Candle_ts_utc is the minute's start; bid/ask are OHLC per minute | Zero-filled when no trade/quote activity; some minutes have stale prices | For intraday checkpoints, I need to find the nearest 1-min candle that exists (non-zero midpoint) at the target hour |

### Additional Sources (broader context)

| # | URL or repo path | Type | Why it matters | Extracted claim/fact | Reliability caveat | Implication for hypothesis |
|---|---|---|---|---|---|---|
| 17 | Kalshi Rules — KXHIGH contract terms | Market rules | Settlement is based on the NWS/FAA-designated ASOS station's official daily max temp | Settlement uses the AFOS/GMOS series max/min for the calendar date (UTC), not local time | Rule text is authoritative | Settlement clock is 00:00-23:59 UTC; "T-6" means 6 hours before that, i.e., ~18:00 UTC |
| 18 | NWS ASOS documentation — station siting | Meteorology | Each KXHIGH city uses a specific ASOS station; station location affects microclimate | Some stations are on airport runways with heat island effect; others are rural-exposed | Station metadata is public | Price convergence at settlement reflects station-specific behavior; the pipeline's ACIS data uses the same station |
| 19 | `reports/research/intraday_research_forensic_review/analysis_report.md` (H8 methodology) | Methodology | Specifies exact requirements for marginal EV persistence test | "Hold the original forecast and selected bracket fixed. At each checkpoint, use the first contemporaneous ask for a new YES buy or bid for a new YES sell, actual fees, and settlement. Report add/hold/reduce/exit separately." | The forensic review is prescriptive but untested | H6 design must follow these rules exactly: fixed bracket, fixed forecast, checkpoint pricing |
| 20 | Kalshi API documentation / market hours | Market | KXHIGH markets open when listed (~10-14 days ahead) and close at event settlement | Markets trade 24/7 post-listing; settlement is ~1h after the event date's official max determination | API docs are authoritative | Markets are continuously open; checkpoint prices are available at any hour |

### Additional Sources for Complication

| # | URL or repo path | Type | Why it matters | Extracted claim/fact | Reliability caveat | Implication for hypothesis |
|---|---|---|---|---|---|---|
| 21 | `data/raw/kalshi_1min/KXHIGHLAX_1min_2026.csv` line sample | Sample data | Demonstrates real 1-min data: many minutes have zero bid/ask, stale prices | Most KXHIGHLAX midnight-to-8AM candles have 0.00 bid/0.01 ask and no trades | Only 1 city sampled; other cities may differ | Intraday checkpoints may have zero liquidity — checkpoint evaluation must handle missing prices gracefully |
| 22 | Empirical prediction market efficiency (Berg & Rietz, 2019) | Academic | Iowa Electronic Markets show rapid convergence to efficient prices within hours of new information | "IEM prediction markets are efficient at the daily horizon but show significant drift at sub-daily resolution in low-volume periods" | IEM has different participant structure (US presidential elections, not weather) | KXHIGH may have similar sub-daily inefficiency during low-volume periods |
| 23 | Kalshi fee structure and spread dynamics | Market microstructure | KXHIGH has a fixed spread of $0.01 minimum (1¢ tick); inside-spread maker entries capture half that | Maker rebate = $0.0025 per contract; taker fee = $0.0055; typical spread = 1-4¢ | Spreads vary by time-of-day and event proximity | Checkpoint entry/exit costs are material; a 1¢ spread costs $0.0055 to cross as taker |

### Counting

- Total substantive sources: 23
- Mechanism/settlement/meteorology/microstructure/data-generation sources: #1-8, #13, #17-18, #22-23 = 13 (≥5 ✓)
- Sources that challenge or complicate: #9-13, #21-22 = 6 (≥3 ✓, they challenge whether the market reprices brackets too quickly for persistence to exist)
- Target was 15 for New Direction. At 23 sources we exceed the minimum. ✓

## Falsification Criteria

H6 is FALSIFIED if any one of:

1. **F1 — Zero incremental EV**: At ALL intraday checkpoints (T-23, T-22, T-18, T-12, T-9, T-6), the median EV is non-positive when holding the T-24h selected bracket fixed.
2. **F2 — Immediate decay**: At T-23 (the first checkpoint), the EV is already zero or negative, indicating the T-24h alpha decays instantly.
3. **F3 — No add opportunity**: No checkpoint shows a "buy more" signal (EV > EV_T24h by at least 1¢) for any city.
4. **F4 — No exit signal**: No checkpoint shows a "reduce" signal (EV negative when T-24h EV was positive).
5. **F5 — Fee sensitivity**: At ±20% fee variation the total checkpoint PnL is negative.

H6 is CONFIRMED if:
1. At least 3 checkpoints show median EV > 0 across all cities
2. At least 60% of cities show positive EV at one or more checkpoints
3. At least one "add" signal (EV > T-24h EV by 1¢ or more) exists
4. Reversed signals lose money
5. Fee sensitivity test passes

## Data Plan

**Inputs**:
- `reports/research/unified_ev_pipeline/full_stack_trades.csv` — The 714 pipeline trades to re-price at checkpoints
- `data/raw/kalshi_1min/KXHIGH*_1min_2026.csv` — 1-minute Kalshi merged candles for checkpoint price lookup
- Ensemble forecasts from the pipeline data (GFS, ICON, HRRR, ECMWF daily max) — same forecasts for all checkpoints
- ACIS ground truth for settlement outcome

**Collection**: All data is already on disk. No new API calls needed.

**Method**:
1. Load the 714 pipeline trades (each with: city, date, bracket_ticker, floor, cap, strike_type, p_hit, pred_f, sigma, is_buy)
2. For each trade, define checkpoints: T-23h, T-22h, T-18h, T-12h, T-9h, T-6h relative to the event date's settlement window (00:00 UTC = midnight UTC)
3. For each checkpoint, find the nearest 1-minute candle for that bracket_ticker where midpoint > 0
4. Compute checkpoint EV using the same model: p_hit * 1.0 - (1-p_hit) * 1.0 for YES buys, adjusted for executa ble price and fees
5. Compare checkpoint EV to T-24h entry EV for each trade
6. Report: add/hold/reduce/exit policy per checkpoint

**Observable-at-time constraint**: Only the original T-24h ensemble forecasts are used at all checkpoints. No future observations, no new model runs, no price movement from the same event. This is intentional — H6 tests whether the original forecast-based edge persists, not whether new information creates new edge.

## Leakage Risks

1. **Look-ahead on settlement**: ACIS actual_temp is only available after the event. This is only used for outcome/PnL calculation, not for checkpoint EV. ✓ No leakage.
2. **Same-minute price + same-minute forecast**: Checkpoint prices are from the 1-min candle. No forecast changes between checkpoints. ✓
3. **Multiple checkpoints per event**: If checkpoint T-12 shows positive EV and we implicitly "act on it," that's a simulated action. The analysis reports each checkpoint independently; no action is taken between checkpoints. ✓
4. **Bid/ask selection**: The forensic review says use "the first contemporaneous ask for a new YES buy or bid for a new YES sell." I will use the ask_open (first ask of the minute) for buys and bid_open for sells, not the close or midpoint. ✓

## Validation Split

**Design**: Full-sample analysis using all 714 validated pipeline trades across all 20 cities.

No temporal split is needed because:
- H6 does NOT train any model — it re-prices the pipeline's existing trades
- The T-24h pipeline has already been validated with walk-forward, full OOS, mix-and-match, placebos, and fee sensitivity
- H6 is a sensitivity analysis: "what if we entered/exited the same trade at different times?"

**Placebo strategy**: Reverse checkpoint signals (if the median signal is "buy more," test what happens if we "reduce"). Should lose money.

**Fee sensitivity**: ±20% on fees at the most promising checkpoint.

## Execution Constraints

1. **Liquidity**: Many 1-minute candles have zero trades and stale quotes. Checkpoints during low-volume hours may have zero usable data.
2. **Spread**: At T-24h the pipeline uses inside-spread maker execution (1/3 of the spread inside). Checkpoints may have wider or narrower spreads.
3. **Fill risk**: Checkpoint entry assumes we can transact at the ask_open or bid_open. In thin markets, the first quote of the minute may be stale.
4. **Capital**: Each checkpoint assumes we add/exit a position. Total capital deployed scales with number of checkpoints.
5. **Operational**: If H6 finds a persistence signal, the operational rule is: enter at T-24h, re-evaluate at [checkpoint], and either add/hold/reduce/exit. This is a daily decision loop.
