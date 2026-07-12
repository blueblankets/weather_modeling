# Research Brief: KXRAIN Monthly Precipitation Markets — Ensemble Forecast-Based EV Pipeline

## Mode

**New Direction** — First systematic exploration of Kalshi KXRAIN monthly total precipitation markets, testing whether weather model ensemble forecasts (GFS/ICON/GEM/ECMWF) can predict cumulative monthly precipitation better than the market's implied probability distribution.

## Hypothesis

The GFS+ICON+HRRR ensemble (or a rolling Ridge model trained on historical GFS precipitation forecasts vs ACIS-observed daily pcpn) can produce a cumulative monthly precipitation distribution that generates positive EV when compared to KXRAIN market prices at T-1 day through T-15 days before month-end (the period where 16-day GFS forecasts cover the remaining days of the month).

## Mechanism

### Monthly cumulative precipitation: a fundamentally different prediction problem

Unlike daily max temperature (a discrete daily binary event on a 1-2°F bracket grid), KXRAIN monthly markets settle on the **cumulative sum** of daily precipitation over the full calendar month. The settlement uses the monthly total stated in the **first Daily Climate Report** (NOWData) that contains all days of the month.

Key structural features of this market:

1. **Cumulative sum relaxes daily accuracy requirements**: Individual daily precipitation forecasts can be noisy, but the monthly sum averages out uncorrelated day-to-day errors. A model that predicts daily precipitation with moderate hourly accuracy can still produce a useful cumulative distribution.

2. **GFS 16-day forecast window covers the month from T-15 onward**: At any point during the month, the GFS forecast covers the remaining days. For a month with 30 days, GFS extends 16 days, meaning that from day 15 onward, ALL remaining days are within the GFS forecast window. From day 1-14, only the trailing 16 days of the 30-day month are covered.

3. **Climatological prior is strong**: Monthly precipitation has well-known climatological distributions (gamma-distributed, zero-inflated for dry months). A Bayesian approach combining climatology + GFS ensemble can produce a posterior that beats market prices.

4. **NOWData first-report settlement**: The settlement uses the first Daily Climate Report that contains all days of the month. "Trace" amounts count as 0.00". Missing days count as 0.00". This means short-duration precipitation events near the threshold are critical — a single 0.10" day can flip a 2-inch threshold.

### Why the market might misprice

1. **Attention asymmetry**: KXRAIN markets have lower volume (LAX $55K, Seattle $46K vs KXHIGHLAX ~$100K+) but are still substantial. Participants may use general climate knowledge rather than model-based forecasts.

2. **Gamma distribution ignorance**: Monthly precipitation follows a non-Gaussian distribution (gamma or zero-inflated gamma). If the market uses a Gaussian approximation (like KXHIGH's mu/sigma framework), probabilities near the extremes will be mispriced.

3. **Cumulative bias in GFS precipitation**: GFS is known to have a wet bias in certain regions (over-predicts light precipitation). This is a known systematic error that could be corrected.

4. **Multi-model ensemble opportunity**: Just as with KXHIGH, using GFS+ICON+GEM+ECMWF ensemble mean precipitation may be more accurate than any single model.

### Key differences from KXHIGH that affect the approach

| Dimension | KXHIGH (daily max temp) | KXRAIN (monthly precip) |
|-----------|------------------------|------------------------|
| Outcome | 1-day temperature (integer °F) | 30-day cumulative (continuous inches) |
| Settlement | NWS CLI (ACIS maxt) | First Daily Climate Report total |
| Bracket structure | 5-7 brackets (less/between/greater) | 7 thresholds (>1in, >2in, ... >7in) |
| Forecast window | T-24h to settlement | T-1d to T-30d before settlement |
| Distribution | Approximately normal | Gamma/zero-inflated (non-Gaussian) |
| Model skill | High (ensemble MAE ~1.9°F) | Moderate (precip harder to forecast) |
| Market liquidity | High ($100K+/city) | Moderate ($1K-$55K/city) |
| Settlement timing | Next day morning | Up to 15 days after month-end |

## New Evidence Trigger

N/A — New Direction. No prior KXRAIN research exists in this repository.

## Prior Repo Artifacts Consulted

1. `data/precipitation/precip_market_survey_20260707_153332.json` — Live KXRAIN market snapshot (12 series, ~$220K total volume)
2. `data/external/acis_KLAX_daily.csv` and other `acis_*_daily.csv` files — ACIS daily precipitation data (pcpn) for 20 cities, 923 rows each
3. `scripts/data/collect_acis_weather.py` — ACIS collection script (already fetches `pcpn` alongside `maxt`/`mint`)
4. `reports/research/noncore_acis_ground_truth/research_brief.md` — Prior ACIS data infrastructure work
5. `strategies/weather_modeling/unified_ev_pipeline/` — Existing unified EV pipeline architecture (rolling Ridge, ECDF filtering)
6. `resources/market_mechanics/rounding_and_settlement.md` — Settlement rules documentation
7. `https://kalshi-public-docs.s3.amazonaws.com/contract_terms/RAINM.pdf` — Official KXRAIN contract terms (settlement uses FIRST Daily Climate Report, trace=0.00", missing=0.00")
8. `reports/research/hrrr_ensemble_integration/analysis_report.md` — HRRR integration methodology that could apply to precip
9. `src/kalshi_weather_agent/` — Reusable code architecture for data ingestion
10. `reports/research/ecdf_cdf_ev_comparison/analysis_report.md` — ECDF methodology that inspired non-Gaussian approach for cumulative precip

## Source Register

| # | URL or repo path | Type | Why it matters | Extracted claim/fact | Reliability caveat | Implication for hypothesis |
|---|---|---|---|---|---|---|
| 1 | `https://kalshi-public-docs.s3.amazonaws.com/contract_terms/RAINM.pdf` | Market structure (settlement rules) | Defines EXACTLY how KXRAIN settles — first Daily Climate Report, trace=0.00", missing=0.00" | Settlement uses the monthly total from the first complete Daily Climate Report, not final LCD data | Kalshi official contract terms are authoritative | Trace counts as 0 — critical for threshold markets near 1"; first-report-only means no lookahead from revisions |
| 2 | `https://help.kalshi.com/en/articles/13823837-weather-markets` | Market structure (Kalshi docs) | Official Kalshi weather market settlement guide | "All weather market contracts settle based on the final climate report issued by the NWS" — note this says "final" but RAINM contract says "first" | Kalshi help page is general; RAINM PDF contract overrides for precipitation | Precipitation has different settlement rules than temperature — need to verify the first-report rule applies specifically |
| 3 | `data/precipitation/precip_market_survey_20260707_153332.json` | Market snapshot (live data) | Shows current KXRAIN pricing, volume, bid/ask across 12 series | LAX: $55K volume, 7 markets per city, Seattle $46K, SF $26K, Denver $16K | Single point-in-time snapshot (2026-07-07) | KXRAIN has meaningful volume ($220K total) — comparable to some KXHIGH cities |
| 4 | `data/external/acis_*_daily.csv` | Historical data (ground truth) | Provides 2.5 years of daily precipitation (pcpn) for all target cities | 922-923 non-empty pcpn values per city, continuous from 2024-01-01 to 2026-07-11 | ACIS station IDs use ICAO airport codes; KXRAIN contracts specify CLI climate stations | Airport precipitation may differ from CLI station data at the same city — must validate correlation |
| 5 | `https://open-meteo.com/en/docs/gfs-api` | Forecast data API | GFS provides 16-day precipitation forecasts at hourly resolution | GFS variable `precipitation` (rain + showers + snow) available daily; probability of precipitation also available | Free API, no auth needed, updated every 6 hours | We can collect GFS daily precipitation forecasts for target city coordinates and aggregate to monthly totals |
| 6 | `https://open-meteo.com/en/docs/ensemble-api` | Forecast data API | ECWMF/GEM/ICON ensemble precipitation forecasts | Ensemble members provide probabilistic precipitation forecasts | Free API, reasonable rate limits | Ensemble spread on precipitation is wider than on temperature — more informative for monthly cumulative |
| 7 | NWS NOWData — `https://www.weather.gov/wrh/climate` | Data source (settlement verification) | NWS Daily Climate Reports are the exact settlement source for KXRAIN | "DAILY CLIMATE REPORT - issued daily: Detailed daily weather statistics (usually for yesterday), including temperature, precipitation" | NWS pages are authoritative | Historical Daily Climate Reports can be scraped for backtesting settlement values |
| 8 | GFS precipitation bias literature — NCEP WPC verification | Meteorology (model bias) | Documents GFS precipitation forecast biases | GFS has a wet bias in warm-season convection (over-predicts light rain) and dry bias in orographic precipitation | WPC verification is authoritative | Systematic GFS bias means uncorrected cumulative precip will be biased; bias correction is essential |
| 9 | `https://www.weather.gov/documentation/services-web-api` | Data source (NWS API) | Access to NWS observational data for settlement verification | NWS API provides Climate Report products | Free, reliable | Can verify individual month settlements against ACIS pcpn |
| 10 | NWS COOP/Climate Reference Network docs — `https://www.ncei.noaa.gov/products/land-based-station/cooperative-observers` | Meteorology (station network) | KXRAIN CLI stations are COOP/Climate Reference stations, not ASOS airports | "COOP observers record daily max/min temperature and precipitation" — manual observations at 7am local time | COOP data may have gaps | Airport ACIS data will differ from CLI station data due to different observation times and locations |
| 11 | Monthly precipitation climatology — NOAA Normals (`https://www.ncei.noaa.gov/products/land-based-station/us-climate-normals`) | Climatology (prior distribution) | 30-year normals provide the climatological prior for monthly precipitation | Monthly precipitation follows a gamma distribution with shape/rate parameters varying by city/season | 30-year normals are stable but don't capture year-to-year variability | Strong prior means even a noisy model can produce useful Bayesian posterior |
| 12 | `https://journals.ametsoc.org/view/journals/wefo/26/3/waf-d-10-05028_1.pdf` | Academic (precipitation forecast skill) | Quantitative analysis of GFS ensemble precipitation forecast skill at week 1-2 lead times | "GFS ensemble precipitation forecast skill drops below climatology at ~7 days lead for most regions" — week 2 skill is low | Academic, peer-reviewed | GFS precipitation skill at 15-day lead is near-zero; monthly cumulative forecast needs early-month updates as lead time decreases |
| 13 | `reports/research/ecdf_cdf_ev_comparison/analysis_report.md` | Repo artifact (methodology) | ECDF approach for non-Gaussian distributions directly applies to gamma-distributed monthly precip | ECDF captures heavy-tailed distributions that Gaussian CDF misprices | Confirmed by permutation test (v119) | Monthly precipitation is gamma-distributed — Gaussian approximations will misprice extreme thresholds, just as ECDF improved on Gaussian for KXHIGH |
| 14 | CLIMIA vs KMIA station comparison — `https://www.weather.gov/mfl/` | Station metadata | Determines whether KXRAIN's CLI station differs from airport ICAO station | "Miami International Airport station ID: KMIA" — NWS WFO Miami manages both ASOS and COOP | NWS local office | If KXRAIN uses CLIMIA (climate division station) vs KMIA (airport), there may be systematic differences in measured precipitation |
| 15 | NOAA GEFS ensemble precipitation — `https://www.ncei.noaa.gov/products/weather-climate-models/global-ensemble-forecast` | Forecast system documentation | GEFS provides 21 ensemble members for probabilistic precipitation | "GEFS generates 21 separate forecasts to address uncertainties" — ensemble members available out to 16 days | NOAA documentation | Ensemble member spread for precipitation is much larger than for temperature — provides real probabilistic information at 7-16 day leads |

### Source counts by category
- **Total sources**: 15
- **Mechanism/settlement/meteorology/data-generation sources**: 8 (items 1, 2, 7, 8, 10, 11, 14, 15)
- **Sources that challenge or complicate the hypothesis**: 4 (items 4, 8, 12, 15 — station mismatch risk, GFS skill drop at >7 days low, ensemble spread may be too wide to create edge)

## Falsification Criteria

**C1 (Data viability)**: ACIS `pcpn` data exists for at least 10 KXRAIN-relevant cities with ≥900 days coverage AND the correlation between airport ACIS `pcpn` and CLI station data (from NOWData) is ≥ 0.80 for at least 3 sampled cities. FAIL if ACIS pcpn is unreliable or does not match CLI settlement data.

**C2 (Section C gate — ensemble advantage over market)**: A simple GFS+ICON ensemble daily precipitation forecast achieves lower MAE (inches/day) than the market-implied daily mean (from bid/ask prices converted to monthly probability, then daily-equivalent) for at least 5/10 sampled cities. FAIL if <5/10.

**C3 (Cumulative EV — PnL simulation)**: A walk-forward EV pipeline using rolling Ridge (or ensemble mean) cumulative monthly precipitation forecasts generates positive maker PnL (≥ $10.00) across the combined KXRAIN portfolio (10 cities × 7 threshold markets) using actual KXRAIN bid/ask prices. FAIL if PnL < $10.00 or negative.

**C4 (Threshold generality)**: At least 4/7 threshold markets (>1in, >2in, ... >7in) show positive maker PnL. FAIL if <4/7.

**C5 (Non-Gaussian distribution benefit)**: Using ECDF-based or gamma-based CDF for cumulative precipitation probability outperforms Gaussian CDF by at least $5.00 across the portfolio. FAIL if <$5.00.

## Data Plan

### Phase 1: Data Collection (this research arc)

1. **Collect GFS daily precipitation forecasts for KXRAIN cities** — Use Open-Meteo GFS API (`/v1/gfs`) with coordinates for each city. Request daily `precipitation_sum` variable. Collect for dates 2024-01-01 to 2026-07-11 with `past_days` parameter (GFS archived forecasts).

2. **Collect ICON/GEM/ECMWF precipitation forecasts** — Same approach via Open-Meteo ensemble API for multi-model ensemble.

3. **Validate station mapping** — Download NOWData Daily Climate Reports for 3 sample KXRAIN CLI stations and compare ACIS `pcpn` vs CLI-station monthly totals to confirm settlement equivalence.

4. **Extract historical KXRAIN market prices** — From Kalshi API or existing data pipeline (need to check availability).

### Phase 2: Analysis (follow-up if Phase 1 passes C1)

5. **Compute monthly cumulative precipitation** from ACIS daily `pcpn` (sum per month).
6. **Build rolling Ridge / ensemble mean** daily-to-monthly cumulative forecast model.
7. **Compute market-implied cumulative probability** from KXRAIN bid/ask spreads (inverting the binary threshold structure).
8. **Test Section C gate** — does ensemble beat market-implied distribution?
9. **Run PnL simulation** with maker/taker execution, fee structure, etc.

### Phase 3: Validation

10. Walk-forward validation across 18 months (Jan 2025 through Jun 2026).
11. Placebo tests (shuffled months, shifted dates, reversed signals).
12. Fee sensitivity (±20%).

### Data already available
- ACIS `pcpn` for all 20 cities (923 rows, 2024-01-01 to 2026-07-11) — from `data/external/acis_*_daily.csv`
- Open-Meteo hourly ensemble data for GFS/ICON/GEM/ECMWF temperature — but NOT precipitation (need new collection)
- KXRAIN market survey snapshot — one point in time

### Data needed
- Historical KXRAIN T-24h price data (need to collect from Kalshi API)
- GFS daily precipitation forecasts (Open-Meteo GFS API with `daily=precipitation_sum`)
- ICON/GEM daily precipitation forecasts (Open-Meteo ensemble API)
- Validation climate reports from NOWData

## Leakage Risks

1. **Monthly cumulative lookahead**: When computing cumulative monthly precipitation from ACIS daily values, the current month is incomplete. Rolling Ridge training must only use COMPLETE months. The test period's current month is never used as training data.

2. **GFS archival bias**: Open-Meteo's `past_days` feature returns archived GFS forecasts. Some archive slots may use a later model cycle than the counterfactual. Verify timestamps.

3. **Station mismatch**: If CLI stations (KXRAIN settlement source) have different precipitation totals than ACIS airport stations (our data source), the backtest may train on the wrong target. Validate correlation before proceeding.

4. **Threshold pricing structure**: KXRAIN markets are all "greater than X inches" — no brackets or less-types. This means the market contains only 7 YES prices per event. The cumulative distribution function must be reconstructed from these 7 points via interpolation/extrapolation, which introduces model risk.

5. **Multiple comparison**: Testing 10 cities × 7 thresholds × multiple model configurations. Must apply Bonferroni correction.

## Validation Split

- **Training period**: Complete months from Jan 2024 to Dec 2024 (12 months)
- **Walk-forward validation**: Jan 2025 to Jun 2026 (18 months), one-step-ahead expanding window
- **Rolling Ridge window**: 12-18 months of completed monthly precipitation data
- **OOS holdout**: None given limited monthly observations (30 total months); use walk-forward only
- **Note**: Monthly data creates a small-sample problem (only ~30 months of data). Daily-level modeling (rolling Ridge on daily GFS forecast vs daily ACIS pcpn, then cumulative sum of daily predictions) may be more appropriate.

## Execution Constraints

1. **Market structure**: KXRAIN lists 7 binary "greater than X" threshold markets per city-month (e.g., >1in, >2in, ... >7in). Each is a separate contract with independent bid/ask spreads.

2. **Liquidity**: Varies significantly. LAX has $55K total volume across all 7 thresholds. Smaller markets like St Pete have only $1.1K. Top 3 cities (LAX, Seattle, SF) account for 58% of total volume.

3. **Execution model**: Maker execution only for thin markets. For LAX top thresholds (1in = $44K volume), taker may be feasible. For smaller markets, maker with midpoint fill and 50% fill-rate assumption.

4. **Position limits**: $25,000 per strike per member (from RAINM contract terms). This is low relative to KXHIGH but sufficient for the volume levels.

5. **Settlement timing**: Up to 15 days after month-end, but typically 1-3 days. The first Daily Climate Report is usually published on the 1st or 2nd of the following month.

6. **Fee structure**: Standard Kalshi maker/taker fees. Maker fee = 0.25 × (0.07 × price × (1 − price)). For a $0.20 contract, this is ~0.28 cents per contract.

7. **Capital efficiency**: KXRAIN is a separate market category from KXHIGH. Cannot cross-margin. Each position requires dedicated capital.

## Result Summary

*(To be filled after analysis)*
