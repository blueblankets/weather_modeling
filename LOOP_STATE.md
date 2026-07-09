# Loop State

Date: 2026-07-08 (update — v122: KSFO GFS h14 Single-Hour EV Pipeline Test — HYPOTHESIS FALSIFIED)

## Loop Control Guardrail

Workers must not create successor Kanban tasks. This task completes a self-contained research arc without handoff.

## Automated (Do Not Touch)
- Jul 7 settlement monitoring (passive)
- Jul 9+ event availability checks (passive)
- GFS vs Market signal monitor (cron job, daily 14:00 PST)
- Forecast assimilation collector (cron job, every 60m)
- Rolling Ridge weekly retrain (NEEDS CRON — deploy once approved — v102 CONFIRMED ready)

## Completed Work

### v122: KSFO GFS h14 Single-Hour Predictor in ECDF-based EV Pipeline (New Direction) — HYPOTHESIS FALSIFIED 2026-07-08

**Mode**: New Direction — First test of the v121 serendipitous finding (KSFO GFS h14 MAE=1.855°F vs 2.265°F baseline, +18.1%) in the ECDF-based rolling Ridge EV pipeline. Hypothesis: GFS h14 as sole predictor improves KSFO maker PnL by >=15% vs 5-model rolling Ridge + ECDF.

**Result**: **ALL FALSIFICATION CRITERIA FAIL — HYPOTHESIS FALSIFIED.** GFS h14 underperforms the 5-model baseline in every dimension:
- KSFO MAE: 1.739°F (GFS h14) vs 1.551°F (5-model) = -0.189°F degradation
- KSFO Maker PnL: **$6.94 vs $15.25 = -$8.31 (-54.5%)**
- Win rate: 63.0% vs 65.5% = -2.5pp
- All 4 coastal cities degrade with GFS h14: KLAX -$19.15, KSEA -$9.54, KBOS -$9.54

#### Key findings
1. **Root cause**: The v121 finding was valid only against the old 2-model (GFS+ICON daily max) static Ridge baseline (2.265°F). The current 5-model rolling Ridge baseline is too strong (1.551°F) — GFS h14 cannot beat it.
2. **The 5-model rolling Ridge + HRRR ensemble is now the dominant temperature predictor** for KSFO. The rolling design + HRRR data + ECDF CDF has closed the gap that GFS h14 exploited against the weak baseline.
3. **v121 recommendation revised**: Do NOT deploy GFS h14 for KSFO. The KSFO h14 finding was context-dependent on a weak baseline and does not translate to the deployed system.
4. **ECDF residuals**: Both GFS h14 and 5-model residuals are statistically non-normal, but the 5-model MAE (1.551°F) is better than GFS h14 (1.739°F).

#### Recommendation
- **Do NOT deploy GFS h14 for KSFO EV pipeline** — underperforms 5-model rolling Ridge + ECDF
- The 5-model rolling Ridge + ECDF remains the strongest KSFO configuration
- Cross-reference v121 to note that the KSFO finding is superseded

#### Files
- `scripts/research/ksfo_gfs_h14_ev_pipeline.py` — Experiment script
- `reports/research/ksfo_gfs_h14_ev_pipeline/research_brief.md` — Research brief (16 sources)
- `reports/research/ksfo_gfs_h14_ev_pipeline/source_register.md` — Source register (16 sources)
- `reports/research/ksfo_gfs_h14_ev_pipeline/ksfo_comparison_results.csv` — Per-event results
- `reports/research/ksfo_gfs_h14_ev_pipeline/ksfo_h14_vs_baseline.csv` — Per-city summary
- `reports/research/ksfo_gfs_h14_ev_pipeline/gfs_h14_error_analysis.csv` — GFS h14 error stats
- `reports/research/ksfo_gfs_h14_ev_pipeline/summary_results.json` — JSON summary

### v121: Multi-Hour Ensemble Prediction via Full Diurnal Forecast Cycle (New Direction) — HYPOTHESIS FALSIFIED 2026-07-08

(unchanged — see prior LOOP_STATE for full details)

**NOTE: v121 KSFO GFS h14 finding superseded by v122.** GFS h14 underperforms 5-model rolling Ridge + ECDF (MAE=1.739°F vs 1.551°F, PnL=$6.94 vs $15.25).

### v120: Intraday Ensemble Forecast Convergence as Error Predictor (New Direction) — HYPOTHESIS FALSIFIED 2026-07-08

(unchanged — see prior LOOP_STATE for full details)

### v119: Empirical CDF vs Gaussian CDF for EV Pipeline Bracket Selection (New Direction) — HYPOTHESIS CONFIRMED 2026-07-08

(unchanged — see prior LOOP_STATE for full details)

### v118: Quantile Mapping Calibration — Post-Processing Correction (New Direction) — HYPOTHESIS FALSIFIED 2026-07-08
(unchanged — see prior LOOP_STATE)

### v117: City-Specific Model Subset EV Pipeline Implementation (Prior Strategy Refinement) — HYPOTHESIS CONFIRMED 2026-07-08
(unchanged — see prior LOOP_STATE)

## Automated (Do Not Touch)
- Jul 7 settlement monitoring (passive)
- Jul 9+ event availability checks (passive)
- GFS vs Market signal monitor (cron job, daily 14:00 PST)
- Forecast assimilation collector (cron job, every 60m)
- Rolling Ridge weekly retrain (NEEDS CRON — deploy once approved — v102 CONFIRMED ready)
