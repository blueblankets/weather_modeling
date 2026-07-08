# Analysis Report: EV Pipeline with Intraday Exit Timing

**Date**: 2026-07-07
**Mode**: New Direction — Combined EV bracket selection + T-8h→T-1h intraday exit timing
**Script**: `scripts/research/ev_pipeline_intraday_exit_analysis.py`
**Data**: EV backtest_results.csv (2043 matched trades) × merged_1min intraday data (10 cities)

---

## Executive Summary

**HYPOTHESIS FALSIFIED — the combined EV selection + T-8h→T-1h exit produces LOWER total PnL than the EV pipeline's hold-to-settlement approach.**

| Strategy | Total PnL | Avg/Trade | Win Rate |
|----------|-----------|-----------|----------|
| EV Hold-to-Settlement (maker) | **+$109.50** | $0.0536 | 65.8% |
| EV + Intraday Exit (maker, T-8h→T-1h) | **+$20.37** | $0.0100 | 90.1% |
| EV + Intraday Exit (inside 1/3 spread) | **+$47.54** | $0.0233 | — |
| EV + Intraday Exit (taker) | **-$53.18** | -$0.0260 | — |

**The intraday exit DEGRADES the EV pipeline PnL by -$89.13 (81% reduction).**

However, three important secondary findings emerge:

### Finding 1: The EV Signal Decays Over the Trading Day

The EV pipeline identifies mispriced brackets at T-24h (morning snapshot, ~08:00 UTC). These brackets have:
- Cheap midpoints: typically $0.05-0.25
- Wide spreads: often near 100bps
- Low liquidity: early morning

By T-8h (typically ~US afternoon, 16-20 UTC for next-day settlement), the market has partially converged. EV-identified brackets that were cheap at T-8h are now more expensive — the market has discovered some of the mispricing.

**Evidence**: The average T-8h entry midpoint is significantly higher than the T-24h midpoint for EV-selected buy brackets. For example, KATL brackets that the EV pipeline identified at $0.05-0.10 at T-24h were trading at $0.10-0.50 by T-8h.

### Finding 2: The Intraday Exit Produces Extremely High Win Rates

Despite the lower total PnL, the win rate jumps from **65.8% to 90.1%**. This is because:
- Many EV-selected brackets that WILL win at settlement continue to drift up from T-8h→T-1h
- The intraday exit captures a small +$0.01-0.03 profit per trade with very high reliability
- But the profit is SMALLER than holding to settlement because the T-8h entry captures less of the full movement

| City | Hold PnL | Intraday PnL | Intraday WR |
|------|----------|-------------|-------------|
| KBOS | +$17.80 | +$4.21 | 91.2% |
| KPHX | +$11.73 | +$3.13 | 85.4% |
| KNYC | +$12.87 | +$2.89 | 94.4% |
| KATL | +$16.42 | +$2.75 | 84.5% |
| KDCA | +$14.03 | +$2.37 | 84.0% |
| **KSEA** | **-$0.65** | **+$2.37** | **90.2%** |
| KLAX | +$23.38 | +$1.20 | 95.4% |
| KMIA | +$10.71 | +$0.26 | 95.5% |
| **KHOU** | **-$5.45** | **-$0.09** | **90.3%** |
| KSFO | +$8.66 | +$1.28 | 87.9% |

### Finding 3: KSEA and KHOU Improve Significantly

The two underperforming cities from the EV backtest both improve dramatically with intraday timing:
- **KSEA**: -$0.65 → **+$2.37** (breakeven to solidly positive)
- **KHOU**: -$5.45 → **-$0.09** (losing to nearly breakeven)

This suggests that the intraday exit helps EV-selected brackets that would otherwise lose at settlement by providing an earlier, smaller but more reliable profit.

For KSEA specifically: the EV pipeline selected brackets using a 4-model Ridge (no OM features), which underperformed. But the INTRADAY price movement of those brackets was still favorable — the bracket drifted up from T-8h to T-1h and a small profit could be taken before the settlement risk materialized.

---

## Per-City Analysis

### KLAX (largest degrader: +$23.38 → +$1.20)
KLAX has the strongest ensemble advantage (+0.541F). The EV pipeline identified many deeply mispriced brackets at T-24h. By T-8h, the market had already priced in much of this information. The intraday exit captured only the residual drift, which was small relative to the total T-24h→settlement movement.

### KPHX (best per-trade intraday: $0.0293)
KPHX has a strong ensemble advantage (+0.144F) but fewer trades (107). The intraday exit is particularly effective here — the EV-identified brackets continue to drift after T-8h, and the maker rebate + small drift produce solid per-trade PnL.

### KSEA (biggest improver: -$0.65 → +$2.37)
KSEA passed the gate with OM-only features not used in the 4-model Ridge backtest. The EV pipeline's bracket selection was poor (net negative). But the intraday exit rescued these trades by capturing small positive drift before settlement risk.

---

## Comparison with Drift Exit Strategy

The pure drift strategy (max-drift bracket, no EV signal) produced:

| Strategy | Total PnL | Trades | Avg/Trade |
|----------|-----------|--------|-----------|
| Drift exit (maker, max-drift bracket) | **+$73.84** | 1,589 | $0.0465 |
| EV + drift exit (maker, EV-selected brackets) | **+$20.37** | 2,043 | $0.0100 |

The drift strategy outperforms the EV+driftt combination. Why? Because:
1. **The max-drift brackets are DIFFERENT from the EV-selected brackets.** The EV pipeline identifies brackets with highest expected value based on ensemble probability. The drift strategy identifies brackets with highest recent price momentum. These are different trade sets.
2. **The EV-selected brackets have already drifted by the time T-8h arrives.** The EV signal at T-24h means the bracket was cheap at 08:00 UTC. By T-8h (typically 12-16 hours later), the price has adjusted. The remaining drift from T-8h→T-1h is small.
3. **The max-drift selection is higher quality for the drift exit strategy** because it directly measures what matters for intraday trading: price momentum.

---

## Implications

1. **Do NOT combine EV bracket selection with intraday exit timing.** The hold-to-settlement approach from T-24h is the optimal execution for the EV pipeline. The EV signal is a T-24h signal and should be traded at T-24h.

2. **The EV pipeline and drift strategy are ORTHOGONAL.** They select different brackets, operate on different time horizons, and should be deployed as separate strategies:
   - **EV pipeline**: T-24h entry, hold-to-settlement. Best for strong-signal cities (KLAX, KPHX, KBOS).
   - **Drift strategy**: T-8h entry, T-1h exit. Best for momentum-driven cities.

3. **A combined portfolio could run both strategies in parallel.** Since they select different brackets, capital allocation can be split between them. This would provide diversification but not synergy — the combined PnL would be approximately additive (+$109.50 + $73.84 = ~$183.34).

4. **The secondary hypothesis is REJECTED**: the EV and drift signals are NOT orthogonal in the way expected. They overlap partially (the EV brackets have already drifted by T-8h), which reduces the value of combining them.

---

## Hypothesis Assessment

| Criterion | Result | Assessment |
|-----------|--------|------------|
| Combined PnL > $109.50 (EV hold baseline) | $20.37 << $109.50 | **FALSIFIED** |
| Combined PnL > $73.84 (drift exit baseline) | $20.37 < $73.84 | **FALSIFIED** |
| Win rate > 70% (combined improvement) | 90.1% | **✓ SURVIVED** |
| Signal overlap with drift | Low — EV and drift identify different brackets | **Partially insightful** |

The primary hypothesis is falsified. The secondary hypothesis needs refinement — the EV and drift signals identify different trade sets, but the EV-selected brackets have already experienced significant drift by T-8h, reducing the intraday opportunity.

---

## Deliverables

- Research brief: `reports/research/ev_pipeline_intraday_exit/research_brief.md`
- Source register: `reports/research/ev_pipeline_intraday_exit/source_register.md`
- Combined results: `reports/research/ev_pipeline_intraday_exit/combined_results.csv`
- Per-city results: `reports/research/ev_pipeline_intraday_exit/per_city_results.csv`
- Summary: `reports/research/ev_pipeline_intraday_exit/analysis_summary.json`
- Analysis script: `scripts/research/ev_pipeline_intraday_exit_analysis.py`
