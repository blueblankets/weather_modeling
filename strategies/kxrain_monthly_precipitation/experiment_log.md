# Experiment Log — KXRAIN Monthly Precipitation Markets

## 2026-07-12: Phase 1 Exploratory Analysis (New Direction)

### Mode
New Direction — First systematic exploration of Kalshi KXRAIN monthly total precipitation markets.

### Hypothesis
Weather model precipitation forecasts can generate positive EV for KXRAIN threshold contracts after bias correction.

### Data Collected
1. **ACIS pcpn for all 20 cities**: 923 rows each, 2024-01-01 to 2026-07-11
2. **GFS precipitation forecasts (13 cities)**: 108 days each (2026-04-10 to 2026-07-26)
3. **KXRAIN market survey snapshot**: 12 series, $220K total volume
4. **Monthly climatology computed**: All 20 cities, 31 months of totals

### Results
**Phase 1 COMPLETED**. The KXRAIN market domain is viable but data collection blocked full analysis.

- KXRAIN has $220K total volume across 12 series, 7 threshold contracts per series
- ACIS pcpn provides 923 days of daily precipitation for all target cities
- GFS has meaningful skill (67-81% rain event recall) but systematic biases that vary by city and convective regime
- Market pricing shows large deviations from ACIS climatology for several city/threshold combos
- Critical risk: CLI stations (settlement) vs ICAO (ACIS data) correlation unvalidated
- GFS historical data only extends 92 days (past_days API limit) — insufficient for backtesting

### Files Created
- `reports/research/kxrain_monthly_precipitation/research_brief.md` — 15 sources
- `reports/research/kxrain_monthly_precipitation/source_register.md` — 15 source register
- `reports/research/kxrain_monthly_precipitation/analysis_report.md` — Exploratory analysis
- `reports/research/kxrain_monthly_precipitation/research_plan.md` — Full plan
- `strategies/kxrain_monthly_precipitation/status.md` — Strategy status
- `scripts/data/collect_gfs_precip.py` — GFS precipitation collector
- `scripts/research/kxrain_market_analysis.py` — Market analysis script
- `data/external/gfs_precip_forecasts/gfs_precip_*.csv` — 13 cities × 108 days

### Next Steps
1. Collect KXRAIN T-24h price data from Kalshi API
2. Validate CLI vs ACIS station correlation
3. Collect ICON/GEM/ECMWF ensemble precipitation
4. Full backtest with proper walk-forward validation
