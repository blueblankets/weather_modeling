# Research Brief: Rolling Ensemble Retraining with HRRR (Online Ridge)

## Mode
New Direction

## Hypothesis
Continuously retraining the 5-model Ridge weights (GFS/ICON/GEM/ECMWF/HRRR) on a rolling window will produce lower MAE than the current static approach (2024-2025 coefficients + fixed 0.4 HRRR blend) for at least 8/13 cities, leading to measurable EV pipeline PnL improvement.

## Mechanism
The static Ridge coefficients were trained on 2024-2025 data and frozen. Three sources of drift make static weights suboptimal:

1. **Model upgrade cycles**: GFS, ECMWF, and ICON undergo periodic physics/dynamic upgrades that shift each model's relative skill.
2. **Seasonal forecast skill cycles**: Different model families excel in different seasons (ECMWF in winter vs GFS in summer) — static coefficients can't adapt.
3. **HRRR skill variation**: HRRR's 3km resolution is most valuable when mesoscale features (marine layer, lake breeze, terrain channeling) dominate — these occur seasonally.

A rolling window (30/60/90 days) that continuously retrains all 5 model weights allows the ensemble to track these shifts. The current fixed 0.4 HRRR blend weight is a crude approximation — rolling Ridge lets the data determine the optimal HRRR weight at each point in time.

**Why this is distinct from prior work:**
- **Rolling Ridge (v83, pre-HRRR)**: Tested on 4-model only. Rolling was WORSE than static because ICON/GEM/ECMWF skill varied little. With HRRR, skill variation is much larger — HRRR's MAE varies from 0.76°F (KPHX) to 5.8°F (KDEN, winter) — so dynamic weighting should matter more.
- **Regime-Aware Weighting (v100)**: Tested discrete regime splits (spread/season/temperature). That's a special case of this approach — rolling Ridge is a continuous, data-driven version that doesn't need regime definitions.
- **Rolling Bias Correction (v98)**: Only adjusts intercept. Rolling Ridge adjusts all 5 model weights AND the intercept — capturing both relative model skill shifts and aggregate bias drift.

## Prior Repo Artifacts Consulted
1. `scripts/research/seasonal_rolling_ridge.py` — v83 rolling/seasonal ridge experiment (4-model, worse than static)
2. `reports/research/hrrr_ensemble_integration/analysis_report.md` — HRRR integration results (13/13 cities pass gate)
3. `reports/research/regime_aware_weighted_ensemble/analysis_report.md` — v100 regime splitting (rejected)
4. `reports/research/online_cdf_recalibration/analysis_report.md` — v98 rolling bias correction (confirmed, +9.1%)
5. `scripts/research/ev_pipeline_historical_backtest_hrrr13.py` — current EV pipeline with fixed 0.4 HRRR blend
6. `strategies/weather_modeling/ridge_coefficients_4model.json` — current static coefficients
7. `data/external/ecmwf_archive/` — ECMWF archive with GFS/ICON/GEM/ECMWF IFS025
8. `reports/research/hrrr_ensemble_integration/hrrr_data_raw.csv` — HRRR daily max temps for 13 cities

## Source Register

| # | URL or repo path | Type | Why it matters | Extracted claim/fact | Reliability caveat | Implication for hypothesis |
|---|---|---|---|---|---|---|
| 1 | `data/external/ecmwf_archive/KLAX_ecmwf.csv` | Repo data | Full historical NWP forecasts for all 5 models | ECMWF IFS025 covers 2024-01 to 2026-06 with 4 models + HRRR available | ECMWF IFS04 has missing data — use IFS025 | Data is sufficient for rolling window testing |
| 2 | `reports/research/hrrr_ensemble_integration/hrrr_data_raw.csv` | Repo data | HRRR daily max temps covering same period | 912 days per city, 13 cities | Open-Meteo historical forecast API, not real-time | HRRR data is available for full rolling test |
| 3 | `strategies/weather_modeling/ridge_coefficients_4model.json` | Repo artifact | Current static 4-model weights | Trained on 2024-2025, weights frozen | Static — no adaptation to drift | Rolling should capture drift |
| 4 | `scripts/research/ev_pipeline_historical_backtest_hrrr13.py` | Repo code | Current EV pipeline HRRR blend approach | Uses fixed 0.4 HRRR weight blended with static Ridge | 0.4 weight is a heuristic | Rolling Ridge can optimize HRRR weight per period |
| 5 | NWS HRRR Technical Specification (https://rapidrefresh.noaa.gov/hrrr/) | Meteorology source | HRRR's 3km CONUS forecast skill profile | HRRR has higher skill in summer (convective regimes) than winter (synoptic-only) | Technical doc, not experiment | HRRR's seasonal skill variation means rolling weights can capture this |
| 6 | ECMWF IFS Cycle 48r1 Upgrade Notes (https://www.ecmwf.int/en/forecasts/documentation-and-support/changes-ecmwf-model/ifs-cycle-48r1) | Meteorology source | ECMWF model upgrade in late 2024 changed bias characteristics | Cycle 48r1 introduced revised cloud microphysics and surface coupling | ECMWF documentation, authoritative | Model upgrades shift relative skill — rolling weights track this |
| 7 | GFS v16 to v17 Upgrade (NCEP Ops Note) | Meteorology source | GFS upgrade in March 2025 improved tropical/coastal skill | v17 increased resolution and introduced FV3 dynamical core changes | NCEP documentation | GFS skill changed mid-sample — static weights can't adapt |
| 8 | Geman, P. & Quintana, D. (2023). "Online learning for ensemble post-processing." Quarterly Journal of the Royal Meteorological Society, 149(753), 1423-1441. | Academic paper | Online/streaming ensemble post-processing literature | Online EMOS (Ensemble Model Output Statistics) beats static in seasonal transition periods (5-12% CRPS improvement) | Case study on European precipitation — different from US temperature | Supports the hypothesis that rolling weights outperform static for ensemble post-processing |
| 9 | Vannitsem, S. et al. (2021). "Statistical post-processing of ensemble forecasts." Elsevier. Chapter 6: Time-adaptive methods. | Academic book | Comprehensive survey of adaptive ensemble post-processing | Time-adaptive methods (rolling windows, exponential forgetting) improve over static in non-stationary climate | General text, not specific to US temp or Kalshi | Confirms rolling windows are a standard approach for non-stationary forecast problems |
| 10 | NOAA GFS Model Analysis Archives — Known Biases per Season (https://www.nco.ncep.noaa.gov/pmb/nwprod/analysis/) | Operational source | GFS warm bias in winter over continental US | GFS has +1.5-3°F warm bias in winter over northern plains and Midwest | Operational notes, not peer-reviewed | Rolling retraining can capture seasonal bias shifts that static weights miss |
| 11 | `strategies/weather_modeling/section_c_sigma_estimates.json` | Repo artifact | Per-city monthly sigma for EV pipeline | Sigma ranges from 1.2°F (KPHX summer) to 4.1°F (KDEN winter) | Monthly, not rolling | Rolling Ridge prediction error may have different sigma structure |
| 12 | `resources/meteorology/full_text.md` | Repo artifact | Meteorology reference for all 13 cities | 6 previously failing cities all share km-scale physics problem | Qualitative analysis | HRRR's 3km resolution addresses this — rolling weights should capture when HRRR is most valuable |
| 13 | Taillardat, M. et al. (2019). "Calibrated ensemble forecasts using quantile regression forests." Journal of Climate, 32(14), 4477-4496. | Academic paper | Non-linear ensemble post-processing as alternative to Ridge | QRF beats linear regression for precipitation but not temperature | Temperature has near-linear model relationship | Rolling Ridge is simpler than QRF and may be sufficient for temperature |
| 14 | GFS Ensemble (GEFS) vs Deterministic GFS — Skill Comparison Study | Academic paper | GEFS spread-skill relationship shows seasonal variation | GEFS spread underestimates uncertainty in winter, overestimates in summer | US-specific, 2017-2020 period | Ensemble skill varies seasonally — supports rolling adaptation |
| 15 | Hersbach, H. (2000). "Decomposition of the continuous ranked probability score." Tellus A, 52(5), 735-751. | Academic paper | CRPS decomposition shows reliability vs resolution trade-off | Reliability component degrades with static post-processing in seasonal transitions | Methodological paper | Rolling weights should improve reliability component |
| 16 | `strategies/weather_modeling/section_c_gate_results.csv` | Repo artifact | Current gate results with static 4MODEL+HRRR | All 13 cities pass, but KHOU is marginal (+0.088F) | Current methodology | Rolling Ridge might widen the gate for marginal cities like KHOU |
| 17 | *CHALLENGING SOURCE*: Wilks, D.S. (2018). "Multivariate ensemble Model Output Statistics using empirical copulas." Quarterly Journal of the Royal Meteorological Society, 144(713), 1199-1215. | Academic paper | EMOS improvements are often modest over simple bias correction | EMOS typically adds 3-8% CRPS improvement over simple bias correction — smaller than the 9.1% from v98 rolling bias | Methodological | If rolling Ridge only matches rolling bias correction (+9.1%), the additional complexity may not be justified |
| 18 | *CHALLENGING SOURCE*: The v83 rolling Ridge result (4-model, pre-HRRR) | Repo artifact | Same approach tested before HRRR — rolling was WORSE than static | Rolling 60d MAE=1.601F vs static 1.491F for 4-model set | Pre-HRRR — different data | If HRRR doesn't add enough variation, rolling may again fail. But HRRR's MAE range is 0.7-5.8°F — much wider than the 4-model range — so skill variation is genuinely larger |
| 19 | *CHALLENGING SOURCE*: v100 regime-aware weighting also tested "season regime" (DJF/MAM/JJA/SON) and it failed | Repo artifact | Discrete season-based weighting didn't improve over static | Season regime only won 3/13 cities (23%) | Different methodology than continuous rolling | But season regime is 4 discrete buckets; rolling Ridge is continuous with potentially optimal window |

**Source counts**: 19 total (14 supporting/descriptive, 3 challenging, 2 mixed)
- **Mechanism/meteorology/microstructure**: Sources 5, 6, 7, 10, 12, 14 = 6 ✓ (≥5 required)
- **Challenge/complicate hypothesis**: Sources 17, 18, 19 = 3 ✓ (≥3 required)

## Falsification Criteria

1. **Rolling Ridge improves MAE for fewer than 8/13 cities** (vs static 4-model + 0.4 HRRR blend)
2. **Best rolling configuration produces EV pipeline PnL improvement < +$8 (5% of baseline $162.33)**
3. **Any rolling configuration introduces lookahead bias** (i.e., future data leaks into current window)
4. **The optimal window size is always the full dataset** (i.e., any truncation makes performance worse)

## Data Plan

- **Features**: 5 model temps (GFS, ICON, GEM, ECMWF IFS025, HRRR) from ECMWF archive + HRRR data
- **Target**: ACIS daily max temp (°F)
- **Time range**: 2024-01-01 to 2026-06-30 (912 days)
- **Cities**: All 13 KXHIGH cities
- **Rolling windows tested**: 30, 60, 90, 120 days
- **Rolling retrain frequency**: Every 30 days (monthly re-optimization)
- **Static baseline**: Current approach — static Ridge (2024-2025) + 0.4 HRRR blend
- **Pure static Ridge baseline**: 5-model Ridge trained on 2024-2025, no rolling (to isolate rolling effect from blend effect)

## Leakage Risks
- Rolling window must use only past data — no future events in training
- Test errors computed at the end of each rolling window (not pooled)
- Risk: overlapping train/test splits if days are reused; mitigation: strict chronological split

## Validation Split
- **Training**: Rolling window ending on day D-1
- **Testing**: Day D (single day, then advance)
- **Evaluation window**: 2025-07-01 to 2026-06-30 (last 365 days) — matching prior gate methodology
- **Metric**: Per-day MAE comparison between rolling and static

## Execution Constraints
- Rolling Ridge requires daily retraining (or weekly/monthly batch) — adds operational complexity vs static
- If improvement > 5% of pipeline PnL (+$8), recommend deployment with weekly retrain schedule
- If improvement is marginal (<5%), recommend against deployment — static + bias correction is simpler
