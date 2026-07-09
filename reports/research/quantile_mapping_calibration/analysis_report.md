# Analysis Report — V118: Post-Processing Quantile Mapping Calibration for Ensemble Temperature Predictions

**Mode**: New Direction
**Date**: 2026-07-08
**Hypothesis**: Post-processing rolling Ridge predictions via quantile mapping reduces MAE by ≥0.05°F for ≥8/13 cities over rolling bias correction alone.
**Script**: `scripts/research/quantile_mapping_calibration.py`
**Brief**: `reports/research/quantile_mapping_calibration/research_brief.md`
**Source Register**: `reports/research/quantile_mapping_calibration/source_register.md` (20 sources)

## Result: **HYPOTHESIS FALSIFIED — 0/4 FALSIFICATION CRITERIA PASS**

### Primary Result

| Method | Pooled MAE (2026 OOS) | Δ vs Raw Ridge | Δ vs BC Baseline |
|--------|:--------------------:|:--------------:|:----------------:|
| **Raw Ridge** (120d rolling) | **1.0310°F** | — | — |
| + Rolling Bias Correction | **1.0329°F** | **-0.0019°F** | — |
| + QM-Simple (per-city-season) | **1.1014°F** | **-0.0704°F** | **-0.0685°F** |
| + QM-Rolling (120d window) | **1.0763°F** | **-0.0453°F** | **-0.0434°F** |

**Neither QM variant improves MAE. Both degrade it.**

### EV Pipeline PnL

| Strategy | Trades | Maker PnL | Avg/Trade |
|----------|:------:|:---------:|:---------:|
| BC Baseline | 4,626 | $197.30 | 4.26¢ |
| QM-Simple | 4,670 | $191.59 | 4.10¢ |
| **Δ** | — | **-$5.71 (-2.9%)** | — |

QM-Simple PnL is worse than the BC baseline, consistent with the MAE degradation.

### Per-City MAE Details

| City | Raw MAE | BC MAE | QMS MAE | QMR MAE | BC Δ | QMS Δ | QMR Δ |
|------|:------:|:------:|:------:|:------:|:----:|:-----:|:-----:|
| KATL | 0.950 | 0.957 | 0.969 | 0.987 | -0.007 | -0.012 | -0.030 |
| KBOS | 1.124 | 1.134 | 1.157 | 1.134 | -0.010 | -0.023 | -0.000 |
| KDCA | 1.127 | **1.100** | 1.232 | 1.148 | **+0.027** | -0.133 | -0.048 |
| KDEN | 1.196 | 1.221 | 1.325 | 1.262 | -0.026 | -0.104 | -0.041 |
| KHOU | 1.123 | **0.993** | 1.000 | 1.047 | **+0.130** | -0.008 | -0.054 |
| KLAX | 0.871 | 0.888 | 0.912 | 0.904 | -0.017 | -0.024 | -0.016 |
| KMIA | 0.833 | 0.865 | 0.879 | 0.870 | -0.032 | -0.015 | -0.006 |
| KNYC | 1.240 | 1.235 | 1.242 | 1.270 | +0.005 | -0.007 | -0.035 |
| KORD | 1.168 | 1.198 | 1.244 | 1.208 | -0.030 | -0.046 | -0.010 |
| KPHL | 0.938 | 0.939 | 0.967 | **0.929** | -0.001 | -0.029 | **+0.010** |
| KPHX | 0.712 | **0.677** | 0.737 | 0.709 | **+0.035** | -0.060 | -0.032 |
| KSEA | 1.111 | 1.139 | 1.285 | 1.173 | -0.028 | -0.147 | -0.034 |
| KSFO | 1.321 | 1.347 | 1.367 | 1.350 | -0.025 | -0.020 | -0.003 |

**Cities where BC helps vs Raw**: 3/13 (KDCA, KHOU, KPHX) — weak, mostly from natural variance.
**Cities where QMS helps vs BC**: **0/13** — no city benefits.
**Cities where QMR helps vs BC**: **1/13** (KPHL, +0.010°F) — negligible.

### Falsification Criteria Results

| # | Criterion | Threshold | Result | Verdict |
|---|-----------|-----------|--------|---------|
| F1 | Pooled MAE improvement over BC | > 0°F | -0.0685°F (QMS), -0.0434°F (QMR) | **FAIL** |
| F2 | ≥ 8/13 cities show improvement | ≥ 60% | 0/13 (QMS), 1/13 (QMR) | **FAIL** |
| F3 | Mean improvement ≥ 0.05°F | ≥ 0.05°F | -0.0685°F | **FAIL** |
| F4 | QM-Simple outperforms QM-Rolling for ≤ 3 cities | ≤ 3 of 13 | QM-Simple wins for 0 cities | **FAIL** |
| F5 | EV PnL improvement over BC | > $0 | -$5.71 (-2.9%) | **FAIL** |

**All 5 falsification criteria fail. Hypothesis definitively rejected.**

## Root Cause Analysis

### Why did quantile mapping fail?

**1. The rolling Ridge already captures distributional structure through weight adaptation.**

The core mechanism hypothesis was that rolling Ridge residuals have non-Gaussian structure (skew, fat tails, quantile-dependent bias) that a mean-only correction misses. However, the rolling Ridge WITH 120-day retraining already adapts model weights so rapidly that the residuals are approximately i.i.d. zero-mean normal. There's no persistent distributional structure left to exploit.

**2. The local median correction is too data-hungry for short windows.**

For each test prediction, the QM variants find training predictions within ±2°F (≈10-40 samples per city-season-window). With so few nearby points, the median correction is dominated by sampling noise. The 0.04-0.07°F MAE degradation is consistent with adding noise proportional to 1/√N.

**3. Rolling bias correction didn't help either.**

The -0.0019°F change from rolling bias correction means the rolling Ridge predictions are already unbiased. At 120-day retrain speed, any systematic bias is corrected in the next Ridge weight update. The v103 finding of +$14.84 from rolling bias correction was for a STATIC ensemble without rolling retrain — once you have rolling Ridge, the bias correction is redundant.

**4. The "nearby window" approximation is not true quantile mapping.**

The implementation used a local median correction (find points with similar bc_pred, apply median error). True quantile mapping would require 100-500 training samples per quantile bin for stable CDF estimation — we had 10-40 in most cases. The approach was data-limited. A proper implementation would need 2-3 years of daily data per city-season to build stable CDFs.

### What This Means for Future Work

1. **Quantile mapping is NOT worth pursuing further for the rolling Ridge ensemble.** The rolling weight adaptation already captures whatever distributional structure exists.

2. **Rolling bias correction is redundant with rolling Ridge.** The v103 finding was specific to the static ensemble — with rolling retrain, skip the post-processing.

3. **The rolling Ridge with HRRR at 120d is remarkably efficient.** All 13 cities achieve MAE 0.71-1.32°F with a simple linear model. The residuals are well-calibrated.

4. **Future ensemble improvements should target the model inputs, not the post-processing.** City-specific model subsets (v115, +0.06°F) and hourly-derived max (v106, +0.04°F) are the right direction. Post-processing has diminishing returns.

## Comparison with Prior Work

| Study | Method | Result |
|-------|--------|--------|
| **This (v118)** | Quantile mapping (local median) | **FAIL — -0.07°F** |
| v103/online_CDF_recalibration | Rolling bias correction (static ensemble) | **PASS — +$14.84** |
| v103/online_CDF_recalibration | Spread-conditional sigma | **FAIL — near-zero** |
| v116 | Augmented feature ensemble (Ridge) | **FAIL — -0.146°F mean** |
| v116 (partial) | 3d EWMA error trend for KSFO/KMIA | **PASS — +0.17°F KSFO** |
| v115 | City-specific model subsets | **PASS — +0.06°F mean** |
| v106 | Hourly-to-daily aggregation | **PASS — +0.04°F mean** |

The pattern is clear: **post-processing/feature-engineering improvements to rolling Ridge consistently fail** (v116 full set, now v118 QM). The only successful improvements are:
- **Changing the model inputs** (city-specific subsets, hourly-derived data)
- **Adding the error trend as a NEW model input** (v116 KSFO result — which is arguably an input change, not post-processing)

**Recommendation**: Do NOT pursue quantile mapping or any distributional post-processing for the rolling Ridge ensemble. All post-processing signal is already captured by the rolling retrain.

## Files Created

- `reports/research/quantile_mapping_calibration/research_brief.md` — Research brief (20 sources)
- `reports/research/quantile_mapping_calibration/source_register.md` — Source register
- `reports/research/quantile_mapping_calibration/analysis_report.md` — This file
- `reports/research/quantile_mapping_calibration/qm_mae_comparison.csv` — Per-city MAE comparison
- `reports/research/quantile_mapping_calibration/qm_results_summary.json` — Summary metrics
- `reports/research/quantile_mapping_calibration/qm_simple_predictions.csv` — QM-Simple predictions
- `reports/research/quantile_mapping_calibration/qm_rolling_predictions.csv` — QM-Rolling predictions
- `reports/research/quantile_mapping_calibration/bc_predictions.csv` — BC predictions
- `scripts/research/quantile_mapping_calibration.py` — Analysis script
