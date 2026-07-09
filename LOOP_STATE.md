# Loop State

Date: 2026-07-08 (update — v120: Intraday Ensemble Forecast Convergence as Error Predictor — HYPOTHESIS FALSIFIED)

## Loop Control Guardrail

Workers must not create successor Kanban tasks. This task completes a self-contained research arc without handoff.

## Automated (Do Not Touch)
- Jul 7 settlement monitoring (passive)
- Jul 9+ event availability checks (passive)
- GFS vs Market signal monitor (cron job, daily 14:00 PST)
- Forecast assimilation collector (cron job, every 60m)
- Rolling Ridge weekly retrain (NEEDS CRON — deploy once approved — v102 CONFIRMED ready)

## Completed Work

### v120: Intraday Ensemble Forecast Convergence as Predictor of Prediction Error (New Direction) — HYPOTHESIS FALSIFIED 2026-07-08

**Mode**: New Direction — First systematic test of whether the intraday trajectory of model forecast convergence/divergence (using hourly GFS/ICON/GEM ensemble data) predicts the ensemble's final prediction error for KXHIGH max-temperature events across all 13 core cities. Used 5,148 event-date pairs with hourly convergence metrics over T-48h to T-24h windows.

**Result**: **ALL 3 PRIMARY FALSIFICATION CRITERIA FAIL.** The global hypothesis is falsified. However, **2 city-specific sub-signals are deployable** (KSFO divergence→error, KSFO directional bias, KHOU convergence→lower error).

#### Key findings
1. **F1 (Correlation) FAIL**: Only 2/12 core cities have |r|>0.10 for spread_trend_12h vs abs_error (KSFO r=+0.1656, KMIA r=+0.1265). Mean |r|=0.0522. The 3-model ensemble provides too few members for reliable spread-skill relationship at intraday scale.
2. **F2 (Directional PnL) FAIL**: Paradoxically, CONVERGING events have HIGHER abs_error (1.606°F) than NEUTRAL (1.371°F) — the opposite of the hypothesis. "Convergent bias": all three models agree on the wrong answer in challenging regimes.
3. **F3 (Orthogonality) FAIL**: Only KSFO exceeds the 0.02 ΔR² threshold (+0.0705). KMIA (+0.0526) and KSEA (+0.0344) notable but below threshold.
4. **KSFO breakout**: Q4(div) abs_err=2.493°F vs Q1(conv)=1.685°F — a +0.808°F delta (p=0.0008). Strongest in summer marine layer months. KSFO model trend→error r=+0.3347 (p<0.0001): when both GFS+ICON cool, ensemble overpredicts by -1.72°F.
5. **KHOU convergence→lower error**: CONVERGING abs_err=1.070°F vs NEUTRAL 1.376°F (-0.306°F improvement). The one city where the mechanism works in the hypothesized direction.

#### Recommendation
- **Do NOT deploy global convergence overlay** — the pooled signal is anti-predictive.
- **Deploy KSFO divergence filter**: when spread_trend_12h > 0.05, reduce KSFO trade size by 50% or skip (avoids worst-performing 25% of events).
- **Deploy KSFO directional bias**: when both GFS+ICON 12h trends are negative (cooling), the ensemble overpredicts by -1.72°F — usable as delta_mu overlay.
- **Do NOT pursue intraday convergence as global research direction** — 3-model ensemble insufficient for reliable spread-skill relationship. Revisit if EPS/SREF data becomes available.

#### Files
- `scripts/research/intraday_convergence_error_prediction.py`
- `scripts/research/intraday_convergence_deep_analysis.py`
- `reports/research/intraday_convergence_error_prediction/research_brief.md` (18 sources)
- `reports/research/intraday_convergence_error_prediction/source_register.md` (18 sources)
- `reports/research/intraday_convergence_error_prediction/analysis_report.md`
- `reports/research/intraday_convergence_error_prediction/convergence_raw_data.csv` (5,148 events)
- `reports/research/intraday_convergence_error_prediction/convergence_by_city.csv`
- `reports/research/intraday_convergence_error_prediction/per_city_regime_analysis.csv`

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
