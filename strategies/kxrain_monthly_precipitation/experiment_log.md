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
| 4. Full backtest with proper walk-forward validation
|
|## 2026-07-12: Phase 2 Settled Market Analysis + CLI Validation (Prior Strategy Refinement)
|
|### Mode
|Prior Strategy Refinement — Extended Phase 1 with Kalshi API settled market collection and CLI vs ICAO station validation.
|
|### Hypothesis
|(H1) CLI and ICAO ACIS precipitation data are interchangeable for KXRAIN settlement purposes.
|(H2) KXRAIN monthly markets show systematic pricing biases that can be exploited.
|
|### Data Collected
|1. **Settled KXRAIN monthly markets**: 134 markets across 10 series, 2 months (May-Jun 2026)
|2. **CLI station validation**: 10 cities × 30 months via ACIS api with `cli` suffix
|
|### Results
|
|**H1 CONFIRMED**: CLI and ICAO ACIS data are IDENTICAL. 0/300 city-months show any difference
|> 0.01in. The critical station-mismatch risk from Phase 1 is resolved. ACIS airport pcpn data
|IS valid for KXRAIN backtesting.
|
|**H2 NOT CONFIRMED**: KXRAIN monthly markets are near-efficient. 56.7% accuracy (76/134 correct)
|with only $9.00 gross sell-YES PnL across all markets. No extreme-price events available for
|sell-high/buy-low strategies.
|
|### Key Findings
|- **>1in threshold is structurally overpriced**: 20% accuracy, 80% settle YES but market overprices
|- **>7in threshold well-calibrated**: 83.3% accuracy (low-probability events easier to price)
|- **Dry cities perfectly predicted**: KLAX 100%, KSFO 100% (all zero-precip, correctly priced NO)
|- **Humid cities least accurate**: KAUS 14.3%, KHOU 14.3% (convective uncertainty)
|- **Data limitation**: Only 2 months of settled data (May+Jun) — cannot draw statistical conclusions
|
|### Recommendation
|Do NOT pursue KXRAIN monthly EV pipeline. Market is roughly efficient and data-limited.
|CLI vs ICAO station equivalence is a durable positive finding.
|
|### Files Created
|- `data/precipitation/kxrain_monthly_all.csv` — 134 settled markets
|- `data/precipitation/kxrain_monthly_analysis.csv` — Detailed analysis
|- `data/precipitation/kxrain_monthly_summary.json` — Summary
|- `scripts/data/collect_kxrain_monthly.py` — Data collector
|- `scripts/data/validate_cli_icao_stations.py` — Station validation
|- `reports/research/kxrain_monthly_precipitation/phase2_analysis.md` — Phase 2 report
|