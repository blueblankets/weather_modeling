# Loop State

Date: 2026-07-08 (update — v119: ECDF vs Gaussian CDF for EV Pipeline — HYPOTHESIS CONFIRMED)

## Loop Control Guardrail

Workers must not create successor Kanban tasks. This task completes a self-contained research arc without handoff.

|## Completed Work
|
|### v119: Empirical CDF vs Gaussian CDF for EV Pipeline Bracket Selection (New Direction) — HYPOTHESIS CONFIRMED 2026-07-08
|
|**Mode**: New Direction — First test of replacing the Gaussian CDF (N(μ, σ)) with an empirical CDF (ECDF) from historical ensemble residuals for bracket-level EV estimation in the rolling Ridge (120d) EV pipeline.
|
|**Result**: **ALL 3 FALSIFICATION CRITERIA PASS — ECDF changes bracket selection for 49.4% of tradeable events, and produces +$59.64 (+50.0%) higher maker PnL than Gaussian CDF ($178.98 vs $119.35). 12/13 cities improve.**
|
|#### Key findings
|1. **ALL 13 cities have statistically significant non-normal residuals** (D'Agostino-Pearson p < 0.05). Only KSFO is borderline (p=0.012). KDEN has extreme non-normality (excess kurtosis=46.25). The prior informal assessment that rolling Ridge residuals are normal was wrong.
|2. **ECDF and Gaussian CDF choose different brackets for 49.4% of tradeable events** — far above the 5% threshold. The Gaussian assumption causes systematic bracket mis-selection.
|3. **Breakout cities**: KPHL +$13.19 (+170.7%), KLAX +$10.46 (+94.9%), KMIA +$8.57 (+131.6%), KPHX +$6.75 (+116.7%).
|4. **Only KORD degrades** (-$3.20, -18.6%), likely due to cold-temperature ECDF bins with small sample sizes.
|5. **This is the first EVER successful non-input change to the rolling Ridge EV pipeline.** Prior QM, augmented features, and spread-conditional sigma all failed. ECDF works because it captures skew and heavy tails that the Gaussian CDF cannot.
|6. **Zero-cost improvement**: uses existing residuals, no API calls, no retraining, ~50 lines of code.
|
|#### Recommendation
|- **DEPLOY** ECDF-based CDF in the EV pipeline. Estimated PnL increase: +$59.64 (+50.0%) over Gaussian CDF.
|- **KORD fallback**: Keep Gaussian CDF for KORD (or use broader temperature bins to increase ECDF sample sizes).
|- **Rebuild ECDF periodically** (monthly/quarterly) as model error distributions drift.
|
|#### Files
|- `scripts/research/ecdf_cdf_ev_comparison.py`
|- `reports/research/ecdf_cdf_ev_comparison/research_brief.md` (18 sources)
|- `reports/research/ecdf_cdf_ev_comparison/source_register.md` (18 sources)
|- `reports/research/ecdf_cdf_ev_comparison/analysis_report.md`
|- `reports/research/ecdf_cdf_ev_comparison/normality_test_results.csv`
|- `reports/research/ecdf_cdf_ev_comparison/ecdf_vs_gaussian_results.csv`
|- `reports/research/ecdf_cdf_ev_comparison/ranking_changes.csv`
|- `reports/research/ecdf_cdf_ev_comparison/per_city_comparison.csv`
|- `reports/research/ecdf_cdf_ev_comparison/comparison_summary.json`
|
|### v118: Quantile Mapping Calibration — Post-Processing Correction (New Direction) — HYPOTHESIS FALSIFIED 2026-07-08
(**unchanged — see prior LOOP_STATE**)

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
