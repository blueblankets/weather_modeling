# Loop State

Date: 2026-07-07 (update — Precipitation Edge A Analysis)

## Loop Control Guardrail

Workers must not create successor Kanban tasks. This task completes a self-contained research arc without handoff.

## Completed Work

### Precipitation Edge A Analysis — COMPLETED 2026-07-07

**Mode**: New Direction — NEXT_ACTIONS.md #4 (Precipitation Data Pipeline + Edge A Test)

**Hypothesis**: GFS precipitation probability at T-24h is more accurate than market-implied probability for KXRAINNYC.

**Result**: **FALSIFIED.** Both GFS and market achieved identical 90% accuracy. When they disagreed, neither had an edge (6/12 correct each). The GFS prob_max from Open-Meteo is a raw GEFS ensemble member count, not a calibrated probability.

**Discovery**: The KXRAINNYC daily market is **strongly bimodal** (prices at $0.01 or $0.99, nothing between). At $0.99, actual rain rate is only 79.3% — the market overprices rain by ~21 percentage points. This creates a candidate Phase 2 edge: sell YES / buy NO when rain is priced at $0.99.

**Research deliverables**:
- `strategies/precipitation_edge/` — New strategy folder with about.md, status.md, experiment_log.md
- `reports/research/precipitation_markets/research_brief_edge_a.md` — Updated research brief with full results
- `reports/research/precipitation_markets/edge_a_results/edge_a_discrepancies.json` — 60-event matched dataset
- `reports/research/precipitation_markets/edge_a_results/edge_a_summary.csv` — Summary CSV
- `scripts/research/precip_edge_a_analysis.py` — Edge A analysis script

**Prior repo artifacts consulted**:
- `reports/research/precipitation_markets/research_brief.md` — Market family survey (v69)
- `scripts/research/precip_data_collector.py` — Existing data collector
- `strategies/gfs_vs_market_disagreement/status.md` — GFS signal framework
- `data/external/acis_KNYC_daily.csv` — ACIS ground truth precipitation
- `strategies/weather_modeling/src/kalshi_implied_temp.py` — mu_k estimation pattern

**Source register**: 8 sources (meets minimum for Prior Strategy Refinement — this refined the prior New Direction survey)

**Validation**: Fetched 67 settled KXRAINNYC markets via Kalshi API, matched 60 with ACIS ground truth, fetched GFS probabilities for all 60. Cross-referenced all outcomes.

## Research Directions Status

### 1. Station Settlement Mechanics
- Phase 1 (Station catalog): COMPLETED
- Phase 2 (Wind-direction bias): COMPLETED
- Phase 3 (KDEN bias correction deployment): READY — currently the highest-value ensemble improvement action

### 2. Precipitation Markets
- **Edge A (GFS vs market)**: FALSIFIED — no tradeable signal
- **Phase 2 (Rain overpricing at $0.99)**: DISCOVERED — promising candidate needs validation
- **Edge B (Multi-model ensemble)**: DEFERRED
- **Edge C (Monthly calibration)**: DEFERRED

### 3. GFS vs Market Disagreement — Automated Deployment
Still the #1 ranked strategy (4.2/5). Code exists at `scripts/research/live_signal_monitor.py`. Needs cron scheduling.

### 4. KDEN Wind-Direction Bias Correction
+18.3% OOS MAE improvement confirmed. Ready for deployment into EV pipeline.

## Automated (Do Not Touch)
- Jul 7 settlement monitoring (passive)
- Jul 9+ event availability checks (passive)
- Jul 8 peak heating checks (passive)
