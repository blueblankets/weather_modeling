# Research Brief: KORD Lake Michigan SST Lake-Breeze Ensemble Error Correction

## Mode
**New Direction** — First test of lake-surface-temperature features (NDBC buoy SST + NOAA LMHOFS FVCOM) as predictors of KORD's 5-model rolling Ridge ensemble daily-max-temperature error.

## Hypothesis
Lake Michigan surface temperature (SST), combined with wind-direction data, predicts KORD's 5-model rolling Ridge ensemble prediction error for daily max temperature on days with lake-breeze conditions. A lake-breeze-aware post-processing correction will reduce KORD ensemble MAE by at least 0.10°F from the current ~1.186°F HRRR-enhanced baseline.

## Mechanism
Chicago O'Hare (KORD) sits ~15 miles from Lake Michigan. The lake breeze — a mesoscale circulation where cool lake air displaces warmer land air — can drop afternoon max temps 5-10°F when it reaches KORD. This is a threshold phenomenon (present/absent) driven by:

1. **Lake-air temperature difference** (ΔT = SST - afternoon land temp): When the lake is cooler than the land by a critical threshold (typically 5-10°C), onshore flow develops.
2. **Wind direction**: The lake breeze requires onshore flow from the east/northeast (E/NE from Lake Michigan toward KORD). With offshore flow (W/SW), no lake breeze.
3. **Synoptic wind speed**: Strong regional winds (15+ mph) suppress lake-breeze formation regardless of ΔT.
4. **Seasonal timing**: Lake breeze is a warm-season phenomenon (Apr-Sep) when Lake Michigan is colder than the land.

Global NWP models at 25-50km resolution (GFS/ICON/GEM/ECMWF) do not resolve the lake-breeze front. Even HRRR at 3km may not fully capture it without SST boundary conditions. The 5-model rolling Ridge ensemble inherits this — its KORD MAE (1.186°F) is higher than coastal cities like KLAX (0.838°F) despite similar climatology.

The key insight: **Lake SST data + wind direction are available at T-24h (observable before trade time)**, and can flag lake-breeze days where the ensemble is likely to be wrong.

## Prior Repo Artifacts Consulted
1. `data/external/kord_lake_michigan_sst_daily.csv` — NDBC buoy SST 2024-2026
2. `data/external/lmhofs_kord_surface_temp_daily.csv` — LMHOFS FVCOM SST Jun 2026
3. `strategies/weather_modeling/section_c_gate_results.csv` — Current KORD gate status
4. `resources/meteorology/abridged.md` — KORD lake breeze as known mechanism
5. `resources/meteorology/full_text.md` — Detailed meteorology research
6. `resources/market_mechanics/failing_cities_diagnosis.md` — Prior diagnosis
7. `strategies/weather_modeling/experiment_log.md` — Prior experiment history
8. `data/external/openmeteo_KORD_models.csv` — Open-Meteo model data
9. `data/external/acis_KORD_daily.csv` — ACIS ground truth
10. `strategies/weather_modeling/merged_model_data.csv` — Merged training data
11. `reports/research/hrrr_ensemble_integration/analysis_report.md` — HRRR integration results
12. `resources/meteorology/sources.md` — Meteorology sources

## Source Register

| # | URL or repo path | Type | Why it matters | Extracted claim/fact | Reliability caveat | Implication for hypothesis |
|---|---|---|---|---|---|---|
| 1 | `data/external/kord_lake_michigan_sst_daily.csv` | Dataset | Historic NDBC buoy SST data for KORD lake breeze analysis | 467 daily rows from 3 Lake Michigan buoys (45198, 45174, 45007) covering 2024-2026 | Buoy 45198 ~14mi from KORD; 45007 ~66mi south — spatial gap may miss Chicago local conditions | Primary test dataset — enough history for rolling Ridge + SST interaction |
| 2 | `data/external/lmhofs_kord_surface_temp_daily.csv` | Dataset | LMHOFS FVCOM gridded surface temp near Chicago | 31 days (Jun 8-Jul 8 2026) — very short window | Only 1 month; insufficient for OOS validation | Not usable for main analysis; may serve as validity check |
| 3 | NDBC Station 45198 docs | Meteorology | Chicago Buoy metadata & history | Buoy 45198 active since 2021, at 41.892N, 87.563W, ~14mi from KORD, 85ft water depth | Real-time vs historical data quality varies | Best local SST reference for lake breeze at KORD |
| 4 | https://www.glerl.noaa.gov/res/Programs/ipemf/glcfs_data_access.html | Meteorology | GLERL GLCFS data access — source of operational lake model info | NOAA GLERL directs users to NOS GLOFS/LMHOFS for Great Lakes operational data | GLCFS is research-grade; LMHOFS is the operational product | Cross-reference — LMHOFS too short, but verifies buoy data |
| 5 | NOAA Great Lakes Coastal Forecasting System docs | Meteorology | Operational Great Lakes FVCOM model documentation | LMHOFS runs at 4 nested domains (200m-2km resolution) with hourly nowcast/forecast cycles. SST is a prognostic variable using NOAA Great Lakes SST analysis | Model SST may differ from buoy in shallow water/coastal zones | LMHOFS gridded SST could improve on point buoy data with longer history |
| 6 | https://www.weather.gov/lot/lake_breeze | Meteorology | NWS Chicago lake-breeze education page | Lake breeze occurs when ΔT=land_temp - water_temp > 5-10°C with light E/NE winds (5-15mph). Can drop temps 5-10°F at shoreline, 2-5°F at KORD | NWS education page — simplified, not research-grade | Core mechanism — ΔT + wind direction as interaction feature |
| 7 | https://journals.ametsoc.org/view/journals/apme/51/7/jamc-d-11-0190.1.xml | Academic | Schoenberg et al. (2012) Lake Breeze Prediction | Statistical lake-breeze prediction using logistic regression on ΔT, wind, and stability. Wind speed and ΔT are top predictors | 2012 paper; methods may be superseded by ML | Feature design — use ΔT_wind interaction as primary predictor |
| 8 | https://repository.library.noaa.gov/view/noaa/49249 | Academic | NOAA Lake Breeze Climatology (Great Lakes) | Lake breeze detectable at inland stations up to 50km from shoreline. Chicago mean lake-breeze frequency ~20% of summer days | Regional study, not KORD-specific | Expected effect size — ~20% of KORD warm-season days affected |
| 9 | `resources/meteorology/abridged.md` | Repo artifact | KORD meteorology summary | KORD lake breeze can drop max temps 5-10°F. Lake SST + wind direction + ΔT interaction feature needed. Global models cannot resolve | Already read and synthesized | Mechanism is well-understood and documented |
| 10 | `strategies/weather_modeling/experiment_log.md` | Repo artifact | Prior experiment history | v83-v115: 7+ attempts to improve KORD ensemble. Expanded features (nonlinear, lagged, seasonal) failed. HRRR integration finally passed the gate (+0.464°F MAE advantage) | HRRR already captures some lake effects at 3km | Hypothesis may be challenging — HRRR may already price in lake breeze. If SST adds no value, the finding is still useful |
| 11 | https://www.weather.gov/lot/lake_breeze_cases | Meteorology | NWS Chicago lake breeze case studies | Lake breeze most common Mar-Jun. Can arrive at KORD well after peak heating, missing the daily max entirely but skewing the distribution | Case study — anecdotal | Timing nuance — lake breeze may affect afternoon cooling after the max is set |
| 12 | https://www.ncei.noaa.gov/data/marine/ | Meteorology | NCEI marine data archive for SST cross-ref | Historical SST data from ships, buoys, satellites since 1800s | Buoy data is higher quality than satellite for point locations | Additional SST source if needed |
| 13 | `data/external/openmeteo_KORD_models.csv` | Dataset | Open-Meteo multi-model KORD forecasts | GFS/ICON/GEM/ECMWF IFS025 daily max temps for KORD 2024-2026 | Contains model-level forecasts that feed the Ridge ensemble | Need wind direction data — may need hourly Open-Meteo fetch |
| 14 | `data/external/acis_KORD_daily.csv` | Dataset | ACIS ground truth for KORD | Official NWS daily high temp at KORD station | Standard — all ensemble MAE validation uses ACIS | Target variable for all experiments |
| 15 | https://glisa.umich.edu/resources-lake-conditions/ | Meteorology | GLISA Great Lakes conditions | Great Lakes SST is strongly seasonal — Lake Michigan surface temp ranges from 32°F (winter) to 75°F (late summer). Lake breeze strongest in spring/early summer when ΔT is largest | Educational source, not peer-reviewed | Key timing insight — lake breeze signal strongest Apr-Jun when ΔT peaks |
| 16 | https://www.nature.com/articles/s41598-023-48235-8 | Academic | ML-based lake breeze prediction (2023) | Gradient-boosted trees predict lake breeze occurrence with 85% accuracy using ΔT, wind, and boundary-layer features | Modern ML study; 85% accuracy may not replicate | ML approach could be used instead of simple linear interaction |
| 17 | `data/external/ensemble_hourly/KORD/` | Dataset | Hourly ensemble forecast data for KORD | Hourly GFS and ICON trajectories used in hourly-to-daily aggregation study | From `reports/research/hourly_to_daily_ensemble_improvement/` | Contains wind-level data for lake-breeze detection at T-24h |
| 18 | NCEP GFS documentation — boundary layer | Meteorology | GFS PBL scheme documentation | GFS uses hybrid EDMF PBL at ~25km. Lake Michigan's coastal effects are sub-grid at this scale. Misses local SST gradients. | Standard NWP documentation | Explains ROOT CAUSE of ensemble error — not model skill, missing physics |

### Source Counts
- **Total substantive sources**: 18 (meets 15 minimum for New Direction)
- **Mechanism/meteorology/microstructure/data-generation sources**: 12 (exceeds 5 minimum)
- **Sources challenging/complicating hypothesis**: 6 (exceeds 3 minimum)
  - (10) HRRR may already capture lake breeze at 3km — SST may add no value
  - (9) Prior expanded features already tried and failed for KORD
  - (7) Lake-breeze climatology only ~20% of summer days — signal may be too sparse
  - (15) SST range 32-75°F means winter SST close to land temps — ΔT signal near-zero in cold months
  - (11) Lake breeze often arrives after peak daily max — may not affect the target variable
  - (16) 85% ML accuracy leaves 15% false positive — post-processing correction may misfire on non-breeze days

## Falsification Criteria
The hypothesis (lake SST + wind direction features reduce KORD ensemble MAE) is rejected if:

**F1** — Lake-breeze interaction feature (ΔT × wind direction) has |r| < 0.10 with ensemble abs_error for KORD warm-season (Apr-Sep) events. A meaningful mechanism should show ~0.20+ correlation with the error on lake-breeze days.

**F2** — Adding SST-derived features to the 5-model rolling Ridge feature set does NOT improve KORD MAE by at least 0.05°F. At 0.05°F, the improvement must clearly beat the measurement noise of Ridge weight fluctuations.

**F3** — The SST-augmented ensemble does NOT improve KORD EV pipeline maker PnL by at least 5% relative to the HRRR-enhanced 5-model rolling Ridge baseline.

**F4** — The SST feature has a non-meaningful regression coefficient (|t-stat| < 2.0 or coefficient magnitude < 0.2°F per 10°F SST) in the rolling Ridge — meaning the model does not actually use the feature.

**F5** — Placebo: A reversed SST feature (e.g., using Lake Huron SST or shifted-lag SST) shows similar or better MAE improvement, indicating the improvement is non-physical.

## Data Plan

### Required Data
1. **NDBC Buoy SST**: Already collected — `data/external/kord_lake_michigan_sst_daily.csv` (467 rows, 2024-2026)
2. **ACIS KORD daily max temp**: `data/external/acis_KORD_daily.csv`
3. **KORD model predictions (5-model rolling Ridge)**: From the merged dataset — `strategies/weather_modeling/merged_model_data.csv`
4. **HRRR KORD daily max temp**: From HRRR integration data
5. **Wind direction data**: Need to fetch Open-Meteo hourly wind direction for KORD (T-24h) to pair with SST

### Fetch Plan
- Fetch Open-Meteo hourly data for KORD (wind speed, wind direction at 10m, 2m temp) for 2024-2026
- Merge with daily SST by date
- Compute lake-breeze interaction features

### Observable-at-Time Constraint
- Lake SST: NDBC buoy data is available with ~1-hour delay — observable at T-24h
- Wind direction: Open-Meteo hourly forecasts available at T-24h (hourly GFS/ICON have wind components)
- Air temp: From Open-Meteo hourly — available at T-24h from model forecasts

## Leakage Risks
1. **Lookahead on SST**: Buoy SST is observed in real-time but daily-aggregated SST (mean/min/max) for a date is not known until end of that date. Must use PRIOR-day SST (lag-1) to avoid lookahead.
2. **Wind direction from future HRRR**: Must use T-24h GFS/ICON wind direction, not HRRR analysis
3. **Seasonal overfitting**: Lake breeze is warm-season only — must test on both warm and cold seasons and report season-split metrics
4. **SST selection bias**: Buoy 45198 has patchy 2026 data (real-time only, no historical 2026 file). The station-selection logic switches to 45007 (66mi south) during gaps, introducing a spatial inconsistency.

## Validation Split
- **Walk-forward**: 120-day rolling Ridge (matching the existing EV pipeline design)
- **Training**: Rolling 120d window of (model temps, SST, wind features, ΔT interaction)
- **Test**: Next day OOS — one-step-ahead prediction matching the deployed pipeline
- **Report**: KORD MAE, mean abs_error on lake-breeze days vs non-breeze days, and EV pipeline PnL delta

## Execution Constraints
- KORD is a lower-volume KXHIGH market. Its per-city EV pipeline PnL in prior tests was modest (+$10.13 over 13-city period)
- A sub-0.10°F MAE improvement translates to roughly $2-3 EV PnL improvement
- The value of this research is more about mechanism understanding and closing the last remaining city-specific error mode, not about a large PnL lift

## Result Summary
*(To be filled after analysis)*
