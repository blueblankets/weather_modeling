# Analysis Report: LAX KXLOWT EV Pipeline Backtest

## Mode: New Direction

## Hypothesis
The LAX KXLOWT EV pipeline, using the GFS+HRRR direct mean ensemble prediction (which passes the Section C gate at -0.016°F advantage), will generate positive total maker PnL when backtested across 73 resolved events with taker/maker/inside execution models.

## Summary

| Metric | GFS+HRRR Direct Mean | 4-model Ridge |
|--------|:--------------------:|:-------------:|
| Trades | 212 | 228 |
| **Maker PnL** | **+$20.24** | **+$28.08** |
| Taker PnL | +$31.17 | +$41.11 |
| Inside PnL | +$25.70 | +$34.59 |
| Win rate | 14.2% | 14.5% |
| Avg PnL/trade (maker) | $0.0955 | $0.1232 |
| Avg spread | 5.2¢ | 5.7¢ |
| Avg |EV| | 16.5¢ | 25.0¢ |
| BUY_YES / SELL_YES | 54 / 158 | 68 / 160 |
| Permutation p | 0.0500 | 0.0035 |
| Section C Gate | **PASS** (-0.016°F) | **FAIL** (+1.788°F) |

## Falsification Check

| Criterion | GFS+HRRR | 4-model Ridge |
|-----------|:--------:|:-------------:|
| F1: Positive maker PnL | PASS (+$20.24) | PASS (+$28.08) |
| F2: Permutation p < 0.05 | **FAIL** (p=0.0500) | PASS (p=0.0035) |
| F3: Not both execution models lose | PASS | PASS |
| F4: Section C gate passes | PASS | **FAIL** |
| F5: SELL dominates BUY (mechanism consistency) | PASS (sell=$17.66, buy=$2.58) | PASS (sell=$22.06, buy=$6.02) |
| **Total failures** | 1/5 | 1/5 |
| **Verdict** | **Borderline viable** | **Mechanism-inconsistent** |

## Key Findings

### 1. GFS+HRRR Direct Mean: Borderline Viable

The GFS+HRRR model passes the Section C gate (-0.016°F advantage) and generates positive PnL (+$20.24 maker, 212 trades). However, the permutation test is borderline at p=0.0500 (just at the 0.05 threshold). This means the PnL is barely significant — there's approximately a 5% chance it could be explained by random label shuffling.

The very low win rate (14.2%) with positive PnL is consistent with the SELL-heavy strategy: 158/212 trades (74.5%) are SELL_YES, collecting premium on overpriced brackets that rarely hit. The known structural SELL bias in LOWT markets (probability sums averaging 1.238 vs ideal 1.0) drives this mechanism — the market systematically overprices brackets, and selling them at T-24h profits from the correction regardless of prediction accuracy.

### 2. 4-model Ridge: PnL Significant but Mechanism Broken

The 4-model Ridge generates the highest PnL (+$28.08, p=0.0035) but fails the Section C gate spectacularly (MAE=3.344°F vs market 1.556°F). This is a **mechanism-inconsistent** result — the ensemble predicts temperature worse than the market, yet the EV pipeline still makes money.

This happens because the 4-model Ridge's larger sigma (3.34°F vs 1.94°F) produces extreme p_hit values (very low for tight brackets, very high for wide ones), pushing more brackets past the spread filter and generating EV that exploits the market's overpricing structure rather than any temperature prediction advantage.

**Critical implication**: The permutation test alone is insufficient to validate a strategy. A strategy can pass permutation testing while relying on a broken mechanism. The Section C gate is the essential first gate — without it, PnL is spurious and should not be trusted.

### 3. LAX LOWT vs Other LOWT Cities

| City-Model | Trades | Maker PnL | WR | Avg/trade | Section C |
|------------|:------:|:---------:|:--:|:---------:|:---------:|
| LAX GFS+HRRR | 212 | +$20.24 | 14.2% | $0.0955 | PASS (marginal) |
| LAX 4-model Ridge | 228 | +$28.08 | 14.5% | $0.1232 | FAIL |
| KSFO 4-model (v92) | 105 | +$18.53 | 61.9% | $0.1765 | PASS |
| KMDW 3-model (v92) | 198 | +$9.95 | 48.0% | $0.0502 | PASS |
| **Ksfo/Mdw combined** | **303** | **+$28.48** | **52.8%** | **$0.0940** | PASS |

LAX under GFS+HRRR ($0.0955/trade) is comparable to the KMDW/KSFO combined average ($0.0940/trade) but with a dramatically lower win rate (14.2% vs 52.8%). The LAX strategy makes money by selling expensive but low-probability brackets — it's a "many small wins, occasional large loss" profile.

### 4. Liquidity and Spread Constraints

LAX LOWT spreads are notably wider than KXHIGH (avg 5.2¢ vs ~1.6¢ for KXHIGH). The filter `|EV| > spread + $0.0055` eliminated 55% of bracket-rows. However, the 212 trades that passed the filter did so because the EV values are large enough (avg 16.5¢) to overcome the spread.

The T-24h data shows that only 64.2% of LAX LOWT brackets have spreads < 10¢, confirming the liquidity constraint from the v93 report.

## Recommendations

1. **Do NOT deploy LAX LOWT EV pipeline standalone.** The GFS+HRRR result is borderline (p=0.0500) and lacks the strong statistical significance needed for deployment. The 4-model Ridge result is contaminated by a failing Section C gate.

2. **Do NOT treat the 4-model Ridge result as valid.** Despite passing permutation tests, the model fundamentally fails at temperature prediction (MAE 3.344°F). PnL comes from structural overpricing, not skill.

3. **LAX LOWT does not add a strong new signal.** The $0.0955/trade is comparable to what KMDW already contributes ($0.0502/trade) but with worse statistical properties (p=0.050 vs KMDW's unknown but higher confidence).

4. **Follow the same recommendation as v91: LOWT EV pipeline is a conditional overlay, not a standalone strategy.** The LAX result reinforces this — LAX makes money but the mechanism is marginal.

5. **Focus on KXHIGH (max temp) for the EV pipeline**, where 13/13 cities pass the gate with HRRR, and the combined maker PnL is +$162.33 across 2,859 trades with strong statistical significance.

## Files

- `reports/research/lax_lowt_ev_pipeline_backtest/research_brief.md` — Research brief (12 sources)
- `reports/research/lax_lowt_ev_pipeline_backtest/source_register.md` — Source register
- `reports/research/lax_lowt_ev_pipeline_backtest/lax_lowt_ev_trades_combined.csv` — 440 trade records
- `reports/research/lax_lowt_ev_pipeline_backtest/lax_lowt_ev_summary.csv` — Per-model summary
- `reports/research/lax_lowt_ev_pipeline_backtest/lax_lowt_gate_recheck.csv` — Section C gate re-verification
- `reports/research/lax_lowt_ev_pipeline_backtest/lax_lowt_permutation_test.csv` — Permutation test (500 iters)
- `reports/research/lax_lowt_ev_pipeline_backtest/lax_lowt_permutation_extended.csv` — Permutation test (2000 iters)
- `reports/research/lax_lowt_ev_pipeline_backtest/lax_lowt_falsification_check.csv` — Falsification check results
- `scripts/research/lax_lowt_ev_pipeline_backtest.py` — EV pipeline script
