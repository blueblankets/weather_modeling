# Next Actions

This file is the research queue for autonomous workers. It exists to prevent the loop from drifting into operational monitoring.

## Exploration Policy

Default mode is **New Direction**. A worker should prefer a new research direction unless `LOOP_STATE.md`, `NEXT_ACTIONS.md`, or a strategy log identifies a specific new evidence trigger for refining an existing strategy.

At least two of every three supervisor-created research arcs should be new-direction or cross-strategy exploration. Prior-strategy refinement is allowed, but it must start by naming the new evidence, mechanism, dataset, market regime, or failed assumption that justifies returning to the old strategy.

Valid research modes:

- New Direction: investigate a materially different market, weather mechanism, data source, city regime, or execution question.
- Prior Strategy Refinement: improve an active strategy using a new mechanism, feature, validation method, or failure analysis.
- Strategy Revival: reopen a rejected or weak strategy only when there is new evidence that could change the prior conclusion.

## Deep Research Gate

Before writing code, running a backtest, or refreshing live EV, the worker must produce a short research brief in the relevant strategy/report/resource path. The brief must include:

- Hypothesis in one sentence.
- Mechanism explaining why the edge could exist.
- Prior repo artifacts consulted, with at least three files or datasets named.
- A source register meeting the mode-specific quota: New Direction requires at least 15 substantive sources and should target 25-30 for broad topics; Prior Strategy Refinement requires at least 8 substantive sources; Strategy Revival requires at least 10 substantive sources including the old strategy notes and the new evidence trigger.
- For every source-register entry: URL or repo path, source type, why it matters, one extracted claim/fact, reliability caveat, and how it changes or constrains the hypothesis.
- At least five sources must explain mechanism, settlement, meteorology, market microstructure, or data-generation process. At least three sources must challenge, complicate, or falsify the hypothesis. Do not count duplicate pages, search snippets, generic landing pages, or sources that do not change the brief.
- If the quota cannot be met because sources are unavailable, explicitly justify the shortfall and deepen local repo/data review instead. Do not use source scarcity as a reason to do a shallow cycle.
- Falsification criteria that would make the worker reject or pause the idea.
- Data required, leakage risks, and validation split.
- Market microstructure or execution constraints.

A cycle is too shallow if it only checks current prices, reruns a live EV scan, updates a paper-trade status, or reports that an existing signal is unchanged. Those actions may support research, but they cannot be the research result.

## Source Register Enforcement

Every research arc must leave behind a `source_register.md` or an equivalent clearly labeled section in its research brief. Use `resources/research_brief_template.md` when starting a new topic.

Minimum source counts are by mode:

- New Direction: 15 substantive sources minimum; target 25-30 for broad or unfamiliar topics.
- Prior Strategy Refinement: 8 substantive sources minimum.
- Strategy Revival: 10 substantive sources minimum, including the old strategy notes and the new evidence trigger.

Counting rules:

- Count repo artifacts and datasets when they materially affect the hypothesis.
- Count external/domain sources only when the worker extracts a relevant claim/fact from them.
- Do not count search result snippets, duplicate mirrors, generic landing pages, raw price checks, or unchanged EV scans.
- At least five sources must be about mechanism, settlement, meteorology, microstructure, or data generation.
- At least three sources must challenge, complicate, or potentially falsify the hypothesis.

## Non-Negotiable Loop Rule

Workers must not create successor Kanban tasks. A worker should finish one coherent research arc inside its own task, then mark that task done. The supervisor may create a new research-arc task later if the board is empty.

Do not create ready/todo Kanban tasks that say "run after <time>". Natural language is not scheduling. Time-gated work belongs in Windows Task Scheduler, cron, or an explicitly scheduled Kanban task.

## Operational Items To Ignore As Research Targets

These are context only. Do not spend a research task on them unless they directly support a new hypothesis test.

- Jul 7 settlement capture and PnL reconciliation.
- Jul 9+ event availability checks.
- Re-running the same live EV scan to see whether KATL B96-97F changed.
- Paper-trade status checks.
- Peak-heating watches.

## Cross-Strategy Calibration & Ranking
**[COMPLETED 2026-07-07]** See `reports/research/cross_strategy_calibration/` for the full strategy inventory and decision framework.

**Question**: Can all candidate strategies be ranked by calibration, expected value, liquidity, drawdown risk, and operational complexity so the loop stops over-focusing on one familiar signal?

**Result**: Complete ranking of 20 strategies across 4 tiers. Only 3 genuinely independent signal families exist (directional, calibration, market making). Top ranked: #1 GFS vs market disagreement (4.2/5), #2 Cross-city R3 low-vol selling (3.9/5), #3 LOWT inside-spread market making (3.7/5). Five strategies definitively rejected ("do not revisit"). Fillability is the largest PnL distortion in the repo.

**Key artifacts created**:
- `reports/research/cross_strategy_calibration/research_brief.md` — Full brief with 28 sources, falsification, validation plan
- `reports/research/cross_strategy_calibration/source_register.md` — 28 categorized sources
- `reports/research/cross_strategy_calibration/full_text.md` — Complete ranking: 20 strategies, 4 tiers, fillability-adjusted PnL, correlation analysis, decision framework
- LOOP_STATE.md updated

## Ready Research Arcs

### 1. GFS vs Market Disagreement — Automated Deployment (Highest Priority)

**Question**: Deploy the live_signal_monitor.py as a cron job that checks GFS vs market mu_k daily for the 4 strong cities (KLAX, KBOS, KDCA, KATL) at the 2.0F threshold, and alerts when an actionable signal fires.

**Status**: Ranked #1 Tier 1 strategy (4.2/5 composite). Walk-forward validated, 87.1% WR, Sharpe 2.34. Code exists at `scripts/research/live_signal_monitor.py`. Needs cron scheduling and a delivery/notification mechanism.

**Expected output**: Cron job script that runs daily, checks GFS vs market for 4 cities, logs signals + bracket price to a timestamped file, and sends the result somewhere reviewable.

### 2. Station Settlement Mechanics — Phase 2 (Highest-Upside Refinement)

**Question**: Can per-city ensemble residuals be partitioned by wind direction using Open-Meteo hourly data, producing a `station_bias_corrections.json` that improves Section C gate performance for KDCA, KBOS, KLAX, and potentially pushes 2 more cities past the gate?

**Status**: Phase 1 complete (station catalog at `reports/research/station_settlement_mechanics/full_text.md`). Phase 2 is the natural next step — compute ensemble residual vs ACIS, partition by wind direction, produce quantifiable bias corrections.

**Expected output**: A script that computes per-city, per-regime bias corrections; a `station_bias_corrections.json`; and a test of whether applying the corrections improves Section C gate MAE.

### 3. Multi-City Volatility Curve Trade Expansion

**Question**: Does the volatility curve trade (Buy R1, Sell R3+) replicate across NYC, Chicago, and other cities in the existing 1-minute merged dataset?

**Status**: Currently KLAX-only, Sharpe 0.54 (maker), not yet significant at p<0.05. The strongest evidence gap is multi-city replication. The 1-minute merged data likely contains NYC and CHI brackets.

**Expected output**: Multi-city backtest. If successful (Sharpe > 0.5 in >1 additional city), promotes this strategy to Tier 1.

### 4. Precipitation Data Pipeline + Edge A Test

**Question**: Can a data pipeline be built from Open-Meteo Archive API to collect historical precipitation data + GFS precipitation probability forecasts for KXRAIN markets, enabling a GFS P(rain>0) vs market price discrepancy test?

**Status**: Survey completed. Markets confirmed viable (12 city series, 76 markets, LA 44K vol). Need to build data collection from scratch.

**Expected output**: Data collection script, cleaned dataset, and an Edge A discrepancy test (GFS P(rain>0) vs Kalshi YES price) for at least daily rain markets (KXRAINNYC daily).

### 5. Forecast Assimilation — Price-Following Data Analysis

**Question**: After 14+ days of continuous intraday price + forecast data collection, does the market price incorporate fresher NWP model data within the first hour, or are there exploitable delays?

**Status**: Phase 1 collector deployed, Phase 2 backtest completed (fresher data 42-71% more accurate). Collector needs 14+ days of run data before the price analysis can begin.

**Expected output**: After sufficient data, compute autocorrelation of price changes vs forecast update timing. Check for 15-60 min windows where fresher forecasts predict price direction.

### 6. Prior Strategy Revival Only With New Evidence

**Question**: Is there new evidence that materially changes the conclusion for a previously rejected or weak strategy?

**Gate**: Before touching code, state the exact new evidence or mechanism. If the only reason is "check again," do not revive it.

**Expected output**: An update to the strategy's `status.md` and `experiment_log.md`, either advancing it with evidence or recording why the new evidence was insufficient.

## Do Not Revisit List

These strategies are definitively rejected or structurally blocked. Future agents should not retry them without fundamentally new evidence or a market structure change:

1. **delta_mu prediction with Tier C features** (weather_model_error_lax_t24h) — Lasso zeroes all features. Dead.
2. **R4+ deep tail selling** (r4plus_deep_tail_characterization) — 12.1% fillability, structural blocker. Requires 5-10x market liquidity increase.
3. **Tree-based models for temperature prediction** (GBM/XGB/LightGBM in weather_modeling) — Ridge4 wins 11/13 cities. Tested and surpassed.
4. **KPHL/KORD/KDEN ensemble improvement** — All 3 confirmed structurally hard (global NWP can't resolve 1-10km physics). Deferred indefinitely.
5. **Empty/superseded folders** (consecutive_day_patterns, spread_capture, volume_liquidity_analysis, multi_city_validation, model_bias_correction) — never started or superseded by active strategies.
