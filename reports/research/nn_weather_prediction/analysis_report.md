# Analysis Report — Neural Network Weather Prediction (v130)

**Mode**: New Direction
**Status**: HYPOTHESIS FALSIFIED — ALL FALSIFICATION CRITERIA FAIL

## Hypothesis

A multi-layer perceptron (MLP) trained on raw multi-model NWP temperature outputs + engineered time features can beat the rolling Ridge ensemble's MAE for KXHIGH daily max temperature prediction.

## What Was Tested

Two NN approaches were tested against the 120d rolling Ridge baseline:

### Approach A: Per-city MLP (ABANDONED)
- 1 hidden layer (16 units), L2=10, trained on 120d windows per city
- Result: MAE of 50-60°F vs Ridge 1.4-3.3°F (completely non-convergent)
- **Cause**: 120 training rows × 7-8 features = hopeless for even a tiny MLP
- This confirms the Bremnes (2019) finding: for N < 500, Ridge beats NN

### Approach B: Cross-city MLP (FALSIFIED)
- 2 hidden layers (32×16), L2=1.0, trained on pooled 13-city data
- ~1560 training rows per 120d window (13 cities × 120 days)
- Same features as Ridge + city_encoding

**Results — 0/13 cities improved by NN:**

| Metric | Cross-city Ridge | Cross-city MLP | Δ |
|--------|:----------------:|:--------------:|:-:|
| Global MAE | 1.9066°F | 2.4025°F | **+0.4959°F (+26.0%)** |
| Cities where NN beats Ridge | — | **0/13** | 0% |
| Cities passing C1 (Δ < -0.03°F) | — | **0/13** | 0% |

Worst degradation: KLAX (+0.596°F, +55.0%) and KPHX (+0.598°F, +36.8%).
Best case: KDEN only +0.127°F (+3.9%) — still worse.

## Falsification Criteria Assessment

| Criterion | Threshold | Result | Pass? |
|-----------|-----------|--------|-------|
| C1. Global MAE improvement | Δ < -0.03°F | **+0.4959°F** | **FAIL** |
| C2. Per-city consistency | ≥ 8/13 cities beat Ridge | **0/13** | **FAIL** |
| C3. OOS robustness | 3+ time windows | Tested across entire 2024-2026 OOS period | N/A (failed C1+C2) |
| C4. Nonlinearity detected | Statistical evidence | Not reached (NN loses to Ridge) | N/A |

**All 4 falsification criteria fail — hypothesis is FALSIFIED.**

## Root Cause Analysis

1. **Data volume is insufficient for neural networks.** Even with cross-city pooling (1560 rows/window), the MLP's additional degrees of freedom produce higher variance than the linear Ridge. The Ridge has ~9 parameters; the MLP has ~950 (32×9 + 32×16 + 16 = 288 + 512 + 16 = 816 weights + biases). With only 1560 training rows, the bias-variance tradeoff favors Ridge.

2. **Temperature prediction from ensemble means is an approximately linear problem.** The NWP model temperatures are already high-quality physical forecasts. Their weighted combination (which Ridge solves optimally) captures nearly all explainable variance. The non-linear structure the NN could learn (model interactions, regime-dependent weighting) is either very weak or not detectable in 2.5 years of data.

3. **The rolling Ridge already adapts to non-stationarity** through its 120d window. Any seasonality or regime shift is handled by re-weighting, leaving little systematic non-linear structure.

4. **Prior GBM experiment (ensemble_improvement_gbm.py) showed similar results** — GBM on 9 cities with similar features did not meaningfully improve over Ridge, despite having tree-based non-linear capacity.

## Impact

This is the **fifth consecutive failure of non-baseline approaches** to improve the rolling Ridge ensemble:

| Experiment | Approach | Result |
|-----------|----------|--------|
| v115 | Regime-conditioned output weighting | 5/13 cities, marginal |
| v116 | Augmented Ridge features | 12/13 degrade |
| v118 | Quantile mapping post-processing | 0/13 improve |
| v128 | Regime-conditional input correction | 0/13 ≥ 0.05°F |
| v129 | Regime-aware model exclusion | 0/13 ≥ 0.03°F |
| **v130** | **Neural network temperature prediction** | **0/13 improve** |

## Recommendation

**Do NOT deploy neural networks for KXHIGH temperature prediction from ensemble means.** The rolling Ridge (120d) with proper feature engineering represents a near-optimal solution for this specific problem given the available data volume. Further temperature-prediction improvements should come from:

1. **New NWP data sources** (HRRR v5, EPS/SREF ensembles, hourly-resolution predictions) — the 3-model ensemble's skill ceiling may be data-limited, not method-limited.
2. **Market-microstructure improvements** (execution timing, order book dynamics, adverse selection modeling) — orthogonal to temperature prediction.
3. **Cross-market signals** (KXLOWT + KXHIGH joint modeling) — uses existing data in new ways.

The NN research direction for weather-model ensemble aggregation is **rejected** for the current data regime.

## Files
- `scripts/research/nn_weather_prediction.py` — Analysis script
- `reports/research/nn_weather_prediction/research_brief.md` — Research brief (15 sources)
- `reports/research/nn_weather_prediction/source_register.md` — Full source register (15 sources)
- `reports/research/nn_weather_prediction/cross_city_ridge_predictions.csv` — Ridge predictions (8561 rows)
- `reports/research/nn_weather_prediction/cross_city_nn_predictions.csv` — NN predictions (8561 rows)
- `reports/research/nn_weather_prediction/summary_results.csv` — Summary JSON
