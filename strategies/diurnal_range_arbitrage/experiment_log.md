# Experiment Log: Diurnal Range Arbitrage

## Experiment 1: Full Analysis (2026-07-08)

**Mode**: New Direction

**Hypothesis**: The diurnal range implied by KXHIGH and KXLOWT bracket prices is inconsistent with the ensemble-forecast range, producing a cross-market signal.

**Data**:
- Hourly ensemble GFS+ICON forecasts for KMDW, KSFO, KLAX (912 days each)
- KXHIGH T-24h prices for Chicago, SF, LA (181 overlapping dates)
- KXLOWT T-24h prices (66 events KMDW, 60 KSFO, 185 KLAX)
- ACIS ground truth max/min temps

**Method**:
1. Phase A: Hourly ensemble Section C gate test for min-temp prediction
2. Phase B: Ensemble diurnal range characterization vs ground truth
3. Phase C: KXHIGH EV pipeline with range-delta filter, sign-flip permutation test

**Results**:
- Section C gate PASSES for ALL 3 cities (prior 0/3 with max-temp Ridge)
- Cross-market range delta dominated by ensemble bias (-1.6 to -2.7°F)
- Chicago KXHIGH: +$14.23, 323 trades, p=0.0254 (existing EV signal, not range)
- Cross-market strategy REJECTED

**Next step**: Hourly ensemble data should be documented as sustainable resource. Consider adding HRRR min-temp to close the range bias gap.
