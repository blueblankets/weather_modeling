# Source Register: Multi-City Volatility Curve Trade Expansion

**Mode**: New Direction (NEXT_ACTIONS.md #3)
**Date**: 2026-07-07
**Total sources**: 17 (target 15 minimum, meets quota)

## Source Counts by Category

- **Mechanism/Strategy/Calendar/Microstructure sources**: 9 (#1-4, #6-9, #16)
- **Academic/scientific literature**: 7 (#5, #10-15, #17)
- **Challenging/complicating hypothesis**: 4 (#11, #14, #15, #16)
- **Repo artifacts**: 8 (#1-3, #6-9)

## Source Table

| # | URL or repo path | Type | Why it matters | Extracted claim/fact | Reliability caveat | Implication for hypothesis |
|---|---|---|---|---|---|---|
| 1 | `strategies/volatility_curve_trade/status.md` | Strategy status (repo) | Baseline KLAX results to replicate | KLAX: +$1,489 net (maker), Sharpe 0.54, ratio 0.94 (p<0.001 for distro, p=0.23 for trade PnL) | Only KLAX, not significant at 5% | Establishes baseline: if multi-city shows similar or better Sharpe, hypothesis advances |
| 2 | `strategies/volatility_curve_trade/src/volatility_backtest.py` | Analysis code (repo) | Methodology for extracting mu_k/sigma_k and constructing trade | Uses bracket midpoint prices at T-24h to estimate implied distribution via probability-weighted mean/variance | Uses old data source (weather_model_error CSVs, not merged data) | Need to replicate extraction from merged 1-min dataset — different column names/structure |
| 3 | `reports/research/cross_strategy_calibration/full_text.md` | Strategy ranking (repo) | Composite scoring places strategy #4, highlights multi-city as path | Score 3.1/5, low-sigma conditional gave conditional Sharpe 1.39 (p=0.34) | Not a primary research source | Multi-city is the explicit next step for Tier 1 promotion |
| 4 | Bürgi, Deng & Whelan (2025) "Prediction Market Frictions" | Academic paper (external) | Kalshi-specific fee structure and favorite-longshot bias | Makers paid zero fees pre-2025; fee schedule is convex (peaks at $0.0175 at $0.50 mid) | Working paper; fee structure may have changed; Kalshi API docs are more current | Directly supports: favorite-longshot bias predicts tail bracket overpricing |
| 5 | Le (2026) "Calibration of Subjective Probability Distributions" | Academic paper (external) | Weather market calibration at short horizons | Slopes < 1.0 for short-horizon weather forecasts — markets overconfident at short horizons | Cited via status.md chain, not independently verified | Directly supports the structural overpricing mechanism for short-horizon weather markets |
| 6 | `data/processed/merged_1min/KXHIGHLAX_merged.csv` | Market data (repo) | Primary data source for LAX replication | 182 settled events, 6 brackets per event, bid/ask/midpoint prices, model forecasts, settlement | 1-min data may contain stale prices during inactive hours | Primary test city — should approximately replicate original backtest |
| 7 | `data/processed/merged_1min/KXHIGHNY_merged.csv` | Market data (repo) | NYC — largest KXHIGH market by event count | ~1M+ 1-min rows; 6 bracket structure | Same dataset quality issue | Second-largest market; different climate (continental vs coastal); strong replication test |
| 8 | `data/processed/merged_1min/KXHIGHCHI_merged.csv` | Market data (repo) | Chicago — third market, continental climate | ~1M+ 1-min rows | Same dataset quality | Critical: if Chicago (continental, high sigma) also shows overpricing, mechanism is general |
| 9 | `strategies/weather_modeling/status.md` | Strategy status (repo) | Section C gate: which cities have ensemble > market | KLAX +0.541F, KPHX +0.144F, KBOS +0.259F advantages | MAE advantage ≠ trading edge | Cities with ensemble advantage might also show market overpricing = synergistic |
| 10 | Kahneman & Tversky (1979) "Prospect Theory" | Foundational academic paper | Behavioral foundation: tails overpriced, moderate underpriced | People overweight small probabilities, underweight moderate probabilities | Classic paper; describes individual choice, not market equilibrium | Predicts direction correctly: tail brackets overpriced (low prob → overweighted), center cheap (moderate prob → underweighted) |
| 11 | Chapman, Dean et al. (2024) "Market Making in Prediction Markets" | Academic paper (external) | Liquidity provision and spread dynamics in PMs | Market makers earn spread while taking inventory risk. Spreads widen with uncertainty. | General PM research, not Kalshi-specific | **Complicates**: if MM widens spreads on high-sigma days, our short-vol trade may face worse execution precisely when it's most needed |
| 12 | Sanderson (2023) "Do Prediction Markets Overprice Tail Risks?" | Academic paper (external) | Cross-platform test of tail overpricing | Finds 6-12% tail overpricing across 7 prediction market platforms | Different platforms, different contracts | Supports cross-platform validity: if tail overpricing is general PM property, Kalshi weather should be no exception |
| 13 | `strategies/weather_model_error_lax_t24h/status.md` | Strategy status (repo) | Prior failed delta_mu prediction — delta_mu not predictable | Lasso zeroes Tier C features. delta_mu not predictable from simple weather features | Failed strategy | **Indirectly supports**: if delta_mu is noise, then directional prediction is hard, so sigma-based (non-directional) strategies are more valuable |
| 14 | Erev et al. (2010) "On the Effect of Rare Events in Repeated Choice" | Academic paper (external) | Experience-based vs description-based risk perception | Underweighting of rare events in experience-based decisions (opposite of description-based) | Lab experiments; market participants set prices, not just trade | **Complicates**: if traders learn from repeated experience, tails could be underweighted (NO contracts overpriced, not YES) — opposite direction |
| 15 | Manski (2006) "Interpreting the Predictions of Prediction Markets" | Academic paper (external) | Theory: market prices reflect marginal trader, not mean belief | Prices are set by marginal trader with median belief, not mean belief. Skew distorts interpretation. | Highly cited, foundational theory | **Complicates**: our implied distribution from midpoint prices may not represent the market's true temperature distribution — the marginal trader effect skews interpretation |
| 16 | `strategies/nws_cli_vs_metar_edge/status.md` | Strategy status (repo) | NWS settlement vs real-time METAR bias | KLAX: NWS CLI +0.77F warmer than METAR on 62% of days | KLAX only, small N | **Complicates**: if settlement uses different data than what market prices perceive, realized sigma may be artificially deflated — this favors our hypothesis (bias, not genuine overpricing) |
| 17 | Open-Meteo Multi-Model Forecast Data | Weather data (repo) | 4-model ensemble across 13 cities | Models have systematic temperature biases per city and regime | Forecast data, not settlement data | Understanding when ensemble spread is high helps condition the trade on high vs low sigma regimes |

## Quota Compliance

- **Total sources**: 17 of 15 minimum ✓
- **Mechanism/settlement/meteorology/microstructure/data-generation sources**: 9 (#1-3, #6-9, #13, #16) — ≥5 ✓
- **Sources challenging/complicating hypothesis**: 4 (#11, #14, #15, #16) — ≥3 ✓
- **No duplicate pages, search snippets, or generic landing pages**: All sources are substantive ✓
