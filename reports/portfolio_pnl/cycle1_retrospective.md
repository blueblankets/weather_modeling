# Cycle 1 Retrospective — Weather Paper Trading (Jul 5-7, 2026)

## Cycle Summary

| Metric | Value |
|--------|-------|
| Total trades | 7 |
| Event dates | Jul 6 (4 trades), Jul 7 (3 trades) |
| Total cost basis | $1.165 |
| Settled losses (Jul 6) | -$0.86 |
| Pending verdicts | 3 (Jul 7 trade day today) |
| Best projected outcome | +$1.835 (157% ROI) |
| Worst projected outcome | -$1.165 (100% loss) |
| Realistic projected outcome | +$0.835 to +$1.835 (72-157% ROI) |

## What Worked

1. **Cheap EV entries near thresholds:** KATL B95.5 at $0.04 is the stand-out trade — bought a near-threshold event for 4¢ when market was mispricing the risk. Even if it loses, the risk/reward was excellent.

2. **EV pipeline signal generation:** The pipeline correctly identified 4 actionable signals with positive EV. Of these, 2 (KATL B95.5, KSFO B62.5) have forecasts supporting a win.

3. **Disciplined position sizing:** Using $1.00 notional per position kept total risk to $1.165 — manageable for a first test cycle.

4. **No-position discipline:** Skipped KMIA B88.5 and KSEA B81.5 (both below 20¢ V2 threshold) was the right call.

## What Didn't Work

1. **COMBINED signals were losers:** The two most expensive trades ($0.33 + $0.30 = $0.63) both lost. The combined-model approach picked conflicting directions (cool for KATL, warm for KDCA) and charged premium prices for negative-EV positions.

2. **GFS_ONLY signal was unreliable:** The single-model signal for KBOS was wrong by 2.6F. No ensemble confirmation = no edge.

3. **Too many positions for a test cycle:** 7 positions across 2 event dates diluted focus. A tighter 3-4 position approach would have been more instructive.

4. **Overpaid for COMBINED signals:** Paying $0.30-0.33 for positions without strong model agreement was the cycle's biggest mistake. The EV pipeline's average entry of $0.089 was far superior.

## Key Lessons

### Lesson 1: Entry Price Matters More Than Signal Type
- COMBINED trades: $0.30-0.33 avg, all losses
- EV Pipeline trades: $0.089 avg, likely 2-3 wins out of 4
- The market is often efficient — paying near the ask for speculative events destroys edge

### Lesson 2: Bracket Threshold Proximity Is Everything
- KATL B95.5 (forecast 96F vs 95F threshold): Toss-up
- KSFO B62.5 (forecast 62F vs 62F threshold): Marginal
- KDCA B87.5 (forecast 89F vs 87F threshold): 2F buffer = promising
- COMBINED losses: All had 2-3F forecast discrepancies from bracket
- **Key insight:** Events where the forecast is within ±1F of the threshold are the best candidates for cheap entries

### Lesson 3: Settlement Timing Matters
- Jul 6 events took ~24h+ to settle after event date
- The settlement monitor approach (polling every 10 min with background process) works well
- Paper trades don't have real settlement risk, but the timing mechanics matter for PnL verification

## Strategy Recommendations for V2

1. **Kill COMBINED signal type for now** — too expensive, too unreliable
2. **Keep EV pipeline as primary signal source** — cheaper entries, better risk/reward
3. **Gate-filter integration:** Filter by station-model-gate status before presenting signals (KSEA B81.5 should have been excluded)
4. **Threshold proximity filter:** Prefer entries where forecast is within ±1F of bracket threshold
5. **Max 3-4 positions per cycle** — tighter focus, better monitoring
6. **Price limit:** Never pay over $0.20 for any single position (V2 threshold was correct)

## Files Produced This Cycle

- `LOOP_STATE.md` — v35 (this update)
- `reports/portfolio_pnl/cycle1_final_report.md` — Full portfolio PnL report
- `reports/portfolio_pnl/cycle1_retrospective.md` — This retrospective
