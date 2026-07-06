# Paper Trading System

## Objective
Build an operational paper trading system that combines three validated Kalshi weather tail selling signals into a real-time scanner and order simulator. The system verifies fillability, accumulates a paper track record, and validates that the backtested edge survives the gap to live execution.

## The Three Signals

### Signal 1: Cross-City R3 Low-Volume Tail Selling
- **Source**: `strategies/cross_city_validation/`
- **Rule**: Sell R3 brackets on events where bracket volume is below median
- **Edge**: Sharpe ~5 OOS across 20 cities
- **Mechanism**: Low-volume brackets are neglected by market makers, leading to stale, overpriced bids

### Signal 2: R4+ Deep Tail Selling
- **Source**: `strategies/r4plus_deep_tail_characterization/`
- **Rule**: Sell R4+ brackets (ranks 4-6+) on 6 significant cities
- **Edge**: R4+ contributes 87% of tail PnL; monotonic with rank
- **Concentration**: 72% of R4+ PnL from Phoenix, LA, Houston, Miami, Minneapolis, Las Vegas
- **Risk**: Median trade volume = 0 on R4+ brackets — fillability is the #1 open question

### Signal 3: Weather Ensemble Discrepancy Directional
- **Source**: `strategies/weather_modeling/`
- **Rule**: When ridge ensemble predicts >1F away from market implied temp, sell the warm-side tails
- **Edge**: Sharpe 13.52 in OOS when disc < -1F (market too warm)
- **Mechanism**: Ensemble forecasts are more accurate than market pricing; the directional discrepancy reveals which tail is systematically overpriced

## System Architecture

```
  Scanner Loop (every 60 min or on-demand)
  1. Fetch all open KXHIGH* events for target cities
  2. Get nested markets (brackets) for each event
  3. Rank brackets by midpoint price
  4. Apply three signal filters in priority order
  5. Log candidate trades to paper_trades.log
  6. Simulate fill at quoted bid
  7. Track stale bids and fillability metrics
```

## Paper Execution Rules
- Entry: Sell at best available YES bid (maker limit order)
- Size: 1 contract per signal (paper unit sizing)
- Exit: Hold to settlement
- Fee: Maker fee = 0.25 * 0.07 * price * (1-price)
- Stale bid: A bid unchanged for >6 hours is flagged
- Fillability: Track what % of target brackets had trade_volume > 0 in the last 24h

## Target Cities (6 Significant)
1. Phoenix (KXHIGHTPHX) — desert, Sharpe 5.48
2. Los Angeles (KXHIGHLAX) — warm coastal, Sharpe 2.74
3. Houston (KXHIGHTHOU) — warm coastal, Sharpe 3.36
4. Miami (KXHIGHMIA) — subtropical, Sharpe 2.13
5. Minneapolis (KXHIGHTMIN) — cold inland, Sharpe 2.08
6. Las Vegas (KXHIGHTLV) — desert, Sharpe 1.95
