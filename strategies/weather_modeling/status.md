# Strategy Status

Status: backtesting — GBM/XGBoost/LightGBM upgrade complete with deep feature engineering

## Latest Result (2026-07-06) — Seasonal & Rolling Ridge Analysis

### Key Findings

#### 1. Seasonal Ridge: No Improvement Over Static
- Tested per-season (DJF/MAM/JJA/SON) Ridge coefficients vs static year-round Ridge
- **Result**: Blended seasonal MAE = 1.671F vs static 1.653F (delta = +0.018F, WORSE)
- **Why**: Only 2 years of training data (~180 days/season) is insufficient for stable 4-parameter Ridge
- JJA alone is sometimes better (KLAX 0.634F vs 0.968F, KDCA 1.358F vs 1.917F) but counts only 27 test days
- **Recommendation**: Keep static Ridge. Revisit seasonal models with 3+ years of training data.

#### 2. Rolling Ridge: Worse Than Static
- Tested 60-day rolling retrain vs static model for each month in 2026
- **Result**: Rolling MAE = 1.601F vs static 1.491F (delta = +0.110F, WORSE for all 4 cities)
- **Why**: 60 days of data = ~30-50 observations after dropping NaN models. 4-parameter Ridge overfits
- **Recommendation**: Rolling window not viable at current sample sizes

#### 3. Production Ensemble Confirmed
- **Static 4-model Ridge remains the optimal production ensemble**
- Seasonal coefficients saved as reference but not recommended for deployment
- The existing `ridge_coefficients_4model.json` is the right model

### Files Created/Updated
- `scripts/research/seasonal_rolling_ridge.py` — Full seasonal + rolling analysis pipeline
- `reports/research/seasonal_rolling_ridge/seasonal_ridge_results.csv` — Per-city seasonal comparison
- `reports/research/seasonal_rolling_ridge/seasonal_coefficients.json` — Per-season coefficients
- `reports/research/seasonal_rolling_ridge/rolling_vs_static_comparison.csv` — Rolling comparison
- `strategies/weather_modeling/about.md` — Updated with seasonal/rolling findings

### Current State
1. **Static 4-model Ridge = production optimal** ✓ (confirmed by seasonal/rolling tests)
2. Seasonal and rolling approaches cannot improve on static with current data volume
3. The GFS vs market disagreement signal (validated) and the Ridge ensemble discrepancy signal
   (supported by 4-model coefficients) are the two active trading strategies
4. Next frontier: consider simpler per-city bias corrections, or acquire more training data

### Next Steps
1. Consider fitting per-city additive bias on GFS alone (simplest possible approach, compare to Ridge)
2. If more data becomes available (2023+, or all-weather hours), re-test seasonal models
3. Market making research per RESEARCH_DIRECTIONS.md priority #2
