# Loop State

Date: 2026-07-08 (update — KXLOWT EV Pipeline Backtest Completed)

## Loop Control Guardrail

Workers must not create successor Kanban tasks. This task completes a self-contained research arc without handoff.

## Completed Work

### KXLOWT EV Pipeline Backtest (New Direction) — COMPLETED 2026-07-08

**Mode**: New Direction — First-ever EV pipeline test on KXLOWT (min temperature) markets.

**Hypothesis**: The ensemble-based CDF bracket EV strategy works for KXLOWT min-temperature markets in Chicago and San Francisco.

**Result**: **PARTIALLY CONFIRMED with critical caveat.** The EV pipeline IS profitable on LOWT (+$36.60 maker, 81.0% WR, both cities positive) BUT the Section C gate fails. Key findings:

#### Section C Gate Fails for LOWT
| City | Ensemble MAE | Market MAE | Advantage | Gate |
|------|-------------|-----------|-----------|------|
| Chicago (KMDW/KORD) | 1.697F | 1.551F | +0.146F | FAIL |
| San Francisco (KSFO) | 1.093F | 1.036F | +0.057F | FAIL |

**Root cause**: The LOWT 3-model ensemble has NO HRRR component and NO ECMWF. Min-temp forecasting is inherently harder than max-temp (boundary-layer decoupling, radiative cooling effects at night). The KXHIGH Section C gate passes 13/13 WITH HRRR. The LOWT gate would likely also pass WITH HRRR for min temp.

#### Despite Gate Failure: EV Pipeline Profitable
| Execution | Total PnL | N | Avg/Trade | WR |
|-----------|-----------|----|-----------|-----|
| Maker | **+$36.60** | 126 | $0.2905 | 81.0% |
| Taker | **+$25.37** | 126 | $0.2013 | 81.0% |
| Inside | **+$40.01** | 126 | $0.3176 | 81.0% |

Both cities profitable: KMDW +$18.23 (66 trades), KSFO +$18.38 (60 trades).

#### Why Profit Despite Gate Failure
93.7% of trades are SELL_YES (ensemble overpricing signal). The ensemble identifies WHICH brackets are overpriced (correct bracket selection) even though its temperature mean is slightly worse than the market. This is consistent with the v90 CDF calibration finding: EV edge from bracket selection, not absolute probability accuracy.

#### Critical Caveat: Permutation Test Fails
Shuffled labels test: p=0.996 (actual result at bottom 0.4% of shuffled distribution). The strategy's PnL is driven by structural SELL bias (selling $0.45 premium, collecting profit unless bracket hits), not by predictive skill distinguishable from random outcomes with the same hit rate.

#### Falsification Results
| Test | Result |
|------|--------|
| Shuffled labels (p < 0.05) | FAIL (p=0.996) |
| Reversed signals lose | PASS |
| Both cities profitable | PASS |
| Maker PnL > $0 at EV≥$0.02 | PASS |
| Win rate > 55% | PASS (81.0%) |
| Outperforms naive strategy | PASS |
| **OVERALL** | **MIXED** |

#### Recommendation
1. **Do NOT deploy LOWT EV pipeline standalone** — structural concerns from permutation test
2. **HRRR integration for min temp** is the #1 improvement to close Section C gate
3. LOWT can be used as **conditional overlay** on main KXHIGH pipeline given high per-trade profitability
4. LAX T-24h data collection needed for most important LOWT city

#### Research deliverables
- Brief: `reports/research/lowt_ev_pipeline_backtest/research_brief.md` (20 sources)
- Analysis report: `reports/research/lowt_ev_pipeline_backtest/analysis_report.md`
- Script: `scripts/research/lowt_ev_pipeline_backtest.py`
- Falsification tests: `scripts/research/lowt_falsification_tests.py`
- Section C gate: `reports/research/lowt_ev_pipeline_backtest/lowt_section_c_gate.csv`
- Selected trades: `reports/research/lowt_ev_pipeline_backtest/lowt_ev_trades.csv`
- Execution results: `reports/research/lowt_ev_pipeline_backtest/lowt_ev_execution_results.csv`
- Falsification results: `reports/research/lowt_ev_pipeline_backtest/falsification_results.json`

## Previously Completed Work

### KXHIGH Historical Adverse Selection Analysis (New Direction) — COMPLETED 2026-07-08
**Result**: HYPOTHESIS STRONGLY CONFIRMED. Maker fills on KXHIGH do NOT systematically suffer from adverse selection. Only 7.5% adverse fills across 179K simulated orders. Net PnL +$0.0419/trade, 92.7% positive rate. All 13 cities pass. Adverse selection concern blocking Phase 1 resolved.

### CDF Calibration Quality for Bracket-Level EV Estimation (New Direction) — COMPLETED 2026-07-08
**Result**: HYPOTHESIS FALSIFIED for absolute probability estimation (Brier Skill Score -0.211). BUT: EV ranking robust to sigma ±50% (0.0% events change). Edge from bracket selection, not absolute prob. No pipeline changes needed.

### Mu_k Estimation Method Comparison (New Direction) — COMPLETED 2026-07-08
**Result**: PARTIALLY CONFIRMED. Probability-weighted mean is best (1.6% MAE reduction, 5/10 cities improve). Recommendation: switch default mu_k to pw_mean.

### 13-City HRRR-Enhanced EV Pipeline Backtest (Prior Strategy Refinement) — COMPLETED 2026-07-08
**Result**: HYPOTHESIS STRONGLY CONFIRMED. +$162.33 maker (+49% over baseline). ALL 13 cities profitable. Previously losing KHOU/KSEA turned.

### HRRR High-Resolution Forecast Integration (New Direction) — COMPLETED 2026-07-08
**Result**: HYPOTHESIS STRONGLY CONFIRMED. HRRR improves ensemble for 13/13 cities (avg +0.74°F). All 3 previously "structurally hard" cities (KPHL, KORD, KDEN) now pass Section C gate.

### (Earlier cycles: EV Pipeline Historical Backtest, Pre-Event Drift, KDEN Wind Correction, Model Market Assimilation, etc.)

## Automated (Do Not Touch)
- Jul 7 settlement monitoring (passive)
- Jul 9+ event availability checks (passive)
- GFS vs Market signal monitor (cron job, daily 14:00 PST)
- Forecast assimilation collector (cron job, every 60m)
