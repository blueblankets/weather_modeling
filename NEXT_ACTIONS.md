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

## Ready Research Arcs

### 1. Failing-City Ensemble Improvement

Question: Why do KPHL, KORD, and KDEN still fail the ensemble-vs-market gate, and can city-specific features improve out-of-sample MAE without data leakage?

Expected output: a documented experiment in `strategies/weather_modeling/` with OOS validation, feature rationale, failure analysis, and an update to `experiment_log.md`.

### 2. Market-Making Spread Forecasting From Existing Snapshots
**COMPLETED 2026-07-07**. See `reports/research/spread_forecasting/`.

Question: Can existing order book snapshots predict when a KXHIGH bracket will have enough persistent spread and queue quality to justify inside-spread maker orders?

**Result**: Yes — logistic regression achieves mean AUC 0.880 (7 cities), cross-city generalization 0.871-0.945. Key finding: ensemble spread is NOT a useful predictor. Spread persistence (lagged spread) dominates. Model is <1MB, suitable as a real-time pre-scan filter.

**Key artifacts created**:
- `scripts/research/spread_forecast_model.py` — Full model pipeline
- `reports/research/spread_forecasting/research_brief.md` — Full brief with falsification, 15 sources
- `reports/research/spread_forecasting/source_register.md` — 15 categorized sources
- `reports/research/spread_forecasting/model_results.md` — Full results report

**Next direction (within this family)**: Deploy the spread filter as a lightweight pre-scanner in the live market making workflow. Skip brackets with recent spread ≤ $0.02. This directly addresses the 100bps barrier. Combine with the GCP VM continuous collection when available.

### 3. Prior Strategy Revival Only With New Evidence

Question: Is there new evidence that materially changes the conclusion for a previously rejected or weak strategy?

Gate: Before touching code, state the exact new evidence or mechanism. If the only reason is "check again," do not revive it.

Expected output: an update to the strategy's `status.md` and `experiment_log.md`, either advancing it with evidence or recording why the new evidence was insufficient.

### 4. Cross-City Weather Mechanism Research
**[COMPLETED 2026-07-07]** See `resources/meteorology/` for the full research artifact.

Question: Are there station/city-specific meteorological regimes that explain model residuals better than generic ensemble spread?

**Result**: All 3 failing cities (KPHL, KORD, KDEN) confirmed structurally hard. Global NWP models at 25-50km cannot resolve the mesoscale (1-10km) physics. A data-extension experiment on KPHL (545→911 rows) showed the gap is structural, not data-quantity-limited. KDEN improved -0.427F from more data but still fails by +1.386F. KORD needs Lake Michigan SST data. Recommend deferring ensemble improvement for these cities.

**Key artifacts created**:
- `resources/meteorology/full_text.md` — Station-by-station mechanism analysis
- `resources/meteorology/abridged.md` — Condensed summary
- `resources/meteorology/sources.md` — 32 sources (18 external + 14 repo)
- `resources/meteorology/research_brief.md` — Full brief with falsification
- `scripts/research/kphl_data_extension_experiment.py` — Data-extension test

### 5. New Market Family Survey
**[COMPLETED 2026-07-07]** See `reports/research/precipitation_markets/` for the full survey.

Question: Are there adjacent Kalshi weather markets beyond daily high temperature where forecast-model structure, reporting lag, or liquidity creates a better research target?

**Result**: Precipitation markets (rain) are viable for research with good liquidity and accessible forecast data. 12 city series identified (76 total open markets). Edge A (GFS forecast vs market price) prototype testable — live 5% discrepancy on KXRAINNYC Jul 8. Monthly rain markets have highest volume (LA 44K, SEA 22K, NYC 11K). Daily rain markets offer faster feedback. Snow markets, hurricane markets, and drought markets also exist but have lower current activity.

**Key artifacts created**:
- `reports/research/precipitation_markets/research_brief.md` — Full brief with 18 sources, falsification, data plan, validation
- `reports/research/precipitation_markets/source_register.md` — 18 sources with categorization
- `scripts/research/precip_data_collector.py` — Reusable data collection and analysis tool
- LOOP_STATE.md updated

**Next direction (within this family)**: Edge A backtest on daily rain markets — compare GFS P(rain>0) to Kalshi market YES price at T-24h, using KXRAINNYC daily history.

### 6. Forecast Assimilation And Update Timing
**[COMPLETED 2026-07-07]** See `reports/research/forecast_assimilation_timing/` for the full study.

Question: Which forecast update windows move market probabilities most inefficiently, and do GFS/ECMWF/HRRR/NBM update lags create predictable mispricings before the market fully adjusts?

**Result**: Phase 2 backtest confirmed hypothesis — fresher model data is 42-71% more accurate than T-24h data (avg 59% MAE reduction across 7 gate-passing cities). 68-90% of days have forecast changes >1°F. The timing improvement (2-4°F) is an order of magnitude larger than the existing ensemble-vs-market discrepancy (0.03-0.55°F). Phase 1 collector deployed as script, ready for cron scheduling.

**Key artifacts created**:
- `reports/research/forecast_assimilation_timing/research_brief.md` — Full brief with 4 edge mechanisms, 20 sources
- `reports/research/forecast_assimilation_timing/source_register.md` — 20 sources with categorization
- `reports/research/forecast_assimilation_timing/backtest_summary.md` — Phase 2 results
- `scripts/research/forecast_assimilation_collector.py` — Phase 1 live collector
- `scripts/research/forecast_assimilation_backtest.py` — Phase 2 backtest
- LOOP_STATE.md updated

**Next step**: Deploy collector as cron job, collect 14+ days of intraday price + forecast data, then analyze whether the market prices incorporate fresher model data within the first hour.

### 7. Station-Specific Settlement Mechanics
**[COMPLETED 2026-07-07]** See `reports/research/station_settlement_mechanics/` for the full station catalog.

Question: Which stations have settlement quirks, observation gaps, siting effects, or microclimates that make generic city-level forecasts systematically wrong?

**Result**: Created a comprehensive 13-city station catalog. Key findings:
1. The two-layer rounding (C→F conversion + truncation) creates an irreducible ±0.5-1.0°F noise floor
2. Wind direction is the single most informative missing feature — at least 4 stations (KDCA, KORD, KLAX, KBOS) have wind-direction-dependent biases
3. KDCA SW flow warm bias (~1.2°F) is the highest-value single correction — alone could close the thin +0.075F ensemble gap
4. KHOU has a station-ID inconsistency (ticker KHOU → actual ASOS KIAH)
5. KNYC (Central Park) is the only non-airport station in the 13-city set

**Key artifacts created**:
- `reports/research/station_settlement_mechanics/research_brief.md` — Full brief with 21 sources
- `reports/research/station_settlement_mechanics/source_register.md` — 21 sources with categorization
- `reports/research/station_settlement_mechanics/full_text.md` — Complete 13-city catalog
- `reports/research/station_settlement_mechanics/abridged.md` — Condensed summary + trading table
- LOOP_STATE.md updated

**Next direction (Phase 2)**: Historical bias analysis — compute per-city ensemble residual vs ACIS, partition by wind direction using Open-Meteo hourly data, produce a `station_bias_corrections.json` overlay for the EV pipeline.

### 8. Cross-Strategy Calibration And Ranking

Question: Can the project rank all candidate weather strategies by calibration, expected value decay, liquidity, drawdown risk, and operational complexity so the loop stops over-focusing on one familiar signal?

Expected output: a strategy-ranking artifact under `reports/research/` or `strategies/` that compares active, paused, and rejected ideas using common criteria.
