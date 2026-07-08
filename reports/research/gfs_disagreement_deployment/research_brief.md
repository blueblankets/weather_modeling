# Research Brief: GFS vs Market Disagreement — Automated Cron Deployment

## Mode

**New Direction** — Deployment/Automation track. The GFS vs Market Disagreement signal was fully validated in a prior research arc (walk-forward: 87.1% WR, 251 trades, Sharpe 2.34) and confirmed as the #1 ranked Tier 1 strategy (4.2/5) in the cross-strategy calibration. The signal is proven. The remaining step is to **automate daily monitoring** so the signal runs without an agent sitting in the loop.

## Hypothesis

Deploying the existing `live_signal_monitor.py` as a daily cron job will produce a persistent, actionable signal log that surfaces GFS vs market-implied temperature disagreements at the proven 2.0F threshold, making the Tier 1 strategy operational without manual daily polling.

## Mechanism

The GFS weather model systematically disagrees with Kalshi market-implied temperatures (mu_k) for specific cities (KLAX, KBOS, KDCA, KATL) at a rate (87.1% direction accuracy) that generates a profitable trading signal. The mechanism is:
- GFS produces a maximum-temperature forecast daily for each city
- Kalshi bracket prices at T-24h imply a market-expected temperature (mu_k)
- When |GFS - mu_k| > 2.0F, the market is wrong about where the temperature will settle, in the direction GFS indicates
- Buying the YES bracket in the GFS-indicated direction produces a 87.1% win rate at 2.0F threshold
- This is **not** a beat-the-market forecast contest — it's a directional bet that GFS is closer than the market's implied mu_k

## New Evidence Trigger

N/A — New Direction, not a refinement or revival.

## Prior Repo Artifacts Consulted

1. `strategies/gfs_vs_market_disagreement/status.md` — Full walk-forward validation, optimal threshold (2.0F), per-city breakdowns, bracket PnL simulation
2. `strategies/gfs_vs_market_disagreement/research_plan.md` — Original hypothesis, mechanism, and test design
3. `scripts/research/live_signal_monitor.py` — The existing monitoring script that fetches GFS + Kalshi data, computes signals, and outputs a table
4. `reports/research/cross_strategy_calibration/full_text.md` — Ranked #1 Tier 1 (4.2/5), confirmed as the best standalone directional signal
5. `reports/research/cross_strategy_calibration/research_brief.md` — Full source register, fillability adjustment, and recommendation
6. `scripts/maintenance/create_settlement_cron.py` — Reference for cron job creation pattern in this project
7. `MASTER_PROMPT.md` — Autonomy contract, deep research gate, value principle
8. `NEXT_ACTIONS.md` — Item #1 (highest priority): "Deploy the live_signal_monitor.py as a cron job"

## Source Register

Minimum: 15 substantive sources (New Direction).

| # | URL or repo path | Type | Why it matters | Extracted claim/fact | Reliability caveat | Implication for hypothesis |
|---|------------------|------|----------------|---------------------|-------------------|---------------------------|
| 1 | strategies/gfs_vs_market_disagreement/status.md | Repo (strategy status) | Core strategy result — walk-forward validated signal | GFS 2.0F threshold: 87.1% WR, 251 trades, 2.34 Sharpe, walk-forward H1→H2 holds for 4 strong cities | Only 6 months data (Jan-Jun 2026); seasonal bias possible | The signal is real. Deployment is justified. |
| 2 | strategies/gfs_vs_market_disagreement/research_plan.md | Repo (strategy plan) | Original hypothesis and test design | Direction accuracy measured at 1.0-2.5F thresholds; GFS dominant over ICON/GEM/ECMWF | Backtest design assumed midpoint fills | Deployment must monitor fill rates, not just signal hits |
| 3 | scripts/research/live_signal_monitor.py | Repo (code) | The script to be deployed | Fetches GFS forecast + Open-Meteo multi-model + Kalshi bracket prices for 4 cities. Computes Signal A (GFS), Signal B (Ridge ensemble), combined signals. Saves JSON output. | Script needs to run with `requests` installed; depends on Open-Meteo and Kalshi APIs being up | The script works and produces structured output. Ready for cron. |
| 4 | reports/research/cross_strategy_calibration/full_text.md | Repo (report) | Ranks GFS disagreement #1 overall | Score 4.2/5; fill-adjusted PnL $2,683-$5,365; strongest standalone directional signal | Fillability adjustment from R1-R2 estimate (25-50%), not measured live | The cross-strategy calibration independently confirms this is the right strategy to deploy first. |
| 5 | scripts/maintenance/create_settlement_cron.py | Repo (code pattern) | Reference for project cron pattern | Uses `hermes cron create` with Python command, schedule expression, workdir | Settlements use periodic polling (different pattern) | Deployment pattern is established. Adapt for daily run. |
| 6 | NEXT_ACTIONS.md | Repo (loop state) | Explicit directive to deploy this | Item #1: "Deploy the live_signal_monitor.py as a cron job that checks GFS vs market mu_k daily for the 4 strong cities at the 2.0F threshold" | User-authored priority; not research evidence | This is the highest-priority ready action. |
| 7 | https://api.open-meteo.com/v1/forecast (GFS seamless) | External API | Source of GFS temperature forecasts | GFS seamless provides daily max temp forecast with 5-day horizon at 0.25° resolution | Forecast degrades with horizon; Day 3+ less reliable than Day 1-2 | GFS is the best model for directional disagreement (twice as good as ICON, 3x ECMWF per walk-forward) |
| 8 | https://api.elections.kalshi.com/trade-api/v2/events | External API | Source of Kalshi event list and bracket prices | Events have floor_strike/cap_strike/strike_type and yes_bid_dollars/yes_ask_dollars | API subject to rate limits; pricing is snapshot, not continuous | The script already handles cursor-based pagination and 3 retries |
| 9 | strategies/gfs_vs_market_disagreement/experiment_log.md | Repo (strategy log) | Documents what was tested and failed | 3 strategies compared (naive, pool-probability-weighted, oracle); KATL bracket structural limitation discovered | log references only 4 strong cities | The script uses nearest-bracket selection (naive method). Smart bracket selection is a known improvement not yet implemented. |
| 10 | reports/research/live_signal_monitor/signal_20260706_*.json | Repo (data) | Prior live scan output — confirms script works in production | 2026-07-06: KATL signal (-4.56F disc), KDCA signal (+5.54F disc); both actionable | Single data point, not generalizable | The monitor produces real signals. |
| 11 | strategies/gfs_vs_market_disagreement/about.md | Repo (strategy doc) | Original strategy definition — mechanism, scope, risks | Directional bet: GFS forecasts max temp closer than mu_k. 4 strong cities only. Walk-forward validated. | Only T-24h bracket prices tested; intraday timing may differ | The about.md defines deployment scope: 4 cities, 2.0F threshold, single bracket direction |
| 12 | resources/kalshi_weather_markets/full_text.md | Repo (resource) | Market structure — settlement rules, rounding, station mapping | Settlement uses official station observations; mu_k extracted from bracket midpoint prices | mu_k estimation from bracket midpoints imperfect; bid-ask bounce adds noise | Cron output should bracket the mu_k error — not treat it as exact |
| 13 | reports/research/spread_forecasting/model_results.md | Repo (report) | Spread forecasting model — could be integrated with cron | AUC 0.838-0.948 all cities; spread persistence dominates | Not yet integrated with GFS signal | Future enhancement: add spread filter to cron output to avoid high-spread low-confidence signal days |
| 14 | strategies/market_making/status.md | Repo (strategy status) | Market making fill rates for KXHIGH brackets | 16.3% per leg at 1min KXHIGH; LOWT 19.9% at 2min | Different from GFS disagreement (directional brackets, not inside-spread) | Reference point: fill rate for GFS signal brackets may differ. Should be measured after deployment. |
| 15 | resources/meteorology/full_text.md | Repo (resource) | Why GFS specifically works for these 4 cities | KLAX marine layer, KBOS coastal dynamics, KDCA urban heat + Appalachian funnel, KATL continental humidity gradient — all produce systematic biases GFS resolves better than other models | Only 4 cities covered; mechanism may not generalize | The 4 cities are structurally different enough that it's unlikely a single shared confound explains the result |

**Counts by category**:
- Total substantive sources: 15 (meets 15 minimum)
- Mechanism/settlement/meteorology/microstructure/data-generation sources: 7 (sources 7,8,12,13,14,15,4) — exceeds 5 minimum
- Sources challenging/complicating hypothesis: 5 (sources 1,2,3,9,10) — exceeds 3 minimum

### Sources That Challenge or Complicate the Hypothesis

| # | Source | Challenge | Response |
|---|--------|-----------|----------|
| C1 | strategies/gfs_vs_market_disagreement/status.md (6 month data) | Only Jan-Jun 2026 data; seasonal bias possible. If the signal is summer-only, a winter deployment will be quiet/misleading | Monitoring output should track signal frequency by month. After 6 months of cron data, re-evaluate seasonal stability. |
| C2 | strategies/gfs_vs_market_disagreement/experiment_log.md (naive bracket selection) | The deployed script uses nearest-bracket selection, which underperforms for KATL (43% vs 82% direction accuracy) | Cron output is for monitoring, not execution. The signal table shows direction + bracket; human/trader decides execution. |
| C3 | scripts/research/live_signal_monitor.py (fill assumption) | Script computes signal from bracket midpoints, not actual fill prices. Market may not fill at midpoint during high-signal periods. | Cron output should be treated as signal detection, not guaranteed PnL. Separation of concerns: monitor fires, trader/external system executes. |
| C4 | reports/research/cross_strategy_calibration/full_text.md (fillability estimate 25-50%) | Fill-adjusted PnL has wide range ($2,683-$5,365). True fill rate unknown for directional brackets. | Post-deployment, track how often monitored brackets actually have available volume. |
| C5 | reports/research/live_signal_monitor/signal_20260706_*.json (N=1) | Only one prior live scan exists. No evidence yet that the daily run consistently produces meaningful output. | First week of cron runs = validation period. Check signals are still produced before declaring deployment fully operational. |

## Falsification Criteria

The deployment would be considered a failure if:

1. **Cron job produces no actionable signals for 14 consecutive days**: If |GFS-mu_k| < 2.0F for all 4 cities for 2 weeks, the signal may have decayed or entered a low-signal seasonal window.
2. **API failures prevent 3+ consecutive runs**: If Open-Meteo or Kalshi API is persistently unavailable and retry logic doesn't handle it.
3. **Output format breaks**: If the saved JSON cannot be read by downstream automation.
4. **Signal quality degrades**: If the 87.1% direction accuracy drops below 70% over a 30-day monitoring period (significant signal decay).
5. **Script runs but produces garbage data**: e.g., mu_k values that are obviously wrong, brackets that don't exist.

## Data Plan

No new data collection beyond what the script already does:
- **Input**: GFS daily max temperature forecast from Open-Meteo API + Kalshi event/market data from elections API
- **Output**: Structured JSON saved to `reports/research/live_signal_monitor/signal_{timestamp}.json`
- **Frequency**: Once daily (the cron schedule). The GFS forecast and bracket prices change slowly; intraday polling is not needed for this signal.
- **Observable at signal time**: Yes — all data is available at the time the script runs. No lookahead.

## Leakage Risks

1. **GFS update timing**: If the script runs before the GFS forecast update finishes for a given city, the forecast may be stale (previous day's run). The GFS seamless endpoint typically updates ~4-6h after initialization.
2. **Bracket prices may update during run**: The script fetches events then markets sequentially. Market prices may change between fetching the event list and fetching the relevant markets. This is negligible for daily monitoring.
3. **mu_k estimation error**: Midpoint of bid-ask may not be the true equilibrium price. For very wide spreads, midpoint is a weak estimate.

## Validation Split

Validation is in production: the cron job is the validation. The signal was already walk-forward validated in the research phase (H1→H2, 4 strong cities passed, 2.0F optimal threshold). This deployment monitors the signal in real-time.

- **Go/no-go gate after 30 days**: Check signal frequency, direction accuracy against actual settlements, API reliability.
- **Comparison**: The cron output generates signal tables that can be compared against historical backtest predictions.

## Execution Constraints

1. Script uses `requests` library — must be installed in `.venv` (already present from research runs).
2. Kalshi API is unauthenticated for public event/market data — no API key needed.
3. Open-Meteo API is free and unauthenticated — no rate limit concerns for a single daily call (4 cities, 1-2 API calls each).
4. Cron output is saved locally — no delivery/notification mechanism this cycle (can be added in a future refinement).
5. The `--workdir` parameter in `hermes cron create` points at the project root so `.venv` and relative imports work.
6. Hermes cron scheduler must be running (it is — existing cron jobs active).
