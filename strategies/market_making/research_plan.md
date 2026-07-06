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

## Phase 3: Live Market Making Simulator ✅

**Status**: Complete

1. ✅ Build virtual limit order model using live API — `scripts/research/lowt_fill_tracker.py`
2. ✅ Track fill probability via re-querying order book — 27/136 (19.9%) fill rate within 2 min
3. ✅ Compare spread capture vs carry-to-settlement PnL — inside-spread profitable (+$62.49 total), carry NEVER profitable (-$79.17)
4. ✅ Continuous depth collection on LOWT only (15 rounds × 120s = 30 min)
5. ✅ Fill probability model produces per-bracket fill rates
6. ✅ Strategy documentation updated with findings

## Phase 4: Multi-Bracket Market Making

**Status**: In progress — KXHIGH fill probability measured

1. ✅ Extend fill tracking to KXHIGH (tighter spreads, lower fill rates) — DONE
   - Built `scripts/research/kxhigh_fill_tracker.py`
   - Ran 15 rounds × 60s on 4 focus cities (ATL, BOS, DC, LAX)
   - Found: 16.3% fill rate, but only 25-30% of brackets are viable due to 100bps barrier
2. Model YES-side vs NO-side simultaneous quoting
2. Test bracket pair hedging (e.g., buy rank 3, sell rank 2)
3. Estimate capacity across multiple brackets
4. Model stale-quote risk during fast markets

## Phase 5: Backtesting on 1-min Data

**Status**: Not started

1. Build a proper event-based backtest using 1-min OHLC
2. Entry at maker prices, exit at taker or settlement
3. Walk-forward validation across 2026 time windows
4. Compare with placebo (random entry, reverse signals)

## Phase 6: Robustness Checks

**Status**: Not started

1. Multiple comparison correction
2. Walk-forward validation
3. Placebo tests (shuffled labels, shifted dates, wrong markets)
4. Sensitivity analysis (fee assumptions, fill rate, spread assumptions)

## Acceptance Criteria

A market making strategy is validated when:
- Net PnL after fees is positive at 95%+ confidence
- At least 100+ simulated trades per city
- Passes all three robustness checks (A, B, C from MASTER_PROMPT)
- Minimum capacity of 5+ contracts per bracket at best prices
- Adverse selection risk quantified and manageable
