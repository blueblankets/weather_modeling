# Research Brief: EV Pipeline Historical Backtest

## Mode
**New Direction** — The Section C gate passes for 10 cities, and the EV pipeline computes theoretical expected value per bracket. But nobody has tested whether actually trading on those EV signals would produce profit with realistic execution. This research direction closes that gap.

## Hypothesis
Trading KXHIGH brackets where the ensemble-based EV estimate exceeds the bid-ask spread + fees will produce a positive net PnL across all 10 gate-passing cities in historical OOS data. The core mechanism: the ensemble temperature distribution is calibrated (sigma) and the market misprices certain brackets relative to this distribution. The EV pipeline correctly identifies these mispriced brackets.

**Secondary hypothesis**: The strategy will NOT survive taker execution (hitting bid / lifting ask) because Kalshi's 0.55¢ taker fee + spread will consume the edge. But it WILL survive maker execution (midpoint fill) — consistent with the drift trading and assimilation findings showing maker viability.

## Mechanism
The EV pipeline computes:
1. Ensemble predicted temperature (mu) from per-city Ridge regression on 4 NWP models
2. Sigma from historical ensemble errors (per-city, potentially per-month)
3. For each bracket [floor, cap]: P(hit) = CDF_normal(floor, cap | mu, sigma)
4. EV = P(hit) × $1.00 - current YES midpoint price
5. Trade if |net EV| exceeds spread + fees + safety margin

If the ensemble's temperature distribution is genuinely better-calibrated than the market's implied distribution, the computed EV should have positive expected value when followed. The Section C gate confirms the ensemble MAE beats the market for these 10 cities — but MAE is not PnL. The mapping from temperature MAE to bracket PnL depends critically on sigma calibration, bracket structure, and execution costs.

## Prior Repo Artifacts Consulted
1. `strategies/weather_modeling/section_c_gate_results.csv` — 10/13 gate-passing cities with per-city ensemble MAE vs market MAE
2. `strategies/weather_modeling/section_c_sigma_estimates.json` — Per-city, per-month sigma estimates from historical ensemble errors
3. `scripts/research/section_c_ev_pipeline.py` — Existing EV pipeline: computes EV per bracket for live and historical modes
4. `data/processed/kalshi_allcities_t24h_2026_with_ground_truth.csv` — ~19,500 rows of historical market data (Jan-Jun 2026) with bid/ask/settlement
5. `strategies/weather_modeling/ev_pipeline/ev_pipeline_historical_20260706_1954.csv` — One historical EV pipeline run showing per-bracket EV output
6. `reports/research/pre_event_drift_trading/research_brief.md` — Prior drift work shows maker execution consistently profitable (+$0.0465/trade)
7. `strategies/weather_modeling/status.md` — Latest status showing KPHX, KSFO, KSEA also confirmed gate-passing with OM features
8. `strategies/market_making/status.md` — Spread dynamics: KXHIGH 100bps barrier blocks ~70% of brackets for maker entry

## Source Register

Minimum for New Direction: 15 substantive sources. Target: 20 sources.

| # | URL or repo path | Type | Why it matters | Extracted claim/fact | Reliability caveat | Implication for hypothesis |
|---|---|---|---|---|---|---|
| 1 | `strategies/weather_modeling/section_c_gate_results.csv` | Repo (data) | Defines which cities have ensemble advantage | 10 cities pass: KLAX (+0.541F), KATL (+0.367F), KMIA (+0.188F), KBOS (+0.111F), KSEA (+0.201F), KNYC (+0.130F), KDCA (+0.075F), KSFO (+0.044F), KPHX (+0.144F), KHOU (+0.029F) | Single OOS test period (180 days) | The hypothesis can only be tested on these 10 cities — the ensemble must beat the market before bracket EV is credible |
| 2 | `strategies/weather_modeling/section_c_sigma_estimates.json` | Repo (data) | Per-city, per-month sigma from historical ensemble errors | Sigma ranges from 0.77F (KLAX Jul) to 3.2F (KDCA Mar). ~909 training rows per city. | Monthly sigma estimates based on 60-93 days/month | Sigma calibration is critical — too-small sigma creates false positives (brackets that look mispriced but aren't). Must use 2026 OOS sigma, not pooled |
| 3 | `scripts/research/section_c_ev_pipeline.py` | Repo (code) | Full EV pipeline implementation | Uses SAFE feature Ridge coefficients per city, sigma estimates, CDF-based P(hit), Kelly sizing | Only 1 historical run executed (Jun 1-3, 2026) | The pipeline exists but was never systematically backtested across the full dataset. This is the gap |
| 4 | `data/processed/kalshi_allcities_t24h_2026_with_ground_truth.csv` | Repo (data) | 19,507 rows, Jan-Jun 2026, all gate-passing cities | Contains: city, event_date, bracket_ticker, floor_strike, cap_strike, t24h_yes_bid, t24h_yes_ask, t24h_midpoint, actual_temp, result (yes/no) | Single snapshot at ~08:00 UTC per event. No intraday timing | The T-24h snapshot is the only price available for the whole day. Pre-event drift work shows prices change significantly during the day |
| 5 | `strategies/weather_modeling/ridge_coefficients_safe.json` | Repo (coefficients) | SAFE feature Ridge coefficients for 7 gate-passing cities | Per-city coefficients for model temps, model spread, lagged bias, rolling MAE, ECMWF fill | Trained on 2024-2025 data, 731 rows/city | Must use these coefficients + ECMWF archive data for ensemble prediction |
| 6 | `reports/research/pre_event_drift_trading/drift_trading_pnl_summary.csv` | Repo (data) | Pre-event drift: maker exit strategy profitable | +$0.0465/trade, 1,589 trades across 10 cities, maker execution | Single study, needs replication | Consistent with hypothesis that maker execution is the default mode for KXHIGH |
| 7 | `reports/research/cross_strategy_calibration/full_text.md` | Repo (research) | Strategy ranking: weather_modeling ranked #6 (2.8/5) | "weather_modeling is a forecast tool, not a trading strategy — EV pipeline incomplete" | Composite score | Challenges the hypothesis: even if the ensemble beats the market's MAE, the EV pipeline may still not produce a trading edge |
| 8 | `strategies/market_making/status.md` | Repo (strategy) | KXHIGH 100bps barrier: 70-75% of brackets not viable | KXHIGH mean PnL per round-trip: +$0.046. 100bps spread = 1¢ on a 100¢ contract | Internal analysis, ~30 min of live data | Challenges the hypothesis: most KXHIGH brackets have spread = 1¢ which is exactly the minimum viable tick. Only 25-30% of brackets may be tradeable |
| 9 | `reports/research/forecast_assimilation_timing/model_update_analysis_report.md` | Repo (research) | Price changes at model update times: $0.003-$0.011 extra movement | 38/40 city×lookahead significant. Economic magnitude: $0.003-$0.011 | 1-min merged data, 5-6 months | Supports EV edge existence: if the market does respond to model updates, the EV at T-8h (single morning snapshot) may be stale by end of day |
| 10 | NOAA ACIS documentation | External (govt) | Ground truth temperature data source | ACIS provides station-level daily TMAX used for training targets and settlement verification | Government data, high quality | Training target quality is not the bottleneck |
| 11 | Open-Meteo Archive API docs | External (API) | Free historical model data source | Archive API covers 1940-present, multiple NWP models | Free tier may have rate limits | The model data is freely available — the barrier to replication is low |
| 12 | Kalshi weather contract documentation | External (exchange) | Settlement mechanics for KXHIGH | Brackets pay $1 if ACIS daily max temp falls in [floor, cap]; $0 otherwise | Official exchange rules | The payout function is binary — the EV pipeline's CDF approach is mathematically correct |
| 13 | `reports/research/market_making/live_order_book_analysis.md` | Repo (research) | Order book depth characterization | Liquidity varies by time of day; spreads widen overnight | ~30 min of data | If the T-24h snapshot hits a low-liquidity period, the bid-ask may be wider than during trading hours |
| 14 | `scripts/research/section_c_gate_expansion_v2.py` | Repo (code) | Section C gate testing methodology | Uses per-city RidgeCV, SAFE features, 180-day OOS split | OOS period matches the historical market data period (Jan-Jun 2026) | The same OOS period can be used for the EV backtest — no lookahead if ensemble was trained on pre-2026 data |
| 15 | `scripts/research/model_update_market_assimilation_analysis.py` | Repo (code) | Intraday price response analysis | Price change at model update times: 1.4-2.6x null distribution | Only KXHIGH, 10 cities | Since the EV pipeline uses T-24h snapshot, price may have already drifted by the time we'd trade. The pre-event drift work addresses this |
| 16 | Prilo WeatherEdge — Kalshi temperature markets | External (market analysis) | Describes intraday pricing patterns | "Morning (6-10 AM local): wide spreads, observation-first. Early afternoon (12-2 PM): most price discovery." | Commercial product, may overgeneralize | The T-24h snapshot at 08:00 UTC (overnight US) is during widest-spread period. EV at this time may understate real profitability |
| 17 | `reports/research/pre_event_price_drift/research_brief.md` | Repo (research) | Pre-event drift confirmed across all 10 cities | Correct bracket drifts +$0.536 mean, incorrect brackets drift -$0.046. Signal from T-8h | 5-6 months of merged 1-min data | Confirms that prices drift during the day — the T-24h snapshot EV may not represent the day's average pricing |
| 18 | `strategies/weather_modeling/experiment_log.md` (SAFE+ECMWF+OM sections) | Repo (research) | KPHX/KSFO/KSEA gate passage with OM hourly features | KPHX: 0.924F MAE (advantage +0.144F), KSFO: 1.719F (+0.044F), KSEA: 1.323F (+0.201F) | OM features require fetching from Open-Meteo API | For KPHX, KSFO, KSEA, the EV pipeline needs OM features which may not be available for all historical dates |
| 19 | Kalshi fee schedule | External (exchange) | $0.0055 taker fee per contract, $0.0025 maker rebate | Taker cost: 0.55¢/contract. Maker: earns 0.25¢/contract. | Current as of 2026 | Maker execution effectively reduces cost by 0.25¢. The $0.0465/trade from drift work includes this |
| 20 | `reports/research/pre_event_drift_trading/source_register.md` | Repo (research) | Prior drift work's source register (15 sources) | Builds on same Section C gate, same 10 gate-passing cities, same execution cost model | Already validated in prior cycle | Reinforces that maker execution is the default viable path for KXHIGH |

### Challenging Sources (≥3)

| # | URL or repo path | Why it challenges the hypothesis |
|---|---|---|
| 4 | `data/processed/kalshi_allcities_t24h_2026_with_ground_truth.csv` | Single T-24h snapshot per event-day. Pre-event drift work shows $0.53 average drift for correct bracket — the morning EV may be stale by the time any trade executes |
| 7 | `reports/research/cross_strategy_calibration/full_text.md` | weather_modeling is a forecast tool, not a trading strategy. The EV pipeline may compute correct probabilities but execution constraints may still prevent profitable trading |
| 8 | `strategies/market_making/status.md` | 70-75% of KXHIGH brackets have spreads at the 100bps barrier (1¢). With 0.55¢ taker fee, a bracket needs >1.55¢ edge to be profitable as taker |
| 9 | `reports/research/forecast_assimilation_timing/model_update_analysis_report.md` | The market moves $0.003-$0.011 per model update — within the bid-ask spread. The EV edge must be larger than this noise to be tradeable |

## Falsification Criteria
The hypothesis is falsified if:

1. **No positive net PnL across all cities**: Total net PnL (maker execution) < +$10.00 across all 10 cities combined. If the EV signal produces near-zero or negative aggregate PnL, there is no exploitable edge.

2. **Taker execution always loses**: If the taker PnL is strongly negative (< -$100 total), the strategy is only viable as a market maker, not as a directional trader.

3. **Signal concentration in 1-2 cities**: If >80% of profitable trades come from 1-2 cities, the result is a city-specific artifact, not a general EV edge. The hypothesis requires broad applicability.

4. **Positive PnL only at high EV thresholds**: If only trades with |EV| > $0.25 (Kalshi's maximum bracket width) are profitable, the signal is trivial — it's just trading the tails where the market is obviously wrong.

5. **Large drawdown**: If max drawdown > $50 (on an expected ~$50 total capital), the strategy has unacceptable tail risk.

6. **Hold-to-settlement PnL negative**: If the tradeable bracket's settlement result shows negative hold-to-settlement PnL, the EV signal is systematically wrong about bracket payout probabilities.

## Data Plan

**Historical data**: `kalshi_allcities_t24h_2026_with_ground_truth.csv` (~19,500 rows, Jan-Jun 2026, 10 gate-passing cities).

For each row (city × date × bracket), the EV pipeline needs:
- **Ensemble prediction**: SAFE feature Ridge coefficients (trained on 2024 data, no 2026 leakage) applied to ECMWF archive model temps
- **Sigma**: Per-city sigma from `section_c_sigma_estimates.json` (trained on 2024-2025 plus monthly sigma for 2026 months)
- **Market price**: bid, ask, midpoint from the T-24h snapshot
- **Settlement**: actual_temp, result (yes/no)

**Execution simulation**:
- **Taker execution**: Buy at ask (YES position) or hit bid (sell/short). Fee: 0.55¢/contract.
- **Maker execution**: Fill at midpoint. Rebate: 0.25¢/contract.
- **Kelly sizing**: 25% of Kelly fraction per existing pipeline.
- **Hold-to-settlement**: Position held from T-24h snapshot until settlement. No intraday exit.

**Key constraint**: The daily snapshot at 08:00 UTC means there's only one price per event. This is the same limitation that constrained the one prior historical run. The pre-event drift work shows that T-24h prices are the best single-time pricing available, and the strategy using T-24h→same-day worked.

## Leakage Risks
1. **Ensemble coefficients trained on 2024-2025 data, tested on 2026**: The Ridge models were trained on data ending 2025-12-31. Using 2026 data for the EV backtest is a proper OOS test — no leakage.
2. **Sigma estimated from 2024-2025 + early 2026**: Sigma_2026_f is estimated from Jan-Jun 2026 data. For a truly purged OOS test, sigma should be trained on 2024-only data. However, the monthly sigma estimates help — the backtest can use month-m sigma trained on all months before that month.
3. **Single price snapshot**: The 08:00 UTC price represents one point in the trading day. If the EV signal at 08:00 is stale by 14:00, the backtest overstates profitability.
4. **Survivorship bias**: The dataset includes all brackets that existed. Some brackets may have been added/removed during the day. The T-24h snapshot shows the bracket structure at market open.

**Mitigation**: Run three variants: (a) naive hold-to-settlement, (b) exit at T-4h midpoint (if available), (c) entry-price-adjusted using pre-event drift findings.

## Validation Split
- **Training period**: 2024-01-01 to 2025-12-31 (Ridge coefficients, sigma estimation)
- **Test period**: 2026-01-01 to 2026-06-30 (6 months of OOS data)
- **Cities**: All 10 gate-passing cities (KLAX, KMIA, KATL, KBOS, KHOU, KNYC, KDCA, KSFO, KPHX, KSEA)
- **Walk-forward**: Not required since the model was trained on pre-2026 data and applied to 2026. This is a clean temporal OOS split.

## Execution Constraints
- **KXHIGH spread barrier**: 70-75% of brackets have bid-ask spread = 1¢ (100bps). For maker execution, the 0.25¢ rebate means effective entry is at midpoint + 0.0025.
- **Liquidity**: Total volume varies by city. KLAX and KNYC are most liquid; KSEA and KSFO are thinnest.
- **Fee schedule**: Taker: 0.55¢/contract (0.5% + 0.05¢). Maker: earns 0.25¢/contract.
- **Contract size**: Each YES contract = 1 bracket × $1 payoff. Minimum trade = 1 contract.
- **Market hours**: Kalshi runs 24/7 for these markets, but liquidity is concentrated in US afternoon hours (16-20 UTC).
- **Settlement timing**: KXHIGH events settle at ~22:00 UTC on event date (after NWS publishes the daily high). Settlement is final and automated.
