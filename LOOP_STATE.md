# Loop State

Date: 2026-07-08 (update — v121: Multi-Hour Ensemble Prediction — HYPOTHESIS FALSIFIED)

## Loop Control Guardrail

Workers must not create successor Kanban tasks. This task completes a self-contained research arc without handoff.

## Automated (Do Not Touch)
- Jul 7 settlement monitoring (passive)
- Jul 9+ event availability checks (passive)
- GFS vs Market signal monitor (cron job, daily 14:00 PST)
- Forecast assimilation collector (cron job, every 60m)
- Rolling Ridge weekly retrain (NEEDS CRON — deploy once approved — v102 CONFIRMED ready)

## Completed Work

### v121: Multi-Hour Ensemble Prediction via Full Diurnal Forecast Cycle (New Direction) — HYPOTHESIS FALSIFIED 2026-07-08

**Mode**: New Direction — First systematic test of using all 24 hourly GFS + 24 hourly ICON forecasts (48 features/day) as Ridge predictors of daily max ACIS temperature, rather than reducing each model to a single daily max value.

**Result**: **ALL 4 FALSIFICATION CRITERIA FAIL.** The 48-feature approach degrades MAE for 10/12 cities (mean -0.499°F). Feature dilution — 48 features on 120 rolling training days (~3.75 obs/feature) — overwhelms Ridge regularization.

#### Key findings
1. **F1 (Pooled ΔMAE) FAIL**: Mean ΔMAE = -0.499°F (threshold: +0.03°F).
2. **F2 (City Count) FAIL**: Only 2/12 cities improve (threshold: 8).
3. **F3 (Breakout) FAIL**: KSFO +0.137°F misses 0.15°F threshold by 0.013°F. KPHX +0.052°F.
4. **F4 (Full vs Single Best Hour) FAIL**: For KSFO, best single hour (GFS h14, MAE=1.855°F) beats the full 48-hour set (2.128°F).
5. **KSFO BREAKOUT**: GFS h14 as a single predictor achieves MAE=1.855°F — beating the 2-model daily-max baseline (2.265°F) by **+0.410°F (+18.1%)**, the largest per-city improvement of any ensemble change in this project. KSFO's daily max typically occurs at 14-15h PDT, aligning with GFS h14. GFS's "daily max" may use a UTC day window that conflates marine-layer-cooled afternoon hours.
6. **KSFO ICON penalty**: Adding ICON's daily max to GFS alone makes KSFO prediction WORSE (GFS-only: 1.846°F, GFS+ICON: 2.265°F). Reaffirms v115: ICON is harmful for marine-layer cities.
7. **Root cause**: v116 failure mode identical — Ridge with >10 features and 180 training samples cannot separate signal from noise. v104 succeeded because it distilled hourly data to 1 value (max), preserving the signal without dilution.

#### Recommendation
- **Do NOT deploy 48-hourly Ridge ensemble** — degrades 10/12 cities.
- **Deploy KSFO GFS h14 as single predictor** — immediately actionable. Change KSFO's rolling Ridge features from [gfs_max, icon_max] to [gfs_h14]. Zero cost, no new API calls. Achieves 18% MAE improvement for KSFO.
- **Drop ICON from KSFO ensemble** — ICON adds noise. GFS h14 alone (or GFS h14 + h15) is better.
- **For GFS daily max vs provided daily max**: GFS max from hourly data (max of 24 hourly values) outperforms GFS-supplied daily max for KSFO. Check if this is a general data-source issue (Open-Meteo vs ECMWF archive).
- **Do NOT pursue multi-hour Ridge feature approach for other cities** — feature dilution is binding for all cities except KSFO (unique marine-layer timing).

#### Files
- `scripts/research/multi_hour_ensemble_prediction.py` — Main experiment
- `scripts/research/f4_single_hour_fast.py` — F4 single-hour analysis for KSFO/KPHX
- `scripts/research/f4_single_hour_all_cities_fast.py` — GFS h14 vs baseline all cities
- `scripts/research/f4_peak_hours_only.py` — Peak-hour single-hour analysis
- `reports/research/multi_hour_ensemble_prediction/research_brief.md` (17 sources)
- `reports/research/multi_hour_ensemble_prediction/source_register.md` (17 sources)
- `reports/research/multi_hour_ensemble_prediction/analysis_report.md` — Full analysis
- `reports/research/multi_hour_ensemble_prediction/multi_hour_ensemble_results.csv` — Per-city MAE
- `reports/research/multi_hour_ensemble_prediction/gfs_h14_vs_baseline.csv` — GFS h14 comparison
- `reports/research/multi_hour_ensemble_prediction/summary_results.json` — Full results

### v120: Intraday Ensemble Forecast Convergence as Predictor of Prediction Error (New Direction) — HYPOTHESIS FALSIFIED 2026-07-08

**(unchanged — see prior LOOP_STATE for full details)**

### v119: Empirical CDF vs Gaussian CDF for EV Pipeline Bracket Selection (New Direction) — HYPOTHESIS CONFIRMED 2026-07-08

**(unchanged — see prior LOOP_STATE for full details)**

### v118: Quantile Mapping Calibration — Post-Processing Correction (New Direction) — HYPOTHESIS FALSIFIED 2026-07-08
**(unchanged — see prior LOOP_STATE)**

### v117: City-Specific Model Subset EV Pipeline Implementation (Prior Strategy Refinement) — HYPOTHESIS CONFIRMED 2026-07-08
(unchanged — see prior LOOP_STATE)

### v116: Augmented Feature Ensemble — Adding Bias-Correction and Regime Features (New Direction) — NOT CONFIRMED 2026-07-08
(unchanged — see prior LOOP_STATE)

### v115: Per-Model Subset Selection for City-Specific Ensemble Optimization (New Direction) — HYPOTHESIS CONFIRMED 2026-07-08
(unchanged — see prior LOOP_STATE)

## Automated (Do Not Touch)
- Jul 7 settlement monitoring (passive)
- Jul 9+ event availability checks (passive)
- GFS vs Market signal monitor (cron job, daily 14:00 PST)
- Forecast assimilation collector (cron job, every 60m)
- Rolling Ridge weekly retrain (NEEDS CRON — deploy once approved — v102 CONFIRMED ready)
