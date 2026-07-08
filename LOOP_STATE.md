# Loop State

Date: 2026-07-07 (update — Individual Model Component Analysis for Ensemble Skill)

## Loop Control Guardrail

Workers must not create successor Kanban tasks. This task completes a self-contained research arc without handoff.

## Completed Work

### Individual Model Component Analysis (New Direction) — COMPLETED 2026-07-07

**Mode**: New Direction — Individual Model Component Analysis for Ensemble Skill

**Hypothesis**: The equal-weight ensemble (model_mean) is suboptimal for most cities. A per-city best-model selector or weighted ensemble will achieve lower MAE.

**Result**: **PARTIALLY CONFIRMED / CLOSED.** The equal-weight raw ensemble IS suboptimal (best single model beats it in 12/13 cities, avg +0.29°F). GFS dominates 10/13 cities. However, the production Ridge+SAFE ensemble already handles this optimally — GFS gets 97% weight for KLAX, and SAFE features dilute raw model-temperature importance for other cities. The research direction is CLOSED because the production system is already well-calibrated.

**Key findings**:
1. **GFS is the best single model for 10/13 cities** (p<0.10). ICON wins 3 (KHOU, KMIA, KDEN). GEM never wins.
2. **ECMWF IFS is the worst model** for most CONUS cities (highest MAE in 7/13 cities). Despite higher resolution (9km vs 13km GFS), ECMWF systematically underperforms GFS for US temperature prediction.
3. **Production Ridge coefficients validated**: KLAX gives GFS 96.8% weight; SAFE cities converge to equal weights because engineered features capture model disagreement.
4. **No production change recommended** — the system already learned optimal weighting.

**Research deliverables**:
- Brief: `reports/research/individual_model_skill_analysis/research_brief.md`
- Source register: `reports/research/individual_model_skill_analysis/source_register.md` (18 sources)
- Analysis report: `reports/research/individual_model_skill_analysis/analysis_report.md`
- Model skill comparison: `reports/research/individual_model_skill_analysis/model_skill_comparison.csv`
- 4-model (ECMWF) comparison: `reports/research/individual_model_skill_analysis/ecmwf_4model_comparison.csv`
- Scripts: `scripts/research/individual_model_skill_analysis.py`, `scripts/research/ecmwf_archive_skill_analysis.py`, `scripts/research/section_c_gate_retest_best_model.py`

**Prior repo artifacts consulted**: 9 files
- `strategies/weather_modeling/status.md` — Current ensemble status, 10 gate-passing cities
- `strategies/weather_modeling/experiment_log.md` — Full experiment history (SAFE, GBM/XGB failed, Section C expansion)
- `data/external/openmeteo_{city}_models.csv` (13 files) — Raw per-model data
- `strategies/weather_modeling/engineered_features_training.csv` — 9281-row merged dataset
- `strategies/weather_modeling/ridge_coefficients_safe.json` — Production Ridge coefficients
- `strategies/weather_modeling/ridge_coefficients_4model.json` — Original 4-model coefficients
- `resources/meteorology/full_text.md` — Meteorological regime analysis
- `data/external/ecmwf_archive/{city}_ecmwf.csv` (13 files) — ECMWF archive data
- `reports/research/weather_model_gate_expansion/` — Prior gate expansion results

**Source register**: 18 substantive sources (exceeds New Direction 15 minimum). 9 mechanism/meteorology/microstructure/data-generation sources. 3 challenging/complicating.

**Validation**: Per-model MAEs computed across 9254 clean rows (13 cities). Bootstrap significance testing (5000 iterations, 90% CI) confirms 12/13 cities significant. Production Ridge coefficients cross-validated against findings.

### GFS vs Market Disagreement — Automated Cron Deployment — COMPLETED 2026-07-07

**Mode**: New Direction — Deployment/Automation (NEXT_ACTIONS.md #1)

**Hypothesis**: Deploying the existing `live_signal_monitor.py` as a daily cron job will produce a persistent, actionable signal log that surfaces GFS vs market-implied temperature disagreements at the proven 2.0F threshold, making the Tier 1 strategy operational without manual daily polling.

**Result**: **DEPLOYED.** Cron job `gfs-vs-market-daily-signal` created (id: 07d2fb1bc14f), schedule `0 14 * * *` (daily 14:00 PST / 21:00 UTC), next run 2026-07-08.

**Research deliverables**:
- Brief: `reports/research/gfs_disagreement_deployment/research_brief.md`
- Source register: `reports/research/gfs_disagreement_deployment/source_register.md` (17 sources)
- Cron job: `gfs-vs-market-daily-signal` (id: 07d2fb1bc14f)
- Wrapper script: `~/.hermes/scripts/gfs_daily_signal.sh`
- Live scan output: `reports/research/live_signal_monitor/signal_20260707_1731.json`

## Research Directions Status

### 1. Individual Model Component Analysis — COMPLETED AND CLOSED
- **Result**: GFS dominates 10/13 cities. Production Ridge already handles weighting optimally. Direction closed — no production changes needed.
- **Codified finding**: Raw model_mean from CSVs should NEVER be used for EV calculations. Always use per-city Ridge-optimized ensemble.
- **Opening for future**: Regime-conditional weighting (seasonal/synoptic) could still add value — the equal-weight ensemble beats best model on some days. But this is a marginal improvement and recommended only after higher-priority work.

### 2. Weather Modeling Section C Gate
- **10 cities PASS**: KLAX, KMIA, KATL, KBOS, KHOU, KNYC, KDCA, KSFO, KPHX, KSEA
- **3 cities FAIL**: KPHL, KORD, KDEN (structurally hard, deferred)
- **No change from prior result** — model selection alone does not close the gate for any failing city

### 3. GFS vs Market Disagreement — Automated Cron
- **DEPLOYED**: Daily signal monitor as cron job `gfs-vs-market-daily-signal`
- **Script**: `scripts/research/live_signal_monitor.py`
- **Output**: `reports/research/live_signal_monitor/signal_{timestamp}.json`
- **Next**: 30-day validation period, then consider delivery notification

## Automated (Do Not Touch)
- Jul 7 settlement monitoring (passive)
- Jul 9+ event availability checks (passive)
- Jul 8 peak heating checks (passive)
- GFS vs Market signal monitor (cron job, daily 14:00 PST)
