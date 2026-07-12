# Strategy Status — KXRAIN Monthly Precipitation Markets (New Direction)

|**Status**: exploratory — Phase 1 and Phase 2 complete. CLI vs ICAO station risk resolved. Monthly markets near-efficient. Recommendation: do NOT pursue monthly EV pipeline.
|
|## Hypothesis
|Weather model ensemble precipitation forecasts (GFS/ICON/GEM/ECMWF) can generate positive EV for KXRAIN monthly cumulative precipitation threshold markets after correcting for systematic model biases.
|
|**Phase 2 finding**: Hypothesis NOT confirmed for available settled market data (2 months, 134 markets). Market accuracy is 56.7% (near-random) with only $9 gross edge. Data insufficient for statistical validation.
|
|## Key Findings

### Phase 1 Results (2026-07-12)
1. **KXRAIN market structure understood**: 12 series, ~60 threshold contracts, $220K total volume. Settlement uses first Daily Climate Report (NOWData), not final LCD. Trace=0.00", Missing=0.00".
2. **ACIS pcpn data validated**: 923 rows/city, ~100% coverage, daily precipitation available for all 20 tracked cities.
3. **GFS precipitation forecasts collected**: 108 days (2026-04-10 to 2026-07-26) for 13 cities.
4. **GFS bias detected**: Strong wet bias in KHOU (+9.5in/month), dry bias in KATL (-2.8in/month), KNYC (-2.5in/month), KORD (-1.5in/month).
5. **Market pricing deviations from climatology**: Several city/threshold combos show large deviations (>10 cents), but 2-year July sample is too small for reliable edge estimates.
6. **Critical unresolved risk**: CLI stations (settlement source) vs airport ICAO (our ACIS data) may have systematic precipitation measurement differences.

### Data Created
- 13 GFS precipitation forecast files (data/external/gfs_precip_forecasts/)
- ACIS monthly climatology for all 20 cities (31 months)
- 15-source research brief and source register
- GFS forecast collection script
- Market analysis script

## Known GFS Bias (May-Jul 2026, from ACIS validation)

| City | GFS Monthly Bias | City | GFS Monthly Bias |
|------|:-:|------|:-:|
| KLAX | 0.00 (dry season) | KSFO | +0.01 (dry season) |
| KORD | -1.50 (dry bias) | KMIA | +0.92 (wet bias) |
| KDEN | -0.35 (dry bias) | KNYC | -2.48 (dry bias) |
| KSEA | -0.78 (dry bias) | KHOU | +9.48 (wet bias!) |
| KATL | -2.82 (dry bias) | KBOS | +0.25 |

## Blockers
1. **No KXRAIN T-24h historical prices** — need Kalshi API data collection script
2. **CLI vs ICAO station mapping** — unresolved; settlement might use different station data
3. **GFS `past_days` limit (92)** — insufficient for proper backtesting; need archived GFS from IOWA Mesonet or similar

## Next Actions
1. Build KXRAIN T-24h price collector
2. Validate CLI vs ACIS station correlation (3 sample cities)
3. Collect ICON/GEM ensemble precip forecasts
4. Full EV pipeline when data available

## Related Research
- KXHIGH daily max temp EV pipeline: $174.87 validated, 13/13 cities profitable
- This is the FIRST exploration of non-temperature Kalshi weather markets in this repo
