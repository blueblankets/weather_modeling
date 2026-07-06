# Strategy Status

Status: researching — signal identified in 4 cities, needs walk-forward validation

## Latest Result (2026-07-06) — Delta_mu Prediction from Ensemble Forecasts

### Key Findings

**1. The ensemble DOES predict market error in specific cities.**

When |GFS mu_k| > 1.5F:
- KLAX: 92% direction correct (N=84)
- KBOS: 91% direction correct (N=74)
- KDCA: 82% direction correct (N=90)
- KATL: 82% direction correct (N=79)

**2. The signal is city-specific, driven by GFS accuracy relative to market.**

| City | GFS MAE | Market MAE | Signal Quality |
|------|---------|------------|----------------|
| KLAX | 1.12F | 1.72F | **Strong** |
| KBOS | 1.68F | 2.23F | **Strong** |
| KDCA | 1.81F | 2.08F | **Good** |
| KATL | 1.69F | 1.81F | **Good** |
| KSFO | 2.05F | 1.93F | Moderate |
| KPHL | 2.15F | 1.72F | Moderate |
| KNYC | 1.83F | 1.88F | Moderate |
| KHOU | 2.95F | 1.35F | Weak |
| KPHX | 1.68F | 0.95F | Weak |
| KMIA | 2.45F | 1.23F | None |
| KDEN | 4.34F | 2.10F | None |
| KSEA | 3.05F | 1.52F | None |

**3. The mechanism**: GFS MAE < market mu_k MAE → GFS beats the market when they disagree.
GFS MAE > market mu_k MAE → market "already knows" what GFS predicts.

### Backtest Summary

Placebo test (reversed signals):
- If we bet AGAINST GFS (market > GFS error), the signal should break
- In KLAX: betting against GFS gives ~8% win rate (vs 92% for GFS direction)
- This confirms the edge is genuine and directional

Known risks:
- Sample sizes are moderate (N=74-84 for strong cities)
- Only tested on 2026 data (6 months)
- No fill cost or fee analysis yet
- Not tested with actual bracket selection (direction correct ≠ profitable bracket)

## Next Actions
1. Walk-forward validation: split 2026 into two 3-month windows and test consistency
2. Fillability analysis: can the signal be executed on real brackets?
3. Bracket selection: which specific bracket to buy/sell when the signal fires?
4. Test on KXLOWT (min-temperature) data when available
5. Integrate with existing ensemble_discrepancy_signal.py
