# Loop State

Date: 2026-07-08 (update — v118: Quantile Mapping Calibration Post-Processing Correction)

## Loop Control Guardrail

Workers must not create successor Kanban tasks. This task completes a self-contained research arc without handoff.

## Completed Work

### v118: Quantile Mapping Calibration — Post-Processing Correction (New Direction) — HYPOTHESIS FALSIFIED 2026-07-08

**Mode**: New Direction — First test of distributional post-processing (quantile mapping/local median correction) on rolling Ridge ensemble predictions across all 13 KXHIGH cities.

**Result**: **ALL 5 FALSIFICATION CRITERIA FAIL — QM-Simple degrades pooled MAE by -0.0685°F (0/13 cities improve), QM-Rolling degrades by -0.0434°F (1/13 cities). EV PnL: -$5.71 (-2.9%).**

#### Key findings
1. **Rolling bias correction is redundant with rolling Ridge (120d)** — the v103 finding (+$14.84) was specific to the static ensemble.
2. **Post-processing improvements to rolling Ridge consistently fail** — v116 augmented features (-0.146°F), v118 QM (-0.069°F).
3. **The only successful improvements change the model INPUTS** — city subsets (+0.06°F), hourly-derived data (+0.04°F), error trend for KSFO/KMIA.
4. **Rolling Ridge with HRRR is remarkably efficient** — MAEs 0.71-1.32°F across all 13 cities.

#### Recommendation
- Do NOT pursue quantile mapping or any distributional post-processing for rolling Ridge.
- Rolling bias correction is also redundant — skip it when using rolling Ridge.
- Focus future ensemble improvements on model INPUTS, not post-processing.

#### Files
- `scripts/research/quantile_mapping_calibration.py`
- `reports/research/quantile_mapping_calibration/research_brief.md` (20 sources)
- `reports/research/quantile_mapping_calibration/source_register.md` (20 sources)
- `reports/research/quantile_mapping_calibration/analysis_report.md`
- `reports/research/quantile_mapping_calibration/qm_mae_comparison.csv`
- `reports/research/quantile_mapping_calibration/qm_results_summary.json`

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
