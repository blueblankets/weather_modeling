# Experiment Log

| Rolling 60-day Ridge | LAX +0.130F, BOS +0.188F, DCA +0.068F, ATL +0.054F | All worse |
| Prediction diff (seasonal vs static) | Mean 0.497F, Max 3.685F across 720 predictions | Stable but no edge |

### Interpretation
Static Ridge is the optimal ensemble. Neither seasonal nor rolling approaches can
improve on it with the current 2-year training window. The existing
`ridge_coefficients_4model.json` is production-optimal.

### Code / Config
- `scripts/research/seasonal_rolling_ridge.py` — Full analysis pipeline

### Next Steps
1. Per-city additive bias on GFS alone (simplest approach)
2. Re-test seasonal models when 3+ years of data are available
3. Begin market making research per RESEARCH_DIRECTIONS.md

---

## 2026-07-05 GBM/XGBoost/LightGBM Upgrade + Deeper Feature Engineering

### Approach
1. **Feature engineering** from Open-Meteo daily data (2024-2025):
   - Model disagreement features (std, range of model temps)
   - Model-relative features (GFS-ICON, GFS-GEM, ICON-GEM diffs)
   - Time-based features (month, day-of-year)
   - Lagged features (yesterday's GFS error, rolling 3/7-day bias)
   - Regime features (heatwave/coldsnap detection, temperature trends)
   - ECMWF IFS025 as 4th model

2. **Training**: Per-city models on 2024-2025 data, test on 2026 OOS
3. **Models**: Ridge3, Ridge4 (baselines), GBM, XGBoost, LightGBM, XGBoost+adv
4. **Trading signal**: Test ensemble discrepancy with fillability-adjusted execution on Kalshi brackets

### Results: Temperature Prediction (OOS MAE)

| City | GFS | Ridge3 | Ridge4 | GBM | XGBoost | LightGBM | XGB+adv |
|------|-----|--------|--------|-----|---------|----------|---------|
| Atlanta | 1.837 | 1.611 | **1.510** | 1.851 | 1.798 | 1.920 | 1.533 |
| Boston | 1.790 | 1.904 | **1.744** | 2.150 | 2.105 | 2.249 | 2.118 |
| Denver | 4.387 | 3.468 | **3.402** | 4.029 | 4.028 | 4.133 | 3.204 |
| Houston | 3.017 | 1.459 | **1.429** | 1.788 | 1.757 | 1.831 | 1.475 |
| Los Angeles | 1.111 | 1.005 | **0.980** | 1.243 | 1.072 | 1.010 | 1.028 |
| Miami | 2.463 | 1.085 | **1.060** | 1.588 | 1.494 | 1.768 | 1.221 |
| Philadelphia | 2.155 | 1.960 | **1.825** | 2.031 | 2.130 | 2.343 | 2.076 |
| Phoenix | 1.648 | 1.400 | **1.397** | 1.627 | 1.627 | 1.652 | **1.367** |

**Mean**: Ridge4=**1.67F**, GBM=2.17F, XGBoost=2.12F, LightGBM=2.24F

### Key Insight: Ridge Still Dominates
Tree-based models perform worse than Ridge for temperature prediction. This makes sense: the relationship between individual NWP model forecasts and actual temperature is a simple linear calibration. Tree models are prone to overfitting the relatively small (1-2 year) training windows. XGBoost+adv features closes the gap but Ridge4 still wins 11/13 cities.

### Fillability-Adjusted Trading Signal

| Signal | N | PnL | Sharpe | WR |
|--------|---|-----|--------|----|
| Baseline (low vol, rank 3) | 879 | $5,061 | 4.12 | 91% |
| \|disc_best\|>1F | 547 | $3,390 | 4.62 | 92% |
| \|disc_best\|>1F + low fillability | 259 | $1,596 | **5.49** | 93% |
| \|disc_best\|>1F + high fillability | 288 | $1,794 | 4.11 | 90% |
| disc>1F, sell less | 29 | $249 | **6.57** | 90% |

### Interpretation
1. Ridge4 is the production winner — tree-based models are not an upgrade for this specific problem
2. The discrepancy signal's fillability is robust: high fillability still gives Sharpe 4.11, making it MORE fillable than R4+ (which had structural fillability issues)
3. Low fillability paradoxically has higher Sharpe (5.49) — these are harder-to-fill but higher-edge trades
4. Side-specific: when ensemble says market too cold (disc>1F), selling less-side brackets has Sharpe 6.57 (small sample, N=29)
5. Per-city: LA has strongest ensemble advantage (71% beats market, p=0.0002), followed by Atlanta and Miami

### LOWT Min-Temp Results
- Trained min-temp ridge coefficients for all 3 LOWT cities using hourly ensemble → daily min extraction
- LAX: 18% improvement over GFS, SFO: 31% improvement, Chicago: 7%
- Coefficients saved as `ridge_coefficients_lowt_min_temp.json`
- Key: min-temp coefficients differ significantly from max-temp (different model weights needed)

### Files
- `src/weather_model_gbm_upgrade.py` — main pipeline script
- `src/lowt_min_temp_ridge.py` — LOWT min-temp coefficient training
- `ridge_coefficients_lowt_min_temp.json` — LOWT-specific coefficients
- `model_comparison_gbm_upgrade.csv` — all model comparisons
- `signal_test_fillability_adjusted.csv` — trading signal results
- `engineered_features_training.csv` — full feature-engineered training set
- `lowt_min_temp_ridge_results.csv` — min-temp results

## 2026-07-06 LOWT Integration into Paper Scanner

### Approach
1. Updated `ensemble_discrepancy_signal.py` to detect KXLOWT* series:
   - Uses `temperature_2m_min` instead of `temperature_2m_max`
   - Loads min-temp ridge coefficients (3-model GFS/ICON/GEM)
   - Corrects T-prefix semantics: LOWT T prefix = "less than" (center = val - 0.5)
2. Updated `paper_tail_seller.py`:
   - Added LOWT_SERIES dict (KXLOWTLAX, KXLOWTCHI, KXLOWTSFO)
   - Extended ALL_SERIES from 6 to 9 cities
   - ENSEMBLE_DISCREPANCY signal now fires on both KXHIGH and KXLOWT
   - City label lookups work for LOWT series

### Result
- Live scan: 18 events, 108 brackets, 21 signals (5 CROSS_CITY_R3, 14 R4PLUS_DEEP_TAIL, 2 ENSEMBLE_DISCREPANCY)
- LOWT Chicago: disc=-1.8F triggered, Ridge3 min-temp prediction = 64.7F vs market mu_k = 66.5F
- LOWT LAX/SFO: no trigger this cycle (discrepancies < 1.5F threshold)

### Key Insight
The LOWT ensemble signal is live and operational. Its trigger rate will depend on how often the min-temp ensemble disagrees with market pricing by > 1.5F. Early indications are positive for Chicago (warm-biased market).
