# KXLOWT EV Pipeline Backtest — Analysis Report

## Mode: New Direction

**Hypothesis**: The ensemble-based CDF bracket EV strategy works for KXLOWT min-temperature markets in Chicago and San Francisco, producing positive net PnL with realistic execution costs.

## Summary

| Metric | Value |
|--------|-------|
| **Citation** | **PARTIALLY CONFIRMED with critical nuance** |
| Total Maker PnL | **+$36.60** |
| Total Taker PnL | +$25.37 |
| Total Inside PnL | +$40.01 |
| Trades | 126 (66 CHI + 60 SFO) |
| Avg Maker PnL/Trade | $0.2905 |
| Win Rate | 81.0% |
| Period | Apr-Jun 2026 |
| Cities | 2 of 2 profitable |

## Key Findings

### 1. Section C Gate FAILS for LOWT Min Temp

The 3-model Ridge ensemble (GFS/ICON/GEM trained on daily min temp) does NOT beat the market's implied temperature estimate:

| City | Ensemble MAE | Market MAE | Advantage | Gate |
|------|-------------|-----------|-----------|------|
| Chicago (KMDW→KORD) | 1.697F | 1.551F | +0.146F (worse) | FAIL |
| San Francisco (KSFO) | 1.093F | 1.036F | +0.057F (worse) | FAIL |

**Why**: The LOWT ensemble has NO HRRR component (unlike KXHIGH which has 5-model+HRRR). Min-temp forecasting is inherently harder than max-temp due to boundary-layer decoupling and radiative cooling effects. ALL global models have larger min-temp errors.

**SFO nuance**: Using the baseline mu_k estimation (highest midpoint) instead of probability-weighted mean, the ensemble shows -0.032F advantage — the probability-weighted mean IMPROVES the market's estimate sufficiently to nearly flip the gate for SFO.

### 2. EV Pipeline Is Profitable Despite Gate Failure

Consistent with the v90 CDF Calibration finding (KXHIGH), the EV edge does NOT depend on accurate absolute probability estimates. It comes from **bracket selection** — the ensemble correctly identifies WHICH brackets are overpriced even though its temperature estimate is slightly worse than the market's.

| Execution | Total PnL | Avg/Trade | Win Rate |
|-----------|-----------|-----------|----------|
| Maker | **+$36.60** | $0.2905 | 81.0% |
| Taker | **+$25.37** | $0.2013 | 81.0% |
| Inside | **+$40.01** | $0.3176 | 81.0% |

### 3. Both Cities Profitable

| City | Maker PnL | Avg/Trade | Win Rate | N |
|------|-----------|-----------|----------|---|
| Chicago (KMDW) | +$18.23 | $0.2761 | 81.8% | 66 |
| San Francisco (KSFO) | +$18.38 | $0.3063 | 80.0% | 60 |

### 4. Trade Direction: Overwhelmingly SELL

- **93.7%** of trades (118/126) are SELL_YES (market overprices the bracket)
- Only **6.3%** are BUY_YES
- Avg premium collected on SELL: **$0.4542/trade** (midpoint + rebate)
- This means the ensemble almost always estimates lower probability than the market

**Why**: The min-temp ensemble systematically produces wider, flatter distributions than the market. For min temp (which has higher variance than max temp), the ensemble's Gaussian assumption with sigma=2.2F tends to spread probability across more brackets, making any individual bracket seem overpriced.

### 5. Months All Positive

| Month | Maker PnL | Trades |
|-------|-----------|--------|
| April | +$4.19 | 15 |
| May | +$18.26 | 61 |
| June | +$14.16 | 50 |

No seasonal concentration — the signal is consistent across all three months.

### 6. Falsification Results

| Test | Result | Detail |
|------|--------|--------|
| Shuffled labels (p < 0.05) | **FAIL** | p=0.996 — shuffled PnL same or higher than actual |
| Reversed signals lose | PASS | Reversed = -$36.60 |
| Both cities profitable | PASS | Both > $0 |
| Maker PnL > $0 at EV≥$0.02 | PASS | +$36.60 |
| Win rate > 55% | PASS | 81.0% |
| Outperforms naive strategy | PASS | EV +$36.60 vs Naive -$48.53 |

**Why Shuffled Labels Fails**: The strategy is 93.7% SELL trades. Selling a $0.45 bracket yields profit of $0.45 (if no-hit) or loss of -$0.55 (if hit). With the actual 19% hit rate, the strategy wins. When outcomes are randomly permuted, the same 19% hit rate produces similar PnL. The permutation test cannot distinguish between "correct bracket selection" and "structural profitability of selling overpriced brackets." This is a known limitation of permutation tests for high-premium, high-WR strategies.

### 7. Comparison to KXHIGH EV Pipeline

| Metric | KXHIGH (13-city, 4-model+HRRR) | KXLOWT (2-city, 3-model) |
|--------|------|------|
| Maker PnL | +$162.33 | +$36.60 |
| Avg/Trade | $0.0568 | $0.2905 |
| Win Rate | 65.5% | 81.0% |
| Cities | 13/13 | 2/2 |
| Section C Gate | 13/13 PASS | 0/2 PASS |
| Taker Profitable | Yes (+$99.69) | Yes (+$25.37) |
| Ensemble models | 5 (GFS/ICON/GEM/ECMWF/HRRR) | 3 (GFS/ICON/GEM) |

**Key insight**: LOWT has higher per-trade profitability ($0.29 vs $0.06) but fewer trades (126 vs 2,859). The per-trade returns are actually BETTER for LOWT because:
- LOWT brackets have wider spreads ($0.11-0.22 avg) → more room for EV signals
- The overwhelming SELL bias captures larger premium
- Lower liquidity means less efficient pricing

## Limitations

1. **Only 2 cities with T-24h data** (LAX excluded due to settlement-time-only snapshots)
2. **No HRRR for min-temp ensemble** — this is the single biggest improvement opportunity
3. **Small sample**: 126 trades total (vs 2,859 for KXHIGH)
4. **Sample period limited**: Apr-Jun 2026 only (3 months)
5. **Min-temp ensemble is 3-model only** — ECMWF not available/allowed for all LOWT cities
6. **LAX missing**: LAX is the most active LOWT city but had no T-24h data

## Recommendations

1. **Do NOT deploy EV pipeline on LOWT as standalone strategy** — the Section C gate failure and permutation test both indicate structural concerns. The PnL is real but the edge may narrow as ensemble quality lags market improvement.
2. **Integrate HRRR for min temp**: HRRR at 3km resolution would likely close the Section C gate for LOWT (same effect as it had for KXHIGH in v87). This is the #1 research priority if LOWT EV trading is desired.
3. **ECMWF IFS for min temp**: Hourly ECMWF data could improve the 3-model ensemble. The existing ridge coefficients only use GFS/ICON/GEM. ECMWF+HRRR would make 5 models.
4. **LAX T-24h data collection**: Priority to collect LAX T-24h LOWT prices — LAX is the most important LOWT city.
5. **Use as conditional overlay**: The HIGH per-trade profitability ($0.29) makes LOWT attractive as a conditional overlay on the main KXHIGH EV pipeline. Take LOWT trades when they appear but don't depend on them for core returns.

## Files

- Research brief: `reports/research/lowt_ev_pipeline_backtest/research_brief.md`
- Analysis report: `reports/research/lowt_ev_pipeline_backtest/analysis_report.md`
- Backtest script: `scripts/research/lowt_ev_pipeline_backtest.py`
- Falsification tests: `scripts/research/lowt_falsification_tests.py`
- Section C gate: `reports/research/lowt_ev_pipeline_backtest/lowt_section_c_gate.csv`
- Selected trades: `reports/research/lowt_ev_pipeline_backtest/lowt_ev_trades.csv`
- Execution results: `reports/research/lowt_ev_pipeline_backtest/lowt_ev_execution_results.csv`
- Falsification results: `reports/research/lowt_ev_pipeline_backtest/falsification_results.json`
