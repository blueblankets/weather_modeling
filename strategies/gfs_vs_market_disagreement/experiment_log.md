# Experiment Log

## 2026-07-06 — Delta_mu Prediction from Ensemble Forecasts (Initial)

### Hypothesis
Multi-model ensemble forecast predictions (GFS, ICON, GEM, ECMWF) can predict
the Kalshi market's implied temperature error (delta_mu = actual - mu_k),
because the market does not fully incorporate all available forecast information.

### Approach
1. Compute mu_k from bracket prices (12 cities, 1974 events, Jan-Jun 2026)
2. Merge with Open-Meteo model predictions for the same dates
3. Train Ridge and Lasso models with 4 feature configurations
4. Evaluate via TimeSeriesSplit (5-fold, gap=3)

### Results

**ML Model Performance:**
- Best feature set: model predictions + model-vs-market differences
- Pooled improvement: +9.9% (1.56F vs 1.71F baseline)
- Per-city best: KBOS +30.3%, KLAX +25.2%, KATL +24.0%

**Trading Signal Analysis:**
When |GFS - mu_k| > 1.5F, simple side-betting wins:

| City | N | Direction Correct | Verdict |
|------|---|-------------------|---------|
| KLAX | 84 | 92% | Strong signal |
| KBOS | 74 | 91% | Strong signal |
| KDCA | 90 | 82% | Good signal |
| KATL | 79 | 82% | Good signal |
| KSFO | 83 | 76% | Moderate |
| KPHL | 101 | 72% | Moderate |
| KNYC | 96 | 71% | Moderate |
| KHOU | 119 | 65% | Weak |
| KPHX | 56 | 61% | Weak |
| KMIA | 114 | 54% | None |
| KDEN | 121 | 51% | None |
| KSEA | 90 | 49% | None |

### Interpretation

The signal works in cities where GFS MAE < market mu_k MAE. This means
GFS is genuinely more accurate than the market's consensus in those cities.
The mechanism is not that GFS has hidden information, but that the market
systematically underweights GFS in cities where GFS happens to be very
accurate (LA: 1.12F, Boston: 1.68F).

### Code / Config
- `scripts/research/delta_mu_ensemble_prediction.py` — Full ML pipeline
- `scripts/research/delta_mu_ensemble_deep_analysis.py` — Trading signal analysis

### Next Steps
1. Walk-forward validate on KLAX (split 2026 into H1/H2)
2. Test bracket-level PnL with realistic fill assumptions
3. Test ICON, GEM, ECMWF — which model has the strongest signal?
4. Test on LOWT data for cross-market validation
