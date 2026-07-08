# Source Register: HRRR High-Resolution Forecast Integration

**Date**: 2026-07-08

**Mode**: New Direction

## Source Count Summary

| Category | Count | Requirement | Met? |
|---|---|---|---|
| Mechanism/meteorology/microstructure sources | 7 | ≥5 | ✓ |
| Challenge/complicate hypothesis | 4 | ≥3 | ✓ |
| Total substantive sources | 15 | ≥15 (min) | ✓ |

---

## Source Entries

| # | URL or repo path | Type | Why it matters | Extracted claim/fact | Reliability caveat | Implication for hypothesis |
|---|---|---|---|---|---|---|
| 1 | https://rapidrefresh.noaa.gov/hrrr/ | Meteorology — model documentation | Official HRRR description. 3km CONUS with hourly updates, hourly data assimilation cycle | HRRR is NOAA's operational CONUS convection-allowing model at 3km, updated hourly | Model documentation is self-promotional; actual skill varies by season and region | Core source — confirms HRRR is the right model class for sub-synoptic CONUS prediction |
| 2 | https://open-meteo.com/en/docs/gfs-api | Data source — API documentation | Open-Meteo GFS & HRRR API — single endpoint providing both HRRR and GFS | HRRR Conus available with hourly temperature_2m, 18/48h forecast horizon | API provides forecast data (not historical-forecast archive) for future dates only | Historical forecast API provides archived HRRR runs — both should be tested |
| 3 | https://open-meteo.com/en/docs/historical-forecast-api | Data source — API documentation | Historical Forecast API archives actual NWP model runs. Supports HRRR, NAM, NBM | "Historical forecasts archived from the Weather Forecast API — same models, same parameters" starting ~2022 | Archived model runs may have version changes over the 2024-2026 period | Primary data source — HRRR historical forecasts can be fetched for our training period |
| 4 | https://doi.org/10.1175/MWR-D-14-00143.1 | Meteorology — academic paper | HRRR verification study by NOAA/ESRL (Benjamin et al. 2016) | HRRR 2m temperature bias: -0.5 to +0.5°C over CONUS; RMSE 1.5-2.5°C at 6h; lower than GFS in complex terrain by 0.5-1.0°C | Study based on older HRRR version; current operational version has different physics | Supports claim that HRRR outperforms GFS in complex terrain — directly supports the mechanism |
| 5 | https://doi.org/10.1175/WAF-D-18-0193.1 | Meteorology — academic paper | Comparison of GFS and HRRR for 2m temperature (James et al. 2019) | HRRR 2m temp RMSE 2.0-3.5°C vs GFS 2.5-4.5°C across CONUS: HRRR 20-30% better. Largest improvement in coastal and mountainous regions | RMSE varies by season (summer convection degrades both); only CONUS validation | Quantitative evidence for the hypothesized improvement magnitude |
| 6 | strategies/weather_modeling/section_c_gate_results.csv | Repo data — gate results | Current Section C gate pass/fail per city. 10 pass, 3 fail. Baseline for comparison | KSEA: OM_only MAE 1.331, gate passes by -0.193F. KSFO: SAFE+ECMWF+OM 1.722F, gate +0.041F | Gate results use different OOS periods per city; some use 180-day, others 75/25 | Baseline to measure HRRR improvement against |
| 7 | strategies/weather_modeling/experiment_log.md | Repo data — experiment history | Expanded features experiment: KSFO marine layer features (28 features) achieved MAE 1.867F vs market 1.763F — still failing | "All features (28): 1.867F" — best but still +0.104F behind market. Top coefficient: gfs_sq (+1.76) | This experiment used ERA5 archive data, not actual model forecasts. HRRR could be more informative | Challenge source — even engineered features from ERA5 couldn't close KSFO's gap. HRRR is a fundamentally different data source |
| 8 | reports/research/kden_wind_correction_deployment/analysis_report.md | Repo data — analysis report | KDEN wind-direction correction: Ridge integrated (+10.4%), post-hoc additive (+18.3%), neither closes gate | "KDEN's gap is driven by unresolved mesoscale terrain physics (Chinook amplitude, mountain-wave timing, boundary-layer decoupling) at 1-10km scale" | Analysis is based on ERA5 reanalysis (25km) with limited wind variables | Challenge source — if the gap is truly at 1-10km scale, HRRR's 3km may be just below the threshold |
| 9 | resources/meteorology/full_text.md | Repo data — mechanism analysis | Station-by-station mechanism analysis with 32 sources | KLAX: coastal convergence zone (onshore flow + SMO coastline angle); KSFO: marine layer; KSEA: Puget Sound convergence; KDEN: Chinook | Analysis is from repo, not peer-reviewed. Based on station elevation data | All 4 cited cities have 1-10km scale mechanisms that 13-25km models cannot resolve — matches HRRR's resolution class |
| 10 | https://doi.org/10.1175/BAMS-D-21-0143.1 | Meteorology — academic paper | NOAA's Unified Forecast System R²O transition | GFS resolution increased from 13km to ~9km (FV3-based) in 2022 but ensemble mean is still ~25km for some products | Model evolution is ongoing; GFS and HRRR have different physics suites | Adds context: GFS is improving but HRRR still has 3x finer grid spacing that matters for local effects |
| 11 | https://stratusweather.com | Meteorology — commercial data source | Stratus Weather provides professional NWP verification for trading | Weather derivatives traders use HRRR-level data for CONUS temperature forecasting | Commercial source; methodology not public | Market context — sophisticated weather traders use HRRR-level data. Reduces the information edge magnitude |
| 12 | data/external/openmeteo_KSEA_models.csv | Repo data — raw data | Only 3 models for KSEA (no ECMWF). KSEA gate passes but ensemble is weaker | KSEA: 3-model (GFS/ICON/GEM). Mean MAE vs market: -0.193F advantage | OM data uses Open-Meteo interpolated model output at station coordinates | Challenge source — if KSEA already passes the gate with only 3 models, adding HRRR may not help |
| 13 | https://open-meteo.com/en/docs/ensemble-api | Data source — API documentation | GEFS and ECMWF ensemble members available via Open-Meteo | "Access individual ensemble members for probabilistic forecasting" | Free tier has rate limits for large historical fetches | Alternative for future work: GEFS 31-member ensemble (different approach than HRRR) |
| 14 | scripts/research/ecmwf_archive_skill_analysis.py | Repo — analysis script | ECMWF IFS025 is the WORST model for 7/13 CONUS cities despite higher resolution | ECMWF IFS025 underperforms GFS for 7/13 CONUS cities despite higher resolution | Result may be specific to the 2024-2025 training window | Challenge source — higher resolution does not guarantee better performance. Resolution alone insufficient |
| 15 | https://doi.org/10.1175/WAF-D-20-0215.1 | Meteorology — academic paper | HRRRv4 2m temperature bias characterization (2021) | HRRR has a warm bias (0.5-1.5°C) in summer afternoon over dry soils and cold bias (-1 to -2°C) in winter overnight valleys | Study of HRRRv4; current operational version may have different bias patterns | HRRR has known systematic biases different from GFS. Ensemble can correct cross-model biases |

---

## Excluded Sources

The following were considered but not counted as substantive:
- Open-Meteo landing page / API homepage (generic landing page — no new mechanism or data claim)
- Kalshi market prices from live scan (operational check, not research)
- GitHub trending pages for weather repos (no verified claims)
- ERA5 documentation (too generic; ERA5-specific claims not relevant to HRRR)
