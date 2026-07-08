# Research Brief: Historical KXHIGH Maker Fill Adverse Selection Analysis

## Mode

**New Direction** — a materially different approach to measuring adverse selection risk for KXHIGH market making, using the full 1-minute merged dataset across all 13 cities instead of the small-sample live order book tests previously conducted.

## Hypothesis

**Maker fills on KXHIGH do not systematically suffer from adverse selection** — when a resting limit order inside the spread would have been filled, the subsequent midpoint movement is not reliably adverse, and the maker-rebate edge from spread capture survives at scale.

## Mechanism

Market making edges can be erased by adverse selection — informed traders who trade against resting limit orders are systematically better informed about the eventual settlement outcome. For KXHIGH weather markets, the key question is whether the information advantage of takers (who might know something about weather forecasts, model updates, or settlement mechanics) is large enough to consistently pick off resting limit orders.

The mechanism that *could* prevent adverse selection:

1. **Public information model**: Weather forecasts are publicly available and updated on predictable schedules. Any taker advantage from fresher data is short-lived (minutes, not hours) and already captured by the forecast-assimilation-timing research (Phase 3 confirmed 1.4-2.6x price movement at model update times, but only $0.003-$0.011 per event).

2. **Retail flow dominance**: Kalshi weather markets appear to have significant retail flow. Retail order flow on prediction markets tends to be uninformed (betting on "hot weather feels hot" rather than systematic model-based analysis). Against retail flow, makers have the structural advantage of the spread + rebate.

3. **Ensemble overlay as protection**: The EV pipeline research showed that the ensemble's CDF-based probability estimates are better-calibrated than market prices for 13/13 cities. If a maker also has the ensemble as a sidecar — posting tighter quotes where the ensemble agrees with the market, wider where it disagrees — adverse selection risk can be further reduced.

The mechanism that *could* cause adverse selection:

1. **Model-aware takers**: If professional weather traders act on fresher forecast data before it's broadly reflected in prices, they could pick off stale maker quotes. The forecast-assimilation research showed this effect is real but economically small ($0.003-$0.011 per event).

2. **Spread narrowing as settlement approaches**: Spreads tighten near settlement. Maker fills that happen near settlement may suffer from the market moving to the "correct" price as information accumulates.

3. **Carry-to-settlement risk**: Prior market making research showed carry-to-settlement is NEVER profitable (0% win rate, -$0.26/contract). This means that any maker fill that can't be flipped intraday and must be held to settlement faces adverse selection.

## Prior Repo Artifacts Consulted

1. `strategies/market_making/status.md` — Current market making status, 147 inside-spread LOWT trades, KXHIGH 100bps barrier
2. `strategies/market_making/experiment_log.md` — Full experiment log including live fill tracking data collection
3. `reports/research/market_making/adverse_selection_20260706_200910.json` — Prior adverse selection result on 273 LOWT observations
4. `reports/research/spread_forecasting/model_results.md` — Spread forecasting model (AUC 0.88)
5. `reports/research/forecast_assimilation_timing/model_update_analysis_report.md` — Forecast assimilation effect sizes ($0.003-$0.011)
6. `reports/research/ev_pipeline_backtest_hrrr13/analysis_report.md` — EV pipeline PnL (+$162.33 maker)
7. `data/market_making/` — Live order book fill tracking data (7 CSV files, ~1,800 observations)
8. `data/processed/merged_1min/` — 19 cities × ~1M rows of 1-minute bid/ask OHLC data
9. `scripts/research/market_making_simulator.py` — Existing market making simulator (752 lines)
10. `scripts/research/market_making_adverse_selection.py` — Existing adverse selection analysis script

## Source Register

| # | URL or repo path | Type | Why it matters | Extracted claim/fact | Reliability caveat | Implication for hypothesis |
|---|---|---|---|---|---|---|
| 1 | `strategies/market_making/experiment_log.md` | Repo artifact | Baseline LOWT adverse selection result | 66 fills, 15.4% spread widened, -53.85 bps mean spread change | Only 273 LOWT obs, no KXHIGH | Positive — spreads narrowed after potential fill, but sample too small |
| 2 | `reports/research/forecast_assimilation_timing/` | Repo artifact | Economic magnitude of informed trading signal | $0.003-$0.011 extra price movement at model update times | 1-min merged data, not order book | Small effect — makers have ~$0.005 margin from rebate alone |
| 3 | `reports/research/ev_pipeline_backtest_hrrr13/analysis_report.md` | Repo artifact | Ensemble advantage confirms market mispricing | 13/13 cities beat market MAE, +$162.33 maker PnL (t-24h hold-to-settlement) | Backtest assumes 100% fill rate | Ensemble-aware makers CAN avoid adverse selection by choosing brackets |
| 4 | Biais, B., Declerck, F., & Moinas, S. (2016). "Who Supplies Liquidity, How and When?" | Academic paper | Market microstructure — who supplies liquidity and who takes it | Informed traders are net takers, uninformed are net makers | European equity markets, not prediction markets | Directly relevant — the maker-taker dichotomy is fundamental |
| 5 | Glosten, L. & Milgrom, P. (1985). "Bid, Ask and Transaction Prices in a Specialist Market" | Academic paper | Classic adverse selection model | Bid-ask spread compensates for adverse selection risk | Stylized model, not empirical | The spread is AT LEAST as large as adverse selection risk — if spread > expected adverse move, maker edge exists |
| 6 | Kalshi fee schedule (https://kalshi.com/fees) | Market documentation | Maker rebate calculation | Maker rebate = 0.25 × 0.07 × p × (1-p) per contract | Official fee schedule | Maker rebate provides ~$0.0025/contract buffer against adverse moves |
| 7 | `scripts/research/market_making_simulator.py` | Repo artifact | Existing simulation methodology | Inside-spread simulation: bid+1tick entry, re-check fill after delay | 30min-2hr live collection only | Prior methodology is fundamentally limited by sample size |
| 8 | `data/market_making/kxhigh_fill_tracking_20260706_061106.csv` | Repo dataset | KXHIGH live fill tracking data | 7 KXHIGH fills from 43 observations (16.3% fill rate) | 15 min of data, 4 cities | KXHIGH fill sample too small for meaningful adverse selection |
| 9 | Menkveld, A. J. (2013). "High Frequency Trading and the New Market Makers" | Academic paper | Modern market making dynamics | HFMs earn 0.5-1.0 tick per round-trip after adverse selection | European equity HFT data (2010-2011) | KXHIGH has 100bps spread (~1 tick) — comparable to early HFT |
| 10 | `reports/research/spread_forecasting/model_results.md` | Repo artifact | Spread persistence finding | spread_lag1 is strongest predictor (coeff +4.18) | 1-min merged data only | High spread persistence means adverse fills are rare — spread doesn't move against you if it's persistent |
| 11 | Cont, R. (2001). "Empirical Properties of Asset Returns: Stylized Facts" | Academic paper | Empirical finance stylized facts | Volatility clustering, fat tails in return distributions | Equity markets | If KXHIGH has volatility clustering, adverse selection risk clusters too |
| 12 | NOAA/NCEP HRRR documentation | Weather model documentation | HRRR update timing | HRRR updates hourly at 00:45 after each hour | Official documentation | Model updates at fixed times — maker can avoid quoting 1-5 min after model update |
| 13 | `data/processed/merged_1min/KXHIGHLAX_merged.csv` | Repo dataset | Full historical market microstructure data | 1.08M rows of 1-min bid/ask OHLC + ensemble data | Only OHLC, not full order book | ENABLER — allows adverse selection simulation at 1000x the prior sample size |
| 14 | Kalshi public API documentation | Market documentation | Order book endpoint details | `/markets/{ticker}/orderbook` returns full depth, no auth | API may change | Full order book available live, but historical simulation must use OHLC |
| 15 | Hasbrouck, J. & Sofianos, G. (1993). "The Trades of Market Makers" | Academic paper | Empirical adverse selection measurement | Use VAR models to decompose price changes into information vs inventory effects | NYSE specialist data, 1990 | VAR decomposition is beyond this experiment — we use simpler spread-change metrics |

## Falsification Criteria

The hypothesis is falsified if ANY of these hold:

1. **Systematic adverse fills**: After simulated maker fill at bid+1tick, the subsequent midpoint moves DOWN by >$0.01 (1¢) more than 40% of the time across all KXHIGH brackets.
2. **Positive-EV maker edge disappears**: After accounting for adverse midpoint movement + round-trip fees, the net expected value per fill is ≤ $0.
3. **City concentration of risk**: More than 3 cities show adverse selection >40% (the strongest cities shouldn't all be toxic).
4. **Adverse selection clusters at key times**: 60%+ adverse fills during model update windows (UTC 06-09, 12-15, 18-21) — if informed traders act on model updates.
5. **Wide-spread brackets fail worst**: Brackets with >$0.05 spread show adverse fills >50% (the 100bps-barrier brackets should be safe).

## Data Plan

**Data**: 19 KXHIGH 1-minute merged CSV files in `data/processed/merged_1min/`. Each row has: candle timestamp, yes_bid_open/high/low/close, yes_ask_open/high/low/close, midpoint, event_date, bracket_ticker.

**Method**:
1. For each 1-minute candle where the spread is >$0.03 (3¢ — minimum for inside room), simulate a maker buy at bid_open+1tick and maker sell at ask_open-1tick.
2. Look forward X minutes (1, 5, 15, 60) to determine if the order would have filled (bid_close ≥ entry price or ask_close ≤ entry price).
3. For filled orders: measure the midpoint change from entry to 5-min-ahead and 60-min-ahead.
4. For unfilled orders: measure the midpoint change — if it moved against, the maker "won" by not filling.
5. Aggregate by city, spread tier, time-of-day, model-update proximity, and ensemble_spread_f.

**Observable-at-time constraint**: Only use bid/ask data available at the simulation timestamp. No future information.

## Leakage Risks

1. **Bid/ask close vs fill at open**: Using candle-close prices instead of the exact price at the simulation timestamp could create slight lookahead. Mitigation: use open prices for entry signal, close prices only for fill check.
2. **1-min data resolution**: Fills could happen at sub-minute timing that the OHLC aggregate doesn't capture. Mitigation: note this as a caveat; within-candle fills are not detectable at this resolution.
3. **Multiple brackets per event**: Events with 12 brackets mean ~200K rows/event. Non-independence of brackets within an event. Mitigation: report both per-row and per-event aggregated metrics.

## Validation Split

Temporal validation: first 60% of data per city as "calibration" (stabilizing metrics across weeks), remaining 40% as "test." Report both pooled and per-period results.

## Execution Constraints

1. **100bps spread barrier**: ~70-75% of KXHIGH brackets have exactly 100bps spread ($0.01 at mid=$0.50). At this width, there's no inside-room — maker entry must match best bid (zero spread capture from price improvement).
2. **Maker rebate only**: Without spread narrowing, the maker edge is only the rebate ($0.0025/contract). With required round-trip (maker entry → taker exit), net is $0.0025 - $0.0055 = -$0.003/contract.
3. **Only brackets with spread >$0.03 are viable**: This covers ~25-30% of KXHIGH brackets per the earlier research.
4. **Fill probability unknown at scale**: The small-sample fill rates (16-20% at 60-120s) may not generalize to the full dataset.
5. **Single-contract sizing only**: This analysis doesn't model multi-contract fills or order book depth constraints.
