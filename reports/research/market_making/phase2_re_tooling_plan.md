# Market Making Phase 2 — Re-tooling Plan

**Date:** 2026-07-07 03:30 UTC (v48)
**Decision from v47:** DO NOT PROCEED to live execution.
**Reason:** Adverse selection signal (-53.85 bps), simulator losses, and poor spread capture.

---

## Assessment of Current State

### Simulator Results (from v44-v47)
| Strategy | PnL | Trades | Win Rate |
|---|---|---|---|
| Spread capture | -$4.90 | 33 | 0% |
| Inside the spread | +$0.41 | 3 | 100% |
| Carry to settlement | -$4.30 | 33 | 0% |

### Adverse Selection Analysis
- **Fill rate**: 24.2% (66/273 obs) — decent for pilot
- **Win rate**: 76% — passes Phase 2 gate
- **Mean spread change on fill**: **-53.85 bps** (84.6% narrow on fill)
- **Conclusion**: Market makers see us coming. When our virtual fills hit, spreads narrow immediately. This is classic adverse selection against uninformed flow.

### Depth Data
- Market depth summary collected 2026-07-06 04:01 UTC across 6 series + dozens of brackets
- Data confirms most brackets outside the money at bid=0/ask=0.01 with thin depth
- Brackets near the money have competitive spreads (1-3¢ wide) with depth concentrated at best levels

---

## Decision Framework

### Option A: Re-run Simulator with >200 bps Spread Threshold
- **Rationale**: If we only post where spread is >200 bps (i.e., very wide markets), we minimize adverse selection because there's less informed flow in wide markets
- **Concern**: Most wide-spread brackets are in illiquid, far-from-the-money brackets where fills are rare and the expected value of a fill is zero (brackets that will almost certainly be 0 or 1 at settlement)
- **Verdict**: Marginal improvement but unlikely to change core economics

### Option B: Signal-Based Execution (Direct Trading)
- **Rationale**: Our EV pipeline already computes expected value for brackets. Skip market making entirely; instead trade on EV signals
- **Advantages**:
  - Existing pipeline works and has generated 9 paper trades already
  - Model predictions give us an information advantage (0.2-0.4F better than market pricing per the gate analysis)
  - No adverse selection from posting passive liquidity
  - Simpler: one strategy to tune (entry threshold, Kelly sizing) instead of three
- **Disadvantages**:
  - We're takers, paying spread + fees on entry
  - Requires active monitoring (not passive spread capture)
  - Positions held to settlement = overnight risk

### Option C: Hybrid — Signal-Based Market Making
- **Idea**: Use the EV pipeline to identify mispriced brackets, then post aggressive limit orders in those specific brackets (combining signal-based entry with maker rebates)
- **Why this could work**: 
  - Instead of posting on every bracket blindly, only market-make on brackets where our model disagrees with market pricing
  - If market is pricing KATL B95.5 at $0.105 (10.5% P(hit)) but our model says 28.1% P(hit), posting a bid at $0.07 would capture the rebate AND buy at a discount to fair value
- **Risk**: Need to avoid becoming the counterparty to informed flow in those brackets

---

## Recommended Path: Hybrid Signal-Based Market Making

### Phase 2a: EV-Screened Limit Posting (1-2 weeks paper)
1. **EV pipeline** scans all 16 cities daily
2. For brackets where |model P(hit) - market P(hit)| > 15% (significant model advantage):
   - Post limit order on the "right" side: bid if model says undervalued, ask if model says overvalued
   - Post at midpoint of bid-ask (capture maker rebate)
   - Size: 1 contract (paper)
3. Track:
   - Fill rate on signal-screened orders
   - Adverse selection (does market move against us after fill?)
   - Rebate-adjusted PnL

### Phase 2b: Time-Based Entry (concurrent with 2a)
- Use OM pipeline to predict peak heating timing
- Enter limit orders 1-2 hours before peak heating when spreads are widest
- Take advantage of day-traders exiting positions before event resolution

### Phase 2c: EV Direct Trading (parallel track)
- Continue paper EV pipeline trades as-is (already 9 trades logged)
- These are direct-buy trades that don't wait for fills
- Compare performance vs signal-screened limit orders

---

## Metrics for Go/No-Go (end of Phase 2a)

| Metric | Target | Current Baseline |
|---|---|---|
| Fill rate | >15% | EV pipeline: N/A (all bought directly) |
| Adverse selection | >0 bps (spread widens on fill, or stable) | -53.85 bps currently |
| Win rate | >60% | EV pipeline: pending settlement |
| Rebate-adjusted PnL | Positive | N/A |

---

## Implementation Plan

### Immediate (this session)
1. Document this plan in LOOP_STATE.md
2. Add EV-screening to market_making_simulator.py:
   - Read `section_c_ev_pipeline.py` outputs
   - Filter simulated brackets to only those with model advantage
3. Create a combined reporting script that runs both pipelines and compares

### Next (after Jul 6 settlement)
4. Run EV pipeline on Jul 8+ events
5. Begin Phase 2a paper trail alongside existing EV trades
6. Track both strategies on the same PnL summary

### If both fail to produce positive PnL after 2 weeks
- Abandon market making entirely
- Focus exclusively on signal-based direct trading
- This would mean our comparative advantage is purely informational (EV pipeline), not structural (market making)
