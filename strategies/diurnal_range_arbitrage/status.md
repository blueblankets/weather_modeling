# Strategy Status — Diurnal Range Arbitrage

**Status**: rejected (cross-market range filter) / partially confirmed (Section C gate for KXLOWT min-temp)

## Latest Result (2026-07-08)

**Mode**: New Direction

**Result**: **BREAKTHROUGH ancillary discovery — cross-market strategy REJECTED.**

### Breakthrough: Hourly Ensemble Min-Temp Section C Gate Passes
The hourly ensemble (GFS+ICON hourly forecasts) passes the Section C gate for ALL 3 KXLOWT cities with T-24h data:
- KMDW (Chicago): ensemble 1.42°F vs market 2.53°F (+1.11°F)
- KSFO (San Francisco): ensemble 0.72°F vs market 1.98°F (+1.26°F)  
- KLAX (Los Angeles): ensemble 1.84°F vs market 2.41°F (+0.57°F)

This was previously believed impossible (0/3 gate passes with 3-model Ridge on max-temp coefficients). The hourly data was the missing piece.

### Cross-Market Strategy Rejected
The diurnal range delta (ensemble_range - market_range) is dominated by a structural bias in the 2-model hourly ensemble (GFS+ICON under-ranges by 1.6-2.7°F for continental cities). The range delta does NOT provide a useful trading signal beyond the existing KXHIGH EV pipeline.

## Key Findings
1. Hourly ensemble data is a new reusable resource (20 stations, 912 days, GFS+ICON hourly)
2. The previous KXLOWT Section C gate failure was NOT a fundamental problem — it was using the wrong tool (max-temp Ridge on min-temp)
3. Cross-market diurnal range is not tradeable due to ensemble bias in the 2-model setup
4. Adding HRRR min-temp + GEM/ECMWF to the hourly ensemble could close the range bias gap

## Next Steps
1. Use the hourly ensemble min-temp data to improve KXLOWT EV pipeline with proper city-specific sigma calibration
2. Consider adding HRRR min-temp to the hourly ensemble (as done for max-temp with +0.74°F avg improvement)
3. The hourly ensemble data itself should be documented as a reusable resource in `resources/`

## Data
- `strategies/diurnal_range_arbitrage/trade_log_KMDW.csv`: 323 KXHIGH trades
- `strategies/diurnal_range_arbitrage/lowt_ev_trades_combined.csv`: 1,797 KXLOWT trades (hourly ensemble)
- `strategies/diurnal_range_arbitrage/analysis_report.md`: Full report
