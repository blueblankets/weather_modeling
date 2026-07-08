# Experiment Log

## 2026-06-28 Initial Discovery (KLAX single-city, Gaussian CDF fit)

**Hypothesis**: The market prices a constant sigma_k regardless of inter-model forecast spread.

**Result**: sigma_k flat Q1-Q4 (2.36-2.44F). Q4 mean delta_mu = -0.93F.

**NOTE 2026-07-08**: THIS ANALYSIS WAS CONTAMINATED by Gaussian CDF fitting artifacts. The sigma_k values were inflated (3.4F vs true 1.8F) and the direction was wrong. See 2026-07-08 entry for corrected multi-city analysis.

## 2026-07-07 Directional Bias Backtest (Prior Strategy Refinement)

**Hypothesis**: The statistically significant Q4 delta_mu biases (KBOS +1.70°F, KNYC +0.83°F, KLAX +0.57°F, KHOU -1.08°F) produce tradeable PnL given actual bracket prices, bid/ask spreads, and fees.

**Method**: Backtest on 69 Q4 events across 4 cities. For each event, the most favorable bracket is selected via EV-based approach (shift distribution by city-specific bias, find bracket with highest edge consistent with bias direction). Three execution models: taker (market order), maker-mid (midpoint fill), maker-inside (1/3 spread inside). Permutation tests (1000 shuffles). Time-split validation.

**Results**:
| City | Dir | Trades | Maker PnL | Mean/Trade | WR | Perm pctl | Verdict |
|------|-----|--------|-----------|------------|-----|-----------|---------|
| KHOU | SHORT | 21 | +$3.89 | +$0.185 | 90.5% | 0.008 | **VALIDATED** |
| KBOS | LONG | 20 | +$0.94 | +$0.047 | 20.0% | 0.257 | Not significant |
| KNYC | LONG | 14 | -$0.57 | -$0.041 | 14.3% | 0.664 | Not significant |
| KLAX | LONG | 14 | -$0.15 | -$0.011 | 21.4% | 0.521 | Not significant |
| **Total** | | 69 | +$4.11 | +$0.060 | 40.6% | — | Mixed |

**Key insight**: The v95 recommendation to trade coastal LONG was premature. Only KHOU SHORT (sell YES on high-spread days) survives execution costs. The asymmetry comes from KXHIGH microstrucuture: selling YES captures bid-side premium; buying YES has to cross the spread.

**Correction to prior**: The original v95 narrative ("Build backtest for KBOS/KNYC/KLAX") is revised. The tradeable signal is KHOU SHORT, not coastal LONG.

**Output**: `strategies/model_spread_sigma_mispricing/directional_backtest/`

## 2026-07-08 Multi-City Analysis (KXHIGH, 13 cities, pw_mean, 1974 events)

**Hypothesis**: The constant-sigma market pricing failure replicates across KXHIGH cities and creates actionable directional/sigma mispricing.

**Method**: Probability-weighted mean mu_k estimation (validated best method in v90). Open-Meteo model_spread join per city+date. Four falsification checks.

**Results**:
- **F1 (constant sigma) PASS**: 7/12 cities |corr|<0.15. Pooled r=0.201. Sigma_k Q1-Q4 range 0.06-0.23F.
- **F2 (coastal bias) PASS**: 3/6 coastal cities show significant Q4 directional bias. KBOS +1.70F (p=0.0000), KNYC +0.83F (p=0.0021), KLAX +0.57F (p=0.0069). Direction is POSITIVE (market too cold).
- **F3 (spread→error) PASS**: corr(spread, |delta_mu|) = 0.208.
- **F4 (ratio increase) PASS**: 8/12 cities show sigma ratio increasing Q1→Q4.

**Correction to prior work**: The original sigma_k of 2.4F and the -0.93F directional bias were both artifacts of Gaussian CDF fitting on only 6 brackets. The correct sigma_k is 1.60-1.99F, and the directional bias is +0.57F (market too cold, not too warm).

**Next step**: Build backtest for directional trade on KBOS/KNYC/KLAX high-spread days.

**Output**: `strategies/model_spread_sigma_mispricing/multi_city_analysis_v2/`
