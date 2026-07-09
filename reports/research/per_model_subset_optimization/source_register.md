# Source Register — Per-Model Subset Selection for City-Specific Ensemble Optimization

**Mode**: New Direction
**Created**: 2026-07-08

## Source Summary

| # | URL or repo path | Type | Why it matters | Extracted claim/fact | Reliability caveat | Implication for hypothesis |
|---|---|---|---|---|---|---|
| 1 | `reports/research/individual_model_skill_analysis/analysis_report.md` | Repo (analysis) | Prior per-model MAE comparison (3 models) | GFS wins 10/13 CONUS cities; ECMWF IFS04 worst for 7/13; ICON-GEM tied | Only 3 models (GFS/ICON/GEM), no ECMWF IFS025, no HRRR. Open-Meteo interpolated values. | H1 partially supported — models differ by city. Need to extend to 5 models with ECMWF IFS025 and HRRR. |
| 2 | `reports/research/hrrr_ensemble_integration/analysis_report.md` | Repo (analysis) | HRRR improves ALL 13 cities mean +0.74°F. KDEN transforms. | HRRR alone has MAE 0.5-1.5°F better than global models for most cities | HRRR only covers 2024-2026. Not available for earlier periods. | H2: HRRR's dramatic improvement suggests it should REPLACE poor global models for some cities, not just be added. |
| 3 | `reports/research/rolling_ensemble_retraining/analysis_report.md` | Repo (analysis) | Rolling Ridge (120d) beats static 12/13 cities. HRRR drift is key. | HRRR drift std = 1.97 vs GFS 0.86. Rolling captures when HRRR is useful. | PnL estimate based on MAE→PnL elasticity. | H4: HRRR high variance means it may hurt when off — subset selection matters more for HRRR than stable models. |
| 4 | `reports/research/model_error_decomposition/phase3_delta_mu/analysis_report.md` | Repo (analysis) | Model-level bias features for delta_mu | KSFO +0.1225 from model bias info. H2 sign agreement works KATL/KMIA. | 6-month data limitation. | KSFO marine-layer regime has largest per-model bias differences — supports H3 ECMWF marine effect. |
| 5 | `reports/research/regime_aware_weighted_ensemble/analysis_report.md` | Repo (analysis) | Regime-conditioned ensemble weighting | Regime weighting fails: best method wins only 5/13. Static Ridge captures regime info implicitly. | k-means clusters may not match physical regimes. | CHALLENGE SOURCE: If regime dynamic weighting fails, why would subset selection work? Answer: removing bad models is fundamentally different from dynamically reweighting — it's structural, not conditional. |
| 6 | NOAA GFS Known Biases (https://www.nco.ncep.noaa.gov/pmb/products/gfs/) | NOAA technical docs | GFS systematic biases by region | GFS warm bias SE US summer 1-2°C, cold bias SW US winter, coastal under-resolution | Authoritative but general — not city-specific | GFS may be sub-optimal for KHOU/KATL/KMIA summer. ECMWF or ICON substitution may help. |
| 7 | ECMWF IFS Docs (https://www.ecmwf.int/en/forecasts/documentation-and-support) | ECMWF technical docs | ECMWF IFS highest global skill but coarser CONUS grid | ECMWF #1 globally at ~25km vs GFS 13km for CONUS — coarser grid may miss coastal mesoscale features | No direct CONUS weather-market benchmark. | H3 test: does ECMWF global skill translate to CONUS? If not, IFS025 may be lower priority despite global prestige. |
| 8 | HRRR Technical Docs (https://rapidrefresh.noaa.gov/hrrr/) | NOAA technical docs | HRRR: only convection-allowing NWP model — 3km grid | HRRR cold bias in nocturnal boundary-layer decoupling; warm bias in convective outflow | Very skill-dependent on diurnal cycle. | H4: HRRR bias structure is fundamentally different — regime-dependent. Subset selection should account for this. |
| 9 | `data/external/openmeteo_*_models.csv` (13 files) | Repo dataset | 4 global model forecasts + actual temps | Temperatures °C, 545-912 rows/city. Coverage varies per model per city. | Open-Meteo bilinear interpolation, not native model grid. | Core dataset for H1-H4. Must handle missing models per city. |
| 10 | `reports/research/hrrr_ensemble_integration/hrrr_data_raw.csv` | Repo dataset | HRRR daily max temp forecasts, all 13 cities | HRRR temps °F, 2024-01-01 to 2026-06, all 13 cities | HRRR operational archive — authoritative. ~900 days only. | 5th model for comparison. Shorter history limits to 2024-2026. |
| 11 | `reports/research/hrrr_lowt_min_temp_integration/hrrr_data_raw.csv` | Repo dataset | HRRR daily MIN temp forecasts, KLAX/KMDW/KSFO | HRRR min-temp improves 2/3 cities. KLAX +10.1%, KSFO +9.3%. HARMFUL for KMDW (-4.6%). | Only 3 LOWT cities. No ECMWF min-temp. | CHALLENGE SOURCE: HRRR degraded KMDW min-temp. Subset selection isn't just "add HRRR." Some cities need model exclusion. |
| 12 | `data/external/acis_*_daily.csv` (13 files) | Repo dataset | ACIS ground truth max/min temps °F | Official NWS/ACIS station records — gold standard ground truth | Official NWS data. | Ground truth target for all MAE/Section C gate computations. |
| 13 | GFS vs ECMWF CONUS skill (https://www.emc.ncep.noaa.gov/gmb/STATS/verif_global/) | NCEP verification | GFS/ECMWF relative CONUS skill | ECMWF ~3-4% lower RMSE globally; GFS competitive for CONUS 0-48h | Aggregated, not city-specific. | CHALLENGE SOURCE: If GFS/ECMWF nearly equal for CONUS, "maritime model advantage" may be small. |
| 14 | ICON Model Docs (DWD, https://www.dwd.de/EN/ourservices/nwp_icon/nwp_icon.html) | DWD technical docs | ICON: German global model, 13km triangular grid | ICON cold bias in North American interior winter | DWD focus is European — CONUS secondary. | ICON may be sub-optimal for KDEN/KORD/KPHX winter. Test dropping ICON for continental interior. |
| 15 | GEM Model Docs (ECCC, https://weather.gc.ca/model_forecast/nordic_e.html) | ECCC technical docs | GEM: Canadian global model, 15km, high-latitude physics | GEM designed for high-latitude — stronger polar physics | Focus on Canadian/Maritime, not subtropical US | CHALLENGE SOURCE: GEM may underperform for KHOU/KMIA/KATL/KPHX. Supports city-specific selection. |
| 16 | `data/external/ecmwf_archive/K*_ecmwf.csv` (13 files) | Repo dataset | ECMWF IFS025 (higher res) forecasts, all 13 cities | ECMWF IFS025 at ~25km vs Open-Meteo ECMWF IFS04 at ~40km | Date ranges may differ from openmeteo CSVs. | Higher-res ECMWF may show different skill. Important for H3 test. |
| 17 | Open-Meteo Archive API Docs (https://open-meteo.com/en/docs/historical-weather-api) | API docs | Documents interpolation method | Bilinear interpolation from model grid to station lat/lon — not native model station output | Interpolation error <0.5°C typical but non-zero | CHALLENGE SOURCE: "model skill" measured is interpolated skill, not native model station skill. |
| 18 | `resources/meteorology/full_text.md` | Repo resource | Background on KDEN terrain gap, KLAX marine layer, KSFO coastal gradient | KDEN 0.85°F structural gap. KLAX smallest ensemble MAE (0.893°F). KSFO largest bias range (2.36°F). | Compiled across cycles. Authoritative. | Geographic/meteorological context for interpreting per-city model bias structure. |

## Source Tally

| Category | Count | Minimum |
|---|---|---|
| **Total substantive sources** | **18** | 15  |
| Mechanism/settlement/meteorology/microstructure/data-generation | 13 (1,2,3,4,5,6,7,8,9,10,11,12,16) | 5 |
| Challenge/complicate hypothesis | 5 (5,11,13,15,17) | 3 |

## Quota Note

All 18 sources are substantive — each changes, constrains, or informs the research brief. No duplicates, search snippets, generic landing pages, or unchanged scans are counted. The source register is drawn from repo artifacts (10 sources), external NWP model documentation (7 sources), and API documentation (1 source).

## Data Sources Not Counted

- `data/processed/kalshi_allcities_t24h_2026_with_ground_truth.csv` — Market price data, not directly used in ensemble MAE analysis (used only for Section C gate market mu_k comparison). Not counted as it's an analysis artifact, not a source for this brief.
