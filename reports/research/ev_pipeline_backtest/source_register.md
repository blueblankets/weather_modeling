# Source Register: EV Pipeline Historical Backtest

## Mode
**New Direction** — Test whether the Section C EV pipeline produces actual trading profit when run on historical data with realistic execution.

## Source Count Summary
- **Total substantive sources**: 20 (meets 15 minimum; targets 25 for broad topics but this is a focused direction)
- **Mechanism/meteo/microstructure/data-generation sources**: 9 sources (exceeds 5 minimum)
- **Challenging/complicating sources**: 4 sources from challenging table (exceeds 3 minimum)
- **Prior repo artifacts**: 14 (sources 1-5, 7-9, 13-15, 17, 18)
- **External sources**: 6 (sources 10-12, 16, 19, 20)

| # | URL or repo path | Type | Why it matters | Extracted claim/fact | Reliability caveat | Implication for hypothesis |
|---|---|---|---|---|---|---|
| 1 | `strategies/weather_modeling/section_c_gate_results.csv` | Repo (data) | Defines which cities have ensemble advantage | 10 cities pass: KLAX (+0.541F), KATL (+0.367F), KMIA (+0.188F), KBOS (+0.111F), KSEA (+0.201F), KNYC (+0.130F), KDCA (+0.075F), KSFO (+0.044F), KPHX (+0.144F), KHOU (+0.029F) | Single OOS test period (180 days) | The hypothesis can only be tested on these 10 cities — the ensemble must beat the market before bracket EV is credible |
| 2 | `strategies/weather_modeling/section_c_sigma_estimates.json` | Repo (data) | Per-city, per-month sigma from historical ensemble errors | Sigma ranges from 0.77F (KLAX Jul) to 3.2F (KDCA Mar). ~909 training rows per city per year | Monthly sigma estimates based on 60-93 days/month | Sigma calibration is critical — too-small sigma creates false positives |
| 3 | `scripts/research/section_c_ev_pipeline.py` | Repo (code) | Full EV pipeline implementation | Uses SAFE feature Ridge coefficients, sigma estimates, CDF-based P(hit), Kelly sizing | Only 1 historical run executed (Jun 1-3, 2026) | The pipeline exists but was never systematically backtested |
| 4 | `data/processed/kalshi_allcities_t24h_2026_with_ground_truth.csv` | Repo (data) | 19,507 rows, Jan-Jun 2026, all gate-passing cities | Contains: city, event_date, bracket bounds, bid, ask, midpoint, actual_temp, result | Single snapshot at ~08:00 UTC per event | The T-24h snapshot is the only price available |
| 5 | `strategies/weather_modeling/ridge_coefficients_safe.json` | Repo (data) | SAFE feature Ridge coefficients for 7 gate-passing cities | Per-city coefficients for model temps, model spread, lagged bias, rolling MAE, ECMWF fill | Trained on 2024-2025 data | Must use with ECMWF archive data for ensemble prediction |
| 6 | `reports/research/pre_event_drift_trading/drift_trading_pnl_summary.csv` | Repo (data) | Pre-event drift: maker exit strategy profitable | +$0.0465/trade, 1,589 trades across 10 cities, maker execution | Single study, needs replication | Consistent with hypothesis that maker execution is viable for KXHIGH |
| 7 | `reports/research/cross_strategy_calibration/full_text.md` | Repo (research) | Strategy ranking: weather_modeling ranked #6 (2.8/5) | "weather_modeling is a forecast tool, not a trading strategy" | Composite score | Challenges: even if ensemble beats market MAE, EV pipeline may not produce trading edge |
| 8 | `strategies/market_making/status.md` | Repo (strategy) | KXHIGH 100bps barrier: 70-75% of brackets not viable | KXHIGH mean PnL per round-trip: +$0.046. 100bps spread = 1¢ | ~30 min of live data | Challenges: most KXHIGH brackets have minimal spread for maker entry |
| 9 | `reports/research/forecast_assimilation_timing/model_update_analysis_report.md` | Repo (research) | Price changes at model update times | $0.003-$0.011 extra movement at model update times | 1-min merged data, 5-6 months | The EV edge must exceed model-update noise to be tradeable |
| 10 | NOAA ACIS documentation | External (govt) | Ground truth temperature data source | ACIS provides station-level daily TMAX used for training targets | High quality government data | Training target quality is not the bottleneck |
| 11 | Open-Meteo Archive API | External (API) | Free historical model data source | Archive API covers 1940-present, multiple NWP models | Free tier may have rate limits | The model data is freely available |
| 12 | Kalshi weather contract documentation | External (exchange) | Settlement mechanics for KXHIGH | Brackets pay $1 if ACIS daily max temp falls in [floor, cap]; $0 otherwise | Official exchange rules | Payout function is binary — CDF approach is mathematically correct |
| 13 | `reports/research/market_making/live_order_book_analysis.md` | Repo (research) | Order book depth characterization | Liquidity varies by time of day; spreads widen overnight | ~30 min of data | The T-24h snapshot hits overnight (low liquidity) pricing |
| 14 | `scripts/research/section_c_gate_expansion_v2.py` | Repo (code) | Section C gate testing methodology | Per-city RidgeCV, SAFE features, 180-day OOS split | Already validated in prior experiments | Same OOS period used for EV backtest — no lookahead |
| 15 | `scripts/research/model_update_market_assimilation_analysis.py` | Repo (code) | Intraday price response analysis | 38/40 city×lookahead significant for model-update price changes | KXHIGH only, 10 cities | EV at T-24h may be stale by end-of-day |
| 16 | Prilo WeatherEdge | External (market analysis) | Intraday pricing patterns | "Morning: wide spreads. Early afternoon: most price discovery." | Commercial product | The T-24h 08:00 UTC snapshot is during widest-spread period |
| 17 | `reports/research/pre_event_price_drift/research_brief.md` | Repo (research) | Pre-event drift confirmed all 10 cities | Correct bracket drifts +$0.536 mean, incorrect -$0.046. Signal from T-8h | ~5-6 months of data | Prices drift significantly during the day |
| 18 | `strategies/weather_modeling/experiment_log.md` (SAFE+OM sections) | Repo (research) | KPHX/KSFO/KSEA gate passage with OM features | KPHX: 0.924F MAE, KSFO: 1.719F, KSEA: 1.323F | OM features require live API fetch | KPHX/KSFO/KSEA need OM features — must handle missing data gracefully |
| 19 | Kalshi fee schedule | External (exchange) | Taker: 0.55¢/contract, Maker: earns 0.25¢/contract | Taker cost: 0.55¢. Maker rebate: 0.25¢ | Current as of 2026 | Maker execution effectively reduces cost by 0.25¢ |
| 20 | `reports/research/pre_event_drift_trading/source_register.md` | Repo (research) | Prior drift work source register (15 sources) | Same Section C gate, same 10 cities, same execution cost model | Already validated | Supports that maker execution is the default viable path |

## Challenging Sources

| # | URL or repo path | Why it challenges the hypothesis |
|---|---|---|
| 4 | `data/processed/kalshi_allcities_t24h_2026_with_ground_truth.csv` | Single T-24h snapshot — $0.53 average drift means morning EV may be stale |
| 7 | `reports/research/cross_strategy_calibration/full_text.md` | Weather_modeling is a forecast tool, not a trading strategy — execution constraints may prevent profitable trading |
| 8 | `strategies/market_making/status.md` | 70-75% of KXHIGH brackets at the 100bps barrier — only 25-30% have room for maker entry |
| 9 | `reports/research/forecast_assimilation_timing/model_update_analysis_report.md` | Market moves $0.003-$0.011 per model update — within the bid-ask spread |
