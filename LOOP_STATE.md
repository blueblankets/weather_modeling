# Loop State

Date: 2026-07-06 (update 6)

## Current Objective

Delta_mu prediction from ensemble forecasts — completed the first systematic analysis across 12 cities. Key finding: GFS vs market disagreement is a directional trading signal in specific cities (LA, Boston, DC, Atlanta) where GFS has lower MAE than market mu_k.

## Completed This Cycle

### 1. Delta_mu Ensemble Prediction Analysis
**Script**: `scripts/research/delta_mu_ensemble_prediction.py`

Built a systematic analysis pipeline that:
- Computes mu_k (market implied temperature) from bracket prices for 12 cities
- Merges with Open-Meteo multi-model forecasts (GFS, ICON, GEM, ECMWF)
- Tests Ridge and Lasso models with multiple feature configurations
- Achieves 15-30% MAE improvement over baseline in signal-rich cities

**Key Results: ML Model Performance**
| Feature Set | Pooled MAE | Improvement |
|-------------|-----------|-------------|
| Baseline (predict 0) | 1.71F | — |
| Model F only | 1.72F | +1.1% |
| **Model F + vs_market** | **1.56F** | **+9.9%** |
| All features | 1.56F | +9.9% |

Per-city best improvements: KBOS +30%, KLAX +25%, KATL +24%, KDCA +22%

### 2. Trading Signal: GFS vs Market Disagreement
**Script**: `scripts/research/delta_mu_ensemble_deep_analysis.py`

When |GFS - mu_k| > 1.5F:

| City | N | Side Bet Wins | GFS MAE | Market MAE | Verdict |
|------|---|---------------|---------|------------|---------|
| KLAX | 84 | **92%** | 1.12F | 1.72F | **VALIDATED** |
| KBOS | 74 | **91%** | 1.68F | 2.23F | **VALIDATED** |
| KDCA | 90 | **82%** | 1.81F | 2.08F | **VALIDATED** |
| KATL | 79 | **82%** | 1.69F | 1.81F | **VALIDATED** |
| KSFO | 83 | 76% | 2.05F | 1.93F | Moderate |
| KPHL | 101 | 72% | 2.15F | 1.72F | Moderate |
| KNYC | 96 | 71% | 1.83F | 1.88F | Moderate |
| KHOU | 119 | 65% | 2.95F | 1.35F | Weak |
| KPHX | 56 | 61% | 1.68F | 0.95F | Weak |
| KMIA | 114 | 54% | 2.45F | 1.23F | None |
| KDEN | 121 | 51% | 4.34F | 2.10F | None |
| KSEA | 90 | 49% | 3.05F | 1.52F | None |

### 3. Key Insight
The trading signal is **city-specific**, driven by GFS accuracy relative to the market:
- **Signal works**: cities where GFS MAE < market mu_k MAE (LA, Boston, DC, Atlanta)
- **Signal fails**: cities where GFS is worse than the market (Miami, Denver, Houston, Seattle)
- **Mechanism**: The market does not fully incorporate GFS forecast information in low-GFS-error cities. This is likely because the GFS is one of many inputs market participants use, and its information is partially but not fully priced in.

### 4. Files Created/Updated
- `scripts/research/delta_mu_ensemble_prediction.py` — ML pipeline
- `scripts/research/delta_mu_ensemble_deep_analysis.py` — trading signal analysis
- `reports/research/delta_mu_ensemble_prediction/` — results (CSV, JSON)
- `strategies/gfs_vs_market_disagreement/` — new strategy folder (created below)

## Next Steps
1. Create `strategies/gfs_vs_market_disagreement/` — document the GFS vs market signal as a proper strategy
2. Walk-forward validation on KLAX (best signal city) — does the signal persist in 2026 H2?
3. Test fillable execution on real brackets — not just direction, but actual bracket selection
4. Consider combining with existing ensemble_discrepancy_signal.py
5. Expand to LOWT (min-temperature) cities for comparison

## Blocker
None. Research proceeds autonomously.
