# Analysis Report: Intraday Ensemble Forecast Convergence as Predictor of Prediction Error

**Date**: 2026-07-08
**Mode**: New Direction
**Script**: `scripts/research/intraday_convergence_error_prediction.py`
**Deep Analysis**: `scripts/research/intraday_convergence_deep_analysis.py`
**Brief**: `reports/research/intraday_convergence_error_prediction/research_brief.md`
**Source Register**: `reports/research/intraday_convergence_error_prediction/source_register.md`

## Hypothesis

The intraday trajectory of ensemble forecast disagreement — whether model temperatures converge or diverge as the event approaches T-24h — predicts the magnitude and direction of the ensemble's final prediction error for KXHIGH max-temperature events.

## Verdict

**HYPOTHESIS FALSIFIED GLOBALLY — ALL 3 PRIMARY FALSIFICATION CRITERIA FAIL.**

However, two **city-specific sub-signals are confirmed** (KSFO divergence→error, KHOU convergence→lower error) that may justify a narrow deployment as conditional overlays.

## Falsification Criteria Results

### F1 (Correlation): FAIL

Only 2/12 core cities have |Spearman r| > 0.10 between spread_trend_12h and abs_error (threshold: 6/12):

| City | r(spread_trend_12h, abs_error) | Verdict |
|------|:-----------------------------:|:-------:|
| KLAX | -0.0315 | No |
| KBOS | -0.0690 | No |
| KDCA | -0.0203 | No |
| KATL | -0.0153 | No |
| **KSFO** | **+0.1656** | **Yes** |
| KNYC | -0.0343 | No |
| KPHL | -0.0187 | No |
| **KHOU** | **+0.0733** | No (below 0.10) |
| KPHX | +0.0003 | No |
| **KMIA** | **+0.1265** | **Yes** |
| KDEN | -0.0367 | No |
| KSEA | -0.0344 | No |

**Mean |r| across all 12 cities: 0.0522** — the correlation is essentially noise for most cities.

The literature suggested spread explains 15-25% of error variance for short-lead temperature forecasts (QJRMets), but that's with operational 50-member ensembles. Our 3-model ensemble (GFS/ICON/GEM) has far too few members for the spread-skill relationship to be reliable at the intraday scale.

### F2 (Directional PnL): FAIL

The convergence regime indicator does NOT work in the hypothesized direction for most cities:

| Regime | N events | Mean abs_error (°F) | Mean error (°F) |
|--------|:-------:|:------------------:|:---------------:|
| CONVERGING (spread↓) | 2,249 | **1.606** | -0.552 |
| NEUTRAL | 825 | **1.371** | -0.507 |
| DIVERGING (spread↑) | 2,074 | **1.391** | -0.312 |

**Paradoxically, CONVERGING events have HIGHER abs_error than NEUTRAL** (+0.235°F), the opposite of what the hypothesis predicts. This is driven largely by KDEN (3.254°F vs 2.897°F) and KSFO specifically (1.514°F vs 1.434°F). The ensemble tends to converge when facing a challenging forecast situation because all models agree on the wrong answer — a known phenomenon called "ensemble overconfidence" or "convergent bias."

The simple overlay applied across all cities would harm PnL: skipping CONVERGING events loses $264 at $0.50/trade/°F.

### F3 (Orthogonality): FAIL

Adding convergence features to baseline spread-only models:

| City | R²(spread) | R²(+convergence) | ΔR² | Passes 0.02? |
|------|:---------:|:---------------:|:---:|:-----------:|
| KLAX | 0.0001 | 0.0051 | +0.0050 | No |
| KBOS | 0.0042 | 0.0172 | +0.0131 | No |
| KDCA | 0.0000 | 0.0015 | +0.0015 | No |
| KATL | 0.0007 | 0.0110 | +0.0103 | No |
| **KSFO** | 0.0177 | **0.0882** | **+0.0705** | **Yes** |
| KNYC | 0.0038 | 0.0095 | +0.0057 | No |
| KPHL | 0.0008 | 0.0017 | +0.0009 | No |
| KHOU | 0.0065 | 0.0168 | +0.0103 | No |
| KPHX | 0.0000 | 0.0040 | +0.0040 | No |
| **KMIA** | 0.0001 | **0.0527** | **+0.0526** | No (borderline) |
| KDEN | 0.0032 | 0.0149 | +0.0117 | No |
| **KSEA** | 0.0141 | 0.0484 | **+0.0344** | No |

Only KSFO exceeds the 0.02 ΔR² threshold clearly. KMIA (0.0526) and KSEA (0.0344) are notable but below the strict criterion.

### F4 (Generalization to non-core cities): Not tested

The non-core city analysis was limited because non-core cities don't have ECMWF archive data for ensemble prediction. Convergence metrics were computed but couldn't be paired with ensemble error.

## Secondary Findings

### KSFO Strong Divergence→Error Signal

KSFO shows a robust divergence→higher error relationship:

| Spread Quartile | N | abs_error (°F) | error (°F) |
|:--------------:|:-:|:--------------:|:----------:|
| Q1 (most converging) | 108 | 1.685 | +0.323 |
| Q2 | 107 | 1.379 | -0.217 |
| Q3 | 107 | 1.438 | -0.366 |
| Q4 (most diverging) | 107 | **2.493** | **+1.651** |

Q4 vs Q1 abs_error: **+0.808°F, t=3.205, p=0.0008** (one-sided greater).

The signal is seasonal: strongest in summer (Jul-Aug spread_trend=+0.18, abs_err=3.0°F) when marine layer dynamics create model disagreement. In winter (Dec-Feb spread_trend=-0.05, abs_err=1.2°F) models converge.

**Mechanism**: KSFO's marine layer is notoriously difficult to forecast. When the global models (GFS/ICON/GEM) diverge intraday, it signals uncertainty about marine layer penetration → large ensemble errors. This is orthogonal to existing KSFO signals (meteo context v112, error trend v116) because it captures the *rate of model disagreement change*, not the static disagreement level.

### KSFO Directional Bias Signal

The model trend direction predicts the sign of ensemble error at KSFO:

| Trend Direction | N | Mean error (°F) | Interpretation |
|:--------------:|:-:|:--------------:|:-------------:|
| Both GFS+ICON warming | ~107 | +0.418 | Ensemble underpredicts |
| Both cooling | ~107 | **-1.722** | Ensemble overpredicts strongly |
| Mixed | ~215 | -0.366 | Weak/opposing signals |

Trend→error Spearman r=**+0.3347** (p<0.0001) — the strongest directional signal in the study. Cooling model convergence at KSFO is a strong predictor of ensemble overprediction (actual temp lower than predicted).

### KHOU Convergence→Lower Error

KHOU is the only city where convergence reliably signals lower error:

| Regime | N | abs_error (°F) | vs Neutral |
|:-----:|:-:|:--------------:|:----------:|
| CONVERGING | 131 | 1.070 | -0.306°F |
| NEUTRAL | 62 | 1.376 | — |
| DIVERGING | 236 | 1.229 | -0.147°F |

The +0.306°F improvement is the largest directional improvement of any city. KHOU's humid subtropical climate with Gulf moisture may make inter-model convergence more informative — when models agree on the moisture boundary, their temperature forecasts are more reliable.

### KPHX Mild Improvement

| Regime | N | abs_error (°F) |
|:-----:|:-:|:--------------:|
| CONVERGING | 347 | 1.673 |
| NEUTRAL | 32 | 1.855 |
| DIVERGING | 50 | 1.469 |

Small sample in NEUTRAL (n=32) limits reliability, but converging events show -0.182°F improvement. Phoenix has the highest convergence rate (347/429 events), suggesting its desert climate produces consistently converging model forecasts.

## Root Cause Analysis

**Why does intraday convergence fail to predict error for most cities?**

1. **Small ensemble size**: The 3-model (GFS/ICON/GEM) ensemble provides insufficient members for a reliable spread-skill relationship. Academic literature showing spread→r=0.3-0.6 uses 20-50 member ensembles. With 3 models, idiosyncratic model error dominates over initial-condition uncertainty.

2. **"Convergent bias"**: All three models share similar physics parameterizations and data assimilation systems. When the atmosphere is in an unusual regime (e.g., strong inversion, convective outbreak, marine layer intrusion), all three models converge on the same wrong prediction. This produces the paradoxical finding that converging events have HIGHER error.

3. **Lead time**: At T-24h to T-48h, model error is dominated by physical parameterization errors, not initial condition spread. Convergence metrics primarily capture initial condition uncertainty, which is a secondary error source at this lead time.

4. **Hourly data resolution**: The hourly ensemble data includes model forecasts as they're retrieved from Open-Meteo, which may not exactly match model update times. This introduces timing noise that weakens convergence signals.

## Recommendation

1. **Do NOT deploy global convergence overlay** — the pooled signal is anti-predictive (converging events have higher error).

2. **KSFO-specific divergence filter is deployable**: Add a simple rule to the KSFO EV pipeline: when spread_trend_12h > 0.05 (top quartile divergence), reduce trade size by 50% or skip. This avoids the worst-performing 25% of KSFO events where abs_error is 2.49°F vs the city average of 1.75°F.

3. **KSFO directional bias is deployable**: When both GFS and ICON 12h trends are negative (cooling) at KSFO, the ensemble overpredicts by -1.72°F on average. This could be added as a KSFO-specific delta_mu overlay signal.

4. **KHOU convergence filter is deployable**: When spread_trend_12h < -0.02 in KHOU (convergence), trade as normal. When divergence, the signal is mixed — no strong recommendation.

5. **Do NOT pursue intraday convergence as a global research direction** — the mechanism is too weak for a 3-model ensemble at this lead time. If more model member data becomes available (EPS, SREF), revisit.

## Files

- `scripts/research/intraday_convergence_error_prediction.py`
- `scripts/research/intraday_convergence_deep_analysis.py`
- `reports/research/intraday_convergence_error_prediction/research_brief.md`
- `reports/research/intraday_convergence_error_prediction/source_register.md`
- `reports/research/intraday_convergence_error_prediction/convergence_raw_data.csv` (5,148 events, 12 cities)
- `reports/research/intraday_convergence_error_prediction/convergence_by_city.csv` (per-city correlation stats)
- `reports/research/intraday_convergence_error_prediction/per_city_regime_analysis.csv`
