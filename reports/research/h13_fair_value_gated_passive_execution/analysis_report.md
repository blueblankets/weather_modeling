# Analysis Report: H13 — Fair-Value-Gated Passive Execution

## Mode

**New Direction** — H13 from RESEARCH_DIRECTIONS.md. Tests whether maker (passive-limit-order) execution can monetize KXHIGH microstructure signals by earning the spread instead of paying it.

## Hypothesis

A maker (passive-limit-order) strategy that posts bids/asks on extreme spread-change events — spread compression (narrowing) → buy at the bid, spread expansion (widening) → sell at the ask — can generate positive EV by earning the spread instead of paying it.

## Executive Summary

**HYPOTHESIS PARTIALLY CONFIRMED** — but only for SELL-on-expansion. BUY-on-compression fails systematically.

The key directional asymmetry: spread compression is followed by bid price reversal (mean reversion), while spread expansion is followed by ask price normalization. Selling at the ask during expansion captures the subsequent spread normalization. Buying at the bid during compression loses money because the bid price continues to drop.

### SELL-on-Expansion Maker Strategy

| Metric | Value |
|--------|-------|
| Total PnL | **+$1,609.98** |
| Total trades | 308,359 |
| Per-trade edge | **+$0.0052** (0.52¢) |
| Win rate | 52-56% across cities |
| Cities positive | **19/19 (100%)** |
| Mean EV across cities | $0.0059 (range $0.0014-$0.0105) |
| Fee sensitivity | Profitable at -20%, base, +20% fees |
| Placebo | Real +$0.0052 vs placebo -$0.0075, p=0.0000 |

### BUY-on-Compression Maker Strategy

| Metric | Value |
|--------|-------|
| Total PnL | **-$3,344.28** |
| Total trades | 299,543 |
| Per-trade edge | -$0.0112 |
| Win rate | 34-37% across cities |
| Cities positive | **0/19 (0%)** |

## Data

- **Source**: `data/processed/merged_1min/*.csv` — 19 KXHIGH cities
- **Period**: Test = Feb 15 - Feb 27, 2026 (train = Jan 1 - Feb 14)
- **Split**: Temporal (events ≤ Feb 14 train, > Feb 14 test)
- **Features**: 1-minute bid/ask OHLC — spread_change computed per bracket_ticker

## Falsification Results (SELL-on-Expansion)

| Criterion | Result | Detail |
|-----------|--------|--------|
| F1: Positive total PnL | **PASS** ✓ | +$1,609.98 across 19 cities |
| F2: ≥60% cities positive | **PASS** ✓ | 19/19 cities (100%) — passes easily |
| F3: Positive EV per trade | **PASS** ✓ | +$0.0052/trade; t-test vs zero: t=8.733, p=0.0000 |
| F4: Placebo | **PASS** ✓ | Real signal beats random-minute placebo: t=94.3, p=0.0000. Randomized maker at ask yields -$0.0075/trade |
| F5: Fee sensitivity (±20%) | **PASS** ✓ | Profitable at 0.6¢ (-20%): +$0.0042; at 0.8¢ (+20%): +$0.0014 |

## Root Cause Analysis

### Why SELL-on-Expansion Works
1. When spread expands (widens sharply), the ask price has moved up faster than the bid — indicating selling pressure or market maker pullback
2. Over the next 5 minutes, the spread normalizes: the ask price drops back toward the midpoint
3. A maker who sold YES (entered at the elevated ask) can buy back at the normalized ask price 5 minutes later, capturing the spread normalization
4. The effect is consistent across all 19 cities — it is a microstructure universal

### Why BUY-on-Compression Fails
1. Spread compression (narrowing) predicts a brief positive midpoint return (H11 confirmed this)
2. BUT the bid price does NOT follow the midpoint upward — the bid actually drops slightly after compression events (mean reversion)
3. Entering at the bid during compression and exiting at the bid 5 minutes later loses $0.01/trade because:
   - Bid prices have a slight downward bias after compression events
   - The 0.7¢ taker exit fee adds to the loss
4. This is the same root cause as H11: the signal is real but too weak to overcome frictions. Even maker execution cannot save the compression side.

### The Asymmetry
The asymmetry between compression and expansion makes sense microstructurally:
- **Spread expansion** is a more persistent signal: when the market widens, it tends to stay wide for a few minutes, giving the maker time to enter at the unfavorable side and exit as it normalizes
- **Spread compression** is quickly reversed: the narrowing is typically followed by re-widening, and the bid price drops during this re-widening

## Interpretation

### For the Intraday EV Extension Problem
- H13 does NOT solve the intraday EV extension at scale for the full pipeline. The per-trade edge of 0.5¢ is too small for capital-efficient deployment.
- The SELL strategy is directionally profitable (19/19 cities) but the economics are thin.
- **However**: H13 confirms that **maker microstructure execution is viable** for KXHIGH. The signal exists and can be captured with passive orders.
- The SELL side of H13 could be deployed as a secondary overlay: when spread expands and no intraday EV signal is present, sell YES at the ask as a market-making fill to capture the 0.5¢ edge.

### Comparison to Prior Work
- **H11** (taker on spread compression): FALSIFIED. Taker execution loses -$0.0474/trade.
- **H13 SELL** (maker on spread expansion): PASSES all 5 criteria. Per-trade edge +$0.0052, across all 19 cities.
- **H13 BUY** (maker on spread compression): FAILS. Per-trade edge -$0.0112, 0/19 cities positive.
- **H4** (information-void MM): PASSES 4/5. Market making is viable but requires directional gate.
- The SELL side of H13 provides a directional gate: only sell during expansion events, not continuously.

### Why the Fair-Value Gate Was Dropped
The initial brief proposed a fair-value gate using ensemble forecasts. This was abandoned because:
1. The naive Gaussian probability model (ensemble_mean as mean, ensemble_spread as sigma) systematically undervalued bracket probabilities, making >90% of compression events appear "overvalued"
2. The pure microstructure signal (spread-change percentile) was cleaner and more robust than a miscalibrated fair-value model
3. Adding fair value did not improve the PnL in any tested configuration

## Files Produced
- `reports/research/h13_fair_value_gated_passive_execution/research_brief.md` — 20 sources
- `reports/research/h13_fair_value_gated_passive_execution/source_register.md` — 20 sources
- `reports/research/h13_fair_value_gated_passive_execution/analysis_report.md` — This file
- `reports/research/h13_fair_value_gated_passive_execution/h13_phase3_results.json` — Full phase3 results
- `scripts/research/h13_fair_value_gated_passive_execution.py` — Phase 1 analysis script
- `scripts/research/h13_phase2_diag.py` — Phase 2 diagnostics
- `scripts/research/h13_phase3_honest_grid.py` — Phase 3 honest grid
- `scripts/research/h13_phase4_falsification.py` — Phase 4 falsification tests

## Verdict

**H13: Fair-Value-Gated Passive Execution — HYPOTHESIS PARTIALLY CONFIRMED (New Direction)**

SELL-on-expansion maker strategy passes all 5 falsification criteria. BUY-on-compression fails (strengthening the previous H11 finding).

The per-trade edge is small (+0.5¢) but universal (19/19 cities). This is the first KXHIGH microstructure strategy to achieve positive PnL through maker execution, proving that microstructure signals in KXHIGH can be monetized if the execution channel is correct. The SELL-side edge is not large enough for standalone deployment but could serve as an intraday overlay for the T-24h pipeline.

**Do NOT revisit BUY-on-compression for KXHIGH microstructure.** The signal is consumed by bid price reversal.

## Recommendations
1. Do NOT pursue H13 further as a standalone strategy — per-trade edge is too thin
2. Record the directional asymmetry (SELL yes on expansion works, BUY yes on compression fails) as a durable research artifact for future microstructure work
3. If future work involves depth data (L2 orderbook), the expansion→sell signal may be stronger with proper queue position modeling
4. Consider combining H13 SELL with H9 nowcast: sell YES on expansion events where the nowcast says temperature will NOT exceed the bracket threshold
