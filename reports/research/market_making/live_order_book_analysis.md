# Market Making Research — Live Order Book Analysis Results

Date: 2026-07-06

## Executive Summary

The Kalshi public API (`/markets/{ticker}/orderbook`) provides **full order book depth** (all bid levels for YES and NO with quantities) — **no authentication required**. The prior assumption that depth data wasn't available was wrong. This is a game-changer for market making research.

## Tools Built

### 1. Live Order Book Analyzer
`scripts/research/market_making_orderbook.py`
- Scans N series (6 significant cities by default), fetches all open events
- For each bracket: fetches order book, computes spread, depth, maker/taker viability
- Saves snapshots to `data/market_making/orderbook_snapshots.csv`
- One-shot or continuous collection mode
- Historical spread dynamics analysis using 1-min data

### 2. Deep Order Book Analyzer
`scripts/research/market_making_depth_analysis.py`
- Full depth analysis per bracket: level counts, size concentration, slippage
- Maker strategy modeling: gross profit + rebate - exit fee
- Capacity estimation: max position at best bid based on bid/ask depth
- Single bracket deep-dive with full order book visualisation
- Historical spread regression (correlations with hour, midpoint, volume)

## Key Findings

### Order Book Structure
| Metric | Value |
|--------|-------|
| YES bid levels per bracket | 1-45 (avg ~12 for liquid brackets) |
| NO bid levels per bracket | 30-65 (always deeper than YES side) |
| Top-level YES bid size | 1-600 contracts (liquid brackets) |
| YES depth within 1c of best bid | 1-1,500 contracts |
| Total NO book depth | 5,000-200,000 contracts |

### Spread Dynamics (from 1-min historical data, 19 cities)
| Metric | Value |
|--------|-------|
| Median spread | 100 bps (universal across all cities) |
| Mean spread | 187-498 bps (city-dependent) |
| Best hours (tightest spreads) | UTC 0-4 (US overnight) |
| Worst hours | UTC 14-22 (US afternoon) |
| Spread ↑ with midpoint | Peak at 60-70c (mean 410 bps) |
| Spread ↑ with volume | Volume is a proxy for deeper markets |

### Maker Strategy Viability (Live API)
- **72/72 brackets (100%)**: Maker-viable after fees + rebate
- **Net profit range**: 0.23c to 7.34c per contract
- **Best opportunities**: Mid-range brackets (midpoint 15-60c) with 200-800bps spreads
- **Max position at best bid**: 0-600 contracts (limited by liquidity)
- **Total theoretical profit**: ~$1,947 across 6 cities × 12 brackets

### The 0.995c Bracket Anomaly
All expired events (Jul 5) show a single bracket at $0.995 with ~10,000-83,000 contracts of YES bid depth
- This is the winning bracket — all YES bids at $0.995 (fair value ~$1.00)
- Zero YES bid depth on the other side (everywhere else is 0 YES bids)
- Indicates "everyone crowded into the winning bracket" after settlement

### Key Bottlenecks (No Longer Applicable)
- ~~No bid/ask size data~~ → **Available via events API** (`yes_bid_size_fp`, `yes_ask_size_fp`)
- ~~No order book depth~~ → **Available via orderbook API** (all levels, no auth)
- ~~Need live API~~ → **Public API works for read-only market making research**

### Remaining Gaps
1. **Historical order book depth**: We have 1-min bid/ask OHLC but no depth snapshots
2. **Trade execution simulation**: No fill probability model for maker orders
3. **Adverse selection risk**: Can't detect who's hitting your quotes without tick data
4. **Fee schedule verification**: 0.25/0.70 bps formula is from docs, not empirically verified
5. **Inventory / hedging**: Can't model without multi-bracket execution

## Recommended Next Steps

### Immediate (API-based)
1. **Run continuous order book collection** (every 5-30 min) to build a depth time-series
2. **Analyze depth migration**: How does liquidity shift from active-event day to settlement?
3. **Bracket pair correlation**: When a bracket deepens, do neighboring brackets shrink?

### Medium (Simulation)
4. **Build a live market making simulator**: Post virtual limit orders, track fill probability using depth changes
5. **Compare spread capture vs. carrying to settlement**: Is it better to flip or hold?
6. **Multi-bracket MM**: Can you make markets on YES on low-probability brackets and NO on the complementary side?

### Advanced (Need Execution API)
7. **Real-time order book monitoring** via WebSocket
8. **Adverse selection model**: Track who fills against your quotes
9. **Inventory management**: Dynamic quoting based on position

## Data Files

- `data/market_making/orderbook_snapshot_*.json` — Live API snapshots
- `data/market_making/orderbook_snapshots.csv` — Append-only CSV log
- `data/market_making/deep_orderbook_*.json` — Full depth analysis
- `reports/research/market_making/spread_regression.json` — Historical regression
- `reports/research/market_making/historical_spread_dynamics.json` — Per-city spread stats
- `reports/research/market_making/market_making_depth_summary.csv` — Depth analysis log
