# Strategy Status

Status: researching — live order book analysis tools built, historical spread dynamics analyzed, building live market making simulator

## Latest Result (2026-07-06) — Live Order Book Analysis

### Key Finding
The Kalshi public API (`/markets/{ticker}/orderbook`) provides **full order book depth** (all bid levels for YES and NO with quantities) — **no authentication required**. The prior assumption that depth data was unavailable was incorrect.

### Order Book Structure
| Metric | Value |
|--------|-------|
| YES bid levels per bracket | 1-45 (avg ~12 for liquid brackets) |
| NO bid levels per bracket | 30-65 (always deeper than YES side) |
| Top-level YES bid size | 1-600 contracts |
| YES depth within 1c of best bid | 1-1,500 contracts |
| Total NO book depth | 5,000-200,000 contracts |

### Spread Dynamics (from 1-min historical data, 19 cities)
| Metric | Value |
|--------|-------|
| Median spread | 100 bps (universal across all cities) |
| Mean spread | 187-498 bps (city-dependent) |
| Tightest | LAX (187 bps mean), MIA (204), DEN (206) |
| Widest | SFO (498 bps mean), SEA (457), DC (433), NOLA (395) |
| Best hours (tightest spreads) | UTC 0-4 (US overnight) |
| Worst hours | UTC 14-22 (US afternoon) |

### Maker Strategy Viability
- **72/72 brackets (100%)**: Maker-viable after fees + rebate
- **Net profit range**: 0.23c to 7.34c per contract
- **Best opportunities**: Mid-range brackets (midpoint 15-60c) with 200-800bps spreads
- **Total theoretical profit**: ~$1,947 across 6 cities × 12 brackets (single-snapshot)

### Remaining Gaps
1. **Fill probability model**: Can't simulate maker order fills without depth time-series
2. **Adverse selection**: Need to track whether limit orders get picked off by informed traders
3. **Historical depth**: Only 1-min OHLC saved — no historical depth snapshots
4. **Fee schedule verification**: Formula from docs, not empirically verified
5. **Inventory/hedging**: Multi-bracket execution not yet modeled

## Backtest Summary (Historical Spread Capture, 1-min data)

### Null Simulation
- Self-cross spread capture (taker): Mostly unprofitable after fees
- Maker approach (collect rebate, exit as maker): Positive on most brackets
- **Key**: The edge comes from maker rebate + waiting for the inside spread to converge

## Known Risks and Limitations
1. **Liquidity illusion**: Depth may disappear when actual orders are placed
2. **Adverse selection**: Informed traders may take the other side of naive MM quotes
3. **Competition**: Other market makers may tighten spreads below viability
4. **API rate limits**: 3 requests/s limits continuous collection frequency
5. **No historical depth**: Cannot backtest depth-based strategies on historical data

## Next Actions
1. Run continuous order book collection to build depth time-series
2. Build a live market making simulator (virtual limit orders, fill tracking)
3. Compare spread capture vs. carry-to-settlement strategies
4. Multi-bracket MM: YES side vs NO side simultaneously
5. Model adverse selection risk using depth changes around fills
