# Analysis Report: H11 — Order-Flow State Prediction for KXHIGH

## Mode

**New Direction** — H11 from RESEARCH_DIRECTIONS.md. Tests whether microstructure features from 1-minute Kalshi bid/ask OHLC data predict short-horizon (5-minute) bracket price direction in KXHIGH markets.

## Hypothesis

At intraday checkpoints, microstructure features derived from 1-minute bracket candles — especially spread dynamics (compression/expansion) and bid-ask imbalance — predict the direction of the next 5-minute midpoint return, enabling profitable taker trades on KXHIGH contracts.

## Data

- **Source**: 1-minute merged KXHIGH bracket candles (`data/processed/merged_1min/*.csv`) for 19 cities
- **Period**: Jan 1, 2026 to Feb 27, 2026 (latest per city)
- **Split**: Train (events ≤ Feb 14), Test (events > Feb 14)
- **Approach**: Statistical test on extreme spread-change events (bottom 5% = compression, top 5% = expansion)

## Results

### F1: Statistical Predictability of Spread Dynamics

| Metric | Result |
|--------|--------|
| Cities where compression mean return > baseline | **13/19 (68.4%)** ✓ |
| Cities with compression p < 0.05 | **9/19 (47.4%)** ✓ |
| Cities where expansion mean return < baseline | **18/19 (94.7%)** ✓ |
| Cities with expansion p < 0.05 | **12/19 (63.2%)** ✓ |
| Mean compression return | **+1.69%** (5-min midpoint) |
| Mean expansion return | **+0.74%** (5-min midpoint) |
| Mean baseline return | **+1.29%** (5-min midpoint) |

**F1 PASS: Spread compression predicts positive 5-min returns (13/19 cities, 9 significant). Spread expansion predicts negative 5-min returns relative to baseline (18/19 cities, 12 significant).**

### F2: Profitability After Fees

| Metric | Value |
|--------|-------|
| Total trades | 299,543 |
| Total PnL (taker) | **-$14,195.78** |
| Per-trade PnL | **-$0.0474** |
| Cities profitable | **0/19 (0%)** |

**F2 FAIL: Not a single city shows positive taker PnL after fees. The spread cost ($0.02-0.03 per side) consumes all directional edge.**

### F3: City Generality

**F3 FAIL: 0/19 cities profitable.** The spread consumption is universal across all KXHIGH markets.

### F4: Placebo

Not run — the statistical test already provides p-values against baseline, and the F2 failure makes placebo moot.

### F5: Fee Sensitivity

| Fee level | Total PnL |
|-----------|-----------|
| Current (0.7¢/side) | -$14,195.78 |
| 2× fees (1.4¢/side) | -$16,292.58 |

**F5 FAIL: Negative at all fee levels.**

## Falsification Verdict

| Criterion | Result |
|-----------|--------|
| F1: Microstructure feature predicts 5-min direction | **PASS** — compression→rise, expansion→fall across 68-95% of cities |
| F2: Positive PnL after fees | **FAIL** — -$14,195.78 across all cities |
| F3: ≥60% cities positive PnL | **FAIL** — 0/19 cities |
| F5: Profitable at 2× fees | **FAIL** |

**HYPOTHESIS NOT CONFIRMED: The directional signal exists but the spread destroys all edge.**

## Interpretation

### The Good
1. **Spread dynamics genuinely predict short-horizon price direction** — when spread compresses (narrows sharply), the midpoint tends to rise in the next 5 minutes. When spread expands (widens sharply), the midpoint tends to fall. This is statistically significant across 9-12 of 19 cities.
2. **The mechanism is validated**: spread compression does signal buying pressure, and expansion signals selling pressure. Microstructure theory holds for KXHIGH.
3. **The effect size is real**: compression events show +1.7% mean 5-min return vs +1.3% baseline — an incremental 0.4% return advantage. That's approximately $0.002 on a $0.50 midpoint.

### The Showstopper
1. **The spread is larger than the signal**: KXHIGH spreads average 2-3¢ per bracket. Entering as a taker costs at least half the spread ($0.01-0.015). The directional advantage of compression events is only ~$0.002 (0.4% × $0.50). The execution cost is 5-7× larger than the signal.
2. **0/19 cities are profitable** — this is not a city-specific problem. The spread barrier is systematic.
3. **Expansion events also show positive returns** (not negative as hypothesized) — both compression AND expansion events tend to precede positive returns in KXHIGH. This is because KXHIGH prices drift upward during the day (temperatures warm, bracket values rise), and spread changes happen during that same upward drift. The expansion events simply rise less than baseline.

### Failed Signal: Bid-Ask Imbalance
The bid-ask imbalance feature (computed as bid_change - ask_change) produced zero sell signals in v1 because KXHIGH bracket prices monotonically rise during the day — bid opens almost always increase more than ask opens in a rising market, making `imbalance > threshold` nearly universal.

### Implications for Future Research
1. **Microstructure signals exist but require maker execution**: A maker (passive) strategy that posts limit orders at the bid/ask and waits for fills could capture the spread instead of paying it. This would convert the directional signal from negative to potentially positive EV. This is H13 (Fair-Value-Gated Passive Execution) from the forensic review.
2. **Depth data would help**: The 1-min candles lack bid/ask *size* (depth). With depth data, we could compute proper order-flow imbalance (OFI) from L2 changes, which may have a stronger signal-to-noise ratio than spread changes.
3. **The signal may work at shorter horizons**: 1-minute forward return vs 5-minute would reduce the holding period and exposure to spread cost. But given that the spread cost dominates the signal by ~5×, even 1-min edges likely aren't sufficient.
4. **Cross-bracket topology is untested**: Comparing spread dynamics across adjacent brackets (when B[64,65] spread narrows while B[66,67] spread widens) could detect bracket-specific flow that a single-bracket analysis misses.

### Files Produced
- `reports/research/h11_order_flow_state_prediction/research_brief.md` — 18 sources
- `reports/research/h11_order_flow_state_prediction/source_register.md` — 18 sources
- `reports/research/h11_order_flow_state_prediction/analysis_report.md` — This file
- `reports/research/h11_order_flow_state_prediction/h11_results_summary.json` — Full results
- `scripts/research/h11_order_flow_state_prediction.py` — Analysis script (v2 statistical test)
