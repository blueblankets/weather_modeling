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
- A source register meeting the mode-specific quota.
- Falsification criteria.
- Data plan, leakage risks, validation split, execution constraints.

A cycle is too shallow if it only checks current prices, reruns a live EV scan, updates a paper-trade status, or reports that an existing signal is unchanged.

## Non-Negotiable Loop Rule

Workers must not create successor Kanban tasks. A worker should finish one coherent research arc inside its own task, then mark that task done.

## Operational Items To Ignore As Research Targets

- Jul 7 settlement capture and PnL reconciliation.
- Jul 9+ event availability checks.
- Re-running the same live EV scan.
- Paper-trade status checks.
- Peak-heating watches.

## Recently Completed Research

### Cross-Strategy Calibration & Ranking
**[COMPLETED 2026-07-07]** See `reports/research/cross_strategy_calibration/`.

### Station Settlement Mechanics Phase 2
**[COMPLETED 2026-07-07]** 13-city wind-direction bias analysis complete. KDEN bias correction actionable (+18.3% OOS). See `reports/research/station_settlement_mechanics/`.

### Precipitation Edge A (GFS vs Market)
**[COMPLETED 2026-07-07]** Hypothesis FALSIFIED. GFS prob_max and market have identical 90% directional accuracy on KXRAINNYC daily rain. NO tradeable GFS-vs-market discrepancy signal.

**Discovery**: The market is strongly bimodal (prices at $0.01 or $0.99). At $0.99, actual rain rate is 79.3% — 21% overpricing. Phase 2 candidate: sell YES at $0.99.
See `strategies/precipitation_edge/` and `reports/research/precipitation_markets/edge_a_results/`.

## Ready Research Arcs

### 1. GFS vs Market Disagreement — Automated Deployment (Highest Priority)

**Question**: Deploy the live_signal_monitor.py as a cron job that checks GFS vs market mu_k daily for the 4 strong cities (KLAX, KBOS, KDCA, KATL) at the 2.0F threshold, and alerts when an actionable signal fires.

**Status**: Ranked #1 Tier 1 strategy (4.2/5 composite). Walk-forward validated, 87.1% WR, Sharpe 2.34. Code exists at `scripts/research/live_signal_monitor.py`. Needs cron scheduling and a delivery/notification mechanism.

**Expected output**: Cron job script that runs daily, checks GFS vs market for 4 cities, logs signals + bracket price to a timestamped file.

### 2. KDEN Wind-Direction Bias Correction Deployment

**Question**: Can applying the wind-direction-conditioned bias corrections from Phase 2 reduce the KDEN ensemble MAE (+18.3% OOS) and potentially push Denver past the Section C gate?

**Status**: Phase 2 analysis found KDEN has R²=0.124, +18.3% OOS MAE improvement, and 5/6 quadrants temporally stable. Correction reduces KDEN OOS MAE from 4.088°F to 3.340°F. However, even with correction, Section C gap remains large (-1.211F currently, would improve to ~-0.46F). May still not pass the gate.

**Expected output**: Update the EV pipeline to apply quadrant bias corrections for KDEN; re-run Section C gate.

### 3. Precipitation Markets — Phase 2 (Rain Overpricing Validation)

**Question**: Does the $0.99 rain overpricing pattern (21% overpricing on 29 events) replicate across:
- More KXRAINNYC events (expand beyond May-Jun 2026)
- Monthly rain markets (KXRAINNYCM, KXRAINLAXM, etc.)
- Other daily rain markets (if available)

**Status**: Edge A (GFS vs market) falsified. Phase 2 hypothesis discovered: market systematically overprices rain at $0.99. Strong risk/reward asymmetry (risk 1¢ to make 99¢). Needs larger N and multi-city validation.

**Expected output**: Extended backtest with 100+ KXRAINNYC events. Multi-city check on 2-3 additional rain markets. Seasonality analysis.

### 4. Multi-City Volatility Curve Trade Expansion

**Question**: Does the volatility curve trade (Buy R1, Sell R3+) replicate across NYC, Chicago, and other cities in the existing 1-minute merged dataset?

**Status**: Currently KLAX-only, Sharpe 0.54 (maker), not yet significant at p<0.05.

**Expected output**: Multi-city backtest. If successful (Sharpe > 0.5 in >1 additional city), promotes to Tier 1.

### 5. Forecast Assimilation — Price-Following Data Analysis

**Question**: After 14+ days of continuous intraday price + forecast data collection, does the market price incorporate fresher NWP model data within the first hour?

**Status**: Phase 2 backtest completed (fresher data 42-71% more accurate). Collector needs 14+ days of run data.

**Expected output**: After sufficient data, compute autocorrelation of price changes vs forecast update timing.

### 6. Prior Strategy Revival Only With New Evidence

**Gate**: Before touching code, state the exact new evidence or mechanism. If the only reason is "check again," do not revive it.

## Do Not Revisit List

1. **delta_mu prediction with Tier C features** (weather_model_error_lax_t24h) — Lasso zeroes all features. Dead.
2. **R4+ deep tail selling** (r4plus_deep_tail_characterization) — 12.1% fillability, structural blocker.
3. **Tree-based models for temperature prediction** (GBM/XGB/LightGBM in weather_modeling) — Ridge4 wins 11/13 cities.
4. **KPHL/KORD/KDEN ensemble improvement** — All 3 confirmed structurally hard. KDEN partially redeemable with wind-direction correction.
5. **Empty/superseded folders** — never started or superseded by active strategies.
6. **Precipitation Edge A (GFS vs market)** — FALSIFIED, no tradeable GFS-vs-market discrepancy signal on KXRAINNYC.
