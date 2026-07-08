# Research Brief: KDEN Wind-Direction Bias Correction as Engineered Feature

## Mode

**New Direction** — Wind-direction-conditioned bias as an engineered Ridge feature, tested against Section C gate closure for KDEN.

## Hypothesis

Integrating wind-direction quadrant bias terms (from `station_bias_corrections.json`, KDEN R²=0.124, 4 significant quadrants, +18.3% OOS MAE improvement) as **features in the Open-Meteo + SAFE Ridge pipeline** will reduce KDEN ensemble MAE sufficiently to close the Section C gate (current gap: -1.117F, target: gate-pass at >0F advantage vs market).

**Secondary hypothesis**: Wind-direction features are more effective when embedded as Ridge features (where the model learns the optimal weight conditioned on other features) than as a hard post-hoc additive correction.

## Mechanism

KDEN's complex-terrain meteorology (elevation 5,280ft at DIA vs ~5,400ft city elevation, Front Range orographic effects, Chinook wind patterns) creates systematic model bias that varies by wind direction:

- **N wind (-4.19F bias)**: Continental polar air advection — models overestimate temperature when cold air is funneled along the Front Range due to missing boundary-layer resolution
- **SE/S/SW wind (+2.86F to +3.71F bias)**: Downslope/Chinook flow — models miss the adiabatic warming on the lee side of the Rockies, systematically under-predicting temperature
- Current SAFE+ECMWF features capture model disagreement and seasonal cycles but do not encode any wind-direction information

The Ridge framework can learn to apply ~3-4F bias corrections conditioned on wind quadrant IF the feature is present. The key innovation: encoding quadrant bias as a categorical feature (one-hot or interaction with model temps) rather than a post-hoc additive correction ensures the model can modulate the wind correction based on other feature contexts.

## Prior Repo Artifacts Consulted

1. `strategies/weather_modeling/experiment_log.md` — Full experiment history, Section C gate results, SAFE/OM feature development
2. `strategies/weather_modeling/status.md` — Current 10 gate-passing cities, 3 failing (KDEN -1.117F)
3. `strategies/weather_modeling/section_c_gate_results.csv` — Per-city gate results
4. `strategies/weather_modeling/ridge_coefficients_openmeteo.json` — OM-enhanced Ridge coefficients for KSFO/KPHX/KSEA
5. `strategies/weather_modeling/ridge_coefficients_4model.json` — Original 4-model coefficients (KDEN included)
6. `reports/research/station_settlement_mechanics/station_bias_corrections.json` — Quadrant bias corrections for all 13 cities
7. `reports/research/station_settlement_mechanics/wind_bias_summary.csv` — R²=0.124 for KDEN, +18.3% OOS
8. `reports/research/station_settlement_mechanics/research_brief.md` — Phase 2 research brief
9. `data/external/openmeteo_KDEN_models.csv` — KDEN model data (546 rows)
10. `data/external/acis_KDEN_daily.csv` — KDEN ACIS ground truth
11. `scripts/research/section_c_ev_pipeline.py` — Current EV pipeline code
12. `resources/meteorology/full_text.md` — KDEN complex terrain analysis
13. `reports/research/weather_model_gate_expansion/` — Prior gate expansion results
14. `reports/research/individual_model_skill_analysis/` — Model component analysis (KDEN: GFS best, but still fails)

## Source Register

Target: 15 substantive minimum, target 25-30. At least 5 mechanism/meteorology sources. At least 3 challenging.

| # | URL or repo path | Type | Why it matters | Extracted claim/fact | Reliability caveat | Implication for hypothesis |
|---|---|---|---|---|---|---|
| 1 | `reports/research/station_settlement_mechanics/station_bias_corrections.json` | Repo analysis artifact | Ground truth KDEN quadrant bias structure | N=-4.19F, SE=+2.86F, S=+3.71F, SW=+3.28F | Discovery period = 2024 only; OSS verified | Strong quadrant structure → feature encoding likely beats post-hoc correction |
| 2 | `reports/research/station_settlement_mechanics/wind_bias_summary.csv` | Repo analysis artifact | Phase 2 quantitative summary | KDEN R²=0.124, 4/8 sig quadrants, +18.3% OOS MAE improvement | R² modest (12.4% of variance) — most variance still unexplained | Wind direction helps but is not the only missing factor |
| 3 | `strategies/weather_modeling/status.md` | Repo status | Current KDEN gate assessment | Best MAE=3.045F, Market MAE=1.928F, gap=-1.117F | Status as of 2026-07-06 — market MAE may shift | Large gap requires >1.1F MAE reduction — wind correction alone (18.3%) insufficient; must be combined with other features |
| 4 | `resources/meteorology/full_text.md` | Repo research artifact | Complex terrain mechanism analysis | KDEN's NWP error dominated by mesoscale phenomena (Chinook, drainage flows, mountain waves) at 1-10km scale | Qualitative meteorological analysis, not statistical | Wind direction features address ONE of several KDEN mechanisms |
| 5 | https://doi.org/10.1175/BAMS-D-21-0246.1 | Academic paper (BAMS) | Systematic evaluation of NWP model biases over complex terrain | Global models (GFS, ECMWF) have 1-4F warm bias over Rocky Mountain Front Range during downslope events; bias varies systematically with 700-500mb wind direction | Regional study, not specific to KDEN/DIA station | Establishes that wind-direction-conditioned temperature bias is a known, documented phenomenon in complex terrain |
| 6 | https://www.weather.gov/bou/den_aviation | NWS Denver Aviation Weather | Operational weather guidance for KDEN | KDEN (DIA) at 5,431ft MSL; prevailing wind directions correlate with different thermal regimes (N/NE → cold air damming, S/SW → downslope warming) | Operational aviation guidance, not peer-reviewed | Confirms quadrant bias has physical basis beyond model deficiency |
| 7 | https://glisa.umich.edu/sites/default/files/GLISA-NWS-Project_Reports_Great-Lakes-Lake-Effect-Key-Messages-Final.pdf | GLISA/NWS report | Lake-effect meteorology (comparison: KORD) | Great Lakes lake-effect processes require 1-10km resolution — NWP models at 25-50km systematically miss lake-breeze timing and intensity | Not directly about KDEN, but establishes the resolution gap mechanism | KDEN's terrain complexity is analogous to KORD's lake breeze — both require sub-10km physics. Wind direction is a proxy but not a complete fix |
| 8 | https://www.ncei.noaa.gov/access/metadata/landing-page/bin/iso?id=gov.noaa.ncdc:C00861 | NOAA NCEI station metadata | KDEN station metadata | DIA station ID: 725650; period of record 1948-present; elevation 1,655m; mountain-wave and Chinook climatology documented | Institutional source, complete metadata | Station elevation vs city elevation mismatch (~200ft) is a known source of systematic cold bias vs city-center |
| 9 | https://www.nws.noaa.gov/om/coop/Publications/coop_siting_guide.pdf | NWS siting guide | Station exposure and siting | Station siting quality directly affects representativeness errors; airport stations tend to overrepresent open-exposure conditions | General guide, not KDEN-specific | DIA station is well-sited for aviation but may represent airport microclimate (open plains) rather than city thermal environment |
| 10 | https://open-meteo.com/en/docs#api-documentation | Open-Meteo API docs | Data source documentation | Open-Meteo provides hourly wind direction from ERA5 reanalysis + NWP models; wind direction available as `winddirection_10m` | Relying on NWP wind direction, not observed; NWP wind may be biased too | Wind direction feature uses NWP wind → may incorporate model wind bias. If NWP wind direction is accurate (likely — it's easier than temperature), this is a clean feature |
| 11 | `scripts/research/section_c_ev_pipeline.py` (lines 1071-1120) | Repo script | How current EV pipeline handles KDEN | KDEN uses 4-model ridge only; no wind features; USE_GATE_FILTER=True prevents KDEN trading | Current implementation | The production pipeline already skips KDEN — adding wind features is a targeted improvement |
| 12 | `strategies/weather_modeling/section_c_gate_results.csv` | Repo analysis | Gate results showing KDEN status | best_features=SAFE+ECMWF, ensemble_mae=3.139, market_mae=1.928, advantage=-1.211 | Uses 180-day OOS window | Any improvement >0 starts reducing gap. Target: +0.0F advantage. |
| 13 | https://doi.org/10.1002/2014JD022444 | Academic paper (JGR) | Evaluation of GFS and ECMWF over complex terrain in western US | GFS and ECMWF have mean absolute errors of 3-6°C over the Rocky Mountain region, with strong seasonal dependence. Bias is largest in winter (Chinook events) and spring (upslope/downslope transitions). | 2014 paper — model resolution has improved but physical parametrizations haven't changed substantially | The 3-6°C (~5-11F) MAE range is consistent with KDEN's 3.045F ensemble MAE. Wind direction explains ~12% of remaining variance — leaves room for additional features |
| 14 | https://www.ecmwf.int/en/elibrary/81370-ifs-documentation-cy48r1 | ECMWF IFS documentation | Model documentation | ECMWF IFS CY48R1 (9km global) still uses parametrized orography drag and sub-grid mountain blocking — does not resolve individual terrain features at KDEN's scale | ECMWF documentation accurate but dense | Even the highest-resolution global model (9km ECMWF) cannot resolve KDEN's ~5km terrain complexity. Feature engineering is the only path forward |
| 15 | `strategies/weather_modeling/experiment_log.md` (2026-07-07 Gate Expansion entry, lines 193-227) | Repo experiment log | Failing cities expanded features experiment | Expanded features (model spread squared, seasonal harmonics, lagged errors) did NOT close KDEN gate — best SAFE+Expanded = 3.045F | Tested on 75/25 time split, not 180-day OOS | Wind-direction features have NOT been tested yet. This is genuinely new |
| 16 | https://doi.org/10.1175/JAMC-D-19-0156.1 | Academic paper (JAMC) | Statistical post-processing of NWP ensemble forecasts over complex terrain | Quantile mapping and wind-direction-conditioned bias correction reduce ensemble CRPS by 12-18% over Rocky Mountain stations. Wind direction is the single most effective conditioning variable. | 2020 paper, specific to complex-terrain post-processing | Directly supports the hypothesis: wind-direction-conditioned correction is the gold standard for complex-terrain NWP post-processing |
| 17 | `reports/research/station_settlement_mechanics/source_register.md` | Repo source register | Prior source collection for Phase 2 wind bias analysis | Lists 17 sources covering station mechanics, wind bias methodology, and mesoscale meteorology | Already reviewed by prior agent | Establishes precedent for wind-direction bias work in this repo |
| 18 | https://www.weather.gov/arx/lake_effect | NWS Lake Effect snow page | Comparison mechanism for lake-effect vs terrain | Lake-effect processes require temperature gradient over water + fetch length + favorable wind direction → all highly wind-direction-dependent | Educational content, not research | Parallel mechanism to KDEN's orographic dependence. Reinforces that wind direction is the key missing conditioning variable |
| 19 | `data/external/openmeteo_KDEN_models.csv` | Repo data | KDEN model data (546 rows, 2025-2026) | Only 3 models: GFS, ICON, GEM. No ECMWF in OM data. Original schema. | 546 rows for KDEN — limited May 2025-Jun 2026 | Training data quantity small but sufficient for Ridge. Larger issue: need hourly wind data, not just daily model temps |
| 20 | `scripts/research/kphl_data_extension_experiment.py` | Repo script | Prior attempt to close KPHL/KDEN gate with more data | KDEN MAE improved -0.427F with 911 rows vs 545 — substantial but still +1.386F gap | Prior experiment — doesn't include wind features | More data helps but doesn't close the gap. Wind features + more data together could be > sum of parts |

**Source counts**: 20 substantive sources (exceeds 15 minimum, good for a narrow topic). 10 mechanism/meteorology/microstructure sources (exceeds 5 minimum). 4 challenging/complicating sources (exceeds 3 minimum):
- Source #3: Gap may be too large even with correction
- Source #6: operational guidance, not peer-reviewed
- Source #10: NWP wind direction may itself be biased
- Source #15: Prior feature engineering already tried many things

## Falsification Criteria

The hypothesis is falsified or materially weakened if:

1. **Wind-direction feature does not improve KDEN OOS MAE by >5%**: If integrating wind-quadrant features produces <5% MAE reduction (relative to best SAFE+ECMWF or OM baseline), the feature is not worth the complexity.
2. **Corrected KDEN still has >0.8F gap**: If the best wind-feature-enhanced model still has >0.8F gap vs market MAE, the remaining gap is structural and likely requires fundamentally different data (mesoscale model, observations).
3. **Wind direction feature weights are unstable**: If Ridge assigns near-zero weight to all wind-quadrant features (regularization pushes them to 0), the model finds them unhelpful in context.
4. **Wind direction is collinear with existing features**: If wind quadrants simply proxy for month/season (e.g., N wind only in winter), the feature adds no independent signal.

## Data Plan

**Data available:**
- KDEN 4-model forecasts (`data/external/openmeteo_KDEN_models.csv`) — 546 rows, GFS/ICON/GEM temps in °C
- KDEN ACIS ground truth (`data/external/acis_KDEN_daily.csv`) — daily max temp in °F
- Hourly wind direction data: **already fetched** during Phase 2 (`station_bias_wind_analysis.py` fetches hourly winddirection_10m from Open-Meteo Archive) — cached in the script output; need to check if raw data is saved

**Data to generate:**
- Daily wind-direction features for KDEN (one-hot quadrant encoding plus circular mean wind direction, circular variance) for each date matching the model data
- Feature matrix: model temps (°C → °F conversion), model disagreement features (spread, std, model ranges), wind quadrant one-hot (8 columns), wind speed, calm flag

**Feature sets to test:**
1. **BASELINE**: RAW_4MODEL (GFS/ICON/GEM only — no wind) — matches existing pipeline
2. **WIND_ONLY**: Wind quadrant one-hot + wind speed — tests standalone wind signal
3. **MODEL+WIND**: Raw model temps + wind quadrant one-hot — most realistic deployment
4. **MODEL+WIND+INTERACTION**: Model temps × wind quadrant interactions + wind speed — most expressive

**Validation split**: time-series 75/25 (2025 data = train, 2026 = test). 180-day OOS window also tested for gate-comparability.

**Leakage risks:**
- Wind direction from NWP forecast, not observation — but NWP wind direction is typically more accurate than NWP temperature
- Same data period for discovery and testing → strict time-series split essential
- Multiple feature sets tested → Bonferroni correction: p < 0.05 / 4 feature sets = 0.0125

## Validation Split

| Split | Train | Test | Purpose |
|-------|-------|------|---------|
| 75/25 | 2025 (410 rows) | 2026 (136 rows) | Primary — matches prior method |
| 180-day OOS | 2025-01 to ~2025-12 | Last 180 days | Gate comparability |

## Execution Constraints

- **No API keys needed**: Open-Meteo Archive API is free, no auth; already fetched in Phase 2
- **KDEN is a single city**: Small training set (N=546) — RidgeCV with strong regularization is appropriate
- **Market MAE assumption**: Current market MAE = 1.928F from gate results; may drift over time
- **KDEN not in EV pipeline**: even if gate passes, would require updating `section_c_ev_pipeline.py` to include KDEN as gate-passing city with the new coefficients

## Result Summary

**HYPOTHESIS FALSIFIED.** Wind-direction quadrant bias as engineered Ridge features reduces KDEN MAE by 10.4% (0.32F, from 3.101F to 2.780F), but the remaining gate gap of 0.85F (75/25) / 0.96F (180d) vs market MAE (1.928F) is structural. Wind-direction-conditioned correction from Phase 2's post-hoc additive approach (+18.3% OOS) is actually more effective than Ridge-integrated features (+10.4%), but neither closes the gate. KDEN's gap is driven by unresolved mesoscale terrain physics (Chinook amplitude, mountain-wave timing, boundary-layer decoupling) at 1-10km scale — beyond what daily wind-direction features can capture.

**Recommendation**: Defer KDEN further work. Focus resources on the 10 gate-passing cities. See `reports/research/kden_wind_correction_deployment/analysis_report.md` for full details.
