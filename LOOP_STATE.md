# Loop State

Date: 2026-07-05 (Run 7)

## Completed This Cycle (Run 7)

### R4+ Deep Tail Characterization
- Analyzed all 19 cities (14.8M rows of merged 1-minute data)
- **Confirmed monotonic edge**: R1 loses money (-$149.76), R4+ makes +$60.15 (87% of total tail PnL)
- Edge increases with rank: R4 (Sharpe 1.26) → R5 (2.70) → R6+ (9.58)
- **Critical finding**: Only 6/19 cities significant (Phoenix, Houston, LA, Miami, Minneapolis, Vegas)
- City concentration: 72% of PnL from top 6 cities — warm/desert climates dominate
- Time-to-expiry: edge present at all intraday TTE windows, strongest 6-12h out
- **Major risk**: R4+ brackets have median trade volume = 0 across all 19 cities — fillability unvalidated
- Script: `scripts/research/r4plus_deep_tail_characterization.py`
- Reports: `reports/research/r4plus_characterization/`
- Strategy folder: `strategies/r4plus_deep_tail_characterization/`

## Research State Assessment

### Cross-City Tail Selling (strategies/cross_city_validation/)
- Status: **validated** — Sharpe ~5 OOS across 20 cities

### Weather Modeling (strategies/weather_modeling/)
- Status: **backtesting — Phase 1-3 complete**
- Ridge ensemble beats market in some cities; ensemble discrepancy signal is strong

### R4+ Deep Tail Characterization (strategies/r4plus_deep_tail_characterization/)
- Status: **backtesting — characterization complete**
- Edge confirmed but concentrated in 6/19 cities; fillability is the #1 risk

## Current Blocker
None. R4+ characterization is complete.

## Next Actions
1. **Paper trading system build**: Now that R4+ deep tail edge is characterized (3 strategies worth combining), build a real-time signal scanner and paper trading system to:
   - Verify fillability of R4+ bracket bids
   - Operaify the combined signals (cross-city R3 low-vol + R4+ deep tail + ensemble discrepancy)
   - Start the 30-trade/14-day paper trading clock
2. **LOWT expansion**: Check if same pattern holds for daily low temperature contracts
3. **Fill probability analysis**: Deeper investigation of when R4+ bids actually fill
