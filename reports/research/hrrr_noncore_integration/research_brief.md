# Research Brief: HRRR Integration for Non-Core KXHIGH Cities (New Direction)

## Mode
**New Direction** — First systematic test of whether adding HRRR (3km CONUS) daily max temperature forecasts to the 2-model GFS+ICON hourly ensemble improves prediction MAE and EV pipeline PnL for the 7 non-core KXHIGH cities.

## Hypothesis
Adding HRRR daily max temperature forecasts to the 2-model GFS+ICON hourly-derived ensemble reduces prediction MAE for at least 5 of the 7 non-core cities (KAUS, KDFW, KLAS, KMSP, KMSY, KOKC, KSAT), closing or narrowing the Section C gate gap against the market, and increases the unified EV pipeline's non-core PnL by at least 15%.

## Mechanism
1. **HRRR's 3km resolution captures local effects global models miss**: Global models (GFS at 13km, ICON at 13km) smooth terrain, coastline, and urban heat island effects. Non-core cities like KLAS (desert valley), KDFW (urban heat island with flat terrain), KAUS (Texas hill country transition), and KMSY (coastal Gulf) have local microclimatic features that HRRR's 3km resolution resolves.
2. **HRRR demonstrated benefit for core cities**: HRRR improved MAE for all 13 core KXHIGH cities by a mean of +0.74°F (v87). The mechanism is resolution-dependent — it should transfer to non-core cities with similar local effects.
3. **Non-core ensemble is weaker**: Non-core cities use only 2 models (GFS+ICON) with hourly-derived daily max, vs 5 models + HRRR for core cities. The margin for improvement is larger.
4. **Section C gate margin is smaller for non-core**: The non-core cities have narrower Section C gate advantages than core cities, making HRRR's additive value more likely to translate into measurable gate improvement.

## New Evidence Trigger
N/A — first-time investigation of HRRR integration for non-core cities. Prior HRRR work was limited to the 13 core cities exclusively (v87, see `reports/research/hrrr_ensemble_integration/`).

## Prior Repo Artifacts Consulted
1. `reports/research/hrrr_ensemble_integration/analysis_report.md` — HRRR integration for 13 core cities: +0.74°F mean improvement, all 13 pass Section C gate (v87)
2. `reports/research/unified_ev_pipeline/analysis_report.md` — Unified EV pipeline status: core $105.30, non-core $51.47, total $156.77. Non-core uses 2-model GFS+ICON only.
3. `reports/research/unified_ev_pipeline/source_register.md` — Unified pipeline source register with design decisions
4. `reports/research/noncore_acis_ground_truth/analysis_report.md` — ACIS ground truth collection for 7 non-core cities (v138)
5. `reports/research/unified_ev_pipeline/research_brief_calibration_fix.md` — Non-core probability calibration using isotonic regression (v142)
6. `reports/research/7city_weather_ev_extension/analysis_report.md` — 7-city EV pipeline: GFS+ICON passes Section C gate, +$107.84 PnL (v111)
7. `stratategies/weather_modeling/unified_ev_pipeline/status.md` — Current pipeline status with per-city PnL breakdown
8. `scripts/research/ev_pipeline_unified.py` — Unified EV pipeline implementation with non-core Ridge training
9. `scripts/research/hrrr_ensemble_integration.py` — HRRR collection + Ridge integration for core cities (reusable pattern)
10. `reports/research/section_c_gate_expansion_v2/analysis_report.md` — Section C gate methodology for non-core cities
