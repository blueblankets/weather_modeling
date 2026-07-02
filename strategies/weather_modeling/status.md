# Strategy Status

Status: backtesting — Phase 1-3 complete

## Latest Result (2026-07-01)

Built per-city Ridge regression ensemble (GFS + ICON + GEM) to predict daily high temps. Compared ensemble predictions to Kalshi market implied temperature (mu_k).

### Phase 1: Model Evaluation

| Model | Mean MAE (13 cities) | Best City |
|-------|---------------------|-----------|
| GFS (baseline) | 2.24F | KLAX (1.04F) |
| ICON | 2.61F | KHOU (1.60F) |
| GEM | 2.91F | KMIA (1.78F) |
| Ridge ensemble | **1.90F** | KLAX (1.01F) |

Ridge ensemble improves on GFS by 15.2% overall.

### Phase 2: Market vs Ensemble

| Metric | Market (mu_k) | GFS | Ridge Ensemble |
|--------|---------------|-----|----------------|
| MAE vs actual | **1.61F** | 2.27F | 1.93F |
| Bias | -0.06F | -0.17F | -0.37F |

The market is quite good overall (1.61F). But the ridge ensemble beats the market in specific cities: **KLAX** (ridge 1.01F vs market 1.53F, p=0.0007), Atlanta (1.51F vs 1.76F).

### Phase 3: Trading Signal (★★★ KEY FINDING)

When the ensemble disagrees with the market's implied temperature by >1F, the direction of the market error is predictable:

| Discrepancy | Direction | Rank-3 Sell Sharpe | Win Rate |
|-------------|-----------|-------------------|----------|
| Disc > 1F (market too cold) | All tails | **4.61** | 92% |
| Market > Ridge by 0.5-1F | Sell warm side | **9.48** | 96% |
| Market > Ridge by >1F | Sell greater (warm) | **8.02** | 74% |
| Disc > 1F (market too cold) | Sell less (cool) | **7.10** | 77% |

The mechanism: when the market's center temperature is wrong, the tail on the side of the error is most overpriced. If the market thinks it will be 68F but the ensemble says 66F, then the "greater than 68F" brackets are priced as if they're likely to be hit — but they're not. This compounds the tail selling signal.

### Known Risks

1. Only 13 cities with model data (7 missing)
2. Ridge ensemble trained on limited data (2024-2025)
3. No out-of-sample validation of the trading signal yet
4. Ensemble is worse than market in some cities (Denver, Seattle)
5. Only 3 NWP models — ECMWF would likely improve ensemble

### Next Actions

1. **OOS validation**: Split 2026 into train/test for the trading signal
2. **Add ECMWF data**: Could improve ensemble significantly
3. **Test on LOWT** data if collected
4. **Consider paper trading**: The directional signal is strong enough to warrant testing
