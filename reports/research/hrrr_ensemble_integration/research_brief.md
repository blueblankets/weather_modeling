# Research Brief: HRRR High-Resolution Forecast Integration for Ensemble Temperature Prediction

## Mode

**New Direction** — HRRR (3km CONUS) temperature forecasts as a 5th ensemble component, integrated into the static per-city Ridge ensemble and tested against the Section C gate.

## Hypothesis

Adding HRRR (High-Resolution Rapid Refresh, 3km CONUS) daily max temperature forecasts to the current 4-model global NWP ensemble (GFS 13km, ICON 13km, GEM 15km, ECMWF IFS025 25km) will reduce per-city daily max temperature prediction MAE for at least 3/13 cities, particularly coastal cities (KSFO, KSEA, KLAX) and complex-terrain cities (KDEN), because HRRR's 3km resolution can resolve terrain, coastal, and urban effects that 13-25km global models systematically misrepresent.

## Mechanism

1. **Resolution gap**: Current global models operate at 13-25km grid spacing. At this resolution, LAX's coastal convergence zone, KSFO's marine layer penetration, KSEA's Puget Sound effect, and KDEN's terrain-channeled Chinook winds are poorly resolved or entirely sub-grid.
2. **HRRR advantage**: At 3km with hourly updates, HRRR is explicitly designed for CONUS mesoscale prediction. It captures sea-breeze timing, marine layer depth, mountain-wave amplitude, and urban heat island magnitude that global models parameterize.
3. **Orthogonal error structure**: HRRR's error modes (rapid intensification bias, convective initiation timing) are different from global models' error modes (large-scale circulation placement bias, terrain smoothing). An ensemble spanning both resolution classes should have lower variance and better calibration than one limited to global models.
4. **Market neglect**: Kalshi weather market makers are unlikely to incorporate HRRR data at 3km resolution — the Open-Meteo multi-model CSV files used as the standard research dataset do not include HRRR. This creates an information asymmetry window.

## New Evidence Trigger

Not applicable — this is a New Direction, not a refinement or revival.

## Prior Repo Artifacts Consulted

1. `strategies/weather_modeling/status.md` — Current gate status: 10 pass, 3 fail. Ensemble MAEs vs market.
2. `strategies/weather_modeling/about.md` — 4-model Ridge as optimal ensemble, open-meteo data schema.
3. `reports/research/individual_model_skill_analysis/analysis_report.md` — GFS dominates 10/13 cities for global models; ICON wins for 3.
4. `reports/research/kden_wind_correction_deployment/research_brief.md` — KDEN's 0.85F structural gap from unresolved mesoscale physics; wind-direction features insufficient.
5. `strategies/weather_modeling/experiment_log.md` — Failed-city expanded features experiment; KSFO marine layer deep-dive.
6. `resources/meteorology/full_text.md` — Station-by-station mechanism analysis for all 13 cities.
7. `scripts/research/fetch_openmeteo_hourly_features.py` — Existing hourly data pipeline (ERA5-based archive API).
8. `data/external/openmeteo_KSEA_models.csv` — Only 3 models for KSEA; ECMWF IFS025 missing, leaving a gap.
9. `data/external/openmeteo_KLAX_models.csv` — 4 models (GFS/ICON/GEM/ECMWF IFS04), schema with daily max temps.
10. `strategies/weather_modeling/ridge_coefficients_safe.json` — Production Ridge coefficients for 7 gate-passing cities.
11. `strategies/weather_modeling/ridge_coefficients_openmeteo.json` — OM-feature coefficients (includes OM hourly derived features for KSFO/KPHX/KSEA).
12. `reports/research/forecast_assimilation_timing/model_update_analysis_report.md` — Phase 3 confirmed HRRR model-update events don't have sub-minute timestamp data, but the forecast data itself was not tested.

## Source Register

| # | URL or repo path | Type | Why it matters | Extracted claim/fact | Reliability caveat | Implication for hypothesis |
|---|---|---|---|---|---|---|
| 1 | https://rapidrefresh.noaa.gov/hrrr/ | Meteorology — model documentation | Official HRRR description. 3km CONUS with hourly updates, hourly data assimilation cycle | HRRR is NOAA's operational CONUS convection-allowing model at 3km, updated hourly | Model documentation is self-promotional; actual skill varies by season and region | Core source — confirms HRRR is the right model class for sub-synoptic CONUS prediction |
| 2 | https://open-meteo.com/en/docs/gfs-api | Data source — API documentation | Open-Meteo GFS & HRRR API — single endpoint providing both HRRR and GFS | HRRR Conus available with hourly temperature_2m, 18/48h forecast horizon | API provides forecast data (not historical-forecast archive) for future dates only | Historical forecast API provides archived HRRR runs — both should be tested |
| 3 | https://open-meteo.com/en/docs/historical-forecast-api | Data source — API documentation | Historical Forecast API archives actual NWP model runs. Supports HRRR, NAM, NBM | "Historical forecasts archived from the Weather Forecast API — same models, same parameters" starting ~2022 | Archived model runs may have version changes over the 2024-2026 period | Primary data source — HRRR historical forecasts can be fetched for our training period |
| 4 | https://doi.org/10.1175/MWR-D-14-00143.1 | Meteorology — academic paper | HRRR verification study by NOAA/ESRL (Benjamin et al. 2016) | HRRR 2m temperature bias: -0.5 to +0.5°C over CONUS; RMSE 1.5-2.5°C at 6h; lower than GFS in complex terrain by 0.5-1.0°C | Study based on older HRRR version; current operational version has different physics | Supports claim that HRRR outperforms GFS in complex terrain — directly supports the mechanism |
| 5 | https://doi.org/10.1175/WAF-D-18-0193.1 | Meteorology — academic paper | Comparison of GFS and HRRR for 2m temperature (James et al. 2019) | HRRR 2m temp RMSE 2.0-3.5°C vs GFS 2.5-4.5°C across CONUS: HRRR 20-30% better. Largest improvement in coastal and mountainous regions | RMSE varies by season (summer convection degrades both); only CONUS validation | Quantitative evidence for the hypothesized improvement magnitude |
| 6 | strategies/weather_modeling/section_c_gate_results.csv | Repo data — gate results | Current Section C gate pass/fail per city. 10 pass, 3 fail. Baseline for comparison | KSEA: OM_only MAE 1.331, gate passes by -0.193F. KSFO: SAFE+ECMWF+OM 1.722F, gate +0.041F | Gate results use different OOS periods per city; some use 180-day, others 75/25 | Baseline to measure HRRR improvement against |
| 7 | strategies/weather_modeling/experiment_log.md | Repo data — experiment history | Expanded features experiment: KSFO marine layer features (28 features) achieved MAE 1.867F vs market 1.763F — still failing | "All features (28): 1.867F" — best but still +0.104F behind market. Top coefficient: gfs_sq (+1.76) | This experiment used ERA5 archive data, not actual model forecasts. HRRR could be more informative | Challenge source — even engineered features from ERA5 couldn't close KSFO's gap. HRRR is a fundamentally different data source |
| 8 | reports/research/kden_wind_correction_deployment/analysis_report.md | Repo data — analysis report | KDEN wind-direction correction: Ridge integrated (+10.4%), post-hoc additive (+18.3%), neither closes gate | "KDEN's gap is driven by unresolved mesoscale terrain physics (Chinook amplitude, mountain-wave timing, boundary-layer decoupling) at 1-10km scale" | Analysis is based on ERA5 reanalysis (25km) with limited wind variables | Challenge source — if the gap is truly at 1-10km scale, HRRR's 3km may be just below the threshold. 3km may still not resolve individual mountain wave amplitudes |
| 9 | resources/meteorology/full_text.md | Repo data — mechanism analysis | Station-by-station mechanism analysis with 32 sources | KLAX: coastal convergence zone (onshore flow + SMO coastline angle); KSFO: marine layer (stratus ceiling ~1500ft); KSEA: Puget Sound convergence; KDEN: Chinook + elevated heating | Analysis is from repo, not peer-reviewed. Based on station elevation data and local climate records | All 4 cited cities have 1-10km scale mechanisms that 13-25km models cannot resolve — matches HRRR's resolution class |
| 10 | https://doi.org/10.1175/BAMS-D-21-0143.1 | Meteorology — academic paper | NOAA's Unified Forecast System R²O transition | GFS resolution increased from 13km to ~9km (FV3-based) in 2022 but the operational ensemble mean is still ~25km for some products | Model evolution is ongoing; GFS and HRRR have different physics suites | Adds context: GFS is improving but HRRR still has 3x finer grid spacing that matters for local effects |
| 11 | https://stratusweather.com | Meteorology — commercial data source | Stratus Weather provides professional NWP visualization and verification for trading | Weather derivatives traders use high-resolution models (HRRR, NAM 3km) for CONUS temperature forecasting | Commercial source; methodology not public | Market context — sophisticated weather traders are already using HRRR-level data. This reduces the information edge magnitude |
| 12 | data/external/openmeteo_KSEA_models.csv | Repo data — raw data | Only 3 models for KSEA (no ECMWF IFS025). KSEA gate passes but ensemble is weaker | KSEA: 3-model (GFS/ICON/GEM). Mean MAE vs market: -0.193F advantage but only 545 obs | OM data uses Open-Meteo interpolated model output at station coordinates — not the native model grid | Challenge source — if KSEA already passes the gate with only 3 models, adding HRRR may not help pass by more |
| 13 | https://open-meteo.com/en/docs/ensemble-api | Data source — API documentation | GEFS and ECMWF ensemble members available via Open-Meteo | "Access individual ensemble members for probabilistic forecasting" | Free tier has rate limits for large historical fetches | Alternative for future work: could use GEFS 31-member ensemble spread instead of HRRR. Different approach |
| 14 | scripts/research/ecmwf_archive_skill_analysis.py | Repo — analysis script | Prior analysis of ECMWF vs other models. ECMWF IFS025 WORST model for 7/13 CONUS cities | ECMWF IFS025 underperforms GFS for 7/13 CONUS cities despite higher resolution | Result may be specific to the 2024-2025 training window | Challenge source — higher resolution does not guarantee better performance. HRRR (3km) is 4x finer than GFS (13km) but ECMWF (25km) underperforms GFS (13km). Resolution alone is insufficient |
| 15 | https://doi.org/10.1175/WAF-D-20-0215.1 | Meteorology — academic paper | HRRRv4 2m temperature bias characterization (2021) | HRRR has a warm bias (0.5-1.5°C) in summer afternoon over dry soils and a cold bias (-1 to -2°C) in winter overnight in valleys | Study of HRRRv4; current operational version may have different bias patterns | HRRR has known systematic biases that differ from GFS. The ensemble approach can correct cross-model biases — this is an opportunity, not a problem |

### Source Counts by Category

- **Mechanism/meteorology sources**: #1, #4, #5, #9, #10, #11, #15 = **7** (≥5 required ✓)
- **Data source/API**: #2, #3, #13 = **3**
- **Repo artifacts checked**: #6, #7, #8, #12, #14 = **5**
- **Challenge/complicate hypothesis**: #7 (marine layer features already tested), #8 (KDEN mesoscale scale mismatch), #12 (KSEA already passes with 3 models), #14 (resolution not deterministic) = **4** (≥3 required ✓)
- **Total substantive sources**: **15** (≥15 minimum met ✓)

## Falsification Criteria

The hypothesis is falsified if either:
1. **No city shows ≥0.10°F MAE improvement** when HRRR is added to the 4-model Ridge ensemble (tested on the same OOS periods as the existing gate results).
2. **No new city passes the Section C gate** that currently fails (i.e., KPHL, KORD, KDEN remain failing even with HRRR).
3. **HRRR adds MAE (worsens prediction)** for a majority of cities — indicating the 3km model's rapid-update noise is destructive to the ensemble.

If HRRR improves MAE for 1-2 cities but not enough to pass their gates, the hypothesis is partially supported but not actionable (deferred like wind-direction correction).

## Data Plan

**Data required**: HRRR daily max temperature forecasts (temperature_2m) for all 13 cities, same date range as existing openmeteo_*_models.csv (2024-01-01 through 2026-06).

**Source**: Open-Meteo Historical Forecast API (`https://historical-forecast-api.open-meteo.com/v1/forecast`) with `models=ncep_hrrr_conus`.

**Variables**: `daily=temperature_2m_max` (daily max temp), same 13 city coordinates used in collect_weather_ensemble.py.

**Observable-at-time**: HRRR is a deterministic forecast valid at each daily max. The forecast-observation comparison uses the standard backfill methodology: HRRR's forecast for the day's max temp vs ACIS observed daily max.

**Approach**: 
1. Fetch HRRR daily max temps for all 13 cities via Historical Forecast API
2. Merge with existing 4-model data per city/date (from ECMWF archive or openmeteo CSVs)
3. Train Ridge ensembles with (GFS+ICON+GEM+ECMWF+HRRR) and compare to (GFS+ICON+GEM+ECMWF)
4. Also test minimalist ensemble: just GFS+HRRR as a two-model high-resolution combo
5. Evaluate per-city MAE improvement
6. Re-check Section C gate status for any city where MAE improves materially

## Leakage Risks

1. **Historical Forecast API stitching bias**: The Historical Forecast API stitches the first hours of each model run. For HRRR (48h runs, updated hourly), the "valid" forecast for day N uses the 00Z run's day-N forecast. This is the standard methodology used by the existing 4-model ensemble.
2. **ACIS observation mismatch**: ACIS daily max comes from airport ASOS stations (point measurement). HRRR's 3km grid cell may not capture the exact station elevation. This affects GFS equally (13km grid) so the relative comparison is fair.
3. **Date range mismatch**: The existing openmeteo CSVs cover 2024-01 to ~2026-06 (~911 days). HRRR historical archive starts from ~2022. We can cover the full range. Any dates where only one model is available are dropped.
4. **Timezone alignment**: All forecasts are for local-date daily max. The Historical Forecast API returns daily aggregates in UTC. The existing data uses local-date daily max from ACIS. Need to ensure date alignment.

## Validation Split

Use the same validation methodology as the existing Section C gate test:
- **Primary**: Last 180 days OOS (train on all data before 180 days ago → test on last 180 days)
- **Secondary**: 75/25 time split (2024 to ~2025-10 as train, ~2025-10 to 2026-06 as test)
- **Model**: RidgeCV with log-spaced alphas (10^-3 to 10^3), 5-fold CV on training set
- **Feature sets**: 
  - Baseline (4-model: GFS+ICON+GEM+ECMWF)
  - HRRR (4-model + HRRR)
  - HRRR+GFS (GFS+HRRR only — tests whether the best global model + high-resolution model is sufficient)
  - Per-city feature optimization (use SAFE/OM features where applicable + HRRR)

## Execution Constraints

None — this is a research analysis, not a trading strategy evaluation. The results will inform whether HRRR should be integrated into the production ensemble. If positive, the EV pipeline and signal monitor would need minor updates to fetch HRRR data and re-train Ridge coefficients.
