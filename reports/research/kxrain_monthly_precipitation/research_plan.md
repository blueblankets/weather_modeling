# KXRAIN Monthly Precipitation Markets — Research Plan

## Mode
**New Direction** — First systematic exploration of Kalshi KXRAIN monthly total precipitation markets.

## Hypothesis
Weather model precipitation forecasts (GFS, ICON, GEM, ECMWF) can generate positive EV when compared to KXRAIN market prices for monthly cumulative precipitation thresholds, after correcting for known model biases (GFS wet bias in convective regimes, dry bias in orographic regimes).

## Test Approach

### Phase 1 (Exploratory — COMPLETED)
1. ✅ Assess KXRAIN market structure (7 threshold contracts per city, $220K total volume)
2. ✅ Validate ACIS pcpn data availability (923 days, 20 cities, ~100% coverage)
3. ✅ Compute monthly climatology from ACIS (2024-01 to 2026-07 = 31 months)
4. ✅ Compare market pricing vs historical probability for July 2026
5. ✅ Collect GFS precipitation forecasts (92 past days + 16 forecast days)
6. ✅ Analyze GFS vs ACIS daily precipitation (62 overlapping days, Apr-Jul 2026)
7. ✅ Identify systematic GFS biases by city and convective regime

### Phase 2 (Data Collection Gap)
- Collect KXRAIN historical T-24h prices from Kalshi API (need script)
- Collect ICON/GEM/ECMWF ensemble precipitation forecasts (Open-Meteo ensemble API)
- Validate CLI vs ICAO station correlation (need NOWData scraping)
- Backfill GFS historical forecasts (may need external archive — ERA5 reanalysis is NOT a forecast)

### Phase 3 (Full Analysis — Blocked by Phase 2 data)
- Build rolling Ridge daily precipitation forecast from multi-model ensemble
- Compute cumulative monthly distributions via Monte Carlo simulation
- Compare ensemble-implied threshold probabilities vs market prices
- Run walk-forward backtest (Jan 2025 - Jun 2026)
- Placebo and robustness tests

## Key Findings (Phase 1 Exploratory)

### Market Structure
- 12 KXRAIN series, each with ~3-7 threshold contracts (n = ~60 contracts total)
- Top 3 cities by volume: LAX ($55K), Seattle ($46K), SF ($26K) — 58% of $220K total
- Settlement: first Daily Climate Report (NOWData) for the CLI station; trace = 0.00", missing = 0.00"
- Spread varies: 1-200% — liquid markets (Chicago/NYC/Houston mid) have 1-6% spreads

### GFS Precipitation Forecast Skill (May-Jul 2026)
| City | MAE (in/day) | Bias | TP | FP | FN | Recall |
|------|:-----:|:----:|:-:|:-:|:-:|:------:|
| KORD | 0.097 | -0.055 | 17 | 6 | 4 | 81% |
| KSEA | 0.028 | -0.013 | 10 | 0 | 3 | 77% |
| KMIA | 0.238 | +0.045 | 21 | 7 | 7 | 75% |
| KNYC | 0.125 | -0.011 | 16 | 3 | 8 | 67% |
| KATL | 0.184 | -0.010 | 19 | 8 | 5 | 79% |
| KHOU | 0.323 | +0.178 | 18 | 6 | 7 | 72% |

GFS has real skill (67-81% rain event recall) but systematic bias:
- **Wet bias** in convective cities: KHOU +9.5in/month, KMIA +0.9in/month
- **Dry bias** in midwest/northeast: KATL -2.8in/month, KNYC -2.5in/month, KORD -1.5in/month

### Market Pricing vs Historical (July 2026)
Large deviations detected for several cities, but 2-year sample (2024-2025 July) is too small for reliable edge estimates. Most striking:
- KNYC >4in: market at 46.5%, historical 100% (4.03-4.20in) — BUY YES if ACIS is settlement source
- KMIA >5in: market at 39.5%, historical 100% (5.44-8.92in) — BUY YES
- KSEA >1in: market at 11.5%, historical 0% (0.01-0.16in) — SELL YES
- KORD >4in: market at 92.5%, historical 100% (4.29-5.89in) — tiny edge

### Critical Station Risk
The CLI station data may differ from airport ACIS data. KXRAIN uses CLIMDW (Chicago climate division), NOT KORD airport. This needs validation before any backtest using ACIS data is accepted.

## Next Actions
1. **Build KXRAIN T-24h price collector** — extend existing Kalshi API scripts to collect historical KXRAIN event data
2. **Validate CLI station mapping** — sample 3 cities, compare CLI vs ACIS monthly totals
3. **Collect ICON/GEM ensemble precip forecasts** — Open-Meteo ensemble API
4. **Backfill GFS historical forecasts** — ERA5 is reanalysis (not a forecast), need archived GFS from IOWA Environmental Mesonet or equivalent
5. **Build daily precipitation prediction model** — rolling Ridge from multi-model ensemble
6. **Full EV pipeline** with ECDF-based CDF for gamma-distributed monthly totals

## Data Files Created
- `reports/research/kxrain_monthly_precipitation/research_brief.md` — Full research brief (15 sources)
- `reports/research/kxrain_monthly_precipitation/source_register.md` — Source register (15 sources)
- `reports/research/kxrain_monthly_precipitation/analysis_report.md` — Exploratory analysis report
- `scripts/data/collect_gfs_precip.py` — GFS precipitation forecast collection script (13 cities)
- `scripts/research/kxrain_market_analysis.py` — Market analysis script
- `data/external/gfs_precip_forecasts/gfs_precip_*.csv` — 13 city files × 108 days (Apr-Jul 2026)
