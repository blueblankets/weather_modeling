# Loop State

Date: 2026-07-01 (end of cycle)

## Summary of Completed Research

### Finished: Cross-City Validation (HIGH series)

The cross-city analysis of the volatility curve trade is complete and has produced the strongest result in this repository:

| Strategy | N legs | PnL | Sharpe | p-value | Win Rate |
|----------|--------|-----|--------|---------|----------|
| Sell R3 on low-vol brackets (all 20 cities) | 1,356 | +$88.93 | **4.97** | <0.001 | 92.3% |
| Sell R4+ on low-vol brackets | 6,541 | +$141.74 | 4.58 | <0.001 | 80% |
| Low-vol tail sell OOS holdout | — | Holds up | 5.11 | — | 93% |
| Best 5 cities (Houston/LA/Miami/Vegas/Denver) | 255 | +$21.69 | **8.95** | <0.001 | 96.1% |

### Mechanism
Low-volume brackets are systematically overpriced by 5-8 percentage points compared to actual hit rates. High-volume brackets are approximately efficiently priced. The market doesn't adjust its probability distribution for liquidity differences.

### Research Gaps (not pursued this cycle)
- **NWS>METAR conditional**: Requires per-city hourly METAR data (not available in this repo for multi-city). ACIS merges confirmed ACIS = Kalshi actual_temp, so no incremental signal.
- **LOWT (daily low)**: Data exists for 3 cities but has different schema, extreme spreads in early data, and requires dedicated collection. Worth a separate research campaign.
- **Open-Meteo model data**: Available in data/external/ as `openmeteo_*_models.csv` — could be merged to test model-spread conditional.

### Lean Canvas

**What we have**: A structural market mispricing that's been cross-validated across 20 cities, survives OOS testing, and has a clear mechanism (market doesn't adjust pricing for liquidity). The edge is small per trade (~$0.066/contract) but highly consistent (92% win rate).

**What's needed for paper trading**:
1. Real-time Kalshi API access (read market data)
2. A monitoring script that scans for low-volume events and identifies overpriced rank-3 brackets
3. A limit order execution system (maker at bid)
4. Position sizing rules

**What's missing**:
- Live API credentials (requires user authorization)
- Kalshi account funding
- Confirmation that low-volume bracket bids are executable

## Next Concrete Action

**Pause multi-city research.** The signal is well-characterized. Next step depends on user intent:

Option A: Build paper trading infrastructure
Option B: Start a genuinely new strategy direction (consider Open-Meteo model data, LOWT collection, or microstructure research from the resources folder)
Option C: Document everything and commit

**No user input required yet** — I should document the findings properly and commit the work, then present a clear next-direction menu.
