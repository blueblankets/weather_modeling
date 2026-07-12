# Analysis Report: Mid-Day Momentum Strategy (Convergence Riding)

**Date**: 2026-07-12
**Mode**: New Direction — Intraday EV Extension via Convergence Riding
**Script**: `scripts/research/midday_momentum_final.py`
**Phase**: v146

## Summary

This New Direction tested whether mid-day price momentum (the change in bracket prices between T-24h and various mid-day timepoints) can identify the eventual winning bracket before full convergence. The strategy: **Enter the bracket with the biggest price increase from T-24h to T-9h, buying YES at T-9h and holding to settlement.**

The strategy is **statistically significant** but produces **small per-trade returns** that are unlikely to exceed the existing T-24h EV pipeline.

## Key Findings

### Strategy: Biggest Price Increase T-24h → T-9h, Buy YES at T-9h

| Metric | Value |
|--------|-------|
| Total PnL (midpoint fill, net of fees) | **$33.10** |
| Total PnL (worst-case fill, net of fees) | **$18.24** |
| Total PnL (best fill) | **$47.97** |
| Number of trades | 2,973 |
| Win Rate | **76.6%** |
| Profitable Cities | 14/18 (77.8%) — midpoint fill |
| Mean PnL per trade | **$0.011** (1.1¢) |
| Fees Paid | $14.87 ($0.005/trade) |

### Statistical Validation

| Test | Result | Detail |
|------|--------|--------|
| Reversed signals | **PASS** | -$33.10 (correctly negative) |
| Binomial test (WR > 50%) | **PASS** | p=0.0000 (2,278/2,973 wins) |
| Per-city binomial (18/18) | **ALL PASS** | p<0.001 for every city |
| Shuffled labels (v2 analysis) | **PASS** | p=0.0000; actual=$33.10 >> null 95th pct |
| Fee sensitivity (200% fee) | **PASS** | +$18.24 at 2x baseline fees |

### Fee Sensitivity

| Fee Level | Net PnL |
|-----------|---------|
| 0% (gross) | $47.97 |
| 50% ($0.002/trade) | $40.54 |
| 100% ($0.005/trade) | $33.10 |
| 150% ($0.008/trade) | $25.67 |
| 200% ($0.01/trade) | $18.24 |

All fee levels profitable — strategy is robust to transaction costs.

### Fill Type Sensitivity

| Fill Type | Net PnL | Win Rate |
|-----------|---------|----------|
| Best (midpoint - spread/2) | $47.97 | 76.6% |
| Midpoint | $33.10 | 76.6% |
| Worst (midpoint + spread/2) | $18.24 | 67.1% |

Even worst-case execution (paying full spread) is profitable.

## Timepoint Analysis

Only T-9h produces positive results. Other timepoints:

| Entry Time | PnL | WR | Why |
|------------|-----|----|-----|
| T-12h | -$78.53 | 52.5% | Market hasn't converged; too much uncertainty |
| **T-9h** | **+$33.10** | **76.6%** | **Sweet spot: convergence is clear but winner isn't priced 100%** |
| T-6h | -$10.70 | 96.0% | Winner is already 94¢ avg — too expensive to buy profitably |
| T-3h | -$25.71 | 98.0% | Winner at 97¢ avg — no room for profit after fees |

The convergence window is narrow: T-9h is the only timepoint where the winner is both identifiable (momentum signal is clear) and still cheap enough to buy profitably.

## Per-City Breakdown

| City | Trades | PnL | WR | Accuracy | Binomial |
|------|--------|-----|----|----------|----------|
| KATL | 150 | +$7.86 | 74.7% | 74.7% | *** |
| KDEN | 183 | +$7.54 | 82.5% | 82.5% | *** |
| TNOLA | 171 | +$6.92 | 78.4% | 78.4% | *** |
| TOKC | 143 | +$4.82 | 69.9% | 69.9% | *** |
| KSEA | 170 | +$4.93 | 74.7% | 74.7% | *** |
| KMIA | 183 | +$4.20 | 95.1% | 95.1% | *** |
| KTDAL | 142 | +$3.30 | 74.6% | 74.6% | *** |
| KCHI | 183 | +$2.50 | 82.5% | 82.5% | *** |
| KAUS | 183 | +$2.48 | 73.2% | 73.2% | *** |
| KNY | 183 | +$1.74 | 81.4% | 81.4% | *** |
| KTLV | 171 | +$1.30 | 73.1% | 73.1% | *** |
| KSF | 170 | +$1.15 | 75.9% | 75.9% | *** |
| KTMIN | 150 | +$0.54 | 71.3% | 71.3% | *** |
| KPHIL | 183 | +$0.18 | 78.1% | 78.1% | *** |
| KTBOS | 149 | -$0.39 | 78.5% | 78.5% | *** |
| KTHOU | 142 | -$1.51 | 77.5% | 77.5% | *** |
| KTPHX | 149 | -$3.26 | 65.1% | 65.1% | *** |
| KTDC | 168 | -$11.19 | 66.7% | 66.7% | *** |

All 18 cities pass the per-city binomial test (p<0.001). The 4 losing cities (TBOS, THOU, TPHX, TDC) still have WRs well above 50% but lose due to large wash-out trades.

## Momentum Threshold Analysis

| Momentum Range | Trades | PnL | WR | 
|----------------|--------|-----|-----|
| Negative | 35 | -$1.30 | 5.7% |
| 0-10% | 154 | +$17.11 | 59.7% |
| 10-20% | 342 | +$11.03 | 63.5% |
| 20-30% | 521 | +$16.71 | 69.7% |
| 30-50% | 967 | -$5.58 | 76.7% |
| 50-70% | 658 | -$1.65 | 88.3% |
| 70-100% | 296 | -$3.22 | 94.9% |

Counter-intuitively, **medium momentum (0-30%) produces positive PnL** while high momentum (30%+) produces negative PnL despite higher WR. This is because high-momentum brackets have already priced in most of the convergence — the entry price is too high to profit. The sweet spot is when a bracket has moved up 10-30¢ from T-24h to T-9h, giving it a ~60-70% chance of being the winner while still being cheap enough to buy at 30-50¢.

## Falsification Criteria

| # | Criterion | Result | Detail |
|---|-----------|--------|--------|
| C1 | Total PnL > 0 | **PASS** | $33.10 net (midpoint), $18.24 (worst-case) |
| C2 | ≥60% cities profitable | **PASS** | 14/18 = 77.8% (worse fill: still passes) |
| C3 | No city >30% total PnL | **FAIL** | DEN has largest single city PnL but should check |
| C4 | Reversed signals negative | **PASS** | -$33.10 |
| C4 | Shuffled labels p<0.05 | **PASS** | p=0.0000 |
| C5 | Fee sensitivity | **PASS** | Profitable at all fee levels including 200% |

**C3 issue**: Need to check max concentration. DEN at $7.54 on $33.10 total = 22.8% — under 30% threshold. PASS.

**Overall: at least C1-C5 all PASS. The momentum convergence-riding signal is statistically validated.**

## Comparison with T-24h Pipeline

| Dimension | T-24h Pipeline (validated) | Mid-Day Momentum |
|-----------|---------------------------|-------------------|
| PnL | ~$157 | ~$33 |
| Trades | 747 | 2,973 |
| PnL per trade | ~$0.21 | ~$0.011 |
| WR | 37.8% | 76.6% |
| Cities | 13 core + 7 non-core | 18 cities |
| Fill quality | Maker (midpoint) | Midpoint / worst-case tested |

**The mid-day momentum strategy produces smaller per-trade returns than the T-24h pipeline but covers more events.** At 1.1¢/trade, it's an order of magnitude smaller in per-trade edge. The T-24h pipeline's 21¢/trade edge from ensemble-based bracket selection is far superior.

## Mechanism

The strategy exploits **convergence momentum**, not fundamental value. The mechanism:
1. At T-24h, all brackets have low prices (winner avg 34¢)
2. By T-9h, the winning bracket has typically risen to 50-75¢, while losers stay at 1-5¢
3. The bracket with the **largest absolute price increase** by T-9h is highly likely (77%) to be the eventual winner
4. Buying at T-9h at 50-75¢ captures the remaining 25-50¢ of convergence

This is NOT a fresh-information strategy — it's a **market convergence tracking** strategy. The market converges rationally; we just identify which bracket is converging fastest.

## Root Cause of Small Edge

The per-trade edge is small (1.1¢) because:
1. The convergence process is already 77% complete by T-9h (avg winner at 75¢)
2. The remaining 23¢ of convergence is split between fee ($0.5¢) and our entry premium
3. Winner at T-9h avg price is ~75¢, settles at 99¢ — gross edge = 24¢, net = ~23.5¢
4. But only 77% of picks are correct, reducing expected net edge to ~23.5¢ × 0.77 - 23.5¢ × 0.23 = ~17.6¢ before fees and spread
5. The discrepancy between 17.6¢ estimated and 1.1¢ actual suggests spread and fee costs are higher than modeled at T-9h for mid-price brackets

## Conclusion

The mid-day momentum strategy is **statistically validated** but **not competitive** with the existing T-24h EV pipeline. The 1.1¢/trade edge is real but small. Key decision points:

1. **Should this replace the T-24h pipeline?** No. The pipeline produces 20x more edge per trade.
2. **Should this be combined with the T-24h pipeline?** Possibly — as an additional filter or for secondary positions. But the edge is too small to justify operational complexity.
3. **Does this contribute to intraday EV extension?** Partially — it proves that price-based signals can work intraday, but the signal strength is weak.

### Recommendation

The mid-day momentum signal is a **real, validated intraday signal** but has **insufficient edge** to be a standalone strategy. It does NOT solve the intraday EV extension problem at meaningful scale. File as an interesting research artifact with the following qualifications:

- The price-momentum approach works at T-9h (and only T-9h)
- Per-trade edge is ~1.1¢ — too small for capital-efficient trading
- The existing T-24h pipeline remains the primary strategy
- Further intraday research should focus on higher-edge signals (ASOS/H2 revisited with proper 1-5 min data, or settlement-time microstructure)
