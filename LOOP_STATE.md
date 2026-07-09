# Loop State

Date: 2026-07-08 (update — v116: Augmented Feature Ensemble for City-Specific Ridge Prediction)

## Loop Control Guardrail

Workers must not create successor Kanban tasks. This task completes a self-contained research arc without handoff.

## Completed Work

### v116: Augmented Feature Ensemble — Adding Bias-Correction and Regime Features (New Direction) — NOT CONFIRMED 2026-07-08

**Mode**: New Direction — First systematic test of augmenting Ridge regression features (beyond raw model temperatures) with explicit bias-correction and regime-aware variables (month, model spread, 3d error trend, HRRR deviation, model agreement) for KXHIGH max-temp ensemble prediction across 13 cities.

**Result**: **MAIN HYPOTHESIS NOT CONFIRMED — Full augmented feature set degrades performance 12/13 cities (mean -0.146°F). However, H3 (Error Trend) shows genuine signal: KSFO +0.170°F (+9.8%), KMIA +0.048°F (+5.2%).**

#### Key findings
1. **H1 (Month Features) REJECTED — actively harmful for all 13 cities.** Month sin/cos encoding overfits to seasonal patterns within 120-day training windows (worst: KNYC -57.1%, KPHL -21.7%). Rolling Ridge already captures seasonal shifts through sample selection.
2. **H2 (Model Spread) — weak positive for KBOS (+0.036°F) but negative overall (4/13 cities improve).** Model spread is already implicitly captured by Ridge model weights.
3. **H3 (Error Trend) — PARTIALLY CONFIRMED: KSFO +0.170°F (+9.8%), KMIA +0.048°F (+5.2%).** Cities with high error autocorrelation (KSFO lag-1 = 0.22-0.38) benefit from 3-day EWMA error trend. The feature is orthogonal to rolling Ridge (rolling adapts model weights; error trend captures day-to-day persistence).
4. **H4 (HRRR Deviation) — weak, KBOS +0.027°F but marine-layer hypothesis not confirmed.** HRRR deviation collinear with HRRR_f feature.
5. **Full augmented set fails** due to feature competition in Ridge with limited training data (120 days × 10+ features = ~12 samples/feature) and multicollinearity among engineered features.

#### False positive mechanism
The core insight: adding engineered features to Ridge creates **feature weight dilution** — the uninformative features (month, model_agreement) absorb coefficient mass that should go to the primary model-temperature features. With 10 features and 120 training samples, the Ridge regularization (α=1.0) is insufficient to prevent this. Rolling Ridge succeeds because it keeps the feature set minimal (5 model temps) and adapts through sample selection, not feature engineering.

#### Recommendation
- **Do NOT deploy full augmented feature set.**
- **Add 3-day EWMA error trend to KSFO rolling Ridge** (~+0.17°F MAE improvement, free feature).
- **Consider 3d EWMA for KMIA rolling Ridge** (~+0.05°F improvement).
- The vertical direction (bias-correction features) produced one actionable finding: KSFO error persistence. A dedicated KSFO-specific analysis with multi-day error features may yield further improvement.

#### Files
- `reports/research/augmented_feature_ensemble/research_brief.md` (15 sources)
- `reports/research/augmented_feature_ensemble/source_register.md` (15 sources)
- `reports/research/augmented_feature_ensemble/analysis_report.md`
- `reports/research/augmented_feature_ensemble/mae_comparison.csv`
- `reports/research/augmented_feature_ensemble/spread_conditional_mae.csv`
- `reports/research/augmented_feature_ensemble/feature_importance.csv`
- `reports/research/augmented_feature_ensemble/summary_results.json`
- `scripts/research/augmented_feature_ensemble.py` (new)

### v115: Per-Model Subset Selection for City-Specific Ensemble Optimization (New Direction) — HYPOTHESIS CONFIRMED 2026-07-08
...

### v114: Market Microstructure Features for Delta_mu Prediction (New Direction) — PARTIALLY CONFIRMED 2026-07-08
...

### v113: Meteorological-Context Extension to 7 Core Cities (Prior Strategy Refinement) — HYPOTHESIS CONFIRMED 2026-07-08
...

### v112: Meteorological-Context-Aware Error Prediction (New Direction) — PARTIALLY CONFIRMED 2026-07-08
...

## Automated (Do Not Touch)
- Jul 7 settlement monitoring (passive)
- Jul 9+ event availability checks (passive)
- GFS vs Market signal monitor (cron job, daily 14:00 PST)
- Forecast assimilation collector (cron job, every 60m)
- Rolling Ridge weekly retrain (NEEDS CRON — deploy once approved — v102 CONFIRMED ready)
