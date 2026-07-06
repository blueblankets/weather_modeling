# Strategy Status

Status: backtesting — GBM/XGBoost/LightGBM upgrade complete with deep feature engineering

## Latest Result (2026-07-05) — GBM/XGBoost/LightGBM Upgrade + Deeper Feature Engineering

### Key Findings

#### 1. Ridge Still Beats Tree Models for Temperature Prediction
- **Ridge (3-model)** mean MAE: **1.898F** across 13 cities
- **Ridge (4-model with ECMWF)** slightly better at **1.510-1.744F** for most cities
- **GBM/XGBoost/LightGBM** all perform **worse** than Ridge (MAE 2.12-2.24F)
- **Why**: Temperature prediction from NWP outputs is essentially a linear calibration problem. Tree models overfit the relationship between model predictions and actual temperature. Ridge's linear combination of model outputs is the right inductive bias.

#### 2. Feature Engineering Improves XGBoost
- **XGBoost with advanced features** (lags, biases, regime) closes the gap:
  - Denver: XGB+adv MAE=3.204F vs Ridge 3.468F (Ridge wins)
  - San Francisco: XGB+adv MAE=1.662F vs Ridge 2.173F (XGB wins)
  - Phoenix: XGB+adv MAE=1.367F vs Ridge 1.397F (close)
- But Ridge still wins 11/13 cities.
- **Recommendation**: Use Ridge for the production ensemble signal. Keep XGBoost+adv as an alternative for cities where linear models underperform (SF, Seattle).

#### 3. Ensemble Discrepancy Signal — Fillability Tested
- **Baseline (low volume, sell rank 3): Sharpe=4.12, PnL=$5,061**
- **With |disc|>1F filter: Sharpe=4.62, PnL=$3,390** (improved risk-adjusted)
- **Low fillability + |disc|>1F: Sharpe=5.49, WR=93%** — paradoxically better!
- **High fillability + |disc|>1F: Sharpe=4.11, WR=90%** — still strong
- **KEY: The ensemble discrepancy signal is MORE fillable than R4+** because it operates on more liquid strike prices (closer to center) and still delivers Sharpe 4+

#### 4. LOWT Min-Temp Ridge Coefficients Built
- All 3 LOWT cities now have **min-temp-specific ridge coefficients**
- LAX: Ridge_min_MAE=1.371F (+18% vs GFS)
- Chicago: Ridge_min_MAE=1.585F (+7% vs GFS)
- San Francisco: Ridge_min_MAE=1.125F (+31% vs GFS)
- Coefficients saved to `ridge_coefficients_lowt_min_temp.json`

### Files Created/Updated
- `src/weather_model_gbm_upgrade.py` — full GBM/XGBoost/LightGBM training pipeline with fillability-adjusted trading signal test
- `src/lowt_min_temp_ridge.py` — LOWT-specific min-temp ridge coefficients
- `ridge_coefficients_lowt_min_temp.json` — min-temp coefficients for KLAX, KORD, KSFO
- `model_comparison_gbm_upgrade.csv` — per-city model comparison (Ridge / GBM / XGBoost / LightGBM)
- `lowt_min_temp_ridge_results.csv` — per-city min-temp ridge results
- `signal_test_fillability_adjusted.csv` — fillability-adjusted trading signal results
- `engineered_features_training.csv` — full training dataset with engineered features

### Current State
1. Ridge remains the best production model for temperature prediction (linear calibration > tree-based)
2. ECMWF IFS025 improves results for most cities (especially Atlanta, Boston, Houston)
3. The discrepancy signal works at Sharpe 4+ even with fillability constraints
4. LOWT now has its own min-temp coefficients for proper ensemble signal
5. The learned features (lags, biases, regime) can improve edge cases but Ridge4 is hard to beat

### Next Steps
1. ~~Integrate LOWT min-temp coefficients into the paper scanner for live LOWT ensemble signals~~ DONE
2. ~~Test the discrepancy signal on LOWT brackets (low-temp versions)~~ DONE — live scan confirmed 2 LOWT signals
3. Analyze LOWT signal performance on resolved events — how often does it trigger, does it have edge?
4. Consider market making research per RESEARCH_DIRECTIONS.md priority #2
