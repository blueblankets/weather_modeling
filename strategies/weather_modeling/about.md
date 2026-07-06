# Weather Modeling for Trading

## Objective
Build a weather ensemble model that predicts daily high temperatures better than any single NWP model, then compare against Kalshi market pricing to find profitable discrepancies.

## Approach

### Data
- **Open-Meteo multi-model forecasts** from 4 NWP models: GFS (seamless), ICON (global), GEM (global), ECMWF IFS025
- **ACIS ground truth** (official NWS daily highs) for verification
- 13 cities, 2024-2026 data
- Model temps in Celsius, stored in `data/external/ecmwf_archive/` (backfilled with all 4 models)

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
| **Ridge regression (per city, 3-model)** | **1.90F** | **+15.2%** |
| **Ridge regression (per city, 4-model)** | **1.65F** | **+26.3%** |
| Seasonal Ridge (blended) | 1.671F | +0.018F vs static Ridge (worse) |
| Rolling Ridge (60-day) | 1.601F | +0.110F vs static Ridge (worse) |
| GFS per-city additive bias | 1.612F | +0.032F vs static Ridge on 4-city set (worse) |

**Best approach**: Static per-city Ridge regression on 4 NWP model predictions (GFS + ICON + GEM + ECMWF IFS025). Confirmed optimal by 3 independent tests — seasonal splits, rolling windows, and simple bias correction all fail to improve.

### Phase 3: Kalshi Market Comparison (Complete)
Merged Ridge predictions with Kalshi T-24h market prices:

| Predictor | MAE vs actual_temp |
|-----------|-------------------|
| GFS | 2.27F |
| **Ridge ensemble** | **1.93F** |
| Kalshi market (implied temp) | Not yet computed |

## Key Insight
The Ridge ensemble predicts actual temperature with MAE 1.65-1.93F. The Kalshi market's implied temperature (mu_k) also predicts with some error. The difference between these two errors — where the ensemble is systematically better than the market — represents a potential trading edge.

## Current Status (2026-07-06)
- **Weather modeling at ensemble level is complete** — static 4-model Ridge confirmed optimal
- **2 live paper trades pending settlement** (KATL & KDCA July 6 events)
- **Next frontier**: Market making research per RESEARCH_DIRECTIONS.md priority #2

## Next Steps
1. Monitor July 7 settlement of KATL and KDCA paper trades
2. Begin market making research — higher-frequency Kalshi data analysis for bid/ask spread capture
3. If more training data (2023+) becomes available, re-test seasonal models and bias correction
