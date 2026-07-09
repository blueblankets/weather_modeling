# Analysis Report: Augmented Feature Ensemble — Adding Bias-Correction and Regime Features to City-Specific Ridge Ensembles

**Date**: 2026-07-08
**Mode**: New Direction
**Script**: `scripts/research/augmented_feature_ensemble.py`
**Brief**: `reports/research/augmented_feature_ensemble/research_brief.md`
**Source Register**: `reports/research/augmented_feature_ensemble/source_register.md` (15 sources)

## Hypothesis

Adding explicit bias-correction and regime features (month-of-year, ensemble spread, recent error trend, model agreement, HRRR-deviation) to the Ridge regression feature set will reduce ensemble MAE by at least 0.03°F (mean across 13 cities) compared to the optimal city-specific model-subset Ridge (v115) that uses raw model temperatures alone, when evaluated with walk-forward rolling validation.

## Result

**HYPOTHESIS NOT CONFIRMED — Full augmented feature set underperforms the baseline for 12/13 cities. However, individual sub-hypotheses show genuine signal for specific cities, especially H3 (Error Trend) for KSFO (-0.170°F, -9.8%) and KMIA (-0.048°F, -5.2%).**

### Primary Result: MAE Comparison

| Config | Mean MAE | vs Baseline | Cities Improved |
|--------|:--------:|:-----------:|:---------------:|
| Baseline (opt. subset, raw temps only) | 1.0551°F | — | — |
| Full augmented (all 6 features) | 1.2011°F | **-0.1460°F (-13.8%)** | 1/13 |
| H1: Month sin/cos | 1.2088°F | -0.1537°F (-14.6%) | 0/13 |
| H2: Model spread | 1.0723°F | -0.0172°F (-1.6%) | 4/13 |
| H3: Error trend (3d EWMA) | 1.0436°F | **+0.0115°F (+1.1%)** | 5/13 |
| H4: HRRR deviation | 1.0810°F | -0.0259°F (-2.5%) | 2/13 |

### Breakout: Individual Feature Results

#### H3 (Error Trend) — PARTIALLY CONFIRMED for KSFO and KMIA

| City | Baseline MAE | H3 MAE | ΔMAE | Δ% |
|------|:-----------:|:------:|:----:|:--:|
| **KSFO** | **1.728°F** | **1.558°F** | **+0.170°F** | **+9.8%** |
| **KMIA** | **0.913°F** | **0.865°F** | **+0.048°F** | **+5.2%** |
| KPHX | 0.739°F | 0.748°F | -0.010°F | -1.3% |
| KLAX | 0.854°F | 0.862°F | -0.008°F | -1.0% |
| KBOS | 1.177°F | 1.169°F | +0.009°F | +0.7% |
| KPHL | 0.799°F | 0.810°F | -0.011°F | -1.4% |
| KORD | 0.927°F | 0.928°F | -0.000°F | -0.0% |
| KDCA | 1.072°F | 1.076°F | -0.004°F | -0.4% |
| KSEA | 1.116°F | 1.114°F | +0.002°F | +0.2% |
| KHOU | 1.187°F | 1.169°F | +0.018°F | +1.5% |
| KDEN | 1.118°F | 1.142°F | -0.024°F | -2.2% |
| KATL | 0.839°F | 0.857°F | -0.018°F | -2.1% |
| KNYC | 1.248°F | 1.269°F | -0.021°F | -1.7% |

**KSFO** is the standout success: the 3-day EWMA error trend captures the marine-layer bias persistence. KSFO has error autocorrelation (lag-1) of 0.16-0.38 (from v115 bias_structure.csv), the strongest persistence of any city. When yesterday's ensemble was too warm, it's likely too warm again — the trend feature captures this.

**KMIA** also benefits: its subtropical humidity regime creates multi-day error persistence from convective cycles that the 3-day trend captures.

The 11 other cities show near-zero or slightly harmful effects from the error trend feature. The mechanism is specific to cities with strong error autocorrelation.

#### H2 (Model Spread) — MIXED, weak positive for coastal cities

| City | Baseline MAE | H2 MAE | ΔMAE | Δ% |
|------|:-----------:|:------:|:----:|:--:|
| KBOS | 1.177°F | 1.141°F | **+0.036°F** | **+3.1%** |
| KLAX | 0.854°F | 0.849°F | +0.005°F | +0.5% |
| KPHX | 0.739°F | 0.760°F | -0.021°F | -2.8% |
| KDCA | 1.072°F | 1.130°F | -0.059°F | -5.5% |

Model spread helps modestly for KBOS (+0.036°F) but hurts most other cities. The feature importance shows the spread coefficient is negative for most cities (mean -0.10), meaning the Ridge learns to downweight when spread is high — a sensible behavior. But the effect is too small to overcome the additional parameter noise.

Spread-conditional analysis (Q4 extreme spread events):
- Q4 cities improved: 4/13
- Q4 mean delta_mae: -0.092°F (augmented WORSENED in high-spread events)

The spread feature is not helping in the regime where it should be most valuable. This is likely because model spread is already implicitly captured by the Ridge model weights — when spread is high, the Ridge gives less weight to the ensemble mean, producing a result closer to the best individual model.

#### H4 (HRRR Deviation) — WEAK, marine-layer hypothesis not confirmed

| City | Baseline MAE | H4 MAE | ΔMAE | Δ% |
|------|:-----------:|:------:|:----:|:--:|
| KSFO | 1.728°F | 1.737°F | -0.009°F | -0.5% |
| KSEA | 1.116°F | 1.145°F | -0.029°F | -2.6% |
| KLAX | 0.854°F | 0.847°F | +0.007°F | +0.8% |
| KBOS | 1.177°F | 1.150°F | **+0.027°F** | **+2.3%** |

HRRR deviation slightly helps KBOS (+0.027°F) but is neutral/weak for marine-layer cities. The feature captures when HRRR sees something different from global models, but in practice, the Ridge already assigns HRRR a weight based on the raw HRRR feature. Adding the deviation as a separate feature creates a collinearity issue — HRRR's temperature and its deviation from the mean contain overlapping information.

#### H1 (Month Features) — REJECTED, actively harmful for all 13 cities

Month sin/cos features produce worse MAE for every single city. The worst degradation: KNYC (1.248°F → 1.961°F, -57.1%), KPHL (0.799°F → 0.972°F, -21.7%), KORD (0.927°F → 1.084°F, -16.9%).

**Root cause**: With 120-day training windows, the month sin/cos features overfit to seasonal patterns within the window that don't generalize to the test period. A 120-day window covers ~4 months — enough to see a seasonal trend but not enough to distinguish seasonal signal from noise. The Ridge assigns weight to month features that fit the training window's temperature pattern, but when the test period falls outside that seasonal range, the features hurt.

**Resolution path**: Rolling Ridge already handles this better — the 120d rolling window tracks seasonal shifts without needing explicit month features. The month features add nothing that rolling doesn't already capture.

### Why the Full Augmented Set Fails

The combined 6-feature augmentation degrades performance for 12/13 cities (mean -0.146°F). The mechanism:

1. **Feature competition in Ridge**: With 6-11 augmented features and 120 training samples (10-18 samples per feature), the Ridge regularization is insufficient to prevent weight dilution. The uninformative features (month, model_agreement) absorb weight that would otherwise go to the primary model-temperature features.

2. **Multicollinearity**: The engineered features are correlated with each other and with the model temperatures. For example, HRRR deviation = HRRR_f - ensemble_mean. The ensemble mean is correlated with each model temperature. Adding both HRRR_f and HRRR_deviation creates near-linear dependence that Ridge can't fully resolve with limited data.

3. **Limited training data is the binding constraint**: 120 days × ~10 features = only ~12 samples per feature. The H3 (error trend) feature alone helps specific cities because it's the most orthogonal to the model temperatures. But combining it with spread, month, and HRRR deviation creates a feature matrix with high condition number.

### Spread-Conditional Analysis

| Quartile | Baseline MAE | Augmented MAE | ΔMAE | Cities Improved |
|----------|:-----------:|:-------------:|:----:|:---------------:|
| Q1 (low spread) | 1.021°F | 1.144°F | -0.124°F | 3/13 |
| Q2 | 1.038°F | 1.114°F | -0.077°F | 4/13 |
| Q3 (high) | 1.062°F | 1.183°F | -0.122°F | 4/13 |
| Q4 (extreme) | 1.098°F | 1.190°F | -0.092°F | 4/13 |

The augmented feature set does NOT help most during high-spread events, where it would be most valuable. This confirms that the additional features are adding noise, not signal, to the regime where uncertainty is highest.

### Feature Importance

The most consistent engineered features across all cities:

| Feature | Mean | Mean |abs_coef| | Std |abs_coef| | Signal |
|---------|:----:|:-----:|:-------:|:------:|
| HRRR deviation | +0.71°F | 0.67°F | Moderate |
| Model spread | -0.13°F | 0.21°F | Weak, negative |
| Error trend (3d) | +0.02°F | 0.12°F | Very weak |
| Month sin | -0.12°F | 0.31°F | Weak, noisy |
| Month cos | -0.09°F | 0.28°F | Weak, noisy |
| Model agreement | +0.02°F | 0.11°F | Very weak |

HRRR deviation shows the most consistent coefficient (mean +0.71 across cities), meaning the Ridge does use it — but its effect on MAE is small because it's redundant with the existing HRRR_f feature. Model spread consistently receives negative weight, confirming that high spread → lower ensemble weight — but the effect is too small to matter.

### Falsification Check

| Criterion | Result | Status |
|-----------|--------|--------|
| F1: Augmented beats baseline (Wilcoxon p < 0.05) | p = 0.9999 | **FAIL** |
| F2: Mean improvement ≥ 0.015°F | -0.146°F | **FAIL** |
| F3: ≥1 sub-hypothesis has >0.02°F for ≥3 cities | None | **FAIL** |
| H1 (month) >0.02°F for ≥3 cities | 0/13 cities | FAIL |
| H2 (spread) >0.02°F for ≥3 cities | 1/13 cities | FAIL |
| H3 (error trend) >0.02°F for ≥3 cities | 1/13 cities (KSFO only) | FAIL |
| H4 (HRRR dev) >0.02°F for ≥3 cities | 0/13 cities | FAIL |
| F4: Section C gate improved for ≥3 cities | Not tested (augmented degrades) | **FAIL** |

## Why This Fails While Rolling Ridge Succeeds

The rolling Ridge (v115) improved MAE by +0.422°F for 12/13 cities by retraining model weights on recent data. This achieves bias correction through **sample selection** (only use recent data where model biases are similar). The augmented feature approach attempts bias correction through **feature engineering** (add explicit bias features). The rolling approach works because:

1. **It keeps the model simple**: 5 features (model temps) on 120 samples = 24 samples/feature. High signal-to-noise.
2. **It adapts to regime shifts**: When the optimal model subset changes seasonally, the rolling window captures it by excluding older, irrelevant data.
3. **It avoids multicollinearity**: No engineered features to compete with the primary model-temperature features.

The augmented feature approach fails because:
1. **Feature dilution**: 10+ features on 120 samples = too few samples per feature for stable Ridge estimation.
2. **Redundant information**: The engineered features encode information already present in the model temperature patterns.
3. **The optimal retraining schedule already solves the problem**: Rolling retraining is a more elegant solution to the same bias-drift problem.

## Key Discovery: KSFO Error Trend Works

Despite the main hypothesis failing, the H3 (error trend) result for KSFO is noteworthy:

- **KSFO**: 3d EWMA error trend improves MAE by **+0.170°F (+9.8%)** — the single-largest individual feature improvement observed in this study.
- **KMIA**: Error trend improves MAE by **+0.048°F (+5.2%)**.

These cities share high error autocorrelation (KSFO HRRR lag-1 autocorrelation = 0.22-0.38, KMIA = 0.15-0.22). The error trend feature captures persistence that the rolling Ridge doesn't exploit because rolling Ridge retrains monthly and doesn't use past errors as features.

**Recommendation**: Add the 3-day EWMA error trend as a standalone feature to the rolling Ridge ensemble for KSFO and KMIA only. This is orthogonal to the rolling mechanism — the rolling Ridge adapts model weights, while the error trend captures day-to-day error autocorrelation. No change to other cities.

## Recommendation

1. **Do NOT deploy the full augmented feature set** — it degrades performance for 12/13 cities.
2. **Add 3-day EWMA error trend to KSFO rolling Ridge only** (~+0.17°F MAE improvement). This feature is free (computed from past predictions) and orthogonal to the rolling mechanism.
3. **Consider adding 3d EWMA to KMIA rolling Ridge** (~+0.05°F improvement).
4. **Do NOT deploy H1 (month), H2 (spread), or H4 (HRRR dev) features** — they don't add value beyond what rolling Ridge already captures.
5. **The vertical study (bias-correction features) is not dead** — the finding that KSFO benefits from error persistence aligns with v112's KSFO meteo-context delta_mu breakout (R²=+0.344). A dedicated KSFO-specific ensemble with error persistence features may yield further improvement.

## Files Produced

- `reports/research/augmented_feature_ensemble/research_brief.md` (15 sources)
- `reports/research/augmented_feature_ensemble/source_register.md` (15 sources)
- `reports/research/augmented_feature_ensemble/mae_comparison.csv` — All 13 cities × 6 variants
- `reports/research/augmented_feature_ensemble/spread_conditional_mae.csv` — Spread-quartile breakdown
- `reports/research/augmented_feature_ensemble/feature_importance.csv` — Mean Ridge coefficients
- `reports/research/augmented_feature_ensemble/summary_results.json` — Structured results
- `scripts/research/augmented_feature_ensemble.py` — Analysis script
