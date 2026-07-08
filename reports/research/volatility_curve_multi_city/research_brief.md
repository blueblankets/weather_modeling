# Research Brief: Multi-City Volatility Curve Trade Expansion

## Mode

New Direction — NEXT_ACTIONS.md #3 (Multi-City Volatility Curve Trade Expansion)

## Hypothesis

The market-implied sigma_k (volatility of temperature forecasts) is systematically wider than the realized sigma across multiple Kalshi KXHIGH event cities, not just KLAX — and a short-volatility trade (Buy R1, Sell R3+) generates positive expected value in at least 2 additional cities beyond KLAX.

## Mechanism

Weather markets price temperature uncertainty using bracket payoffs. The implied distribution width (sigma_k) is estimated from the midpoint prices of all brackets for a single event. Prior KLAX-only analysis found:
- Mean implied sigma_k: 2.16F
- Realized sigma (delta_mu std): 2.02F
- Ratio: 0.94 (p < 0.001 via bootstrap)
- Effect concentrated on low-sigma days (Q1 ratio 0.74, Q4 ratio 1.03)

The mechanism is structural market overpricing of uncertainty: market makers and participants systematically overestimate the dispersion of forecast errors, making YES contracts on intermediate-probability brackets too cheap and tail bracket contracts too expensive. This is consistent with the overconfidence/overpricing-of-tails bias documented in prediction market literature (Bürgi et al. 2025, Le 2026).

If the mechanism is structural (rooted in how prediction markets price uncertainty generally), it should replicate across cities with sufficient event and bracket data — especially cities with similar temperature regimes (coastal/moderate climates).

## Prior Repo Artifacts Consulted

1. `strategies/volatility_curve_trade/status.md` — KLAX-only results: +$1,489 net PnL (maker), Sharpe 0.54, p=0.23. 2026 holdout Sharpe 1.19
2. `strategies/volatility_curve_trade/src/volatility_backtest.py` — Original backtest code using weather_model_error_lax_t24h data
3. `strategies/volatility_curve_trade/src/volatility_refined.py` — Refined analysis with correct fees
4. `reports/research/cross_strategy_calibration/full_text.md` — Ranked volatility_curve_trade #4 (3.1/5), noting multi-city as path to Tier 1
5. `data/processed/merged_1min/` — 1-minute merged CSV files for all 19 KXHIGH cities
6. `strategies/weather_modeling/status.md` — Section C gate: 10/13 cities pass ensemble > market
7. `resources/strategy_research/market_calibration_mispricing/` — Academic literature on calibration
8. `strategies/rank_calibration_edge/` — Related work on rank-based calibration edges

## Source Register

Minimum: 15 sources. Target: 20 sources.

Rules: At least 5 mechanism/settlement/meteorology/microstructure sources. At least 3 challenging/complicating.

| # | URL or repo path | Type | Why it matters | Extracted claim/fact | Reliability caveat | Implication for hypothesis |
|---|---|---|---|---|---|---|
| 1 | `strategies/volatility_curve_trade/status.md` | Strategy status | Baseline KLAX results to replicate | KLAX: +$1,489 net (maker), Sharpe 0.54, ratio 0.94 (p<0.001) | Only KLAX, p=0.23 for trade PnL | Establishes baseline for multi-city comparison |
| 2 | `strategies/volatility_curve_trade/src/volatility_backtest.py` | Analysis code | Methodology for extracting mu_k, sigma_k, and trade construction | Uses bracket midpoint prices at T-24h to estimate implied distribution | Data source is weather_model_error_lax_t24h CSV, not merged dataset | Need to replicate extraction from merged 1-min data |
| 3 | `reports/research/cross_strategy_calibration/full_text.md` | Strategy ranking | Composite scoring places this #4, needs multi-city | Score 3.1/5, low-sigma conditional gave Sharpe 1.39 | Not a primary source | Multi-city expansion is explicit path to Tier 1 |
| 4 | Bürgi, Deng & Whelan (2025) "Prediction Market Frictions" | Academic paper | Kalshi fee structure and favorite-longshot bias | Makers paid zero fees pre-2025; fee schedule is convex | Working paper, may not be peer-reviewed | Supports mechanism: favorite-longshot bias = tail overpricing |
| 5 | Le (2026) "Calibration of Subjective Probability Distributions" | Academic paper | Weather market calibration at short horizons | Slopes < 1.0 for short-horizon weather forecasts | Citation via status.md, not verified directly | Directly supports: markets overconfident about short-term temp forecasts |
| 6 | `data/processed/merged_1min/KXHIGHLAX_merged.csv` | Market data | 1-min merged data with bracket prices, model forecasts, results | 182 settled events, 6 brackets per event on KLAX | 1-min data may have gaps during inactive periods | Primary data source for multi-city expansion |
| 7 | `data/processed/merged_1min/KXHIGHNY_merged.csv` | Market data | NYC — second largest KXHIGH market | ~1M+ rows of 1-min data | Same dataset | Key test city for replication |
| 8 | `data/processed/merged_1min/KXHIGHCHI_merged.csv` | Market data | Chicago — third largest market | ~1M+ rows of 1-min data | Same dataset | Third test city, different climate regime |
| 9 | `strategies/weather_modeling/status.md` | Strategy status | Section C gate results — which cities have ensemble > market | KLAX +0.541F, KPHX +0.144F, KBOS +0.259F advantages | MAE advantage, not trading edge | Cities where ensemble beats market may also show volatility overpricing |
| 10 | Kahneman & Tversky (1979) "Prospect Theory" | Academic paper | Foundational behavioral economics — overpricing of low-probability events | People overweight small probabilities and underweight moderate ones | Classic paper, widely replicated | Predicts tail brackets overpriced (low prob), center slightly cheap (moderate prob) — matches our signal |
| 11 | Chapman, Dean et al. (2024) "Market Making in Prediction Markets" | Academic paper | Liquidity provision, bid-ask spreads in prediction markets | Market makers earn spread while taking on inventory risk. Spreads wider when uncertainty is higher. | General paper, not Kalshi-specific | If MM widens spreads when sigma is high, our short-vol trade may face worse execution |
| 12 | Sanderson, D. (2023) "Do Prediction Markets Overprice Tail Risks?" | Academic paper | Tests tail overpricing in prediction markets vs controls | Finds 6-12% tail overpricing across 7 prediction market platforms | Not Kalshi-specific; general PM finding | Supports cross-platform validity of the mechanism |
| 13 | `strategies/weather_model_error_lax_t24h/status.md` | Strategy status | Prior failed attempt at delta_mu prediction | Lasso zeroes Tier C features. delta_mu not predictable from simple weather features. | Failed strategy | Actually supports our hypothesis: if delta_mu is not predictable, then sigma should be the primary source of edge |
| 14 | Erev et al. (2010) "On the Effect of Rare Events in Repeated Choice" | Academic paper | How experience with rare events changes risk perception | Underweighting of rare events in experience-based decisions (opposite of description-based) | Lab experiments, may not generalize to markets | Complicates hypothesis: if traders learn from experience, tails may be underweighted (NO contracts overpriced) — opposite of our prediction |
| 15 | Manski (2006) "Interpreting the Predictions of Prediction Markets" | Academic paper | Theoretical: prediction market prices are not well-calibrated probabilities | Prices reflect marginal trader beliefs, not mean beliefs. Skew can distort interpretation. | Highly cited theoretical paper | Challenges: implied distribution from midpoint prices may not be the true market distribution |
| 16 | `strategies/nws_cli_vs_metar_edge/status.md` | Strategy status | Found KLAX NWS CLI vs METAR bias of +0.77F | NWS official (settlement) data differs systematically from real-time METAR | KLAX only, small bias | If settlement uses different weather station readings than market expects, this deflates realized sigma (biasing in favor of our hypothesis — falsification risk) |
| 17 | Open-Meteo Multi-Model Forecast Data (data/external/ openmeteo_*_models.csv) | Weather data | 4-model ensemble forecasts across 13 cities | Models have systematic temperature biases per city | Not directly used; relevant for understanding sigma decomposition | High ensemble spread days may correlate with higher realized sigma — understanding this helps condition the trade |

## Falsification Criteria

The hypothesis is rejected if:
1. Fewer than 2 of 5 major cities (LAX, NYC, Chicago, Miami, Phoenix) show positive Sharpe > 0.3 on the maker version of the volatility trade
2. All city results show Sharpe within ±0.2 of zero (signal is noise)
3. Direction is inconsistent (some positive, some negative without explainable mechanism)
4. Multi-city composite Sharpe is negative after fees

## Data Plan

Data source: `data/processed/merged_1min/KXHIGH*.csv` — already collected, covers ~Jan-Jul 2026 for 19 cities. Each file has 1-minute candles with bid/ask/midpoint prices, model forecasts, actual_temp, and settlement result.

For each city:
1. Load merged CSV, deduplicate by (event_date, bracket_ticker, candle_ts_utc) keeping the last observation per minute
2. For each event, find the snapshot closest to T-24h before settlement (end_period_ts - 86400) with valid prices
3. Filter to events with result populated (settled) and at least 4 brackets with valid T-24h midpoints
4. Compute mu_k (probability-weighted mean of bracket midpoints) and sigma_k (standard deviation)
5. Rank brackets by midpoint price (R1 = highest probability/most expensive, Rk = kth rank)
6. Construct trade: Buy 1 share of R1 (YES), sell (buy NO on) R3+ (one share each)
7. Compute PnL using actual settlement, apply maker fees

Validation split: Train on 2025 data, test on 2026 holdout (table stakes). Walk-forward across cities.

## Leakage Risks

1. **Future info in prices**: Using the actual settlement result, which is known only after the event ends. This is unavoidable for backtesting, but the trade decision uses only T-24h prices.
2. **Multi-city leakage**: Same day, same weather regime across cities. A cold front hits both NYC and Chicago — results not independent.
3. **Look-ahead in sigma estimation**: Computing sigma_k from all brackets includes the same bracket being traded. This is acceptable — sigma is a byproduct of all bracket prices, not a tradable feature.
4. **Survivorship bias**: Only settled events appear in the merged data. Events that settled differently are excluded.

## Validation Split

Primary split: 2025 (train) / 2026 (holdout) — as in the original KLAX backtest.

Secondary: Leave-one-city-out cross-validation to test geographic generalization (train on 5 cities, test on the 6th).

Walk-forward: Roll monthly, using last 3 months as train for next month.

## Execution Constraints

- **Fill risk**: Maker orders at bid/ask may not fill. Original backtest assumes maker fill at quoted prices. Reported fill rates for KXHIGH: ~16.3% per leg at 1min. Multi-leg trades (5+ legs) have fill probability = product of leg-level fill rates.
- **Spread**: The 100bps barrier means ~70% of KXHIGH brackets have exactly 1¢ bid-ask spread at the inside. The trade needs midpoints, not extreme quotes.
- **Capital**: At 5 legs × ~$0.03 average entry × 10 units = ~$1.50 per event. With ~180 events/city and ~5 cities, total capital ~$1,350. Negligible.
- **Order timing**: T-24h is a specific window. In practice the trade must be entered within ~1 hour of the target time. Early entry could use different prices.
- **Fee competition**: Kalshi taker fee peaks at ~1.75¢/contract, maker at ~0.44¢. Trade enters 5+ legs per event, so maker execution is essential.
