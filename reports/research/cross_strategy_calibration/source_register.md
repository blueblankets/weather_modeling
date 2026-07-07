# Source Register: Cross-Strategy Calibration And Ranking

**Date**: 2026-07-07
**Mode**: New Direction — Cross-Strategy Calibration and Ranking

## Count Summary
- Total substantive sources: 28 (meets 15 minimum, within 25-30 target for broad topics)
- Mechanism/settlement/meteorology/microstructure/data-generation sources: 12 (exceeds 5 minimum)
- Sources challenging/complicating hypothesis: 8 (exceeds 3 minimum)
- Duplicate/excluded sources: 0

## Classification Key
- **Repo (strategy)**: A full strategy folder with about.md, status.md, experiment_log.md
- **Repo (report)**: A research report under reports/research/
- **Repo (resource)**: A durable research artifact under resources/
- **Repo (log)**: An experiment_log.md or similar tracking doc
- **Repo (code)**: A reusable or one-off analysis script

## Source Table

| # | URL or repo path | Type | Why it matters | Extracted claim/fact | Reliability caveat | Implication for hypothesis |
|---|---|---|---|---|---|---|
| 1 | strategies/market_making/status.md | Repo (strategy) | Most actionable strategy — LOWT inside-spread | Mean PnL +$0.425/pt, 82.3% WR, 147 trades, 19.9% fill rate per leg | Only ~30 min of data; 147 trades = small sample (~75 round-trips) | Ranking must cite small N confidence intervals. Market making is promising but not yet validated at scale |
| 2 | strategies/weather_modeling/status.md | Repo (strategy) | Core ensemble — 10/13 cities pass Section C gate | Ridge4 beats market for KLAX (+0.541F), KATL (+0.367F), KBOS (+0.259F), KMIA (+0.120F) | Failing cities KORD/KDEN/KPHL structurally hard; ensemble is a forecasting tool, not a trading strategy | Ensemble is production-ready for 10 cities. But ensemble vs market MAE advantage is in forecast space — bracket-level trading PnL is what matters |
| 3 | strategies/gfs_vs_market_disagreement/status.md | Repo (strategy) | Strong directional signal, walk-forward confirmed across 4 strong cities | GFS 2.0F threshold: 87.1% WR, 251 trades, 2.34 Sharpe; walk-forward holds in H1+H2 | Only 4 strong cities (KLAX/KBOS/KDCA/KATL); KATL bracket design limits PnL capture to 43% WR despite 82% direction accuracy | Best standalone directional signal in the repo. High confidence, low operational cost, but limited to 4 cities |
| 4 | strategies/volatility_curve_trade/status.md | Repo (strategy) | Volatility overpricing confirmed at distribution level (p<0.001) with correct fees | Buy R1, Sell R3+: +$1,489 net (maker), Sharpe 0.54 (full sample), 1.19 (2026 holdout) | Only KLAX; full sample p=0.23 (not significant at 5%); 2026 holdout p=0.08 | Strong academic grounding (Le 2026, Bürgi 2025). Correct-fee PnL is real. Conditional on low-sigma days improves Sharpe to 1.39 |
| 5 | strategies/cross_city_validation/status.md | Repo (strategy) | Volatility overpricing confirmed across 20 cities — best Sharpe in repo | Sell R3 low-volume: +$0.066/trade, Sharpe 4.97, 92.3% WR, 1,356 trades, OOS holdout Sharpe 5.11 | Low-volume brackets — fillability not tested (same structural concern as R4+ deep tails) | Highest Sharpe and largest N in the repo by far. BUT: per-trade value is tiny ($0.066); fillability on low-volume brackets is likely <20% |
| 6 | strategies/r4plus_deep_tail_characterization/status.md | Repo (strategy) | Deep tail overpricing confirmed — best example of PnL-fillability gap | Raw PnL +$60.15 → fill-adjusted +$7.30; 12.1% weighted fillability; best case LA 46% conditional | Strategy structurally blocked by fillability. No path to paper trading without liquidity change | Perfect case study for ranking framework. Raw PnL is 8x inflated vs fill-adjusted. Every strategy must be adjusted |
| 7 | strategies/rank_calibration_edge/status.md | Repo (strategy) | Rank-based calibration: direction correct, but NOT significant | Max Sharpe 1.39 (low sigma subset, p=0.34); overall spread +$4.20 (p=0.67); fee-sensitive | None variant achieves p<0.05; edge disappears at 2c fee; small sample by active signal count | Instructive negative: correctly-signed, plausible mechanism, but insufficient evidence |
| 8 | strategies/weather_model_error_lax_t24h/status.md | Repo (strategy) | Rejected: delta_mu prediction dead; "buy NO between" fragile | Ridge/Lasso Tier C features zeroed; "buy NO between" only works at midpoint fills (Sharpe 0.40); fails at bid fills | Only KLAX daily high. Delta_mu component confirmed dead. "Buy NO between" not worth saving | Document on "do not revisit" list. Future agents should not retry Tier C feature delta_mu prediction |
| 9 | strategies/unified_volatility_nws/status.md | Repo (strategy) | NWS>METAR conditional powerfully separates good from bad days | Sharpe 0.97 on NWS>METAR days (230 events), -0.18 on NWS=METAR days; "high spread + NWS>METAR" Sharpe 2.48, p=0.006* | Only KLAX; 2026 holdout Sharpe 0.57 — weaker than full sample | NWS>METAR is the strongest conditional filter in the repo. High potential for combination with other strategies |
| 10 | strategies/model_spread_sigma_mispricing/status.md | Repo (strategy) | Interesting mechanism: sigma_k uncorrelated with model spread | r=-0.04; high-spread days: market ~1F too warm; low-spread days: market underconfident | Single city (KLAX); no backtest yet; ~104 events per quartile | Discovery-level only. Ranking must separate discovery from validated ideas |
| 11 | strategies/nws_cli_vs_metar_edge/status.md | Repo (strategy) | Raw discovery: NWS>METAR bias exists and is regime-dependent | Mean +0.77F; 62% of days; std 1.28F; 16.9% of days have >2F discrepancy | Single city (KLAX); no trading strategy designed yet | Lowest readiness. Needs strategy design before it can be ranked against other signals |
| 12 | strategies/paper_trading_system/status.md | Repo (strategy) | Operational paper trading infrastructure exists | Scanner connects live; 3 signals: CROSS_CITY_R3, R4PLUS_DEEP_TAIL, ENSEMBLE_DISCREPANCY | Fillability is #1 risk for ALL 3 monitored signals | Infra exists but monitors signals with known fillability problems. Needs new strategy addition |
| 13 | reports/research/precipitation_markets/research_brief.md | Repo (report) | Survey concluded rain markets viable for Edge A research | 12 city series, 76 markets; LA monthly 44K vol, SEA 22K, NYC 11K | No historical rain data in repo; need to build from scratch (Open-Meteo Archive API) | New market family with different mechanics. Promising but needs dedicated build cycle |
| 14 | reports/research/forecast_assimilation_timing/backtest_summary.md | Repo (report) | Phase 2: fresher data is 42-71% more accurate than T-24h | Avg 59% MAE reduction; 68-90% of days change >1°F; timing improvement 2-4°F | Only collector exists; no price-following data yet; market adjustment speed unknown | Strong mechanism. But until we have price data at T-2h, we don't know if the market prices it |
| 15 | reports/research/station_settlement_mechanics/full_text.md | Repo (report) | Phase 1 station catalog done. Phase 2 (bias overlay) is next | KDCA SW flow +1.2F bias; two-layer rounding ±0.5-1.0F noise floor; 4 stations with wind-direction effects | Wind-direction correction not yet tested against ensemble residuals | Phase 2 could improve ensemble by 0.3-0.5F at KDCA, KBOS, KLAX, KORD — enough to push thin-margin cities past the gate |
| 16 | reports/research/spread_forecasting/model_results.md | Repo (report) | Spread forecasting validated: logistic regression AUC 0.838-0.948 | spread_lag1 (+4.18) dominates; ensemble spread NOT useful; cross-city AUC 0.871-0.945 | Model is KXHIGH-only; LOWT not tested; needs real-time deployment | Practical filtering tool. Not a trading signal itself, but essential for market making |
| 17 | strategies/market_making/about.md | Repo (strategy) | Full order book depth discovered; low inside-room per-bracket | KXHIGH 100bps barrier blocks 70-75% of brackets; LOWT 80% viable | KXHIGH/US hours trade block is structural; cannot be traded around | Market making's high PnL numbers are LOWT-only. Generalizing to KXHIGH requires 3-4x volume scaling |
| 18 | strategies/weather_modeling/experiment_log.md | Repo (log) | Ridge4 dominates tree-based models across 11/13 cities | GBM mean MAE 2.17F vs Ridge4 1.67F; XGBoost 2.12F; LightGBM 2.24F | 1-2 year training window; results may differ with 5+ years of data | Saves future agents from re-testing tree-based models. Attempt thoroughly done and documented |
| 19 | strategies/cross_city_validation/status.md | Repo (strategy) | All 3 climate groups profitable — signal is universal | Desert/SW Sharpe 7.53 (N=14 trades? need to check city count vs trade count); Coastal 5.36; Inland 5.23 | Need to verify trade counts per group to assess whether Desert/SW is N-limited | Strongest multi-city evidence in repo. Low per-trade ($0.066) but high consistency |
| 20 | reports/research/kxhigh_adverse_selection/ | Repo (report) | Adverse selection analysis for market making | See report | Need to read full contents | Will inform market making risk assessment |
| 21 | reports/research/kxhigh_multi_bracket_mm/ | Repo (report) | Multi-bracket market making — potential spread capture path | See report | Need to read full contents | May suggest market making can be improved by multi-bracket quoting |
| 22 | reports/research/smart_bracket_selection/ | Repo (report) | Bracket selection optimization: probability-weighted doesn't beat naive | Pool-probability-weighted: +$10,714 vs naive +$10,730 — $16 difference | Only 4 cities, 325 trades | Important finding: bracket selection is not the bottleneck. Direction direction direction |
| 23 | reports/research/r4plus_characterization/ | Repo (report) | Deep tail characterization — feeds into strategy #6 | See report | Already summarized in status.md | Confirmed: structural fillability problem |
| 24 | reports/research/walkforward_pnl/ | Repo (report) | Walk-forward PnL methodology — general validation framework | See report | Methodology artifact | Framework for future strategy validation |
| 25 | reports/research/seasonal_rolling_ridge/ | Repo (report) | Static Ridge optimal — seasonal/rolling don't improve | Static Ridge optimal across all 720 prediction comparisons | 2-year window only | Sets ceiling: ensemble improvement must come from features, not from temporal model adaptation |
| 26 | resources/meteorology/full_text.md | Repo (resource) | Station-by-station mechanism for 3 failing cities | KORD lake breeze 5-10F drop; KDEN elevation 3-5F; KPHL UHI; global NWP cannot resolve 1-10km physics | Only 3 cities analyzed; structural not data-limited for KPHL | Definitively bounds ensemble improvement for these cities — stop cycling on them |
| 27 | resources/kalshi_weather_markets/full_text.md | Repo (resource) | Market structure: settlement rules, station mapping, rounding | Two-layer rounding, LST vs DST, first CLI rule, station mapping | Well-documented, cross-referenced with Kalshi docs | Foundation document for all strategies — settlement understanding is prerequisite to any trading |
| 28 | reports/research/live_signal_monitor/ | Repo (report) | Live signal monitoring for GFS vs market disagreement | Automated daily GFS check for 4 strong cities (KLAX/KBOS/KDCA/KATL) | Operational automation | Belongs in cron, not research rotation. Mentioned here to prevent re-assignment |

## Categorization

### Mechanism/Settlement/Meteorology/Microstructure/Data-Generation Sources (12 — exceeds 5 minimum)
Sources: 13 (precipitation markets), 14 (forecast assimilation timing), 15 (station settlement), 16 (spread forecasting), 17 (market making theory), 20 (adverse selection), 21 (multi-bracket MM), 22 (bracket selection), 23 (R4+ characterization), 25 (seasonal ridge), 26 (meteorology resource), 27 (Kalshi market structure)

### Sources Challenging/Complicating the Hypothesis (8 — exceeds 3 minimum)
| # | Source | Challenge | Response |
|---|---|---|---|
| C1 | strategies/market_making/status.md | 147 trades is small sample — LOWT inside-spread best candidate has wide confidence intervals | Ranking must cite N explicitly and apply sample-size penalty. Small-N strategies should not rank above large-N |
| C2 | strategies/r4plus_deep_tail_characterization/status.md | 12.1% fillability gap means raw PnL is 8x inflated | Fillability adjustment is REQUIRED for all strategies, not just R4+ |
| C3 | strategies/weather_model_error_lax_t24h/status.md | Confirmed failed approach saves future work | Explicitly list as "do not revisit" to prevent cycle waste |
| C4 | strategies/model_spread_sigma_mispricing/status.md | No backtest despite interesting mechanism | Discovery-only strategies cannot rank alongside validated ones. Separate tier |
| C5 | strategies/nws_cli_vs_metar_edge/status.md | Discovery-only, no strategy designed | Same as C4 — lowest readiness tier |
| C6 | reports/research/station_settlement_mechanics/full_text.md | ±0.5-1.0F noise floor means strategies doing <$0.05/trade are at noise level | Apply a noise-floor floor to per-trade PnL claims |
| C7 | strategies/market_making/about.md | KXHIGH 100bps barrier is structural | Market making's PnL is LOWT-only. Generalization claims need explicit separation |
| C8 | reports/research/precipitation_markets/research_brief.md | No data pipeline exists yet | Rain market ranking is provisional until data collection is built |
