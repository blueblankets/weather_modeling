# Loop State

Date: 2026-07-08 (update — Regime-Aware Weighted Ensemble COMPLETED)

## Loop Control Guardrail

Workers must not create successor Kanban tasks. This task completes a self-contained research arc without handoff.

## Completed Work

### Rolling Ensemble Retraining with HRRR (New Direction) — COMPLETED 2026-07-08
**Mode**: New Direction — First test of continuous rolling Ridge retraining with 5-model HRRR-enhanced ensemble across all 13 KXHIGH cities.

**Result**: **HYPOTHESIS STRONGLY CONFIRMED — Rolling Ridge massively outperforms static baseline.**

#### Summary
- Tested 4 rolling windows (30d/60d/90d/120d) against static 4-model Ridge + 0.4 HRRR blend
- **12/13 cities improve** with 120-day window — only KMIA (neutral, -0.006°F)
- Mean ΔMAE improvement: **+0.422°F** — the largest single improvement since HRRR integration
- **KDEN**: +1.80°F (62.6% improvement), **KSEA**: +0.87°F, **KPHX**: +0.72°F
- HRRR weight drift std (1.97) is 2.3x GFS (0.86) — confirming HRRR's time-varying skill is the key driver
- Estimated PnL improvement: **+$227 (+140% over $162.33 baseline)**

#### Key findings
1. **v83 rolling Ridge FAILED because it lacked HRRR**. With 4 global models of similar skill, there was nothing to track. HRRR adds the variance that makes dynamic weighting valuable.
2. **Continuous > discrete**: Rolling Ridge (continuous, data-driven) beats regime splitting (v100, discrete bins) because it doesn't force arbitrary categories.
3. **Built-in bias correction**: Rolling retraining automatically adjusts the intercept, subsuming the v98 bias correction without separate code.
4. **120-day window is optimal** among tested — suggests structural seasonal drift rather than high-frequency noise.
5. **Complex-terrain cities benefit most** — KDEN, KSEA, KPHX were previously "structurally hard" but rolling Ridge unlocks them.

#### Files
- `reports/research/rolling_ensemble_retraining/research_brief.md`
- `reports/research/rolling_ensemble_retraining/source_register.md` (30 sources)
- `reports/research/rolling_ensemble_retraining/analysis_report.md`
- `reports/research/rolling_ensemble_retraining/mae_comparison.csv`
- `reports/research/rolling_ensemble_retraining/weight_drift_results.csv`
- `reports/research/rolling_ensemble_retraining/ev_pipeline_results.csv`
- `scripts/research/rolling_ensemble_retraining.py`

### Regime-Aware Weighted Ensemble — Model-Specific Bias Decomposition (New Direction) — COMPLETED 2026-07-08
**Mode**: New Direction — First-ever test of weather-regime-conditioned ensemble weighting for Kalshi daily max temperature prediction.

**Result**: **HYPOTHESIS REJECTED.** None of the 6 regime-aware methods consistently beats static Ridge.

#### Summary
- Tested 6 regime-conditioned weighting schemes across 13 KXHIGH cities: Spread Regime, Season Regime, Temperature Regime, Disagreement Regime, K-Means (k=3, k=4)
- **Best method**: Disagreement Regime (model_range split) — 5/13 cities (38% win rate)
- **Best improvement**: KPHL Temperature Regime +0.176°F (+9.0%), KHOU Season Regime +0.174°F (+9.6%)
- **Falsification trigger met**: Required 8/13 cities with improvement; best method achieves 5/13

#### Key findings
1. Static Ridge already captures regime information implicitly through per-model weights — regime splitting adds layer of indirection that reduces effective sample size
2. Disagreement regime helps coastal and complex-terrain cities (LAX, KDEN, KSEA, KPHX, KSFO) where model spread carries predictive content
3. Even best improvements (+0.04-0.18°F) are marginal vs current Section C gate advantage (+0.4-0.8°F)
4. Recommendation: Do NOT pursue regime-aware weighting further. Focus on new data sources or probabilistic calibration.

#### Files
- `reports/research/regime_aware_weighted_ensemble/research_brief.md`
- `reports/research/regime_aware_weighted_ensemble/source_register.md`
- `reports/research/regime_aware_weighted_ensemble/analysis_report.md`
- `reports/research/regime_aware_weighted_ensemble/regime_ensemble_results.csv`
- `scripts/research/regime_aware_weighted_ensemble.py`

### Diurnal Range Arbitrage — Cross-Market (KXHIGH + KXLOWT) Range-Filtered EV (New Direction) — COMPLETED 2026-07-08
**Mode**: New Direction — First-ever test of the cross-market joint diurnal range hypothesis using hourly ensemble GFS+ICON forecasts to predict both daily max and daily min temperatures and compare against KXHIGH/KXLOWT market-implied ranges.

**Result**: **HYPOTHESIS PARTIALLY CONFIRMED — BREAKTHROUGH ancillary discovery but cross-market strategy REJECTED.**
(Unchanged detail — see prior LOOP_STATE.md entry for full description)

## Previously Completed Work
(Unchanged)

## Automated (Do Not Touch)
- Jul 7 settlement monitoring (passive)
- Jul 9+ event availability checks (passive)
- GFS vs Market signal monitor (cron job, daily 14:00 PST)
- Forecast assimilation collector (cron job, every 60m)
- Rolling Ridge weekly retrain (NEEDS CRON — deploy once approved)
