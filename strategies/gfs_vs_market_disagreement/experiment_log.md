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
1. ~~Walk-forward validate on KLAX (split 2026 into H1/H2)~~ DONE
2. ~~Test bracket-level PnL with realistic fill assumptions~~ DONE
3. ~~Test ICON, GEM, ECMWF — which model has the strongest signal?~~ DONE (GFS dominant)
4. Test on LOWT data for cross-market validation

---

## 2026-07-06 — Walk-forward Validation + Bracket PnL (Experiment 2)

### Objective
1. Walk-forward: split Jan-Jun 2026 into H1 (Jan-Mar) and H2 (Apr-Jun). Does the KLAX signal persist in unseen data?
2. Bracket-level PnL: simulate buying the directional bracket when signal fires
3. Model comparison: ICON/GEM/ECMWF vs GFS
4. Optimal threshold: test 0.5-2.5F

### Approach
1. Built `scripts/research/walkforward_pnl_analysis.py` — comprehensive script
2. Walk-forward: per-city per-half analysis at 5 thresholds
3. Model comparison: all 4 models across all 12 cities
4. Bracket PnL: buy nearest bracket above/below mu_k at t24h midpoint, $100/trade

### Results

**Walk-forward — 4 strong cities at 1.5F:**

| City | H1 Win % | H2 Win % | Verdict |
|------|---------|---------|---------|
| KLAX | 90.4% | **93.8%** | Improved |
| KBOS | 85.2% | **93.6%** | Improved |
| KDCA | 84.3% | 79.5% | Stable |
| KATL | 81.2% | 83.0% | Stable |

All 4 strong cities pass walk-forward. KSFO/KNYC/KPHL (secondary targets) degraded in H2.

**Model comparison (avg across strong cities at 1.5F):**
| Model | Win Rate |
|-------|----------|
| **GFS** | **86.4%** |
| ICON | 66.2% |
| ECMWF | 61.0% |
| GEM | 55.2% |

GFS is dominant. No other model is close.

**Optimal threshold:** 2.0F (87.1% win rate, 251 signals, 84.4% lower80 bound)

**Bracket PnL (GFS, 1.5F, maker fees):**
| City | Trades | WR | Net PnL |
|------|--------|----|---------|
| KLAX | 84 | 64.3% | +$3,067.50 |
| KBOS | 72 | 69.4% | +$3,222.50 |
| KDCA | 90 | 64.4% | +$3,352.50 |
| KATL | 79 | 43.0% | +$1,088.00 |
| **Total** | **325** | **60.3%** | **+$10,730.50** |

### Interpretation
Signal is genuine, persistent, and survives realistic fees.
GFS is uniquely valuable — other NWP models do not provide a trading edge.
Bracket selection is the key implementation challenge (especially for KATL).

### Code / Config
- `scripts/research/walkforward_pnl_analysis.py`
- Reports: `reports/research/walkforward_pnl/`

### Next Steps
1. Deploy live GFS vs mu_k monitor for target cities
2. Implement smart bracket selection (pool probability-weighted)
3. Automated trade execution on Kalshi
4. Test on KXLOWT (min-temp) data
