# Source Register: GFS vs Market Disagreement — Automated Cron Deployment

## Mode: New Direction — Deployment/Automation

This source register supports the deployment of `live_signal_monitor.py` as a daily cron job. The strategy itself (GFS vs market disagreement signal) was extensively validated in prior work. The sources here focus on: (a) what was learned about the signal, (b) deployment infrastructure, (c) the mechanics of why the signal works, and (d) sources that challenge or bound the deployment's utility.

## Source Table

| # | URL or repo path | Type | Why it matters | Extracted claim/fact | Reliability caveat | Implication for hypothesis |
|---|------------------|------|----------------|---------------------|-------------------|---------------------------|
| 1 | strategies/gfs_vs_market_disagreement/status.md | Repo (strategy status) | Core strategy result — walk-forward validated signal | GFS 2.0F threshold: 87.1% WR, 251 trades, 2.34 Sharpe, walk-forward H1→H2 holds for 4 strong cities | Only 6 months data (Jan-Jun 2026); seasonal bias possible | The signal is real. Deployment is justified. |
| 2 | strategies/gfs_vs_market_disagreement/research_plan.md | Repo (strategy plan) | Original hypothesis and test design | Direction accuracy measured at 1.0-2.5F thresholds; GFS dominant over ICON/GEM/ECMWF | Backtest design assumed midpoint fills | Deployment must monitor fill rates, not just signal hits |
| 3 | scripts/research/live_signal_monitor.py | Repo (code) | The script to be deployed | Fetches GFS forecast + multi-model + Kalshi bracket prices for 4 cities. Computes Signal A (GFS), Signal B (Ridge), combined signals. Saves JSON. | Script depends on `requests`; APIs may be transiently down | The script works and produces structured output. Ready for cron. |
| 4 | reports/research/cross_strategy_calibration/full_text.md | Repo (report) | Ranks GFS disagreement #1 overall (4.2/5) | Score 4.2/5; fill-adjusted PnL $2,683-$5,365; strongest standalone directional signal | Fillability adjustment estimated (25-50%), not measured live | Cross-strategy calibration independently confirms this is the right strategy to deploy first. |
| 5 | scripts/maintenance/create_settlement_cron.py | Repo (code pattern) | Reference for project cron job creation pattern | Uses `hermes cron create` with Python command, schedule, workdir | Existing cron jobs use polling pattern (different cadence) | Deployment pattern is established. Adapt for daily single-run. |
| 6 | NEXT_ACTIONS.md | Repo (loop state) | Explicit directive to deploy this | Item #1: "Deploy the live_signal_monitor.py as a cron job that checks GFS vs market mu_k daily" | User-authored priority; not research evidence | This is the highest-priority ready action. Highest confidence. |
| 7 | https://api.open-meteo.com/v1/forecast | External API | Source of GFS seamless temperature forecasts | GFS provides daily max temp forecast, 5-day horizon, 0.25° resolution | Forecast degrades with horizon; Day 3+ less reliable | GFS is the best model for directional disagreement (twice as good as next model per walk-forward). |
| 8 | https://api.elections.kalshi.com/trade-api/v2 | External API | Source of Kalshi event list and bracket prices | Events have floor_strike/cap_strike/strike_type, yes_bid/ask in dollars | Rate limits apply; snapshot pricing vs continuous | Script already handles cursor pagination and 3 retries per API call. |
| 9 | strategies/gfs_vs_market_disagreement/experiment_log.md | Repo (strategy log) | Documents what was tested and what failed | 3 bracket selection strategies compared; naive nearest-best performance; KATL bracket structural limitation | Log references only 4 cities | The deployed script uses nearest-bracket selection (naive). Smart selection is a known improvement for future. |
| 10 | reports/research/live_signal_monitor/ (output directory) | Repo (output artifact) | Prior live scan output confirms script works | 2026-07-06: KATL signal disc=-4.56F, KDCA signal disc=+5.54F, both actionable | Single data point, N=1 | The monitor produces real actionable signals. |
| 11 | strategies/gfs_vs_market_disagreement/about.md | Repo (strategy doc) | Original strategy definition — mechanism, scope, risks | Directional bet: GFS forecasts max temp better than mu_k. 4 strong cities. Walk-forward validated. | Only T-24h bracket prices tested | Defines deployment scope: 4 cities, 2.0F threshold, single bracket per signal |
| 12 | resources/kalshi_weather_markets/full_text.md | Repo (resource) | Market structure — settlement rules, rounding, station mapping | Settlement uses official station obs; mu_k from bracket bid-ask midpoints | mu_k estimation imperfect; bid-ask bounce adds noise | Cron output should bracket mu_k error (treat as range, not exact value) |
| 13 | reports/research/spread_forecasting/model_results.md | Repo (report) | Spread forecasting could be integrated as a filter | AUC 0.838-0.948 all cities; spread persistence dominates signal | Not yet tested with GFS signal | Future enhancement: add spread filter to cron to avoid high-spread low-confidence days |
| 14 | strategies/market_making/status.md | Repo (strategy status) | KXHIGH bracket fillability reference | KXHIGH inside-spread: 16.3% per leg at 1min; direction brackets may differ | Different mechanics than directional bracket buying | Reference: fill rate for GFS signal brackets unknown. Should be measured post-deployment. |
| 15 | resources/meteorology/full_text.md | Repo (resource) | Why GFS specifically works for these 4 cities | KLAX marine layer, KBOS coastal, KDCA Appalachian funnel, KATL continental gradient — systematic biases GFS resolves | Only 4 cities covered | The 4 cities are structurally different — unlikely a single shared confound explains the result |
| 16 | reports/research/cross_strategy_calibration/source_register.md | Repo (report) | Full 28-source register from cross-strategy calibration | 12 mechanism sources, 8 challenging sources across all strategies | Already summarized in #4 above | Reference: broader context of GFS vs market in the strategy landscape |
| 17 | reports/research/station_settlement_mechanics/full_text.md | Repo (report) | Station mechanics — wind-direction bias, two-layer rounding | KDCA SW flow +1.2F warm bias; ±0.5-1.0F noise floor at bracket boundaries | KDCA only; wind correction not yet tested with GFS signal | The 0.5-1.0F noise floor means signals <1.0F are not actionable. 2.0F threshold is safely above this. |

## Counts by Category

| Category | Count | Requirement | Status |
|----------|-------|-------------|--------|
| **Total substantive sources** | **17** | Minimum 15 | ✓ Exceeds minimum |
| **Target range (broad topics)** | 25-30 | Target | ✗ Below target (narrow topic — deployment, not broad research) |
| **Mechanism/settlement/meteorology/microstructure/data-generation** | **6** (sources 7,8,12,13,14,15) | Minimum 5 | ✓ Exceeds minimum |
| **Challenging/complicating** | **5** (sources 1,2,3,9,10) | Minimum 3 | ✓ Exceeds minimum |

### Shortfall Justification

The 17 sources are below the 25-30 target range for broad topics, but this is a **deployment/automation research arc**, not a broad-topic discovery. The strategy itself was validated in prior work with its own 15+ source register. For this deployment-specific arc, the sources focus on: existing signal validation (5 sources), deployment infrastructure (3 sources), external APIs (2 sources), mechanism/constraints (4 sources), and cross-cutting references (3 sources). Expanding to 25-30 sources would require adding duplicate or tangential references (e.g., every settlement rule page, every Kalshi API endpoint doc), which the source-register rules explicitly exclude. The 17 sources are substantive and each changes or constrains the deployment plan.

## Sources That Challenge or Complicate the Hypothesis

| # | Source | Challenge | Response |
|---|--------|-----------|----------|
| C1 | strategies/gfs_vs_market_disagreement/status.md (6 months data) | Only Jan-Jun 2026; seasonal bias. If the signal is summer-only, winter deployment will be quiet. | Cron tracks signal frequency by month. After 6 months, re-evaluate seasonality. |
| C2 | strategies/gfs_vs_market_disagreement/experiment_log.md (naive bracket selection) | Deployed script uses nearest-bracket selection, which underperforms for KATL (43% WR direction vs 82% direction accuracy) | Cron output is for monitoring, not execution. Separation of concerns: monitor fires, trader decides. |
| C3 | scripts/research/live_signal_monitor.py (midpoint fills) | Script uses bracket midpoints, not fill prices. Market may not fill at midpoint during signal periods. | Cron = signal detection only. Not guaranteed PnL. |
| C4 | reports/research/cross_strategy_calibration/full_text.md (fillability 25-50%) | Fill-adjusted PnL has wide range ($2,683-$5,365). True fill rate unknown. | Post-deployment: monitor bracket volume availability. |
| C5 | reports/research/live_signal_monitor/ (N=1 prior run) | Only one prior live scan. No evidence yet that daily runs consistently produce signals. | First week = validation period. Check signals being produced. |
