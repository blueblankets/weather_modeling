# Experiment Log: Market Making

## 2026-07-06 — Live Order Book Analysis Tools Built

### Approach
1. Built `scripts/research/market_making_orderbook.py`:
   - Scans N series for open events, fetches order books for all brackets
   - Computes spread, depth, maker/taker viability per bracket
   - Continuous collection mode (`--collect N`) for time-series snapshots
   - Historical spread dynamics analysis (`--analyse`) using 1-min data (19 cities)

2. Built `scripts/research/market_making_depth_analysis.py`:
   - Full depth analysis: level counts, size concentration, slippage to N contracts
   - Maker strategy modeling: gross + rebate - exit fee per contract
   - Capacity estimation: max position at best bid based on bid/ask depth
   - Single bracket deep-dive with full order book visualization
   - Historical spread regression (hour, midpoint, volume)

### Key Discovery
The Kalshi public API provides FULL order book depth (`/markets/{ticker}/orderbook`, no auth).
Prior assumption that bid/ask sizes weren't available was incorrect.

### Live Order Book Scan (6 significant cities, 72 brackets)
- Maker-viable brackets: 72/72 (100%)
- Maker net profit range: 0.23c to 7.34c per contract
- Max position at best bid: 0-521 contracts (liquidity-limited)
- Median spread: 100 bps (universal)
- Total theoretical profit: ~$1,947 across all scanned brackets

### Historical Spread Dynamics (19 cities, 200K rows each)
- Median spread: 100 bps across ALL cities
- Tightest: LAX (187 bps mean), MIA (204), DEN (206)
- Widest: SFO (498 bps mean), SEA (457), DC (433), NOLA (395)
- Best hours: UTC 0-4 (US overnight)
- Worst hours: UTC 14-22 (US afternoon)

## 2026-07-06 — Spread Capture Simulation Built

### Approach
- Used 1-min KXHIGH data for LAX, CHI, NY (500K rows each)
- Simulated bid→ask flip (buy at bid close, sell at ask close, net of fees)
- Analyzed spread distribution by city, time, midpoint, volume
- Compared taker vs maker execution models

### Results
- Median 100 bps universal spread
- Maker strategy viable on all brackets; taker only on wide spreads
- LAX tightest, SFO widest
- Best hours UTC 0-4
- Spread widest at midpoints 50-70c

### Key Insight
The maker approach is structurally viable. Even conservative modeling (capture 1/3 of spread, 60% fill rate) shows positive expected value. The edge comes from the combination of maker rebate + narrowing spreads as settlement approaches.

## 2026-07-06 — Live Market Making Simulator (Next)

### Plan
Build a simulator that:
1. Queries live API for open events and order books
2. Posts virtual limit orders at strategic prices (1 tick inside the spread)
3. Re-queries after variable delay (30s-5min) to check fill status
4. Compares spread capture vs carry-to-settlement simulated PnL
5. Models multi-bracket simultaneous quoting
