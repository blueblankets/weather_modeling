# Loop State

Date: 2026-07-07 (update — Pre-Event Price Drift Detection Completed)

## Loop Control Guardrail

Workers must not create successor Kanban tasks. This task completes a self-contained research arc without handoff.

## Completed Work

### Pre-Event Price Drift Detection (New Direction) — COMPLETED 2026-07-08

**Mode**: New Direction — detect whether KXHIGH bracket prices drift systematically toward the eventual settlement outcome during the trading day, creating a tradeable directional signal.

**Result**: **HYPOTHESIS CONFIRMED.** All 10 gate-passing cities show statistically significant pre-event price drift. The bracket with maximum positive drift is the correct bracket 41-63% of the time vs 16.7% expected by random chance (6 brackets). All p < 10⁻⁶.

**Key findings**:
- Signal is present from T-8h (accuracy nearly identical to T-1h across all cities)
- Drift is not a subtype of the model-update effect — accuracy is stable from first hours of the day
- Mean drift of correct bracket: $0.536 vs incorrect: -$0.046 (15-20x spread+friction)
- Drift direction accuracy crosses coastal, continental, tropical, and transition climate regimes
- KPHX (desert) weakest at 41.9% — still 2.5x random

**Research deliverables**:
- Brief: `reports/research/pre_event_price_drift/research_brief.md` (20 sources)
- Source register: `reports/research/pre_event_price_drift/source_register.md` (20 sources)
- Analysis report: `reports/research/pre_event_price_drift/analysis_report.md`
- KLAX script: `scripts/research/pre_event_price_drift_analysis.py`
- Multi-city script: `scripts/research/pre_event_drift_multi_city.py`
- Results: `reports/research/pre_event_price_drift/pre_event_drift_multi_city_results.csv`

**Prior repo artifacts consulted**: 8 files (see research_brief.md)

**Source register**: 20 substantive sources (exceeds 15 minimum). 6 mechanism/meteorology/microstructure sources. 5 challenging/complicating.

**Validation**: 10-city cross-validation across 1,187-1,432 events per city, binomial test vs 1/6 chance, all horizons independently tested.

### Individual Model Component Analysis (New Direction) — COMPLETED 2026-07-07

**Mode**: New Direction — Individual Model Component Analysis for Ensemble Skill

**Result**: **PARTIALLY CONFIRMED / CLOSED.** The equal-weight raw ensemble IS suboptimal (best single model beats it in 12/13 cities, avg +0.29°F). GFS dominates 10/13 cities. However, the production Ridge+SAFE ensemble already handles this optimally — GFS gets 97% weight for KLAX, and SAFE features dilute raw model-temperature importance for other cities. The research direction is CLOSED because the production system is already well-calibrated.

### GFS vs Market Disagreement — Automated Cron Deployment — COMPLETED 2026-07-07

**Result**: **DEPLOYED.** Cron job `gfs-vs-market-daily-signal` created (id: 07d2fb1bc14f), schedule `0 14 * * *` (daily 14:00 PST / 21:00 UTC), next run 2026-07-08.

### KDEN Wind-Direction Bias Correction as Engineered Feature — COMPLETED 2026-07-07

**Mode**: New Direction — Wind-direction quadrant bias as engineered Ridge feature for KDEN Section C gate closure.

**Result**: **HYPOTHESIS FALSIFIED.** Wind-direction quadrant features reduce KDEN ensemble MAE by 10.4% (0.32F, from 3.101F to 2.780F) but the remaining gate gap of 0.85F (75/25) vs market MAE (1.928F) is structural. KEY FINDING: The Phase 2 post-hoc additive correction (+18.3% OOS) is more effective than Ridge-integrated features (+10.4%) because Ridge regularization shrinks wind signal. But even the post-hoc approach leaves a ~0.46F gap — not enough to pass the gate. KDEN's gap is driven by unresolved mesoscale terrain physics (Chinook amplitude, mountain-wave timing, boundary-layer decoupling) at 1-10km scale, beyond what daily wind-direction features can capture.

**Impact**: KDEN confirmed as structurally hard. Deferred alongside KORD and KPHL. NEXT_ACTIONS.md #2 answered (do not deploy). Resources should focus on the 10 gate-passing cities.

**Research deliverables**:
- Brief: `reports/research/kden_wind_correction_deployment/research_brief.md` (20 sources)
- Source register: `reports/research/kden_wind_correction_deployment/source_register.md` (20 sources)
- Analysis report: `reports/research/kden_wind_correction_deployment/analysis_report.md`
- Experiment results: `reports/research/kden_wind_correction_deployment/kden_wind_experiment_results.csv`
- Script: `scripts/research/kden_wind_feature_experiment.py`

**Prior repo artifacts consulted**: 14 files (see research_brief.md)

**Source register**: 20 substantive sources (exceeds 15 minimum). 10 mechanism/meteorology/microstructure sources. 4 challenging/complicating.

**Validation**: 4 feature sets tested on both 75/25 time split (657/219 rows) and 180-day OOS (696/180 rows). RidgeCV with log-spaced alphas, 5-fold CV. Results consistent across both validation splits.

## Research Directions Status

### 1. Individual Model Component Analysis — COMPLETED AND CLOSED
- **Result**: GFS dominates 10/13 cities. Production Ridge already handles weighting optimally. Direction closed.
- **Opening for future**: Regime-conditional weighting (seasonal/synoptic) could still add value — but marginal improvement, defer to higher-priority work.

### 2. Weather Modeling Section C Gate
- **10 cities PASS**: KLAX, KMIA, KATL, KBOS, KHOU, KNYC, KDCA, KSFO, KPHX, KSEA
- **3 cities FAIL**: KPHL (-0.112F), KORD (-0.609F), KDEN (-0.852F to -0.964F wind-adjusted)
- **KDEN wind correction tested**: Confirmed structurally hard — all 3 failing cities now confirmed as structural, not feature-limited
- **No production change needed**: Wind-direction Ridge features underperform Phase 2 post-hoc approach; neither closes the gate

### 3. GFS vs Market Disagreement — Automated Cron
- **DEPLOYED**: Daily signal monitor as cron job `gfs-vs-market-daily-signal`
- **Next**: 30-day validation period, then delivery notification consideration

### 4. KDEN Wind-Direction Bias Correction — ANSWERED, NOT DEPLOYED
- NEXT_ACTIONS.md #2 resolved: wind-direction bias correction tested as Ridge feature. Improvement real (+10.4%) but insufficient to close gate (+0.85F remaining gap). Post-hoc additive approach is better (+18.3% OOS) but also insufficient (~0.46F remaining gap).
- **Recommendation**: Do not deploy for KDEN. Apply to other cities only if their Phase 2 R² > 0.10 (KDEN and KSEA are the only two above that threshold; KSEA already passes the gate with OM features).

### 5. Model Update Market Assimilation (New Direction) — COMPLETED 2026-07-08

**Mode**: New Direction — Intraday price response to weather model temperature updates using merged 1-minute KXHIGH data.

**Result**: **HYPOTHESIS CONFIRMED.** All 10/10 gate-passing cities show statistically significant price changes after model temperature updates. Effect size: 1.4-2.6x the null distribution (random windows at the same time of day). 38/40 city × lookahead combinations significant at bootstrap 95% CI.

**Key findings**:
- ~10K model update events per city over 5-6 months
- ~80K bracket-event price-change observations per city
- KMIA has the strongest signal (2.61x ratio at 5min, $0.0061 extra movement)
- KPHX has the weakest but still significant signal (1.53x, $0.0034 extra)
- KHOU fails at 60min (only city where 60min not significant)
- Economic magnitude: $0.003-$0.011 extra price movement at model update times
- Maker execution clearly profitable ($0.003-$0.011 edge vs $0.0025 rebate)
- Taker execution marginal ($0.003-$0.006 at 5min vs $0.0055 fee)

**Research deliverables**:
- Brief: `reports/research/forecast_assimilation_timing/research_brief_phase3.md`
- Source register: `reports/research/forecast_assimilation_timing/source_register_phase3.md` (15 sources)
- Analysis report: `reports/research/forecast_assimilation_timing/model_update_analysis_report.md`
- Script: `scripts/research/model_update_market_assimilation_analysis.py`
- Consolidation: `scripts/research/consolidate_assimilation_report.py`
- Cron deployed: `forecast-assimilation-collector` (every 60m, --no-agent mode)

**Phase 1/2 source registers**: 20 sources carried forward from earlier phases.
**Phase 3 additional sources**: 15 new sources (10 repo data sources + 5 external/domain)
**Total for this direction**: 35+ substantive sources

**Next steps**: Model-specific breakdown (GFS vs ICON vs GEM), hour-of-day analysis, bracket depth filtering, pre-event price drift detection, LOWT replication.

## Automated (Do Not Touch)
- Jul 7 settlement monitoring (passive)
- Jul 9+ event availability checks (passive)
- Jul 8 peak heating checks (passive)
- GFS vs Market signal monitor (cron job, daily 14:00 PST)
- Forecast assimilation collector (cron job, every 60m)
- 30-day KDEN wind correction re-test NOT needed (hypothesis falsified)
