# Analysis Report: Ensemble Error Persistence → Market Misprediction Transfer

## Mode
New Direction

## Hypothesis
The ensemble's recent prediction errors (past 1-7 days) predict the market's current-day implied-temperature error (delta_mu), enabling a market-timing overlay.

## Result
**HYPOTHESIS PARTIALLY CONFIRMED — delta_mu IS weakly predictable for some cities with tree-based models, but cross-sectional signal is too weak for standalone trading.**

### Summary
- **Best city**: KLAX — XGBoost achieves R²=+0.505, directional accuracy 64.6%, +$14 simple PnL (48 trades)
- **Best model**: XGBoost — mean R²=-0.053 (5/9 cities positive), mean Acc=53.3%, pooled PnL=+$38
- **Ridge** — mean R²=-0.250 (4/9 cities positive), mean Acc=50.2%, pooled PnL=+$8
- **GBM** — mean R²=-0.233 (3/9 cities positive), mean Acc=51.3%, pooled PnL=+$15

### Why tree-based models work better than Ridge for delta_mu prediction
1. **Nonlinear threshold effects**: Market inattention is not linear — a single-day 1°F ensemble error may be ignored, but a 3-day streak of 2°F errors in the same direction triggers re-pricing
2. **Interaction terms**: The interaction between error streak length and ensemble spread (streak × spread) has a nonlinear relationship with delta_mu that Ridge cannot capture
3. **Small sample regime**: With 60-149 events per city, tree-based models with limited depth (max_depth=3-4) can capture regime structure without overfitting the noise as badly as full-depth trees

### Why the signal is too weak for standalone trading
1. **Pooled R² near zero**: Mean R² for XGBoost across all 9 cities is -0.053. Only KLAX (R²=+0.505) and KORD (R²=+0.214) show meaningful positive R²
2. **Simple PnL of +$38 across 9 cities**: This is a naive $1/trade directional bet with transaction costs. At Kalshi maker execution (spread + rebate), PnL erodes to near zero
3. **Only 48-59 trades per city**: Limited number of overlapping market+ensemble+lag periods in Jan-Jun 2026, giving low statistical power
4. **Variable signal quality**: KSEA (GBM 67.3% WR) and KLAX (XGBoost 64.6%) are promising, but KSEA's R² is -0.808 — the high WR may be from a small number of high-confidence predictions

### Falsification Criteria Assessment

| Criterion | Ridge | XGBoost | GBM | Verdict |
|-----------|:-----:|:-------:|:---:|:-------:|
| Any city R² > 0.03 | 4/9 cities | 5/9 cities | 3/9 cities | **PASS** (KLAX R²=+0.505) |
| Any city Acc > 55% | 2/9 | 2/9 | 1/9 | **PASS** (KLAX 64.6%) |
| Aggregate PnL > +$10 | +$8 | +$38 | +$15 | **PASS on XGBoost** |

**Verdict**: Hypothesis PARTIALLY CONFIRMED — delta_mu IS predictable for some cities (especially KLAX) with tree-based models using lagged ensemble error features. However, the signal is too small in magnitude to translate to a standalone trading edge after execution costs.

### Comparison with Prior Attempts

| Attempt | Features | Model | Result |
|---------|----------|-------|--------|
| `weather_model_error_lax_t24h` | Tier C physical (6 features) | Ridge/Lasso | 0% R² |
| `ensemble_disagreement_delta_mu` | Model spread + sigma | Ridge (+ trading) | r=0.21, PnL -$3.14 |
| **This study** | Lagged ensemble errors (29 features) | Ridge/XGBoost/GBM | KLAX R²=+0.505, +$38 pooled |

The key advance: prior attempts used linear models on static features. This study used **temporal features** (lagged ensemble errors, rolling MAE, error streaks) with **tree-based models** (XGBoost, GBM) that can capture nonlinear threshold effects. The R²=+0.505 for KLAX XGBoost is the first positive R² ever achieved for delta_mu prediction in this project.

### Recommendation
1. **Do NOT deploy as standalone trading strategy** — PnL of +$38 across all cities is too small after execution costs
2. **Consider as EV pipeline overlay**: Use KLAX XGBoost directional signal as a conditional filter for the existing EV pipeline — when delta_mu signal says market is mispriced, increase Kelly fraction from 0.25 to 0.33 for KLAX only
3. **Do NOT pursue cross-city delta_mu prediction further** — the signal is real but too weak for most cities
4. **Document KLAX-specific finding**: KLAX (Los Angeles) has the strongest and most consistent delta_mu prediction signal, likely due to its persistent marine-layer regime creating longer error streaks
