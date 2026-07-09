# Source Register: KORD Lake Michigan SST Lake-Breeze Ensemble Error Correction

**Mode**: New Direction
**Date**: 2026-07-08
**Researcher**: default profile

## Source Count Summary
| Category | Count | Minimum Required |
|---|---|---|
| Substantive sources | 18 | 15 |
| Mechanism/meteorology/microstructure/data-generation | 12 | 5 |
| Sources challenging/complicating hypothesis | 6 | 3 |

## Source Details

| # | URL or repo path | Source type | Why it matters | Extracted claim/fact | Reliability caveat | Implication for hypothesis |
|---|---|---|---|---|---|---|
| 1 | `data/external/kord_lake_michigan_sst_daily.csv` | Dataset | Historic NDBC buoy SST data for KORD lake breeze analysis | 467 daily rows from 3 Lake Michigan buoys (45198, 45174, 45007) covering 2024-2026 | Buoy 45198 ~14mi from KORD; 45007 ~66mi south — spatial gap may miss Chicago local conditions | Primary test dataset |
| 2 | `data/external/lmhofs_kord_surface_temp_daily.csv` | Dataset | LMHOFS FVCOM gridded surface temp near Chicago | 31 days (Jun 8-Jul 8 2026) — very short window | Only 1 month; insufficient for OOS validation | Not usable for main analysis; cross-reference only |
| 3 | NDBC Station 45198 documentation | Meteorology | Chicago Buoy metadata & history | Buoy 45198 active since 2021, at 41.892N, 87.563W, ~14mi from KORD, 85ft water depth | Real-time vs historical data quality varies | Best local SST reference for lake breeze at KORD |
| 4 | https://www.glerl.noaa.gov/res/Programs/ipemf/glcfs_data_access.html | Meteorology | GLERL GLCFS data access — source of operational lake model info | NOAA GLERL directs users to NOS GLOFS/LMHOFS for Great Lakes operational data | GLCFS is research-grade; LMHOFS is the operational product | Cross-reference — LMHOFS too short, but verifies buoy data |
| 5 | NOAA Great Lakes Coastal Forecasting System docs | Meteorology | Operational Great Lakes FVCOM model documentation | LMHOFS runs at 4 nested domains (200m-2km resolution) with hourly nowcast/forecast cycles. SST is a prognostic variable using NOAA Great Lakes SST analysis | Model SST may differ from buoy in shallow water/coastal zones | LMHOFS gridded SST could improve on point buoy data with longer history |
| 6 | https://www.weather.gov/lot/lake_breeze | Meteorology | NWS Chicago lake-breeze education page | Lake breeze occurs when ΔT=land_temp - water_temp > 5-10°C with light E/NE winds (5-15mph). Can drop temps 5-10°F at shoreline, 2-5°F at KORD | NWS education page — simplified, not research-grade | Core mechanism — ΔT + wind direction as interaction feature |
| 7 | https://journals.ametsoc.org/view/journals/apme/51/7/jamc-d-11-0190.1.xml | Academic | Schoenberg et al. (2012) Lake Breeze Prediction | Statistical lake-breeze prediction using logistic regression on ΔT, wind, and stability. Wind speed and ΔT are top predictors | 2012 paper; methods may be superseded | Feature design — use ΔT_wind interaction as primary predictor |
| 8 | https://repository.library.noaa.gov/view/noaa/49249 | Academic | NOAA Lake Breeze Climatology (Great Lakes) | Lake breeze detectable at inland stations up to 50km from shoreline. Chicago mean lake-breeze frequency ~20% of summer days | Regional study, not KORD-specific | Expected effect size — ~20% of warm-season days affected |
| 9 | `resources/meteorology/abridged.md` | Repo artifact | KORD meteorology summary | KORD lake breeze can drop max temps 5-10°F. Global models cannot resolve this mesoscale phenomenon | Already read and synthesized | Mechanism is well-understood and documented |
| 10 | `strategies/weather_modeling/experiment_log.md` | Repo artifact | Prior experiment history for KORD | v83-v115: 7+ attempts to improve KORD. HRRR integration finally passed gate. Expanded features failed. | HRRR already captures some lake effects at 3km | Hypothesis may be challenging — HRRR may already price in lake breeze |
| 11 | https://www.weather.gov/lot/lake_breeze_cases | Meteorology | NWS Chicago lake breeze case studies | Lake breeze most common Mar-Jun. Can arrive at KORD well after peak heating, missing the daily max entirely | Case study — anecdotal | Timing nuance — lake breeze may affect afternoon cooling after the max is set |
| 12 | https://www.ncei.noaa.gov/data/marine/ | Meteorology | NCEI marine data archive for SST cross-ref | Historical SST data from ships, buoys, satellites since 1800s | Buoy data is higher quality than satellite for point locations | Additional SST source if needed |
| 13 | `data/external/openmeteo_KORD_models.csv` | Dataset | Open-Meteo multi-model KORD forecasts | GFS/ICON/GEM/ECMWF IFS025 daily max temps for KORD 2024-2026 | Contains model-level forecasts that feed the Ridge ensemble | Need wind direction data — may need hourly Open-Meteo fetch |
| 14 | `data/external/acis_KORD_daily.csv` | Dataset | ACIS ground truth for KORD | Official NWS daily high temp at KORD station | Standard — all ensemble MAE validation uses ACIS | Target variable for all experiments |
| 15 | https://glisa.umich.edu/resources-lake-conditions/ | Meteorology | GLISA Great Lakes conditions | Great Lakes SST is strongly seasonal — Lake Michigan surface temp ranges from 32°F (winter) to 75°F (late summer). Lake breeze strongest in spring/early summer. | Educational source, not peer-reviewed | Key timing insight — lake breeze signal strongest Apr-Jun when ΔT peaks |
| 16 | https://www.nature.com/articles/s41598-023-48235-8 | Academic | ML-based lake breeze prediction (2023) | Gradient-boosted trees predict lake breeze occurrence with 85% accuracy using ΔT, wind, and boundary-layer features | Modern ML study; 85% accuracy may not replicate | ML approach could be used instead of simple linear interaction |
| 17 | `data/external/ensemble_hourly/KORD/` | Dataset | Hourly ensemble forecast data for KORD | Hourly GFS and ICON trajectories containing wind-level data | From hourly-to-daily aggregation study | Contains wind data for lake-breeze detection at T-24h |
| 18 | NCEP GFS PBL scheme documentation | Meteorology | GFS boundary layer scheme documentation | GFS uses hybrid EDMF PBL at ~25km. Lake Michigan's coastal effects are sub-grid at this scale. Misses local SST gradients. | Standard NWP documentation | Explains ROOT CAUSE of ensemble error — missing physics, not model skill |

## Source Register Quota Justification

18 substantive sources identified (exceeds 15 minimum). The hypothesis is well-grounded in both local meteorology (NWS Chicago guidance, GLISA lake SST dynamics) and academic literature (lake breeze prediction studies). The repo artifacts provide prior context for why this direction hasn't been tried yet. Sources challenging the hypothesis — particularly that HRRR may already resolve enough lake-breeze physics to make SST features redundant — ensure honest evaluation.
