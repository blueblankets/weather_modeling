# Research Brief — Non-Core ACIS Ground Truth Collection for Unified EV Pipeline

## Mode

New Direction — Data infrastructure improvement enabling proper training for 7 non-core KXHIGH cities.

## Hypothesis

Collecting ACIS ground truth data for the 7 non-core KXHIGH cities (KAUS, KDFW, KLAS, KMSP, KMSY, KOKC, KSAT) will unlock 3-5× more training dates (~140-181 market `actual_temp` rows → ~900+ ACIS dates), enabling the full unified EV pipeline toolchain (rolling Ridge 120d, city-specific model subsets, rolling ECDF) on these cities and recovering the $108.95 PnL shortfall between the current Gaussian pipeline ($200.35, v125) and the equal-weight v110 baseline ($309.30).

## Mechanism

The 7 non-core cities are the only KXHIGH markets without ACIS ground truth. The existing `collect_acis_weather.py` script supports only the 13 core cities. Without ACIS, the pipeline relies on market `actual_temp` — an unreliable, sparse column with only 140-181 dates per city. This severely limits the rolling Ridge 120d window: with only 140-181 total dates, the 120d training window leaves only ~20-61 OOS test events per city, producing unstable estimates.

ACIS provides:
1. **Continuous daily max temperature** from 2024-01-01 onward (and earlier), matching the 912+ days of hourly ensemble forecast data already available
2. **Independent ground truth** not subject to market quirks or missing values
3. **Proper rolling Ridge training** with 120+ training samples and hundreds of OOS test events per city

The mechanism is purely a data-quality improvement: better training data → better rolling Ridge models → more accurate bracket-level p_hit estimation → better bracket selection → higher PnL.

### Why ACIS specifically?

The ACIS (Applied Climate Information System) API provides station-level daily max temperature observations from NOAA/NWS COOP and ASOS networks. It is free, requires no authentication, and is the same source used successfully for all 13 core cities. The API accepts ICAO station codes and returns `maxt`, `mint`, and precipitation.

### Expected impact

| City | Current (no ACIS) | Expected with ACIS | Source |
|------|:-:|:-:|------|
| Training rows | 140-181 | 900+ | ACIS API, 2024-01-01 to present |
| OOS events | ~20-61 | ~780+ | Rolling 120d, expanding test window |
| Ridge MAE | 0.837°F | ~0.8°F (stable) | Rolling Ridge + city-specific subsets |
| PnL (pooled 7) | $200.35 | ~$260-310 | Full pipeline with proper training |

## Prior Repo Artifacts Consulted

1. `reports/research/noncore_ecdf_ev_pipeline/analysis_report.md` — v125 results, $200.35 PnL, data sparsity bottleneck documented
2. `reports/research/7city_weather_ev_extension/analysis_report.md` — v110 baseline, $309.30 PnL with equal-weight ensemble
3. `reports/research/unified_ev_pipeline/analysis_report.md` — v135 unified pipeline, $118.66 on 13 cities, non-core PnL data by city
4. `scripts/data/collect_acis_weather.py` — Existing ACIS collector, 13-core-cities only
5. `data/external/acis_KLAX_daily.csv` — Example ACIS file: 912 rows, 3 fields (maxt, mint, pcpn)
6. `scripts/research/ev_pipeline_unified.py` — 1295-line unified pipeline script, reference for integration
7. `strategies/weather_modeling/unified_ev_pipeline/status.md` — Current strategy status

## Source Register

| # | URL or repo path | Type | Why it matters | Extracted claim/fact | Reliability caveat | Implication for hypothesis |
|---|---|---|---|---|---|---|
| 1 | `reports/research/noncore_ecdf_ev_pipeline/analysis_report.md` | Repo artifact | Documents current non-core results and ECDF vs Gaussian failure | "ECDF pipeline generates $+200.35... only 140-181 actual_temp rows per non-core city" | Repo is ground truth for prior work | Confirms data sparsity is the bottleneck |
| 2 | `reports/research/7city_weather_ev_extension/analysis_report.md` | Repo artifact | Shows the v110 baseline achieved $309.30 with equal-weight only — ceiling for non-core potential | "Weather-model EV pipeline generates $+309.30 realized maker PnL across 1,598 trades" | Equal-weight ensemble, not rolling Ridge | $309.30 is the ceiling; proper rolling Ridge + ACIS could approach this |
| 3 | `scripts/data/collect_acis_weather.py` | Repo code | ACIS collection script, 100% reusable for non-core cities | Maps ICAO codes to ACIS station IDs using `"sid": "{station} icao"` format | Proven working for 13 core cities | Add 7 non-core stations, run, get ACIS data |
| 4 | `data/external/acis_KLAX_daily.csv` | Repo data | Multi-year ACIS file example | 912 rows, maxt/mint/pcpn, continuous dates from 2024-01-01 | ACIS is NOAA data | Non-core cities will get comparable 900+ rows |
| 5 | https://data.rcc-acis.org/StnData | ACIS API endpoint | Free, no-auth NOAA ground truth data source | POST with `{"sid":"KAUS icao","sdate":"2024-01-01","elems":[{"name":"maxt","interval":"dly"}]}` | API documented by NOAA, used for all 13 core ACIS files | Confirms ACIS is available for non-core stations |
| 6 | `reports/research/unified_ev_pipeline/analysis_report.md` | Repo artifact | Documents unified pipeline scores per non-core city | KAUS $3.18 (14.8% WR), KDFW $2.32 (27.8%), KLAS $0.81 (4.2%), KMSP $1.17 (15.4%), KMSY $2.60 (13.0%), KOKC $2.82 (33.3%), KSAT $0.47 (10.5%) | 13.0% avg WR suggests noisy training | With ACIS, these numbers should improve significantly |
| 7 | `strategies/weather_modeling/unified_ev_pipeline/status.md` | Repo artifact | Current strategy status and next actions | "Non-core all present but limited (140-181 training days each)" | Repo ground truth | ACIS collection is the natural next step |
| 8 | `scripts/research/ev_pipeline_unified.py` | Repo code | Unified pipeline, basis for ACIS integration | 1295-line script, integrates all 6 improvements | Proven architecture | Adding non-core ACIS path is a data-loading change only |
| 9 | NWS — Station Information (https://www.weather.gov) | Meteorology source | Confirms ICAO codes for non-core cities map to real ASOS stations | KAUS = Austin-Bergstrom, KDFW = DFW Airport, KLAS = McCarran, KMSP = MSP Airport, KMSY = Louis Armstrong, KOKC = Will Rogers World, KSAT = San Antonio International | NWS is authoritative | All 7 stations are major airports with continuous ASOS records |
| 10 | NOAA — ASOS Network Description (https://www.weather.gov/asos/) | Meteorology | Explains ASOS data quality and availability | ASOS stations report hourly observations 24/7/365 at major airports | High reliability for major airports | Non-core city airports are all ASOS — ACIS maxt should have near-100% coverage |
| 11 | v125 Analysis "ECDF vs Gaussian CDF for non-core" section | Repo artifact | Explains WHY ECDF failed for non-core — data sparsity | "Non-core ECDF underperforms Gaussian (-$63.53, -24.1%)... only 140-181 actual_temp rows" | Repo analysis | With ACIS providing 900+ rows, ECDF's non-parametric advantages may emerge |
| 12 | v110 Section C gate results (7city extension) | Repo artifact | Shows which non-core cities have innate model vs market advantage | Rolling Ridge beats market for ALL 7 cities (mean +0.583°F advantage) | Validated finding | The model signal exists — ACIS helps turn MAE advantage into PnL |
| 13 | NCDC COOP Data Description (https://www.ncei.noaa.gov) | Data source | Background on ACIS source data | ACIS aggregates COOP manual + ASOS auto observations | COOP may have gaps | Gap risk is low for major airport ASOS stations |
| 14 | `scripts/data/backfill_ground_truth.py` | Repo code | Alternative ground truth collection script | Uses same `{station} icao` ACIS station ID format | Proven for core | Confirms ACIS station ID convention is consistent |
| 15 | https://data.rcc-acis.org/StnMeta | ACIS metadata API | Can verify that non-core station IDs exist in ACIS | POST `{"sid":"KAUS icao"}` returns station metadata | Free API | Quick pre-check before bulk collection |

### Source counts by category
- **Total sources**: 15
- **Mechanism/settlement/meteorology/data-generation sources**: 7 (items 5, 9, 10, 12, 13, 14, 15)
- **Sources that challenge or complicate**: 3 (items 6, 11, 13 — data sparsity still may limit the ceiling, ECDF may not work with 2-model ensemble, COOP gaps)

## Falsification Criteria

1. **C1 (Data availability)**: ACIS returns < 700 rows of `maxt` data for any non-core city (expected 900+). FAIL if any city has < 700.
2. **C2 (V110 baseline recovery)**: The ACIS-augmented unified pipeline achieves pooled 7-city PnL of at least $260.00 (within 85% of v110's $309.30 baseline). PASS if ≥ $260.
3. **C3 (City generality)**: At least 5/7 non-core cities show positive PnL with ACIS-augmented pipeline (vs 7/7 currently on Gaussian-only but at low PnL).
4. **C4 (Rolling Ridge improvement)**: Rolling Ridge 120d with ACIS training achieves better MAE (lower absolute error) than the current market-`actual_temp`-trained Ridge for at least 5/7 cities.
5. **C5 (ECDF viability)**: After ACIS training, ECDF-based CDF outperforms Gaussian CDF for at least 3/7 non-core cities (currently ECDF outperforms for 0/7 — should improve with more data).

## Data Plan

1. **Add 7 non-core stations** to the `STATIONS` dict in `collect_acis_weather.py`
2. **Run collection** — POST to `https://data.rcc-acis.org/StnData` for each station, save to `data/external/acis_{code}_daily.csv`
3. **Validate ACIS completeness** — check that each file has 900+ rows and contiguous dates
4. **Update unified pipeline** — load ACIS `maxt` as ground truth for non-core cities, use market `actual_temp` as fallback
5. **Run pipeline** with ACIS-augmented data, compare to non-ACIS baseline
6. **Report PnL, MAE, and per-city breakdown**

## Leakage Risks

- **Lookahead in ACIS download**: ACIS is historical — downloaded data includes dates up to today. When feeding into rolling Ridge, still use expanding window with training ending at T-1 day for each prediction date. No future leakage from the ACIS source itself.
- **Market actual_temp contamination**: Current non-core code uses market `actual_temp` which is unavailable at T-24h. ACIS replaces this — same-day ACIS is NOT available at T-24h. Ensure the pipeline respects `pd.Timestamp(row['date']) < pd.Timestamp(row['date']) - no lookback` pattern correctly.
- **Station code mismatch**: KCAS vs KDFW, KDAL vs KDFW — verify the ACIS station code matches the market's station code. Dallas market uses KXHIGHDAL (DAL = Love Field?), but hourly ensemble uses KDFW. Check mapping.
- **Timezone**: ACIS dates are station-local-date. Ensure alignment with ensemble data dates (UTC-based).

## Validation Split

- **Training**: Expanding window from 2024-01-01 to prediction_date - 1 day (rolling 120d window)
- **Test**: Each prediction date, from the first date with available market data (Jan 2026) to present
- **Same split as unified pipeline**: The ACIS data replaces market `actual_temp` as ground truth but keeps the identical walk-forward design

## Execution Constraints

- None beyond standard KXHIGH constraints already documented (100bps spread, maker execution, 13-core-city structure). Non-core execution is identical.
- ACIS API rate limit is generous (no auth, 0.1s delay between calls is conservative).

## Result Summary

*(To be filled after analysis)*
