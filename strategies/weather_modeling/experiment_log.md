# Experiment Log

## 2026-07-01 Weather Modeling Phase 1-3

### Phase 1: Model Evaluation
Loaded Open-Meteo multi-model forecast data (GFS, ICON, GEM) for 13 cities, merged with ACIS ground truth (9,254 rows total). Evaluated individual model performance on 2024-2025 training data.

**Finding**: Best model varies by city. GFS wins in most cities (best MAE 1.02F KLAX). ICON wins in Houston (1.72F) and Miami (1.56F). Simple ensemble mean is worse than GFS alone because ICON and GEM are noisier.

### Phase 2: Ensemble Building
Built per-city Ridge regression models combining all 3 model predictions. Tested on 2026 holdout.

**Result**: Ridge ensemble achieves MAE 1.90F vs GFS 2.24F — 15.2% improvement. Best in KLAX (1.01F), worst in Denver (3.47F — high variability).

### Phase 3: Market Comparison
Computed Kalshi implied temperature (mu_k) from bracket prices for 3,251 events across 20 cities. Compared to ridge ensemble predictions.

**Key Result**: The market (MAE 1.61F) beats the ridge ensemble (MAE 1.93F) overall. But in KLAX, the ridge significantly beats the market (1.01F vs 1.53F, p=0.0007).

**Trading signal**: When ensemble vs market discrepancy > 1F, the direction of market error is predictable. Combined with low-volume tail selling:
- High discrepancy: Sharpe 4.6-9.5 (stronger than uncoditional tail selling)
- Side-specific selling when discrepancy is directional: Sharpe 7-8

### Interpretation
The market is a good temperature forecaster (MAE 1.61F), but our ensemble adds edge in specific cities (LA, Atlanta) and specific conditions (when models disagree with the market). The combined strategy of (a) identifying when the market center is wrong + (b) selling tails on the wrong side produces the strongest signal yet.
