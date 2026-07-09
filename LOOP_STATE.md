# Loop State

Date: 2026-07-08 (update — v117: City-Specific Model Subset EV Pipeline Implementation)

## Loop Control Guardrail

Workers must not create successor Kanban tasks. This task completes a self-contained research arc without handoff.

## Completed Work

### v117: City-Specific Model Subset EV Pipeline Implementation (Prior Strategy Refinement) — HYPOTHESIS CONFIRMED 2026-07-08

**Mode**: Prior Strategy Refinement — Implemented v115-confirmed city-specific optimal model subsets into the EV pipeline and validated at the PnL level.

**Result**: **ALL 4 FALSIFICATION CRITERIA PASS — Pooled maker PnL +$16.18 (+14.6%), 10/13 cities improve (77%).**

#### Key findings
1. **KDEN breakout (+$4.84, +43.4%)** — ECMWF IFS04 + HRRR only drops 4 harmful global models for Denver's complex terrain.
2. **KSFO breakout (+$4.50, +51.8%)** — GFS + GEM + HRRR (+51.8%) confirms marine-layer bias cancellation mechanism.
3. **KHOU degradation (-$3.55)** — Dropping ECMWF IFS04 for Houston was wrong; re-test with ECMWF included.
4. **KMDW degradation (-$2.89)** — Lake-effect Chicago needs Ridge-weighted coefficients, not equal-weight.
5. **MAE→PnL elasticity is ~$271/°F** (half the previously assumed $539/°F), confirming linear overestimation for small MAE improvements.

#### Recommendation
- **DEPLOY** city-specific subsets as zero-cost config change
- **RE-TEST** KHOU with ECMWF IFS04
- **ADD** 3d EWMA error trend for KSFO and KMIA (from v116)
- **NEXT**: Ridge-weighted subset integration using rolling Ridge framework

#### Files
- `reports/research/city_subset_ev_implementation/research_brief.md` (10 sources)
- `reports/research/city_subset_ev_implementation/source_register.md` (10 sources)
- `reports/research/city_subset_ev_implementation/analysis_report.md`
- `reports/research/city_subset_ev_implementation/per_city_comparison.csv`
- `reports/research/city_subset_ev_implementation/comparison_summary.json`
- `scripts/research/ev_pipeline_city_subset.py` (new)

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
