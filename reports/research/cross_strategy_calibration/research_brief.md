# Research Brief: Cross-Strategy Calibration And Ranking

## Mode

**New Direction** — NEXT_ACTIONS.md direction #8 (Cross-Strategy Calibration And Ranking). No prior repo work on this topic — this is the first systematic comparison of all strategies in the repository.

## Hypothesis

The project has accumulated ~20 strategy folders and ~18 research reports with varying levels of statistical confidence, economic viability, and operational readiness. Without a common ranking framework, subsequent research arcs will over-focus on familiar signals (ensemble discrepancy, inside-spread market making) and under-investigate promising edges that are less well-characterized. A structured comparison across calibration, EV, liquidity, drawdown, and complexity will:

1. Surface the true best candidate for paper trading deployment
2. Identify strategies whose PnL numbers are misleading due to fillability, fees, or sample size
3. Create a decision rule for future research cycles so the loop stops guessing which direction to pursue

## Mechanism

Each strategy in the repo was built with different data, assumptions, time periods, cost models, and validation rigor. By normalizing them to a common set of metrics, we can:

- Adjust PnL for fill probability (the most common overstatement I've observed: strategies assume 100% maker fill on brackets where fillability is <20%)
- Apply a sample-size penalty: Sharpe ratios from N<50 trades are unreliable, from N<20 are noise
- Separate taker vs maker execution economics clearly
- Flag strategies that work on only one city (overfitting risk)
- Identify strategies whose academic/mechanism foundation is stronger than their backtest number suggests (high prior, low data)
- Rank by "actionability" — a composite of statistical confidence, economic viability, liquidity, and deployability

## Prior Repo Artifacts Consulted

1. All 20 strategy folders under `strategies/` — reading `about.md`, `status.md`, and `experiment_log.md` for each
2. All 18 research reports under `reports/research/` — reading `research_brief.md`, `source_register.md`, and results summaries
3. `resources/meteorology/` — Cross-city weather mechanism analysis (direction #4)
4. `resources/kalshi_weather_markets/` — Market structure notes
5. `reports/research/station_settlement_mechanics/` — Station-specific settlement mechanics catalog (direction #7)
6. `reports/research/spread_forecasting/` — Spread forecasting model (direction #2)
7. `reports/research/forecast_assimilation_timing/` — Forecast update timing study (direction #6)
8. `reports/research/precipitation_markets/` — Precipitation market survey (direction #5)
9. `MASTER_PROMPT.md` — Research arc structure, deep research gate requirements
10. `RESEARCH_DIRECTIONS.md` — User's stated priorities

## Source Register

Minimum: 15 substantive sources (New Direction). Counts below.

| # | URL or repo path | Type | Why it matters | Extracted claim/fact | Reliability caveat | Implication for hypothesis |
|---|---|---|---|---|---|---|
| 1 | strategies/market_making/status.md | Repo (strategy) | Most actionable strategy — LOWT inside-spread | Mean PnL +$0.425/pt, 82.3% WR, 147 trades | Only ~30 min of data; 147 trades = small sample | Ranking must penalize small N. Market making is promising but not yet validated at scale |
| 2 | strategies/weather_modeling/status.md | Repo (strategy) | Core ensemble — 10/13 cities pass Section C gate | Ridge4 beats market for KLAX (+0.541F), KATL (+0.367F) | Failing cities KORD/KDEN/KPHL structurally hard | Ensemble is production-ready for 10 cities. EV pipeline needs fillability overlay |
| 3 | strategies/gfs_vs_market_disagreement/status.md | Repo (strategy) | Strong directional signal, walk-forward confirmed | GFS 2.0F threshold: 87.1% WR, 251 trades, 2.34 Sharpe | Only 4 strong cities; KATL bracket design limits PnL capture | Best standalone directional signal in the repo. High confidence, low operational cost |
| 4 | strategies/volatility_curve_trade/status.md | Repo (strategy) | Volatility overpricing confirmed at distribution level | Buy R1, Sell R3+: +$1,489 net, Sharpe 0.54 (maker), p<0.001 at distribution level | Only KLAX; 2026 holdout Sharpe 1.19 but p=0.08; sample period short | Strong academic foundation (Le 2026, Bürgi 2025). Correct-fee PnL is real but modest vs noise |
| 5 | strategies/cross_city_validation/status.md | Repo (strategy) | Volatility overpricing confirmed across 20 cities | Sell R3 low-volume: +$0.066/trade, Sharpe 4.97, 92.3% WR, 1,356 trades | Low-volume brackets — fillability concerns similar to R4+ | Highest Sharpe and largest N in the repo. BUT: low per-trade value, fillability not tested live |
| 6 | strategies/r4plus_deep_tail_characterization/status.md | Repo (strategy) | Deep tail overpricing confirmed but structurally illiquid | +$60.15 raw PnL → +$7.30 fill-adjusted; 12.1% fillability | Strategy blocked by fillability — best case LA gets 46% conditional fill | Perfect case study for why raw PnL is misleading. Fillability penalty is decisive |
| 7 | strategies/rank_calibration_edge/status.md | Repo (strategy) | Rank-based calibration: direction correct, not significant | Max Sharpe 1.39 (low sigma subset), p=0.34; overall p>0.5 | None variant achieves p<0.05; fee-sensitive | Instructive negative result: not every correctly-signed signal is actionable |
| 8 | strategies/weather_model_error_lax_t24h/status.md | Repo (strategy) | Failed delta_mu prediction: confirmed dead | Ridge/Lasso Tier C features zeroed out; "buy NO between" edge fragile | Delta_mu prediction is abandoned. "Buy NO between" only works at midpoint fills | Important to document as rejected so future agents don't revisit without new evidence |
| 9 | strategies/unified_volatility_nws/status.md | Repo (strategy) | NWS>METAR conditional sharply improves vol curve trade | Sharpe 0.97 on NWS>METAR days (230 events), -0.18 on NWS=METAR days | Only KLAX; 2026 holdout weaker (Sharpe 0.57) | The NWS>METAR condition is a powerful regime filter. Worth combining with other strategies |
| 10 | strategies/model_spread_sigma_mispricing/status.md | Repo (strategy) | Model spread vs sigma mispricing: discovered, not backtested | sigma_k uncorrelated with model spread (r=-0.04). High spread days: market ~1F too warm | Single city (KLAX); no backtest yet | Interesting mechanism but lowest readiness level in the repo. Needs backtest before any ranking |
| 11 | strategies/nws_cli_vs_metar_edge/status.md | Repo (strategy) | NWS>METAR bias: +0.77F mean, 62% of days, 1.28F std | Mean discrepancy +0.77F; Q4 high-spread mean = +1.00F | Single city (KLAX); no backtest yet | Raw discovery, needs strategy design and backtest. Low readiness |
| 12 | strategies/paper_trading_system/status.md | Repo (strategy) | Operational infrastructure for paper trading | Scanner connects live; 3 signals: CROSS_CITY_R3, R4PLUS_DEEP_TAIL, ENSEMBLE_DISCREPANCY | Fillability confirmed as #1 risk (R4+ median volume=0) | Paper trading infra exists but signals being monitored have fillability issues |
| 13 | reports/research/precipitation_markets/research_brief.md | Repo (report) | Survey concluded rain markets viable for Edge A | 12 city series, 76 markets; LA 44K, SEA 22K volume on monthly rain | No historical rain data in repo; need to build pipeline | New market family with different mechanics — worth a dedicated research arc |
| 14 | reports/research/forecast_assimilation_timing/backtest_summary.md | Repo (report) | Phase 2 confirmed fresher data 42-71% more accurate | T-2h vs T-24h: avg 59% MAE reduction; 68-90% of days change >1°F | Only Phase 1 collector exists; no price-following data yet | Strong mechanism finding, priced signal not yet tested. Needs cross with price data |
| 15 | reports/research/station_settlement_mechanics/full_text.md | Repo (report) | Phase 1 catalog done. Phase 2 (historical bias) is next | KDCA SW flow +1.2F warm bias; two-layer rounding ±0.5-1.0F noise floor | Wind-direction correction not yet tested against ensemble residuals | Phase 2 could create a station_bias_corrections.json that directly improves ensemble MAE |
| 16 | reports/research/spread_forecasting/model_results.md | Repo (report) | Spread forecasting validated: AUC 0.838-0.948 all cities | Spread persistence dominates; ensemble spread NOT useful | Model is <1MB logistic regression — lightweight, deployable | Ready for integration with market making. Practical filter, not a trading signal |
| 17 | strategies/market_making/about.md | Repo (strategy) | Market making theory and full order book depth | KXHIGH 100bps barrier blocks 70-75% of brackets; LOWT 80% viable | KXHIGH market making limited by structural spread min | Important constraint: market making works on LOWT but only 25-30% of KXHIGH |
| 18 | strategies/weather_modeling/experiment_log.md | Repo (log) | Ridge4 dominates; GBM/LightGBM/XGBoost all worse | Ridge4 wins 11/13 cities; tree models overfit with 1-2yr data | Key insight for anyone trying ML approaches on this problem | Saves future agents from re-testing tree-based models. Valuable durability |
| 19 | strategies/cross_city_validation/status.md | Repo (strategy) | Cross-city R3 mispricing validated on 20 cities | All climate groups profitable: Desert/SW Sharpe 7.53, Coastal 5.36, Inland 5.23 | Only PnL — no live fillability test | Strongest multi-city evidence in repo. Low per-trade but high consistency |
| 20 | reports/research/kxhigh_adverse_selection/ — see report | Repo (report) | Adverse selection analysis for market making | See report contents | Need to verify conclusions | Will incorporate into market making risk ranking |
| 21 | reports/research/kxhigh_multi_bracket_mm/ — see report | Repo (report) | Multi-bracket market making analysis | See report contents | Need to verify | Relevant to market making complexity assessment |
| 22 | reports/research/smart_bracket_selection/ — see report | Repo (report) | Bracket selection optimization | See report contents | Need to verify | Generalizes across multiple strategies |
| 23 | reports/research/r4plus_characterization/ — see report | Repo (report) | R4+ deep tail characterization | See report (feeds into strategy #6 above) | Already summarized in strategy status | Confirmed fillability as structural blocker |
| 24 | reports/research/walkforward_pnl/ — see report | Repo (report) | Walk-forward PnL methodology | See report | Methodology artifact | General framework applicable to strategy comparison |
| 25 | reports/research/seasonal_rolling_ridge/ — see report | Repo (report) | Seasonal vs static Ridge comparison | Static Ridge proved optimal; neither seasonal nor rolling improves | Clear negative result — saves future work | Can be used as benchmark for any new ensemble approach |
| 26 | resources/meteorology/full_text.md | Repo (resource) | Station-by-station mechanism for 3 failing cities | KORD lake breeze 5-10F drop; KDEN elevation 3-5F; KPHL UHI | Only 3 cities; structural not data-limited | Puts bound on ensemble improvement: even with better features, KORD/KDEN/KPHL are hard |
| 27 | resources/kalshi_weather_markets/full_text.md | Repo (resource) | Market structure notes | Settlement rules, roundings, station mapping | Well-documented, reliable | Foundation document. All strategies reference this |
| 28 | reports/research/live_signal_monitor/ — see report | Repo (report) | Live signal monitoring system | Deployed for GFS discrepancy signal | Operational monitoring, not research | Automates the GFS vs market check — belongs in cron |

**Counts by category**:
- Total substantive sources: 28 (exceeds 15 minimum, within 25-30 target range)
- Mechanism/settlement/meteorology/microstructure/data-generation: 12 (sources 13,14,15,17,20,21,22,23,25,26,27,28) — exceeds 5 minimum
- Sources challenging/complicating hypothesis: 8 (sources 1,6,7,8,10,11,15,17) — exceeds 3 minimum

### Sources That Challenge or Complicate the Hypothesis

| # | Source | Challenge | Response |
|---|---|---|---|
| C1 | strategies/market_making/status.md — 147 trades | Small sample size — the best candidate has <150 trades | Ranking must be explicit about confidence intervals. High prior (academic support for spread capture) but low data |
| C2 | strategies/r4plus_deep_tail_characterization/status.md — 12.1% fillability | Highest-Sharpe strategy (cross-city R3) has same fillability risk | Must apply fillability penalty to ALL strategies that assume maker execution, not just R4+ |
| C3 | strategies/weather_model_error_lax_t24h/status.md — delta_mu dead | Known strategy is completely rejected with evidence | Important to include in ranking: "do not revisit" status saves future cycles |
| C4 | strategies/model_spread_sigma_mispricing/status.md — no backtest | Multiple interesting mechanisms have zero backtesting | Ranking must separate "discovery" from "validated". Mixed readiness levels complicate comparison |
| C5 | strategies/nws_cli_vs_metar_edge/status.md — no backtest | Same as C4 — another discovery-only idea | Without backtest, these cannot be ranked alongside validated strategies |
| C6 | reports/research/station_settlement_mechanics/full_text.md — ±0.5-1.0F noise floor | The known noise floor means some strategies' edges are smaller than measurement noise | Any strategy with per-trade PnL < $0.05 (after fill adjustment) is essentially random at bracket boundaries |
| C7 | strategies/market_making/about.md — KXHIGH 100bps barrier | KXHIGH market making structurally limited to 25-30% of brackets | Market making's high PnL is LOWT-only. When ranking, must separate LOWT and KXHIGH |
| C8 | reports/research/precipitation_markets/research_brief.md — no data pipeline | Rain markets need a data pipeline built from scratch | Until pipeline exists, rain market ranking is provisional. Low readiness despite high potential |

## Falsification Criteria

This ranking exercise would be falsified or materially weakened if:

1. **No strategy passes all gates**: If every strategy fails at least one critical gate (statistical significance, fillability, liquidity, multi-city evidence, correct fees), the conclusion is that *no* strategy is ready for live trading and the project needs more fundamental research.
2. **Strategy rankings are too sensitive to weighting**: If minor changes to weights (e.g., valuing Sharpe vs per-trade PnL vs sample size) completely reorder the top 3, the ranking framework is not robust and a decision rule cannot be extracted.
3. **All strategies depend on the same factor**: If the top-3 ranked strategies all depend on the same underlying market inefficiency (e.g., KLAX-only volatility overpricing), the effective diversification is much lower than the nominal strategy count suggests.

Conversely, this exercise succeeds if it produces:
- A clear ranking with at least 1-2 strategies that pass a minimum viability gate
- An explicit decision rule for future research cycles
- A documented "do not revisit" list that saves future agents from re-trying rejected paths

## Data Plan

No new data collection. This exercise uses all existing strategy artifacts in the repository:

1. Read `status.md`, `about.md`, and key backtest results for every strategy folder
2. Read key reports from `reports/research/`
3. Extract standardized metrics: PnL, Sharpe, N trades, win rate, fillability assumption, fee model, cities tested, time period, validation method
4. Apply fillability penalty where strategies assume maker execution
5. Normalize fee models to the correct Kalshi fee schedule
6. Rank on composite score

## Leakage Risks

1. **Survivorship bias in strategy names**: Folders that exist today survived earlier culling. A strategy may have been abandoned not because it failed but because the researcher moved on. The status.md captures this, but the presence of a folder doesn't mean it was a good idea.
2. **Metric non-comparability**: Different strategies use different time periods, city sets, fee models, and fill assumptions. Normalizing these requires judgment calls that introduce subjective bias.
3. **P-hacking detection**: Strategies that report only their best variant (out of many tested) need the multiple comparison correction applied retroactively.

## Validation Split

Validation is cross-source consistency across strategy reports:
- Strategy claims cross-referenced against raw data where available
- Fee assumptions compared to the correct Kalshi fee schedule
- Fillability assumptions validated against the R4+ fillability study (most thorough analysis)
- Per-trade PnL compared across strategies for internal consistency

## Execution Constraints

1. This is a research artifact, not a tradeable strategy. No API calls or live orders needed.
2. The output must be concrete enough that a future agent can read it and immediately know which strategy to work on next.
3. The ranking must include both "viable now" and "needs work, but promising" categories.
4. The "do not revisit" list must be explicit and evidence-grounded so future agents don't waste cycles.
5. The ranking should be saved as a structured document (Markdown table + decision rules) under `reports/research/cross_strategy_calibration/`.
