# Research Plan: Kalshi Weather Market Making

## Objective

Develop and validate a systematic market making strategy for Kalshi weather event contracts
that generates consistent risk-adjusted returns through spread capture, maker rebates, and
careful inventory management.

## Phase 1: Order Book Characterization ✅

**Status**: Complete

1. ✅ Access Kalshi public API order book endpoint
2. ✅ Characterize order book structure per bracket (levels, depth, spread)
3. ✅ Analyze spread dynamics by city, time-of-day, midpoint, volume
4. ✅ Identify most liquid cities and brackets
5. ✅ Document data schema and API capabilities
6. ✅ Report: `reports/research/market_making/live_order_book_analysis.md`

## Phase 2: Spread Capture Simulation ✅

**Status**: Complete

1. ✅ Simulate maker strategy on historical 1-min data (19 cities)
2. ✅ Compare taker vs maker execution models
3. ✅ Account for fees (maker rebate, taker fee, exit fee)
4. ✅ Identify best hours, cities, and bracket ranks
5. ✅ Report: `scripts/research/spread_capture_simulation.py`

## Phase 3: Live Fill Tracking ✅

**Status**: Complete

1. ✅ LOWT fill tracking: 15 rounds × 120s, ~20% fill rate per leg
2. ✅ KXHIGH fill tracking: 15 rounds × 60s, 16.3% fill rate, 100bps barrier identified
3. ✅ Inside-spread profitable (+$0.425 LOWT, +$0.046 KXHIGH)
4. ✅ Carry-to-settlement NEVER profitable (0/572 observations)
5. ✅ Full order book depth available via Kalshi public API

## Phase 4: Historical Validation (Current)

**Status**: Active — needs data from continuous collection

This phase validates the inside-spread strategy with sufficient data before considering
live deployment. The current estimates come from ~30 min of live data on LOWT — far
too small to trust.

### Sub-tasks
1. **Collect 24-48h of continuous order book snapshots** (GCP VM running
   `market_making_simulator.py --all --rounds 4000 --delay 30`)
2. **Adverse selection check**: After 100+ fills, compare price 5/15/60 min
   after fill vs at fill time. If prices move against fills, informed traders
   are fading you and the strategy is dead.
3. **Spread forecasting model**: Can you predict which brackets will have
   >100bps spread and when?
4. **Historical KXHIGH simulation**: Use merged 1-minute data to simulate
   inside-spread strategy historically. Compare fill rates from live data
   to historical data for consistency.

### Gates for Phase 4 completion
- [ ] 100+ fill observations across multiple time windows
- [ ] Adverse selection check passes (no significant price movement after fills)
- [ ] Spread forecasting model identifies viable windows
- [ ] Conservative PnL estimate (lower quartile of fill rates) is positive
- [ ] Held-out data test passes (last 20% of snapshots reserved, untouched)

## Phase 5: Live Tiny

**Status**: Not started — blocked by Phase 4

After Phase 4 passes, deploy the inside-spread strategy with hard limits.

### Deployment Rules
1. **Max 1 contract per leg**
2. **Max $10 total exposure**
3. **Max $5 daily loss limit** — stop if exceeded, review before restarting
4. **Only trade brackets that have shown inside-room (>100bps spread)
   in at least 3 prior snapshots**
5. **Log every fill attempt, every PnL event, every error**

### Good Practices
- Start with 1 contract, 1 city, 1 bracket. Prove it works before expanding.
- If any critical bug occurs (wrong position, unconfirmed order, PnL desync):
  STOP. Fix the bug, replay-test the fix on historical data, THEN restart.
  Do not patch live.
- After 30 resolved trades, do a full review before expanding.

### Before Phase 5 gates
- [ ] Placebo test: shift timestamps by 24h, strategy should lose money
- [ ] Reversed signal test: do opposite of every trade, should lose money
- [ ] Fee sensitivity: vary maker/taker fees by ±20%, should still be profitable
- [ ] Live tiny script built and tested (dry run first)

## Phase 6: Scale and Automate

**Status**: Not started — blocked by Phase 5

1. Gradually increase size based on live tiny PnL
2. Add more cities (KXHIGH cities with >100bps spread)
3. Integrate ensemble discrepancy signal as overlay (from weather_modeling Section C)
4. Build persistent dashboard/monitoring

## Known Risks
1. **Small sample**: current estimates from ~30 min live data
2. **Adverse selection**: informed traders may be fading fills
3. **Competition**: spreads could narrow if strategy works
4. **100bps barrier**: KXHIGH mostly not viable
5. **API rate limits**: ~3 req/s
6. **Market maturity**: weather markets may change structure over time

## Data Sources
- Kalshi public API (no auth): `https://api.elections.kalshi.com/trade-api/v2`
- `data/market_making/` — existing snapshots and fill tracking
- GCP VM: running `market_making_simulator.py` for continuous collection
- `data/processed/merged_1min/` — KXHIGH historical 1-minute data
