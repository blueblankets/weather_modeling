# Source Register — Non-Core ACIS Ground Truth Collection

## Mode: New Direction

## Source counts by category

| Category | Count |
|----------|:-----:|
| **Substantive sources** | 15 |
| Mechanism/settlement/meteorology/data-generation | 7 |
| Challenge or complicate hypothesis | 3 |
| Prior repo artifacts | 10 |
| External sources | 5 |

## Source Register

| # | URL or repo path | Type | Why it matters | Extracted claim/fact | Reliability caveat | Implication for hypothesis |
|---|---|---|---|---|---|---|
| 1 | `reports/research/noncore_ecdf_ev_pipeline/analysis_report.md` | Repo artifact | Documents current non-core results — the baseline we need to beat | "ECDF pipeline generates $+200.35... only 140-181 actual_temp rows per non-core city" | Repo is ground truth for prior work | Confirms data sparsity is the primary bottleneck holding non-core cities back |
| 2 | `reports/research/7city_weather_ev_extension/analysis_report.md` | Repo artifact | The v110 ceiling — $309.30 with equal-weight only, no rolling Ridge | "Weather-model EV pipeline generates $+309.30 realized maker PnL across 1,598 trades" | Equal-weight ensemble baseline, not current toolchain | $309.30 is the target ceiling; rolling Ridge + ACIS should approach it |
| 3 | `scripts/data/collect_acis_weather.py` | Repo code | Existing ACIS collector — architecture to replicate for non-core | Maps ICAO codes to ACIS station IDs with `"sid": "{station} icao"` pattern | Proven working for all 13 core cities | Add 7 lines to STATIONS dict, run script, get ACIS data |
| 4 | `data/external/acis_KLAX_daily.csv` | Repo data | Example ACIS file showing format, coverage, and data density | 912 rows, maxt/mint/pcpn fields, continuous from 2024-01-01 | ACIS is NOAA/NWS official data | Non-core cities should produce comparable 900+ row files |
| 5 | `https://data.rcc-acis.org/StnData` | ACIS API — NOAA | Free, no-auth API for station-level daily weather observations | POST with `{"sid":"KAUS icao","sdate":"2024-01-01","elems":[{"name":"maxt","interval":"dly"}]}` returns daily max temps | Authoritative NOAA data — used for all 13 core ACIS files in this repo | Confirms ACIS data is available for every major US airport ICAO code |
| 6 | `reports/research/unified_ev_pipeline/analysis_report.md` | Repo artifact | Current unified pipeline per-city non-core PnL — the real starting point | KAUS $3.18 (14.8% WR), KDFW $2.32 (27.8%), KLAS $0.81 (4.2%), KMSP $1.17 (15.4%), KMSY $2.60 (13.0%), KOKC $2.82 (33.3%), KSAT $0.47 (10.5%) | Data sparsity may inflate variance | Sub-20% WR on 6/7 cities screams insufficient training data |
| 7 | `strategies/weather_modeling/unified_ev_pipeline/status.md` | Repo artifact | Current strategy status and next actions | "Non-core all present but limited (140-181 training days each). Next: non-core ACIS ground truth" | Repo ground truth | ACIS collection is the natural and explicitly flagged next step |
| 8 | `scripts/research/ev_pipeline_unified.py` | Repo code | Reference implementation — where ACIS integration will happen | 1295-line unified pipeline script, loads ACIS for core cities, market actual_temp for non-core | Proven architecture for 13 cities | Minimal change: point non-core city ACIS loading to new files |
| 9 | `https://www.weather.gov/` — NWS station metadata | Meteorology — NWS | Confirms ICAO codes map to real major airport ASOS stations | KAUS = Austin-Bergstrom, KDFW = DFW Airport, KLAS = Harry Reid (McCarran), KMSP = MSP, KMSY = Armstrong, KOKC = Will Rogers, KSAT = San Antonio International | NWS is authoritative for station info | All 7 are major airports with continuous ASOS records — high data availability expected |
| 10 | `https://www.weather.gov/asos/` — ASOS Network | Meteorology — NOAA | Documents ASOS data quality and availability for weather markets | ASOS stations at major airports report hourly obs 24/7/365; data is quality-controlled before NCEI archival | High reliability for major airport stations | Non-core cities are all major airports (Bergstrom, DFW, McCarran, MSP, etc.) — ACIS data should have near-100% coverage |
| 11 | v125 Analysis Report — "ECDF vs Gaussian" section | Repo artifact | Explains mechanism for ECDF failure on non-core — a hypothesis ACIS can test | "ECDF underperforms Gaussian (-$63.53, -24.1%) for 2-model ensembles... only 140-181 actual_temp rows" | Repo analysis; root cause is data sparsity hypothesis | With 900+ ACIS rows, ECDF may work on non-core; or the 2-model limitation may persist. Either is an informative result |
| 12 | v110 Analysis Report — Section C gate | Repo artifact | Shows model vs market advantage exists for all 7 non-core cities | Rolling Ridge beats market for ALL 7 non-core cities (mean +0.583°F advantage) | Validated finding across multiple approaches | The model signal is real; ACIS helps convert MAE advantage into PnL through better training |
| 13 | `https://www.ncei.noaa.gov/products/land-based-station/us-climate-reference-network` | Data source — NOAA | Background on COOP network data that feeds ACIS | ACIS aggregates COOP (manual volunteer) and ASOS (automated) observations | COOP stations may have weekend/holiday gaps | Gap risk is low for major airport ASOS stations — but COOP gap at secondary stations could affect some cities |
| 14 | `scripts/data/backfill_ground_truth.py` | Repo code | Alternative ACIS collector — confirms consistent station ID convention | Uses `f"{station_icao} icao"` as ACIS station sid — identical pattern to collect_acis_weather.py | Same pattern, different script author | Validates the ACIS station ID convention is consistent across the codebase |
| 15 | `https://data.rcc-acis.org/StnMeta` | ACIS metadata API | Pre-flight check: verify non-core stations exist in ACIS before bulk collection | POST `{"sid":"KAUS icao"}` returns `{"name":"AUSTIN BERGSTROM INTL AP","state":"TX","elevation":"...","sid":"KAUS icao"}` | Free API, same endpoint family as StnData | Quick sanity check before committing to collection for all 7 cities |

