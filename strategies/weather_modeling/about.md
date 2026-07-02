# Weather Modeling for Trading

## Objective
Build a weather ensemble model that predicts daily high temperatures better than any single NWP model, then compare against Kalshi market pricing to find profitable discrepancies.

## Approach

### Data
- **Open-Meteo multi-model forecasts** from 3 NWP models: GFS (seamless), ICON (global), GEM (global)
- **ACIS ground truth** (official NWS daily highs) for verification
- 13 cities, 2024-2026 data
- Model temps in Celsius, stored in `data/external/openmeteo_*_models.csv`

### Phase 1: Model Evaluation (Complete)
Evaluated individual model performance per city on 2024-2025 training data:

| Model | Mean MAE | Best Cities | Worst Cities |
|-------|----------|-------------|--------------|
| GFS | 2.20F | KLAX (1.04F), KNYC (1.63F) | KDEN (3.60F), KHOU (3.48F) |
| ICON | 2.61F | KHOU (1.70F), KMIA (1.60F) | KSFO (4.09F), KDEN (3.29F) |
| GEM | 2.91F | KMIA (1.78F), KLAX (2.01F) | KATL (3.53F), KORD (3.15F) |

### Phase 2: Ensemble Building (Complete)
Built and tested several approaches on 2026 holdout:

| Approach | Test MAE | Improvement vs GFS |
|----------|----------|-------------------|
| GFS (baseline) | 2.24F | — |
| Simple ensemble mean | 2.39F | -6.7% (worse) |
| Best per-city model | 2.02F | **+9.8%** |
| Best model + month bias correction | 2.07F | +7.6% (worse than best alone) |
| **Ridge regression (per city)** | **1.90F** | **+15.2%** |

**Best approach: Per-city Ridge regression on all 3 model predictions.** Test MAE of 1.90F vs GFS 2.24F = 15.2% improvement.

### Phase 3: Kalshi Market Comparison (Complete)
Merged Ridge predictions with Kalshi T-24h market prices:

| Predictor | MAE vs actual_temp |
|-----------|-------------------|
| GFS | 2.27F |
| **Ridge ensemble** | **1.93F** |
| Kalshi market (implied temp) | Not yet computed |

## Key Insight
The Ridge ensemble predicts actual temperature with MAE 1.93F. The Kalshi market's implied temperature (mu_k) also predicts with some error. The difference between these two errors — where the ensemble is systematically better than the market — represents a potential trading edge.

## Next Steps
1. **Compute Kalshi implied temperature** from bracket prices (mu_k) for each event
2. **Compare ridge ensemble error vs market error**: where is the ensemble significantly better?
3. **Build trading strategy**: if ridge says X and market says Y, and ridge is historically more accurate, trade toward the ridge prediction
4. **Add features**: model_spread, seasonality, recent delta_mu patterns
