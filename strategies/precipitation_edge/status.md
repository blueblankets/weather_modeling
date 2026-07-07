# Strategy Status

Status: **researching** — Phase 2 analysis complete; overpricing partially supported

## Latest Result (2026-07-07) — Phase 2: Rain Overpricing Validation

### Original Hypothesis (Phase 2)

**Rain overpricing pattern**: The KXRAINNYC daily rain market systematically prices YES at $0.99 when rain is expected, but actual measurable rain occurs only ~82% of the time (27/33 events). This creates a candidate edge: sell YES / buy NO when the market is at $0.99.

| Metric | Value |
|--------|-------|
| Total KXRAINNYC settled events | 67 (May 1 — Jul 6, 2026) |
| Events at $0.98+ | 33 |
| Actual rain rate | 81.8% (27/33) |
| Overpricing | 18.2% |
| EV per share (taker, after fee) | +$0.154 |
| EV per share (maker, after fee) | +$0.167 |
| Low-price dry accuracy | 100.0% (30/30) |
| June overpricing (highest month) | 28.6% (N=14) |
| Other daily rain markets | NONE confirmed |

### Key Findings

1. **Overpricing confirmed** at 18.2% across 33 events — robust but CI is [68.7%, 95.0%] for actual rain rate.
2. **June is the strongest signal**: 28.6% overpricing. **July (N=4) shows 0% overpricing** but sample is tiny.
3. **No scalability**: KXRAINNYC is the only daily rain market. No other daily rain series was found in the Kalshi API.
4. **Monthly rain markets** (KXRAIN\*M) exist for 11 cities but use threshold bracket structure, not binary rain/no-rain. No settled data available yet.
5. **Live opportunity**: KXRAINNYC-26JUL07-T0 at $0.99 with 19,614 volume right now.

### Trade Simulation

| Metric | Value |
|--------|-------|
| Total trades | 33 (1 share each at $0.01) |
| Wins (dry) | 6 (18.2% — but pays $0.99 each) |
| Losses (rain) | 27 (81.8% — costs $0.01 each) |
| Gross PnL | +$5.67 |
| Taker PnL (after 1.75¢ fee) | +$5.09 |
| Maker PnL (after 0.44¢ fee) | +$5.52 |
| Avg taker PnL/trade | +$0.154 |
| Avg maker PnL/trade | +$0.167 |

### Known Risks

1. Small sample (33 events at $0.99, 3 months of data)
2. Single market — no replication possible across other daily rain markets
3. Monthly markets have fundamentally different structure (threshold brackets)
4. The market may learn and correct the overpricing over time
5. Settlement window alignment risk remains (ACIS vs Kalshi)
6. The July 3-6 events all resolved YES, reducing measured overpricing from 20.7% to 18.2% — pattern may be converging

### Next Actions

1. Transition from research to decision: consider a small-scale live test on KXRAINNYC
2. Continue monitoring monthly rain markets as they settle (May 2026 monthly should settle soon)
3. Check if ACIS KNYC data updates to include July dates
4. Research: if the pattern holds at N=50+, consider paper trading the strategy
